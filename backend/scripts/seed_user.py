"""Create a user in Cognito and in the app table (dev bootstrap, before the admin screens exist).

    python scripts/seed_user.py --pool-id ... --table astrisk-dev-main \
        --username asha --name "Asha (test)" --role worker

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
parser.add_argument("--username", required=True)
parser.add_argument("--name", required=True, help="display name shown on bills")
parser.add_argument("--role", choices=["worker", "admin"], default="worker")
parser.add_argument("--region", default="ap-south-1")
args = parser.parse_args()

password = os.environ.get("SEED_PASSWORD") or getpass.getpass("Password (min 10 chars, upper, lower, number): ")
idp = boto3.client("cognito-idp", region_name=args.region)

created = idp.admin_create_user(
    UserPoolId=args.pool_id, Username=args.username, MessageAction="SUPPRESS", TemporaryPassword=password
)
sub = next(a["Value"] for a in created["User"]["Attributes"] if a["Name"] == "sub")
idp.admin_set_user_password(UserPoolId=args.pool_id, Username=args.username, Password=password, Permanent=True)
idp.admin_add_user_to_group(UserPoolId=args.pool_id, Username=args.username, GroupName=args.role)
# Write the app's user record the same way the app does, so the admin Associates list sees it.
os.environ["TABLE_NAME"] = args.table
os.environ.setdefault("AWS_DEFAULT_REGION", args.region)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import db  # noqa: E402

db.put_user(sub, args.username, args.name, args.role)
print(f"Created {args.role} {args.username} ({sub})")
