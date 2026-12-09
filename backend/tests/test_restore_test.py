"""The restore-test script's checks, run against moto tables. Fake data only."""

import importlib.util
from collections import Counter
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

_spec = importlib.util.spec_from_file_location(
    "restore_test", Path(__file__).resolve().parent.parent / "scripts" / "restore_test.py"
)
restore_test = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(restore_test)


def _table(name):
    ddb = boto3.resource("dynamodb", region_name="ap-south-1")
    return ddb.create_table(
        TableName=name,
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
        AttributeDefinitions=[
            {"AttributeName": "pk", "AttributeType": "S"},
            {"AttributeName": "sk", "AttributeType": "S"},
        ],
    )


@pytest.fixture
def table():
    with mock_aws():
        yield _table("t-live")


def test_counts_are_per_company_and_record_type(table):
    for pk, sk in [
        ("CO#co_a#BILL#D-1", "META"),
        ("CO#co_a#BILL#D-1", "LOG#1"),
        ("CO#co_a#BILL#D-2", "META"),
        ("CO#co_b#BILL#X-1", "META"),
        ("CO#co_a#CALL#a", "META"),
        ("CO#co_a#COUNTER#bill", "META"),
        ("USER#u1", "META"),
        ("COMPANY#co_a", "META"),
    ]:
        table.put_item(Item={"pk": pk, "sk": sk})
    assert restore_test.prefix_counts(table) == Counter(
        {"co_a/BILL": 3, "co_b/BILL": 1, "co_a/CALL": 1, "co_a/COUNTER": 1, "USER": 1, "COMPANY": 1}
    )


def test_compare_accepts_fewer_but_never_more():
    live, restored = Counter(BILL=10, LOG=4), Counter(BILL=9, LOG=4)
    _, problems = restore_test.compare(live, restored)
    assert problems == []
    _, problems = restore_test.compare(live, Counter(BILL=11, LOG=4))
    assert problems == ["BILL: restored table has more items than the live table"]


def test_exact_mode_flags_any_difference():
    _, problems = restore_test.compare(Counter(BILL=10), Counter(BILL=9), exact=True)
    assert problems and "differ" in problems[0]
    _, problems = restore_test.compare(Counter(BILL=10), Counter(BILL=10), exact=True)
    assert problems == []


def test_spot_check_finds_an_edited_bill_and_its_log(table):
    table.put_item(Item={"pk": "CO#co_a#BILL#D-1", "sk": "META", "edited": False})
    assert "nothing to spot-check" in restore_test.edited_bill_has_log(table)
    table.put_item(Item={"pk": "CO#co_a#BILL#D-2", "sk": "META", "edited": True})
    assert "PROBLEM" in restore_test.edited_bill_has_log(table)
    table.put_item(Item={"pk": "CO#co_a#BILL#D-2", "sk": "LOG#2026-01-01T00:00:00Z#x"})
    assert restore_test.edited_bill_has_log(table) == "CO#co_a#BILL#D-2: 1 edit-log entries"


def test_whole_script_against_moto(table, capsys):
    """The restore call, the wait and the report, end to end."""
    boto3.client("dynamodb", region_name="ap-south-1").update_continuous_backups(
        TableName="t-live", PointInTimeRecoverySpecification={"PointInTimeRecoveryEnabled": True}
    )
    table.put_item(Item={"pk": "CO#co_a#BILL#D-1", "sk": "META", "edited": True})
    table.put_item(Item={"pk": "CO#co_a#BILL#D-1", "sk": "LOG#2026-01-01T00:00:00Z#x"})
    assert restore_test.main(["--table", "t-live", "--exact"]) == 0
    out = capsys.readouterr().out
    assert "RESTORE TEST PASSED" in out and "aws dynamodb delete-table --table-name t-live-restore-" in out
    assert "CO#co_a#BILL#D-1: 1 edit-log entries" in out


def test_script_refuses_without_point_in_time_recovery(table, capsys):
    assert restore_test.main(["--table", "t-live"]) == 1
    assert "point-in-time recovery is" in capsys.readouterr().out
