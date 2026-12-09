"""Prove a DynamoDB point-in-time restore works, without touching the live table.

    python scripts/restore_test.py --table astrisk-dev-main

Restores the table to a NEW table named <table>-restore-<date>, waits for it, then compares
item counts per company and record type (BILL, LOG, CALL, COUNTER, IDEM, ...) with the live table and
spot-checks that an edited bill still has its edit-log entries.

It only reads the live table and never deletes anything. A restored table has no point-in-time
recovery, deletion protection or tags, and it costs storage until you remove it, so the last
line prints the delete command for someone with admin rights to run (the app's Lambda role has no
DeleteTable or DeleteItem).

Restoring to "now" means the live table may hold newer writes, so a restored count can be lower
(never higher). Use --exact only when nothing is writing, for example a quiet dev stack.
Restoring to an earlier time (--at 2026-12-01T09:00:00Z) is the real recovery case: expect the
counts to differ by what was written since.
"""

import argparse
import sys
from collections import Counter
from datetime import UTC, datetime

import boto3
from boto3.dynamodb.conditions import Attr, Key


def record_kind(pk: str) -> str:
    """'<company id>/<record type>' for a company's records (CO#<id>#BILL#...), else the first part."""
    if pk.startswith("CO#"):
        _, company_id, rest = pk.split("#", 2)
        return f"{company_id}/{rest.split('#', 1)[0]}"
    return pk.split("#", 1)[0]


def prefix_counts(table) -> Counter:
    """Items per company and record type, read consistently."""
    counts: Counter = Counter()
    kwargs = {"ProjectionExpression": "pk", "ConsistentRead": True}
    while True:
        page = table.scan(**kwargs)
        counts.update(record_kind(item["pk"]) for item in page["Items"])
        if "LastEvaluatedKey" not in page:
            return counts
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def compare(source: Counter, restored: Counter, exact: bool = False) -> tuple[list[str], list[str]]:
    """Return (report lines, problems). More items than the source means the wrong table or time."""
    lines: list[str] = []
    problems: list[str] = []
    for prefix in sorted(set(source) | set(restored)):
        s, r = source[prefix], restored[prefix]
        verdict = (
            "same" if s == r else ("fewer (written since the restore point)" if r < s else "MORE than the live table")
        )
        lines.append(f"  {prefix:<22} live {s:>6}   restored {r:>6}   {verdict}")
        if r > s:
            problems.append(f"{prefix}: restored table has more items than the live table")
        elif exact and r != s:
            problems.append(f"{prefix}: counts differ and --exact was given")
    return lines, problems


def edited_bill_has_log(table) -> str:
    """Find a bill that was edited and confirm its log entries came back. Returns a one-line result."""
    kwargs = {
        "FilterExpression": Attr("sk").eq("META")
        & Attr("pk").begins_with("CO#")
        & Attr("pk").contains("#BILL#")
        & Attr("edited").eq(True),
        "ProjectionExpression": "pk",
    }
    while True:
        page = table.scan(**kwargs)
        if page["Items"]:
            pk = page["Items"][0]["pk"]
            logs = table.query(
                KeyConditionExpression=Key("pk").eq(pk) & Key("sk").begins_with("LOG#"),
                Select="COUNT",
                ConsistentRead=True,
            )["Count"]
            return f"{pk}: {logs} edit-log entries" + ("" if logs else "  <-- PROBLEM: edited bill with no log")
        if "LastEvaluatedKey" not in page:
            return "no edited bill in the table, nothing to spot-check"
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--table", required=True, help="the live table, e.g. astrisk-dev-main")
    ap.add_argument("--region", default="ap-south-1")
    ap.add_argument("--at", help="restore to this UTC time (ISO 8601). Default: the latest restorable time")
    ap.add_argument("--exact", action="store_true", help="fail if any count differs (only when nothing is writing)")
    args = ap.parse_args(argv)

    client = boto3.client("dynamodb", region_name=args.region)
    ddb = boto3.resource("dynamodb", region_name=args.region)

    pitr = client.describe_continuous_backups(TableName=args.table)["ContinuousBackupsDescription"]
    status = pitr.get("PointInTimeRecoveryDescription", {}).get("PointInTimeRecoveryStatus")
    if status != "ENABLED":
        print(f"error: point-in-time recovery is {status} on {args.table}. Nothing to restore from.")
        return 1

    target = f"{args.table}-restore-{datetime.now(UTC):%Y%m%d-%H%M}"
    request = {"SourceTableName": args.table, "TargetTableName": target}
    if args.at:
        request["RestoreDateTime"] = datetime.fromisoformat(args.at.replace("Z", "+00:00"))
    else:
        request["UseLatestRestorableTime"] = True
    print(f"Restoring {args.table} to {target} ({args.at or 'latest restorable time'}) ...")
    client.restore_table_to_point_in_time(**request)
    client.get_waiter("table_exists").wait(TableName=target, WaiterConfig={"Delay": 10, "MaxAttempts": 180})
    print("Restored table is active.\n")

    lines, problems = compare(prefix_counts(ddb.Table(args.table)), prefix_counts(ddb.Table(target)), args.exact)
    print("Item counts by company and record type:")
    print("\n".join(lines))
    spot = edited_bill_has_log(ddb.Table(target))
    print(f"\nSpot-check: {spot}")
    if "PROBLEM" in spot:
        problems.append("an edited bill came back without its log")

    print("\nWhen you are done looking, an admin removes the restored table:")
    print(f"  aws dynamodb delete-table --table-name {target} --region {args.region}")
    if problems:
        print("\nRESTORE TEST FAILED:")
        print("\n".join(f"  - {p}" for p in problems))
        return 1
    print("\nRESTORE TEST PASSED. Record the date and the table name in the runbook's log.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
