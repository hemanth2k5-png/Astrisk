import json
from datetime import date, timedelta

from fastapi import FastAPI, Query, Response
from mangum import Mangum

from . import db
from .auth import User
from .config import business
from .models import BillCreate, BillPatch
from .pdf import render_bill

app = FastAPI(title="Astrisk API", docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(db.NotFound)
async def _not_found(_, __):
    return Response(status_code=404, content='{"detail":"not found"}', media_type="application/json")


@app.exception_handler(db.Conflict)
async def _conflict(_, exc):
    return Response(status_code=409, content=json.dumps({"detail": str(exc)}), media_type="application/json")


def _bill_view(bill: dict) -> dict:
    view = {k: v for k, v in bill.items() if not k.startswith(("pk", "sk", "gsi"))}
    view["total"] = f"{view['total']:.2f}"  # money travels as strings, never floats
    view["items"] = [{"description": i["description"], "amount": f"{i['amount']:.2f}"} for i in view["items"]]
    return view


def _summary(item: dict) -> dict:
    if item["type"] == "call":
        return {"type": "call", "id": item["id"], "created_at": item["created_at"], "day": item["day"]}
    return {
        "type": "bill",
        "bill_no": item["bill_no"],
        "customer_name": item["customer_name"],
        "phone": item["phone"],
        "total": f"{item['total']:.2f}",
        "payment_mode": item["payment_mode"],
        "created_at": item["created_at"],
        "day": item["day"],
        "edited": item["edited"],
    }


@app.get("/config")
def public_config():
    """Unauthenticated: only what the login screen and form need. No customer data."""
    biz = business()
    return {"business_name": biz["name"], "payment_modes": biz["payment_modes"], "bill_title": biz["bill_title"]}


@app.get("/me")
def me(user: dict = User):
    return {"id": user["sub"], "name": user.get("display_name", ""), "role": user.get("role", "worker")}


@app.post("/bills", status_code=201)
def create_bill(data: BillCreate, user: dict = User):
    return _bill_view(db.create_bill(user, data))


@app.get("/bills")
def list_bills(
    user: dict = User,
    kind: str = Query("all", pattern="^(all|bill|call)$"),
    q: str = Query("", max_length=60),
    start: date | None = None,
    end: date | None = None,
):
    """My work: newest first. With a search term and no dates, searches all time;
    otherwise the default window is the last 30 days."""
    today = db.ist_day(db.now())
    end_day = (end or date.fromisoformat(today)).isoformat()
    if start:
        start_day = start.isoformat()
    elif q:
        start_day = "2000-01-01"
    else:
        start_day = (date.fromisoformat(end_day) - timedelta(days=30)).isoformat()

    needle = q.strip().lower()
    digits = "".join(c for c in needle if c.isdigit())
    result = []
    for item in db.list_for_worker(user["sub"], start_day, end_day):
        if kind != "all" and item["type"] != kind:
            continue
        if needle:
            if item["type"] != "bill":
                continue
            hit = needle in item["customer_name"].lower() or needle in item["bill_no"].lower()
            hit = hit or (digits and digits in item["phone"])
            if not hit:
                continue
        result.append(_summary(item))
    return {"items": result}


@app.get("/bills/{bill_no}")
def get_bill(bill_no: str, user: dict = User):
    return _bill_view(db.get_bill_for(user, bill_no))


@app.patch("/bills/{bill_no}")
def edit_bill(bill_no: str, patch: BillPatch, user: dict = User):
    return _bill_view(db.update_bill(user, bill_no, patch))


@app.get("/bills/{bill_no}/log")
def bill_log(bill_no: str, user: dict = User):
    db.get_bill_for(user, bill_no)  # ownership check
    return {"items": [{k: e[k] for k in ("field", "old", "new", "by_name", "at")} for e in db.get_log(bill_no)]}


@app.get("/bills/{bill_no}/pdf")
def bill_pdf(bill_no: str, user: dict = User):
    bill = db.get_bill_for(user, bill_no)
    return Response(
        content=render_bill(bill),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{bill_no}.pdf"', "Cache-Control": "no-store"},
    )


@app.post("/calls", status_code=201)
def mark_call(user: dict = User):
    call = db.create_call(user)
    return _summary(call)


handler = Mangum(app, lifespan="off")
