"""Create a company, or update its settings, in a table.

    python scripts/create_company.py --table astrisk-dev-main --details local/acme/business.json

The details file comes from scripts/company_bill.py (it is checked there first). It must include
`code`. If no company has that code yet, one is created with a new permanent company id; otherwise
that company's settings are updated (its code and id never change). Prints the company id, which
nothing in the app ever shows or accepts.

Reads and writes the table you name, so run it only against the stack you mean (dev has fake data only).
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--table", required=True)
    ap.add_argument("--details", required=True, help="JSON file made by company_bill.py")
    ap.add_argument("--region", default="ap-south-1")
    args = ap.parse_args(argv)

    os.environ["TABLE_NAME"] = args.table
    os.environ.setdefault("AWS_DEFAULT_REGION", args.region)
    os.environ.setdefault("AWS_REGION", args.region)
    from company_bill import validate

    from app import db

    details = json.loads(Path(args.details).read_text(encoding="utf-8"))
    config, errors, warnings = validate(details)
    for w in warnings:
        print("warning:", w)
    if not config.get("code"):
        errors.append("the details need a code (1-6 capital letters or digits).")
    for e in errors:
        print("error:  ", e)
    if errors:
        return 1

    existing = db.get_company_by_code(config["code"])
    if existing:
        db.update_company(existing["company_id"], config)
        print(f"Updated {config['code']} ({existing['company_id']}).")
    else:
        item = db.create_company(config["code"], config)
        print(f"Created {config['code']} ({item['company_id']}).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
