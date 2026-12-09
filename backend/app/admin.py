"""Admin API. Every route needs an active admin with an authenticator enrolled."""

import csv
import io
import json
import logging
import re
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator

from . import auth, db, idp
from .auth import Admin
from .models import BillPatch, check_bill_rules, normalize_phone
from .money import to_money
from .pdf import render_bill
from .views import admin_row, bill_view

router = APIRouter(prefix="/admin")
log = logging.getLogger("astrisk.audit")

# One Lambda call has about 6 MB of response and 15 s to run. A month of bills
# is well inside both; three months is the most we promise.
MAX_RANGE_DAYS = 93


def audit(admin: dict, action: str, target: str = "") -> None:
    """One structured line per admin action, for CloudWatch."""
    log.warning(
        json.dumps(
            {
                "audit": action,
                "company": admin.get("company_id"),
                "by": admin["sub"],
                "by_name": admin.get("display_name"),
                "target": target,
            }
        )
    )


def _range(start: date | None, end: date | None, default_days: int = 7) -> tuple[str, str]:
    end = end or date.fromisoformat(db.ist_day(db.now()))
    start = start or end - timedelta(days=default_days - 1)
    if end < start:
        raise HTTPException(status_code=422, detail="the end date is before the start date")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(status_code=422, detail=f"choose at most {MAX_RANGE_DAYS} days at a time")
    return start.isoformat(), end.isoformat()


# --- bills -----------------------------------------------------------------------------


def _bill_candidates(term: str, digits: str, code: str) -> list[str]:
    """Ways an admin might type a bill number: as is, capitals, or just the number (124 -> ACME-000124)."""
    tries = [term, term.upper()]
    if digits == term and len(digits) <= 6:
        tries.append(f"{code}-{int(digits):06d}")
    return list(dict.fromkeys(tries))


def _search(admin: dict, term: str, digits: str, start_day: str, end_day: str) -> list[dict]:
    co = admin["company_id"]
    if not term:
        return db.list_range(co, start_day, end_day)
    for candidate in _bill_candidates(term, digits, db.company_settings(co)["code"]):
        bill = db.get_bill(co, candidate)
        if bill:
            return [bill]
    if digits:  # not a bill number: treat it as a customer phone
        try:
            return db.list_by_phone(co, normalize_phone(digits), start_day, end_day)
        except ValueError:
            return []
    return []


@router.get("/bills")
def list_bills(
    admin: dict = Admin,
    start: date | None = None,
    end: date | None = None,
    q: str = Query("", max_length=40),
    worker: str = Query("", max_length=64),
    payment_mode: str = Query("", max_length=30),
    include_cancelled: bool = False,
    limit: int = Query(500, ge=1, le=1000),
):
    start_day, end_day = _range(start, end)
    term = q.strip()
    digits = re.sub(r"\D", "", term)

    items = _search(admin, term, digits, start_day, end_day)

    rows = []
    for item in items:
        if worker and item["worker_id"] != worker:
            continue
        if item["type"] == "bill":
            if item["status"] == "cancelled" and not include_cancelled:
                continue
            if payment_mode and item["payment_mode"] != payment_mode:
                continue
        elif term or payment_mode:  # calls have no number, phone or payment mode
            continue
        rows.append(admin_row(item))
    return {"items": rows[:limit], "truncated": len(rows) > limit, "start": start_day, "end": end_day}


def _bill(admin: dict, bill_no: str) -> dict:
    bill = db.get_bill(admin["company_id"], bill_no)
    if not bill:
        raise db.NotFound(bill_no)
    return bill


@router.get("/bills/{bill_no}")
def get_bill(bill_no: str, admin: dict = Admin):
    return bill_view(_bill(admin, bill_no))


@router.patch("/bills/{bill_no}")
def edit_bill(bill_no: str, patch: BillPatch, admin: dict = Admin):
    """Only admins edit a saved bill (client decision, 2026-12-09). Every change is logged with the admin's name."""
    try:
        check_bill_rules(db.company_settings(admin["company_id"]), patch.model_dump(), only=patch.model_fields_set)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    bill = db.update_bill(admin, bill_no, patch)
    audit(admin, "edit_bill", bill_no)
    return bill_view(bill)


@router.get("/bills/{bill_no}/log")
def bill_log(bill_no: str, admin: dict = Admin):
    _bill(admin, bill_no)
    log_rows = db.get_log(admin["company_id"], bill_no)
    return {"items": [{k: e[k] for k in ("field", "old", "new", "by_name", "at")} for e in log_rows]}


@router.get("/bills/{bill_no}/pdf")
def bill_pdf(bill_no: str, admin: dict = Admin):
    return Response(
        content=render_bill(_bill(admin, bill_no), db.company_settings(admin["company_id"])),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{bill_no}.pdf"', "Cache-Control": "no-store"},
    )


@router.post("/bills/{bill_no}/cancel")
def cancel_bill(bill_no: str, admin: dict = Admin):
    bill = db.cancel_bill(admin, bill_no)
    audit(admin, "cancel_bill", bill_no)
    return bill_view(bill)


# --- summary -----------------------------------------------------------------------------


@router.get("/summary")
def summary(
    admin: dict = Admin,
    start: date | None = None,
    end: date | None = None,
    payment_mode: str = Query("", max_length=30),
):
    """Worked out from the records each time. Cancelled bills are counted apart and left out of money."""
    start_day, end_day = _range(start, end, default_days=30)
    amount = Decimal("0")
    billed = no_bill = cancelled = 0
    by_worker: dict[str, dict] = {}
    by_mode: dict[str, dict] = {}

    for item in db.list_range(admin["company_id"], start_day, end_day):
        w = by_worker.setdefault(
            item["worker_id"],
            {
                "worker_id": item["worker_id"],
                "name": item.get("worker_name", ""),
                "bills": 0,
                "no_bill": 0,
                "amount": Decimal("0"),
            },
        )
        if item["type"] == "call":
            no_bill += 1
            w["no_bill"] += 1
            continue
        if item["status"] == "cancelled":
            cancelled += 1
            continue
        if payment_mode and item["payment_mode"] != payment_mode:
            continue
        total = to_money(item["total"])
        billed += 1
        amount += total
        w["bills"] += 1
        w["amount"] += total
        m = by_mode.setdefault(item["payment_mode"], {"mode": item["payment_mode"], "bills": 0, "amount": Decimal("0")})
        m["bills"] += 1
        m["amount"] += total

    money = lambda d: f"{d:.2f}"  # noqa: E731 - money travels as strings
    return {
        "start": start_day,
        "end": end_day,
        "payment_mode": payment_mode,
        "amount": money(amount),
        "billed": billed,
        "no_bill": no_bill,
        "calls_total": billed + no_bill,
        "cancelled": cancelled,
        "by_worker": sorted(
            ({**w, "amount": money(w["amount"])} for w in by_worker.values() if w["bills"] or w["no_bill"]),
            key=lambda w: Decimal(w["amount"]),
            reverse=True,
        ),
        "by_mode": sorted(
            ({**m, "amount": money(m["amount"])} for m in by_mode.values()), key=lambda m: -Decimal(m["amount"])
        ),
    }


# --- export ------------------------------------------------------------------------------

CSV_COLUMNS = [
    "Bill no", "Date", "Time", "Associate", "Customer", "Phone", "Address", "Pin code", "Machine model",
    "Machine serial", "Date of purchase", "Customer ID", "Items", "Total", "Payment mode", "Status", "Edited",
]  # fmt: skip


def safe_cell(value) -> str:
    """Stop spreadsheet formulas: a cell starting with = + - @ is run by Excel when the file is opened."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@router.get("/export.csv")
def export_csv(admin: dict = Admin, start: date | None = None, end: date | None = None):
    start_day, end_day = _range(start, end, default_days=30)
    out = io.StringIO()
    out.write("﻿")  # lets Excel read names in any script correctly
    writer = csv.writer(out)
    writer.writerow(CSV_COLUMNS)
    for item in db.list_range(admin["company_id"], start_day, end_day):
        if item["type"] != "bill":
            continue
        created = db.datetime.fromisoformat(item["created_at"].replace("Z", "+00:00")).astimezone(db.IST)
        items = "; ".join(f"{i['description']} {i['amount']:.2f}" for i in item["items"])
        writer.writerow(
            [safe_cell(v) for v in (
                item["bill_no"], created.strftime("%Y-%m-%d"), created.strftime("%H:%M"), item.get("worker_name", ""),
                item["customer_name"], item["phone"], item.get("address", ""), item.get("pin_code", ""),
                item.get("machine_model", ""), item.get("machine_serial", ""), item.get("purchase_date", ""),
                item.get("customer_id", ""), items, f"{item['total']:.2f}", item["payment_mode"], item["status"],
                "yes" if item.get("edited") else "no",
            )]
        )  # fmt: skip
    audit(admin, "export", f"{start_day}..{end_day}")
    return Response(
        content=out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="astrisk-bills-{start_day}-{end_day}.csv"',
            "Cache-Control": "no-store",
        },
    )


# --- users ----------------------------------------------------------------------------------


class NewWorker(BaseModel):
    username: str
    display_name: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=10, max_length=128)

    @field_validator("username")
    @classmethod
    def check_username(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,29}", v):
            raise ValueError("use 3 to 30 lowercase letters, numbers, dots or dashes")
        return v

    @field_validator("display_name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name is required")
        return v


class NewPassword(BaseModel):
    password: str = Field(min_length=10, max_length=128)


def _user_view(user: dict, mfa: bool | None = None) -> dict:
    view = {
        "id": user["sub"],
        "username": user.get("username", ""),
        "display_name": user.get("display_name", ""),
        "role": user.get("role", "worker"),
        "active": bool(user.get("active")),
    }
    if user.get("role") == "admin":
        view["authenticator"] = mfa
    return view


def _target(admin: dict, user_id: str) -> dict:
    user = db.get_company_user(admin["company_id"], user_id)  # another company's user reads as missing
    if not user:
        raise db.NotFound(user_id)
    return {**user, "sub": user_id}


def _idp(call, *args):
    try:
        return call(*args)
    except idp.UserExists as e:
        raise HTTPException(status_code=409, detail="That username is already taken.") from e
    except idp.BadPassword as e:
        raise HTTPException(status_code=422, detail=f"Password not accepted: {e}") from e
    except idp.IdpError as e:
        raise HTTPException(status_code=502, detail="The sign-in service did not respond. Try again.") from e


@router.get("/users")
def list_users(admin: dict = Admin):
    users = []
    for u in db.list_users(admin["company_id"]):
        mfa = None
        if u.get("role") == "admin":
            try:
                mfa = idp.mfa_enrolled(u["username"])
            except (idp.IdpError, KeyError):
                mfa = None
        users.append(_user_view(u, mfa))
    return {"items": users}


@router.post("/users", status_code=201)
def create_worker(data: NewWorker, admin: dict = Admin):
    # Cognito usernames are shared by every company, so each company's start with its code (acme.ravi).
    prefix = db.company_settings(admin["company_id"])["code"].lower() + "."
    username = data.username if data.username.startswith(prefix) else prefix + data.username
    sub = _idp(idp.create_worker, username, data.password)
    user = db.put_user(admin["company_id"], sub, username, data.display_name, "worker")
    audit(admin, "create_worker", username)
    return _user_view({**user, "sub": sub})


@router.post("/users/{user_id}/password")
def reset_password(user_id: str, data: NewPassword, admin: dict = Admin):
    target = _target(admin, user_id)
    if user_id == admin["sub"]:
        raise HTTPException(status_code=400, detail="Ask the other admin to change your password.")
    _idp(idp.set_password, target["username"], data.password)
    _idp(idp.sign_out_everywhere, target["username"])
    audit(admin, "reset_password", target["username"])
    return {"ok": True}


@router.post("/users/{user_id}/revoke")
def revoke(user_id: str, admin: dict = Admin):
    target = _target(admin, user_id)
    if user_id == admin["sub"]:
        raise HTTPException(status_code=400, detail="You cannot switch yourself off.")
    if target.get("role") == "admin" and target.get("active"):
        people = db.list_users(admin["company_id"])
        others = [u for u in people if u.get("role") == "admin" and u.get("active") and u["pk"] != target["pk"]]
        if not others:
            raise HTTPException(status_code=409, detail="That is the last active admin.")
    db.set_user_active(user_id, False)  # first: the app refuses them from this moment
    _idp(idp.disable, target["username"])
    _idp(idp.sign_out_everywhere, target["username"])
    audit(admin, "revoke", target["username"])
    return {"ok": True}


@router.post("/users/{user_id}/restore")
def restore(user_id: str, admin: dict = Admin):
    target = _target(admin, user_id)
    _idp(idp.enable, target["username"])
    db.set_user_active(user_id, True)
    audit(admin, "restore", target["username"])
    return {"ok": True}


@router.post("/users/{user_id}/reset-authenticator")
def reset_authenticator(user_id: str, admin: dict = Admin):
    """Recovery for an admin who lost their phone. The other admin runs it."""
    target = _target(admin, user_id)
    if target.get("role") != "admin":
        raise HTTPException(status_code=400, detail="Only admins have an authenticator.")
    if user_id == admin["sub"]:
        raise HTTPException(status_code=400, detail="Ask the other admin to reset yours.")
    _idp(idp.reset_mfa, target["username"])
    _idp(idp.sign_out_everywhere, target["username"])
    auth.forget_authenticator(user_id)
    audit(admin, "reset_authenticator", target["username"])
    return {"ok": True}
