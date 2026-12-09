"""Create a user in Cognito and in the app table (dev bootstrap, before the admin screens exist).

    python scripts/seed_user.py --pool-id ... --table astrisk-dev-main --company ACME \
        --username acme.asha --name "Asha (test)" --role worker

The company must already exist (scripts/create_company.py). Usernames are shared by every company,
so start yours with the company code in lower case and a dot (acme.asha).

Prompts for the password (or reads it from the SEED_PASSWORD environment variable, for
non-interactive use). Workers can then be added from the app's Workers screen; use this
script for the first admins. An admin signs in with just the password the first time, and the
app then walks them through setting up an authenticator app.
"""

import argparse
import getpass
import os
import sys
from pathlib import Path

import boto3

parser = argparse.ArgumentParser()
parser.add_argument("--pool-id", required=True)
parser.add_argument("--table", required=True)
parser.add_argument("--company", required=True, help="company code, e.g. ACME")
parser.add_argument("--username", required=True)
parser.add_argument("--name", required=True, help="display name shown on bills")
parser.add_argument("--role", choices=["worker", "admin"], default="worker")
parser.add_argument("--region", default="ap-south-1")
args = parser.parse_args()

if not args.username.startswith(args.company.lower() + "."):
    sys.exit(f"error: the username must start with '{args.company.lower()}.' (the company code, then a dot).")
os.environ["TABLE_NAME"] = args.table
os.environ.setdefault("AWS_DEFAULT_REGION", args.region)
os.environ.setdefault("AWS_REGION", args.region)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import db  # noqa: E402

company = db.get_company_by_code(args.company)
if not company:
    sys.exit(f"error: no company with code {args.company} in {args.table}. Run scripts/create_company.py first.")

password = os.environ.get("SEED_PASSWORD") or getpass.getpass("Password (min 10 chars, upper, lower, number): ")
idp = boto3.client("cognito-idp", region_name=args.region)

created = idp.admin_create_user(
    UserPoolId=args.pool_id, Username=args.username, MessageAction="SUPPRESS", TemporaryPassword=password
)
sub = next(a["Value"] for a in created["User"]["Attributes"] if a["Name"] == "sub")
idp.admin_set_user_password(UserPoolId=args.pool_id, Username=args.username, Password=password, Permanent=True)
idp.admin_add_user_to_group(UserPoolId=args.pool_id, Username=args.username, GroupName=args.role)
# Write the app's user record the same way the app does, so the admin Associates list sees it.
db.put_user(company["company_id"], sub, args.username, args.name, args.role)
print(f"Created {args.role} {args.username} ({sub})")
