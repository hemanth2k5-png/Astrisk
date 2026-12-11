import json
from datetime import date, timedelta

from fastapi import FastAPI, HTTPException, Query, Response
from mangum import Mangum

from . import auth, db
from .admin import router as admin_router
from .auth import User
from .models import BillCreate, CallCreate, check_bill_rules
from .pdf import render_bill
from .views import bill_view, summary

app = FastAPI(title="Astrisk API", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(admin_router)


@app.exception_handler(db.NotFound)
async def _not_found(_, __):
    return Response(status_code=404, content='{"detail":"not found"}', media_type="application/json")


@app.exception_handler(db.Conflict)
async def _conflict(_, exc):
    return Response(status_code=409, content=json.dumps({"detail": str(exc)}), media_type="application/json")


@app.options("/{path:path}")
def preflight(path: str):
    """Browser CORS preflight. API Gateway normally answers it itself; this is the safety net."""
    return Response(status_code=204)


@app.exception_handler(db.CompanyMissing)
async def _company_missing(_, __):
    return Response(status_code=403, content='{"detail":"account is not active"}', media_type="application/json")


@app.get("/config")
def company_config(user: dict = User):
    """The signed-in user's company: what the form needs. No customer data."""
    biz = db.company_settings(user["company_id"])
    return {
        "business_name": biz["name"],
        "payment_modes": biz["payment_modes"],
        "bill_title": biz["bill_title"],
        "required_fields": biz["required_fields"],
        "support_phone": biz.get("support_phone", ""),
        "support_email": biz.get("support_email", ""),
    }


@app.get("/me")
def me(user: dict = User):
    info = {"id": user["sub"], "name": user.get("display_name", ""), "role": user.get("role", "worker")}
    if info["role"] == "admin":
        # The app sends admins without an authenticator to the set-up screen.
        info["authenticator"] = auth.mfa_ok(user)
    return info


@app.post("/bills", status_code=201)
def create_bill(data: BillCreate, user: dict = User):
    """Associates bill for themselves. Admins bill for themselves or for an active associate;
    the bill then belongs to that associate and records which admin entered it."""
    biz = db.company_settings(user["company_id"])
    try:
        check_bill_rules(biz, data.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    owner = user
    if user.get("role") == "admin":
        if not auth.mfa_ok(user):
            raise HTTPException(status_code=403, detail="authenticator_required")
        if data.attended_by and data.attended_by != user["sub"]:
            target = db.get_company_user(user["company_id"], data.attended_by)
            if not target or not target.get("active") or target.get("role") != "worker":
                raise HTTPException(status_code=422, detail="choose an active associate")
            owner = {**target, "sub": data.attended_by}
    elif data.attended_by and data.attended_by != user["sub"]:
        raise HTTPException(status_code=403, detail="only admins can bill for someone else")
    return bill_view(db.create_bill(owner, data, entered_by=user))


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
    for item in db.list_for_worker(user["company_id"], user["sub"], start_day, end_day):
        if kind != "all" and item["type"] != kind:
            continue
        if needle:
            if item["type"] != "bill":
                continue
            hit = needle in item["customer_name"].lower() or needle in item["bill_no"].lower()
            hit = hit or (digits and digits in item["phone"])
            if not hit:
                continue
        result.append(summary(item))
    return {"items": result}


@app.get("/bills/{bill_no}")
def get_bill(bill_no: str, user: dict = User):
    return bill_view(db.get_bill_for(user, bill_no))


@app.get("/bills/{bill_no}/log")
def bill_log(bill_no: str, user: dict = User):
    db.get_bill_for(user, bill_no)  # ownership check
    entries = db.get_log(user["company_id"], bill_no)
    return {"items": [{k: e[k] for k in ("field", "old", "new", "by_name", "at")} for e in entries]}


@app.get("/bills/{bill_no}/pdf")
def bill_pdf(bill_no: str, user: dict = User):
    bill = db.get_bill_for(user, bill_no)
    return Response(
        content=render_bill(bill, db.company_settings(user["company_id"])),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{bill_no}.pdf"', "Cache-Control": "no-store"},
    )


@app.post("/calls", status_code=201)
def mark_call(data: CallCreate | None = None, user: dict = User):
    data = data or CallCreate()  # older phones post without a body
    call = db.create_call(user, data.product, data.location)
    return summary(call)


handler = Mangum(app, lifespan="off")
