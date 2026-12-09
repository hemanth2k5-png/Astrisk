import os

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

os.environ.update(
    AWS_ACCESS_KEY_ID="test",
    AWS_SECRET_ACCESS_KEY="test",
    AWS_DEFAULT_REGION="ap-south-1",
    AWS_REGION="ap-south-1",
    TABLE_NAME="astrisk-test-main",
    REQUIRE_ADMIN_MFA="true",  # tests cover the enforced rule; one test checks it can be switched off
)

from app import auth, db, idp  # noqa: E402
from app.main import app  # noqa: E402


def _create_table():
    ddb = boto3.resource("dynamodb", region_name="ap-south-1")
    attrs = ["pk", "sk", "gsi1pk", "gsi1sk", "gsi2pk", "gsi2sk", "gsi3pk", "gsi3sk"]
    ddb.create_table(
        TableName="astrisk-test-main",
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": a, "AttributeType": "S"} for a in attrs],
        GlobalSecondaryIndexes=[
            {
                "IndexName": f"gsi{n}",
                "KeySchema": [
                    {"AttributeName": f"gsi{n}pk", "KeyType": "HASH"},
                    {"AttributeName": f"gsi{n}sk", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
            for n in (1, 2, 3)
        ],
    )
    return ddb.Table("astrisk-test-main")


TEST_COMPANY = "co_test000001"  # code "D", so bills are D-000001, D-000002, ...
OTHER_COMPANY = "co_other00002"  # code "ACME"


@pytest.fixture()
def table():
    with mock_aws():
        db._table.cache_clear()
        db.reset_settings_cache()
        t = _create_table()
        db.create_company("D", {"name": "Test Co"}, company_id=TEST_COMPANY)
        yield t
        db._table.cache_clear()
        db.reset_settings_cache()


@pytest.fixture()
def other_company(table):
    """A second company in the same table, for tests that must prove the two stay apart."""
    db.create_company("ACME", {"name": "Acme Repairs", "payment_modes": ["Cash", "Card"]}, company_id=OTHER_COMPANY)
    return OTHER_COMPANY


def add_user(table, sub, name, role="worker", active=True, company=TEST_COMPANY):
    db.put_user(company, sub, sub, name, role, active)  # username == sub keeps tests simple


class FakeIdp:
    """Stands in for Cognito. Records every call so tests can check what was asked."""

    def __init__(self):
        self.calls = []
        self.mfa = set()  # usernames with an authenticator
        self.existing = set()
        self.reject_password = False

    def _log(self, name, *args):
        self.calls.append((name, *args))

    def mfa_enrolled(self, username):
        return username in self.mfa

    def create_worker(self, username, password):
        from app import idp as real

        if username in self.existing:
            raise real.UserExists("exists")
        if self.reject_password:
            raise real.BadPassword("too weak")
        self.existing.add(username)
        self._log("create", username)
        return f"sub-{username}"

    def set_password(self, username, password):
        self._log("set_password", username)

    def disable(self, username):
        self._log("disable", username)

    def enable(self, username):
        self._log("enable", username)

    def sign_out_everywhere(self, username):
        self._log("sign_out", username)

    def reset_mfa(self, username):
        self.mfa.discard(username)
        self._log("reset_mfa", username)


@pytest.fixture(autouse=True)
def clean_auth_cache():
    auth._mfa_seen.clear()


@pytest.fixture()
def fake_idp(monkeypatch):
    fake = FakeIdp()
    for name in (
        "mfa_enrolled",
        "create_worker",
        "set_password",
        "disable",
        "enable",
        "sign_out_everywhere",
        "reset_mfa",
    ):
        monkeypatch.setattr(idp, name, getattr(fake, name))
    return fake


@pytest.fixture()
def client():
    return TestClient(app)


@pytest.fixture()
def login(monkeypatch):
    """login('sub') makes later requests carry the claims API Gateway's JWT
    authorizer would have verified; login(None) is an unauthenticated call."""

    def _login(sub):
        claims = {"sub": sub, "token_use": "access"} if sub else {}
        monkeypatch.setattr(auth, "_claims", lambda request: claims)

    return _login
