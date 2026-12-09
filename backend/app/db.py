"""DynamoDB access. Key design is documented in docs/data-model.md."""

import json
import uuid
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from .config import business, settings
from .models import BillCreate, BillPatch
from .money import to_money

IST = timezone(timedelta(hours=5, minutes=30))
USERS_PARTITION = "USERS"

# Bill fields a worker may edit, in the order they are logged.
EDITABLE = (
    "customer_name",
    "phone",
    "pin_code",
    "address",
    "machine_model",
    "machine_serial",
    "purchase_date",
    "customer_id",
    "items",
    "payment_mode",
)


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def now() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"  # ms: stable sort order


def ist_day(dt: datetime) -> str:
    return dt.astimezone(IST).date().isoformat()


def day_bounds(day: str) -> tuple[str, str]:
    """UTC ISO bounds of an IST calendar day (inclusive start, inclusive end)."""
    start = datetime.fromisoformat(day).replace(tzinfo=IST)
    end = start + timedelta(days=1) - timedelta(milliseconds=1)
    return iso(start), iso(end) + "~"  # "~" sorts after any "#<id>" suffix


@lru_cache(maxsize=1)
def _table():
    return boto3.resource("dynamodb", region_name=settings.region).Table(settings.table_name)


def table():
    return _table()


def _client():
    return table().meta.client


# --- users -----------------------------------------------------------------


def get_user(sub: str) -> dict | None:
    """Revocation check: one strongly consistent read per request."""
    return table().get_item(Key={"pk": f"USER#{sub}", "sk": "META"}, ConsistentRead=True).get("Item")


def put_user(sub: str, username: str, display_name: str, role: str, active: bool = True) -> dict:
    """Create the app-side record for a Cognito user. gsi2 lists everyone under one partition."""
    item = {
        "pk": f"USER#{sub}",
        "sk": "META",
        "type": "user",
        "sub": sub,
        "username": username,
        "display_name": display_name,
        "role": role,
        "active": active,
        "created_at": iso(now()),
        "gsi2pk": USERS_PARTITION,
        "gsi2sk": f"{display_name.lower()}#{sub}",
    }
    table().put_item(Item=item)
    return item


def set_user_active(sub: str, active: bool) -> None:
    table().update_item(
        Key={"pk": f"USER#{sub}", "sk": "META"},
        UpdateExpression="SET active = :a",
        ConditionExpression="attribute_exists(pk)",
        ExpressionAttributeValues={":a": active},
    )


def list_users() -> list[dict]:
    resp = table().query(IndexName="gsi2", KeyConditionExpression=Key("gsi2pk").eq(USERS_PARTITION))
    return resp["Items"]


# --- bills -----------------------------------------------------------------


def _next_seq() -> int:
    resp = table().update_item(
        Key={"pk": "COUNTER#bill", "sk": "META"},
        UpdateExpression="ADD #n :one",
        ExpressionAttributeNames={"#n": "n"},
        ExpressionAttributeValues={":one": 1},
        ReturnValues="UPDATED_NEW",
    )
    return int(resp["Attributes"]["n"])


def _bill_keys(bill: dict) -> dict:
    """Index attributes derived from the bill itself."""
    return {
        "gsi1pk": f"WORKER#{bill['worker_id']}",
        "gsi1sk": f"{bill['created_at']}#{bill['bill_no']}",
        "gsi2pk": f"DAY#{bill['day']}",
        "gsi2sk": f"{bill['created_at']}#{bill['bill_no']}",
        "gsi3pk": f"PHONE#{bill['phone']}",
        "gsi3sk": f"{bill['created_at']}#{bill['bill_no']}",
    }


def _total(items: list[dict]) -> Decimal:
    return to_money(sum((i["amount"] for i in items), Decimal("0")))


def _dump_items(items) -> list[dict]:
    return [{"description": i.description, "amount": i.amount} for i in items]


def create_bill(user: dict, data: BillCreate, entered_by: dict | None = None) -> dict:
    """user owns the bill (Attended by). entered_by is who saved it, when that is someone else
    (an admin entering a bill for an associate); retries are matched on whoever saved it."""
    caller = entered_by or user
    if data.client_id:
        existing = _get_idempotent(caller["sub"], data.client_id)
        if existing:
            return existing

    seq = _next_seq()  # a number is burned if the write below fails; never reused
    bill_no = f"{business()['bill_prefix']}{seq:06d}"
    created = now()
    items = _dump_items(data.items)
    bill = {
        "pk": f"BILL#{bill_no}",
        "sk": "META",
        "type": "bill",
        "bill_no": bill_no,
        "status": "active",
        "worker_id": user["sub"],
        "worker_name": user.get("display_name", ""),
        "created_at": iso(created),
        "updated_at": iso(created),
        "day": ist_day(created),
        "edited": False,
        "version": 1,
        "customer_name": data.customer_name,
        "phone": data.phone,
        "pin_code": data.pin_code,
        "address": data.address,
        "machine_model": data.machine_model,
        "machine_serial": data.machine_serial,
        "purchase_date": data.purchase_date.isoformat() if data.purchase_date else "",
        "customer_id": data.customer_id,
        "items": items,
        "total": _total(items),
        "payment_mode": data.payment_mode,
    }
    if caller["sub"] != user["sub"]:
        bill["entered_by"] = caller["sub"]
        bill["entered_by_name"] = caller.get("display_name", "")
    bill.update(_bill_keys(bill))

    tx = [{"Put": {"TableName": settings.table_name, "Item": bill, "ConditionExpression": "attribute_not_exists(pk)"}}]
    if data.client_id:
        tx.append(
            {
                "Put": {
                    "TableName": settings.table_name,
                    "Item": {"pk": f"IDEM#{caller['sub']}#{data.client_id}", "sk": "META", "bill_no": bill_no},
                    "ConditionExpression": "attribute_not_exists(pk)",
                }
            }
        )
    try:
        _client().transact_write_items(TransactItems=tx)
    except ClientError as e:
        if e.response["Error"]["Code"] == "TransactionCanceledException" and data.client_id:
            existing = _get_idempotent(caller["sub"], data.client_id)  # lost a race with a retry
            if existing:
                return existing
        raise
    return bill


def _get_idempotent(sub: str, client_id: str) -> dict | None:
    item = table().get_item(Key={"pk": f"IDEM#{sub}#{client_id}", "sk": "META"}, ConsistentRead=True).get("Item")
    return get_bill(item["bill_no"]) if item else None


def get_bill(bill_no: str) -> dict | None:
    return table().get_item(Key={"pk": f"BILL#{bill_no}", "sk": "META"}, ConsistentRead=True).get("Item")


def get_bill_for(user: dict, bill_no: str) -> dict:
    """Workers see only their own bills; anything else is reported as missing."""
    bill = get_bill(bill_no)
    if not bill or bill["worker_id"] != user["sub"] or bill["status"] == "cancelled":
        raise NotFound(bill_no)
    return bill


def _stringify(field: str, value) -> str:
    if field == "items":
        return json.dumps([{"description": i["description"], "amount": str(i["amount"])} for i in value])
    return "" if value is None else str(value)


def update_bill(editor: dict, bill_no: str, patch: BillPatch) -> dict:
    """Admins only (checked by the route). The log records the editor; the bill keeps its owner."""
    bill = get_bill(bill_no)
    if not bill:
        raise NotFound(bill_no)
    if bill["status"] != "active":
        raise Conflict("a cancelled bill cannot be edited")
    if bill["version"] != patch.version:
        raise Conflict("bill was changed elsewhere; reload and try again")

    new_values: dict = {}
    for field in EDITABLE:
        if field not in patch.model_fields_set:
            continue
        value = getattr(patch, field)
        if value is None and field != "purchase_date":
            continue
        if field == "items":
            value = _dump_items(value)
        elif field == "purchase_date":
            value = value.isoformat() if value else ""
        if value != bill.get(field):
            new_values[field] = value
    if not new_values:
        return bill

    when = now()
    names = {"#ver": "version", "#upd": "updated_at", "#ed": "edited", "#st": "status", "#w": "worker_id"}
    values: dict = {
        ":v": bill["version"],
        ":nv": bill["version"] + 1,
        ":upd": iso(when),
        ":true": True,
        ":active": "active",
        ":w": bill["worker_id"],
    }
    sets = ["#upd = :upd", "#ed = :true", "#ver = :nv"]
    for i, (field, value) in enumerate(new_values.items()):
        names[f"#f{i}"] = field
        values[f":f{i}"] = value
        sets.append(f"#f{i} = :f{i}")
    if "items" in new_values:
        names["#tot"] = "total"
        values[":tot"] = _total(new_values["items"])
        sets.append("#tot = :tot")
    if "phone" in new_values:
        names["#g3"] = "gsi3pk"
        values[":g3"] = f"PHONE#{new_values['phone']}"
        sets.append("#g3 = :g3")

    tx = [
        {
            "Update": {
                "TableName": settings.table_name,
                "Key": {"pk": bill["pk"], "sk": "META"},
                "UpdateExpression": "SET " + ", ".join(sets),
                "ConditionExpression": "#ver = :v AND #st = :active AND #w = :w",
                "ExpressionAttributeNames": names,
                "ExpressionAttributeValues": values,
            }
        }
    ]
    # The log entries commit in the same transaction as the edit: both or neither.
    for field, value in new_values.items():
        tx.append(
            {
                "Put": {
                    "TableName": settings.table_name,
                    "Item": {
                        "pk": bill["pk"],
                        "sk": f"LOG#{iso(when)}#{uuid.uuid4().hex[:8]}",
                        "type": "log",
                        "bill_no": bill_no,
                        "field": field,
                        "old": _stringify(field, bill.get(field)),
                        "new": _stringify(field, value),
                        "by": editor["sub"],
                        "by_name": editor.get("display_name", ""),
                        "at": iso(when),
                    },
                }
            }
        )
    try:
        _client().transact_write_items(TransactItems=tx)
    except ClientError as e:
        if e.response["Error"]["Code"] == "TransactionCanceledException":
            raise Conflict("bill was changed elsewhere; reload and try again") from e
        raise
    return get_bill(bill_no)


def get_log(bill_no: str) -> list[dict]:
    resp = table().query(
        KeyConditionExpression=Key("pk").eq(f"BILL#{bill_no}") & Key("sk").begins_with("LOG#"),
        ScanIndexForward=False,
    )
    return resp["Items"]


# --- no-bill calls -----------------------------------------------------------


def create_call(user: dict) -> dict:
    created = now()
    call_id = uuid.uuid4().hex
    call = {
        "pk": f"CALL#{call_id}",
        "sk": "META",
        "type": "call",
        "id": call_id,
        "worker_id": user["sub"],
        "worker_name": user.get("display_name", ""),
        "created_at": iso(created),
        "day": ist_day(created),
        "gsi1pk": f"WORKER#{user['sub']}",
        "gsi1sk": f"{iso(created)}#{call_id}",
        "gsi2pk": f"DAY#{ist_day(created)}",
        "gsi2sk": f"{iso(created)}#{call_id}",
    }
    table().put_item(Item=call)
    return call


# --- worker history ----------------------------------------------------------


def list_for_worker(sub: str, start_day: str, end_day: str, limit: int = 300) -> list[dict]:
    """A worker's bills and calls, newest first, between two IST days (inclusive)."""
    lo, _ = day_bounds(start_day)
    _, hi = day_bounds(end_day)
    out: list[dict] = []
    kwargs = {
        "IndexName": "gsi1",
        "KeyConditionExpression": Key("gsi1pk").eq(f"WORKER#{sub}") & Key("gsi1sk").between(lo, hi),
        "ScanIndexForward": False,
    }
    while len(out) < limit:
        resp = table().query(**kwargs)
        out.extend(i for i in resp["Items"] if i.get("status") != "cancelled")
        if "LastEvaluatedKey" not in resp:
            break
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    return out[:limit]


# --- admin -------------------------------------------------------------------


def cancel_bill(admin: dict, bill_no: str) -> dict:
    """Mark a bill cancelled and log it, in one transaction. Never deletes; the number stays used."""
    bill = get_bill(bill_no)
    if not bill:
        raise NotFound(bill_no)
    if bill["status"] == "cancelled":
        raise Conflict("this bill is already cancelled")
    when = iso(now())
    tx = [
        {
            "Update": {
                "TableName": settings.table_name,
                "Key": {"pk": bill["pk"], "sk": "META"},
                "UpdateExpression": "SET #st = :c, cancelled_at = :t, cancelled_by = :by, #ver = #ver + :one",
                "ConditionExpression": "#st = :active",
                "ExpressionAttributeNames": {"#st": "status", "#ver": "version"},
                "ExpressionAttributeValues": {
                    ":c": "cancelled",
                    ":active": "active",
                    ":t": when,
                    ":by": admin.get("display_name", ""),
                    ":one": 1,
                },
            }
        },
        {
            "Put": {
                "TableName": settings.table_name,
                "Item": {
                    "pk": bill["pk"],
                    "sk": f"LOG#{when}#{uuid.uuid4().hex[:8]}",
                    "type": "log",
                    "bill_no": bill_no,
                    "field": "status",
                    "old": "active",
                    "new": "cancelled",
                    "by": admin["sub"],
                    "by_name": admin.get("display_name", ""),
                    "at": when,
                },
            }
        },
    ]
    try:
        _client().transact_write_items(TransactItems=tx)
    except ClientError as e:
        if e.response["Error"]["Code"] == "TransactionCanceledException":
            raise Conflict("this bill was just changed; reload and try again") from e
        raise
    return get_bill(bill_no)


def _query_all(**kwargs) -> list[dict]:
    items: list[dict] = []
    while True:
        resp = table().query(**kwargs)
        items.extend(resp["Items"])
        if "LastEvaluatedKey" not in resp:
            return items
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def days_between(start_day: str, end_day: str) -> list[str]:
    start, end = date.fromisoformat(start_day), date.fromisoformat(end_day)
    return [(start + timedelta(days=n)).isoformat() for n in range((end - start).days + 1)]


def list_range(start_day: str, end_day: str) -> list[dict]:
    """Every bill and call between two IST days (inclusive), newest first. One query per day."""
    items: list[dict] = []
    for day in reversed(days_between(start_day, end_day)):
        items.extend(
            _query_all(
                IndexName="gsi2",
                KeyConditionExpression=Key("gsi2pk").eq(f"DAY#{day}"),
                ScanIndexForward=False,
            )
        )
    return items


def list_by_phone(phone: str, start_day: str, end_day: str) -> list[dict]:
    lo, _ = day_bounds(start_day)
    _, hi = day_bounds(end_day)
    return _query_all(
        IndexName="gsi3",
        KeyConditionExpression=Key("gsi3pk").eq(f"PHONE#{phone}") & Key("gsi3sk").between(lo, hi),
        ScanIndexForward=False,
    )
