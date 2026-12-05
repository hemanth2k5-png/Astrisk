"""The real app.idp module against moto's Cognito, so a wrong method or parameter name fails here
and not as a 502 on the deployed API. (botocore checks parameter names before moto sees the call.)"""

import boto3
import pytest
from moto import mock_aws

from app import idp
from app.config import settings


@pytest.fixture()
def pool(monkeypatch):
    with mock_aws():
        client = boto3.client("cognito-idp", region_name="ap-south-1")
        policy = {  # the same rules as infra/modules/auth
            "PasswordPolicy": {
                "MinimumLength": 10,
                "RequireLowercase": True,
                "RequireUppercase": True,
                "RequireNumbers": True,
                "RequireSymbols": False,
            }
        }
        pool_id = client.create_user_pool(PoolName="astrisk-test-users", Policies=policy)["UserPool"]["Id"]
        client.create_group(UserPoolId=pool_id, GroupName="worker")
        monkeypatch.setenv("USER_POOL_ID", pool_id)
        idp._client.cache_clear()
        yield client, pool_id
        idp._client.cache_clear()


def test_create_and_manage_a_worker_through_the_real_module(pool):
    client, pool_id = pool
    assert settings.user_pool_id == pool_id
    sub = idp.create_worker("arun.s", "Passw0rd123")
    user = client.admin_get_user(UserPoolId=pool_id, Username="arun.s")
    assert {a["Name"]: a["Value"] for a in user["UserAttributes"]}["sub"] == sub
    groups = client.admin_list_groups_for_user(UserPoolId=pool_id, Username="arun.s")["Groups"]
    assert [g["GroupName"] for g in groups] == ["worker"]

    idp.set_password("arun.s", "NewPassw0rd99")
    idp.disable("arun.s")
    assert client.admin_get_user(UserPoolId=pool_id, Username="arun.s")["Enabled"] is False
    idp.enable("arun.s")
    assert client.admin_get_user(UserPoolId=pool_id, Username="arun.s")["Enabled"] is True
    idp.sign_out_everywhere("arun.s")


def test_duplicate_username_is_reported_as_user_exists(pool):
    idp.create_worker("arun.s", "Passw0rd123")
    with pytest.raises(idp.UserExists):
        idp.create_worker("arun.s", "Passw0rd123")


def test_missing_user_is_an_idp_error_not_a_crash(pool):
    with pytest.raises(idp.IdpError):
        idp.disable("nobody")


def test_authenticator_calls_have_valid_parameters(pool):
    idp.create_worker("owner.a", "Passw0rd123")
    assert idp.mfa_enrolled("owner.a") is False
    idp.reset_mfa("owner.a")  # AdminSetUserMFAPreference: parameter names are validated by botocore
    assert idp.mfa_enrolled("owner.a") is False


def test_a_weak_password_is_reported_as_bad_password(pool):
    with pytest.raises(idp.BadPassword):
        idp.create_worker("arun.s", "weak")
