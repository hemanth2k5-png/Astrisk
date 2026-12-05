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
)

from app import auth, db  # noqa: E402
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


@pytest.fixture()
def table():
    with mock_aws():
        db._table.cache_clear()
        yield _create_table()
        db._table.cache_clear()


def add_user(table, sub, name, role="worker", active=True):
    table.put_item(Item={"pk": f"USER#{sub}", "sk": "META", "active": active, "role": role, "display_name": name})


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
