"""Runtime configuration. Everything comes from environment variables or SSM.

Business details (name, address, phones) are never in the repo: they live in an
SSM parameter holding JSON, re-read every few minutes.
"""

import json
import os
import time

import boto3

# Shown only if the SSM parameter is missing, so a fresh dev stack still works.
# Fictional.
_PLACEHOLDER_BUSINESS = {
    "name": "Sample Service Co.",
    "tagline": "Your company tagline",
    "address": "1 Example Street, Sampletown",
    "phones": ["00000 00000"],
    "bill_prefix": "D-",
    # Bill customisation (per company, set in the SSM parameter)
    "bill_title": "Invoice cum Receipt",
    "bill_note": "",
    "payment_modes": ["Cash", "UPI", "Cheque"],
    # Extra bill fields a company insists on (names, phone, one item and payment mode are always required).
    # Any of: pin_code, address, machine_model, machine_serial, customer_id, purchase_date.
    "required_fields": [],
}

OPTIONAL_BILL_FIELDS = ("pin_code", "address", "machine_model", "machine_serial", "purchase_date", "customer_id")


class Settings:
    @property
    def table_name(self) -> str:
        return os.environ["TABLE_NAME"]

    @property
    def user_pool_id(self) -> str:
        return os.environ.get("USER_POOL_ID", "")

    @property
    def region(self) -> str:
        return os.environ.get("AWS_REGION", "ap-south-1")

    @property
    def business_param(self) -> str:
        return os.environ.get("BUSINESS_PARAM", "")

    @property
    def require_admin_mfa(self) -> bool:
        """Off while developing; switch on (Terraform var require_admin_mfa) before real use."""
        return os.environ.get("REQUIRE_ADMIN_MFA", "false").lower() == "true"


settings = Settings()


BUSINESS_CACHE_SECONDS = 300  # a changed parameter shows within this long, even on a warm container
_RETRY_SECONDS = 30  # after a failed read, fall back to the placeholder only briefly
_cached: tuple[float, dict] | None = None  # (expires at, value)


def business() -> dict:
    global _cached
    now = time.monotonic()
    if _cached and now < _cached[0]:
        return _cached[1]
    name = settings.business_param
    if not name:
        value, ttl = _PLACEHOLDER_BUSINESS, BUSINESS_CACHE_SECONDS
    else:
        try:
            ssm = boto3.client("ssm", region_name=settings.region)
            raw = ssm.get_parameter(Name=name)["Parameter"]["Value"]
            value, ttl = {**_PLACEHOLDER_BUSINESS, **json.loads(raw)}, BUSINESS_CACHE_SECONDS
        except Exception:  # missing or malformed: fall back rather than fail bills
            value, ttl = _PLACEHOLDER_BUSINESS, _RETRY_SECONDS
    _cached = (now + ttl, value)
    return value


def reset_business_cache() -> None:
    global _cached
    _cached = None
