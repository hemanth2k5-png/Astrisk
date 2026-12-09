"""Runtime configuration: environment variables, and the defaults for a company's settings.

A company's own details (name, address, phones, bill wording, payment modes) live in
its settings record in the database (see db.company_settings), never in the repo.
"""

import os

# Used for any setting a company's record leaves out. Fictional.
DEFAULT_COMPANY_SETTINGS = {
    "name": "Sample Service Co.",
    "tagline": "Your company tagline",
    "address": "1 Example Street, Sampletown",
    "phones": ["00000 00000"],
    "bill_title": "Invoice cum Receipt",
    "bill_note": "",
    "payment_modes": ["Cash", "UPI", "Cheque"],
    # Extra bill fields a company insists on (names, phone, one item and payment mode are always required).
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
    def require_admin_mfa(self) -> bool:
        """Off while developing; switch on (Terraform var require_admin_mfa) before real use."""
        return os.environ.get("REQUIRE_ADMIN_MFA", "false").lower() == "true"


settings = Settings()
