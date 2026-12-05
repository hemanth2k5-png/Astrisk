"""Who is calling, and are they still allowed in?

The API Gateway JWT authorizer verifies the Cognito access token (signature,
expiry, audience) before Lambda runs, so the claims below can be trusted. The
token alone is not enough: every request also reads the user's record, so a
revoked account is locked out on its next call even with a valid token.
"""

from fastapi import Depends, HTTPException, Request

from . import db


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
    return {**user, "sub": sub}


User = Depends(current_user)
