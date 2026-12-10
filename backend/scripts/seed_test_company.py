"""Create the fake test company TESTMNC with users and made-up bills (fake data only).

    python scripts/seed_test_company.py --pool-id ... --table astrisk-dev-main

Makes company TESTMNC, an admin (testmnc.admin) and two associates (testmnc.ravi, testmnc.meena),
24 bills and 2 no-bill calls (all dated the day you run it). It exists to click through the
app and to check that one company never sees another's data (log in as demo.* and as testmnc.*).
Safe to run once; it stops if the company already exists. Passwords come from SEED_PASSWORD or a prompt.
"""

import argparse
import getpass
import os
import random
import sys
from pathlib import Path

import boto3

ap = argparse.ArgumentParser()
ap.add_argument("--pool-id", required=True)
ap.add_argument("--table", required=True)
ap.add_argument("--region", default="ap-south-1")
args = ap.parse_args()

os.environ["TABLE_NAME"] = args.table
os.environ.setdefault("AWS_DEFAULT_REGION", args.region)
os.environ.setdefault("AWS_REGION", args.region)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import db  # noqa: E402
from app.models import BillCreate  # noqa: E402

CODE = "TESTMNC"
if db.get_company_by_code(CODE):
    sys.exit(f"{CODE} already exists in {args.table}; nothing done.")

password = os.environ.get("SEED_PASSWORD") or getpass.getpass("Password for the three test users: ")
company = db.create_company(
    CODE,
    {
        "name": "Test MNC Appliance Care",
        "tagline": "Fake company for testing",
        "address": "1 Sample Street, Testville 600001",
        "phones": ["+91 90000 00001"],
        "payment_modes": ["Cash", "UPI"],
    },
)
co = company["company_id"]
idp = boto3.client("cognito-idp", region_name=args.region)


def make_user(username, display, role):
    created = idp.admin_create_user(
        UserPoolId=args.pool_id, Username=username, MessageAction="SUPPRESS", TemporaryPassword=password
    )
    sub = next(a["Value"] for a in created["User"]["Attributes"] if a["Name"] == "sub")
    idp.admin_set_user_password(UserPoolId=args.pool_id, Username=username, Password=password, Permanent=True)
    idp.admin_add_user_to_group(UserPoolId=args.pool_id, Username=username, GroupName=role)
    db.put_user(co, sub, username, display, role)
    return db.get_company_user(co, sub)


admin = make_user("testmnc.admin", "Test Admin", "admin")
people = [make_user("testmnc.ravi", "Ravi (test)", "worker"), make_user("testmnc.meena", "Meena (test)", "worker")]

JOBS = [
    ("Washing machine", "Drain pump replaced", 850),
    ("Washing machine", "Door lock assembly", 620),
    ("Refrigerator", "Compressor relay", 480),
    ("Refrigerator", "Gas refill and leak check", 1800),
    ("Air conditioner", "Gas top-up", 2200),
    ("Air conditioner", "Fan motor capacitor", 540),
    ("Microwave oven", "Magnetron replaced", 1950),
    ("Water purifier", "Filter set", 760),
    ("Mixer grinder", "Motor winding", 900),
    ("Television", "Power board repair", 1500),
]
NAMES = ["Anand K", "Bhavani S", "Chitra R", "Dinesh M", "Eswari P", "Farook A", "Geetha N", "Hari V"]

random.seed(7)
n = 0
for i in range(24):
    person = people[i % 2]
    machine, part, price = random.choice(JOBS)
    items = [{"description": part, "amount": price}, {"description": "Service charge", "amount": 300}]
    bill = db.create_bill(
        person,
        BillCreate(
            customer_name=random.choice(NAMES),
            phone=f"9{random.randint(100000000, 999999999)}",
            pin_code="600001",
            address=f"{random.randint(1, 99)} Sample Nagar, Testville",
            machine_model=f"{machine} {random.choice(['A1', 'B2', 'C3'])}",
            machine_serial=f"SN{random.randint(10000, 99999)}",
            items=items,
            payment_mode=random.choice(["Cash", "UPI"]),
            client_id=f"seed-testmnc-{i:03d}",
        ),
    )
    n += 1
for person in people:
    db.create_call(person)
print(f"Created {CODE} ({co}): admin testmnc.admin, associates testmnc.ravi and testmnc.meena, {n} bills, 2 calls.")
