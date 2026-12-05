"""Runtime configuration. Everything comes from environment variables or SSM.

Business details (name, address, phones) are never in the repo: they live in an
SSM parameter holding JSON, read once per Lambda container.
"""

import json
import os
from functools import lru_cache

import boto3

# Shown only if the SSM parameter is missing, so a fresh dev stack still works.
# Fictional.
_PLACEHOLDER_BUSINESS = {
    "name": "Sample Service Co.",
    "tagline": "Appliance sales and service",
    "address": "1 Example Street, Sampletown",
    "phones": ["00000 00000"],
    "bill_prefix": "D-",
    # Bill customisation (per company, set in the SSM parameter)
    "bill_title": "Invoice cum Receipt",
    "bill_note": "",
    "payment_modes": ["Cash", "UPI", "Cheque"],
}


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


settings = Settings()


@lru_cache(maxsize=1)
def business() -> dict:
    name = settings.business_param
    if not name:
        return _PLACEHOLDER_BUSINESS
    try:
        ssm = boto3.client("ssm", region_name=settings.region)
        value = ssm.get_parameter(Name=name)["Parameter"]["Value"]
        return {**_PLACEHOLDER_BUSINESS, **json.loads(value)}
    except Exception:  # missing or malformed: fall back rather than fail bills
        return _PLACEHOLDER_BUSINESS
