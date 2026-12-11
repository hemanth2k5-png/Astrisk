import re
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from .money import to_money


def normalize_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10:
        raise ValueError("phone must be a 10-digit number")
    return digits


class LineItem(BaseModel):
    description: str = Field(min_length=1, max_length=200)
    amount: Decimal = Field(ge=0, le=Decimal("9999999"))

    @field_validator("description")
    @classmethod
    def strip_description(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("description is required")
        return v

    @field_validator("amount")
    @classmethod
    def round_amount(cls, v: Decimal) -> Decimal:
        return to_money(v)


def check_bill_rules(settings: dict, values: dict, only: set[str] | None = None) -> None:
    """A company's own rules (payment modes, required fields) are settings, not code, so the
    routes check them with that company's settings. With `only`, just those fields are checked
    (an edit that leaves a field alone must not fail because of it). Raises ValueError."""
    mode = values.get("payment_mode")
    if mode is not None and (only is None or "payment_mode" in only) and mode not in settings["payment_modes"]:
        raise ValueError("unknown payment mode")
    for field in settings.get("required_fields", []):
        if only is not None and field not in only:
            continue
        value = values.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ValueError(f"{field} is required")


class BillFields(BaseModel):
    """Fields shared by create and edit (O4: name, phone, item and payment mode required)."""

    customer_name: str = Field(min_length=1, max_length=100)
    phone: str
    pin_code: str = Field(default="", max_length=10)
    address: str = Field(default="", max_length=300)
    machine_model: str = Field(default="", max_length=100)
    machine_serial: str = Field(default="", max_length=100)
    purchase_date: date | None = None
    customer_id: str = Field(default="", max_length=50)
    items: list[LineItem] = Field(min_length=1, max_length=30)
    payment_mode: str

    @field_validator("phone")
    @classmethod
    def check_phone(cls, v: str) -> str:
        return normalize_phone(v)

    @field_validator("customer_name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("customer name is required")
        return v


class CallCreate(BaseModel):
    """A call that ended without a bill: just enough to see where the associate went and for what."""

    product: str = Field(default="", max_length=100)
    location: str = Field(default="", max_length=100)

    @field_validator("product", "location")
    @classmethod
    def trim(cls, v: str) -> str:
        return v.strip()


class BillCreate(BillFields):
    # Generated on the phone per draft; makes retries after a dropped
    # connection safe (same client_id returns the same bill).
    client_id: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9-]+$")
    # Admins only: the associate who did the job, when an admin enters the bill for them.
    # Left out (or the admin's own id) means the bill is the admin's own.
    attended_by: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9-]+$")


class BillPatch(BaseModel):
    """Any subset of the bill fields, plus the version the client last saw."""

    version: int
    customer_name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = None
    pin_code: str | None = Field(default=None, max_length=10)
    address: str | None = Field(default=None, max_length=300)
    machine_model: str | None = Field(default=None, max_length=100)
    machine_serial: str | None = Field(default=None, max_length=100)
    purchase_date: date | None = None
    customer_id: str | None = Field(default=None, max_length=50)
    items: list[LineItem] | None = Field(default=None, min_length=1, max_length=30)
    payment_mode: str | None = None

    @field_validator("phone")
    @classmethod
    def check_phone(cls, v: str | None) -> str | None:
        return None if v is None else normalize_phone(v)

    @field_validator("customer_name")
    @classmethod
    def strip_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if not v:
            raise ValueError("customer name is required")
        return v
