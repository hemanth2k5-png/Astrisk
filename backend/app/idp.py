"""Cognito admin calls, kept in one small module so tests can swap it out.

Passwords are only ever passed straight through to Cognito; nothing here stores
or logs them.
"""

from functools import lru_cache

import boto3
from botocore.exceptions import ClientError

from .config import settings


class IdpError(Exception):
    """The sign-in service refused or failed."""


class UserExists(IdpError):
    pass


class BadPassword(IdpError):
    pass


@lru_cache(maxsize=1)
def _client():
    return boto3.client("cognito-idp", region_name=settings.region)


def _call(method: str, **kwargs):
    try:
        return getattr(_client(), method)(UserPoolId=settings.user_pool_id, **kwargs)
    except ClientError as e:
        code = e.response["Error"]["Code"]
        if code == "UsernameExistsException":
            raise UserExists(code) from e
        if code == "InvalidPasswordException":
            raise BadPassword(e.response["Error"].get("Message", "password is too weak")) from e
        raise IdpError(code) from e


def mfa_enrolled(username: str) -> bool:
    user = _call("admin_get_user", Username=username)
    return "SOFTWARE_TOKEN_MFA" in user.get("UserMFASettingList", [])


def create_worker(username: str, password: str) -> str:
    """Create the account with a permanent password and put it in the worker group. Returns its sub."""
    created = _call("admin_create_user", Username=username, TemporaryPassword=password, MessageAction="SUPPRESS")
    sub = next(a["Value"] for a in created["User"]["Attributes"] if a["Name"] == "sub")
    # Permanent, so the first sign-in is not interrupted by a "choose a new password" step.
    _call("admin_set_user_password", Username=username, Password=password, Permanent=True)
    _call("admin_add_user_to_group", Username=username, GroupName="worker")
    return sub


def set_password(username: str, password: str) -> None:
    _call("admin_set_user_password", Username=username, Password=password, Permanent=True)


def disable(username: str) -> None:
    _call("admin_disable_user", Username=username)


def enable(username: str) -> None:
    _call("admin_enable_user", Username=username)


def sign_out_everywhere(username: str) -> None:
    _call("admin_user_global_sign_out", Username=username)


def reset_mfa(username: str) -> None:
    """Turn the authenticator off. The admin must enrol again before seeing data."""
    _call(
        "admin_set_user_mfa_preference",
        Username=username,
        SoftwareTokenMfaSettings={"Enabled": False, "PreferredMfa": False},
    )
