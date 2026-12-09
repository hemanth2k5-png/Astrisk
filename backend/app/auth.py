"""Who is calling, and are they still allowed in?

The API Gateway JWT authorizer verifies the Cognito access token (signature,
expiry, audience) before Lambda runs, so the claims below can be trusted. The
token alone is not enough: every request also reads the user's record, so a
revoked account is locked out on its next call even with a valid token.

Admin routes need more: the record must say role=admin AND the account must have
an authenticator app enrolled. Cognito's MFA setting is optional pool-wide (workers
have none), so the "admins must use MFA" rule is enforced here. The rule is behind
REQUIRE_ADMIN_MFA, off during development and meant to be switched on before go-live.
"""

import time

from fastapi import Depends, HTTPException, Request

from . import db, idp
from .config import settings

MFA_CACHE_SECONDS = 60
_mfa_seen: dict[str, float] = {}  # sub -> time we last confirmed an authenticator is enrolled


def _claims(request: Request) -> dict:
    event = request.scope.get("aws.event") or {}
    return event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})


def current_user(request: Request) -> dict:
    claims = _claims(request)
    sub = claims.get("sub")
    if not sub or claims.get("token_use") != "access":
        raise HTTPException(status_code=401, detail="not signed in")
    user = db.get_user(sub)
    if not user or not user.get("active"):
        raise HTTPException(status_code=403, detail="account is not active")
    company_id = user.get("company_id")
    if not company_id:
        raise HTTPException(status_code=403, detail="account is not active")  # fail closed: no company, no access
    try:
        db.company_settings(company_id)
    except db.CompanyMissing as e:
        raise HTTPException(status_code=403, detail="account is not active") from e
    return {**user, "sub": sub}


def has_authenticator(user: dict) -> bool:
    """True if this admin has TOTP switched on. Only 'yes' is cached, and only briefly."""
    if time.monotonic() - _mfa_seen.get(user["sub"], -1e9) < MFA_CACHE_SECONDS:
        return True
    try:
        enrolled = bool(user.get("username")) and idp.mfa_enrolled(user["username"])
    except idp.IdpError as e:
        raise HTTPException(status_code=503, detail="could not check sign-in settings, try again") from e
    if enrolled:
        _mfa_seen[user["sub"]] = time.monotonic()
    return enrolled


def forget_authenticator(sub: str) -> None:
    _mfa_seen.pop(sub, None)


def mfa_ok(user: dict) -> bool:
    """True when the authenticator rule is satisfied, or switched off (REQUIRE_ADMIN_MFA)."""
    return not settings.require_admin_mfa or has_authenticator(user)


def require_admin(user: dict = Depends(current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="admins only")
    if not mfa_ok(user):
        raise HTTPException(status_code=403, detail="authenticator_required")
    return user


User = Depends(current_user)
Admin = Depends(require_admin)
