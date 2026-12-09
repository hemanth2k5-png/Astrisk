import csv
import io
import time

import pytest
from conftest import add_user

BILL = {
    "customer_name": "Test Customer",
    "phone": "9876543210",
    "items": [{"description": "Capacitor", "amount": "450"}, {"description": "Labour", "amount": "300.50"}],
    "payment_mode": "Cash",
}

ADMIN_ROUTES = [
    ("GET", "/admin/bills"),
    ("GET", "/admin/bills/D-000001"),
    ("GET", "/admin/bills/D-000001/log"),
    ("GET", "/admin/bills/D-000001/pdf"),
    ("POST", "/admin/bills/D-000001/cancel"),
    ("GET", "/admin/summary"),
    ("GET", "/admin/export.csv"),
    ("GET", "/admin/users"),
    ("POST", "/admin/users"),
    ("POST", "/admin/users/x/password"),
    ("POST", "/admin/users/x/revoke"),
    ("POST", "/admin/users/x/restore"),
    ("POST", "/admin/users/x/reset-authenticator"),
]


@pytest.fixture()
def world(table, fake_idp):
    """Two workers, two admins (a1 has an authenticator, a2 does not)."""
    add_user(table, "w1", "Ravi K")
    add_user(table, "w2", "Meena T")
    add_user(table, "a1", "Admin One", role="admin")
    add_user(table, "a2", "Admin Two", role="admin")
    fake_idp.mfa.add("a1")
    return fake_idp


def make_bill(client, login, sub, **over):
    login(sub)
    return client.post("/bills", json={**BILL, **over}).json()["bill_no"]


# --- who gets in ---------------------------------------------------------------------------


@pytest.mark.parametrize("method,url", ADMIN_ROUTES)
def test_workers_are_refused_everywhere(world, client, login, method, url):
    login("w1")
    assert client.request(method, url, json={}).status_code == 403


@pytest.mark.parametrize("method,url", ADMIN_ROUTES)
def test_admin_without_authenticator_is_refused_everywhere(world, client, login, method, url):
    login("a2")
    r = client.request(method, url, json={})
    assert r.status_code == 403 and r.json()["detail"] == "authenticator_required"


def test_authenticator_rule_can_be_switched_off(world, client, login, monkeypatch):
    monkeypatch.setenv("REQUIRE_ADMIN_MFA", "false")
    login("a2")  # no authenticator
    assert client.get("/admin/bills").status_code == 200
    assert client.get("/me").json()["authenticator"] is True
    login("w1")  # the admin role check still applies
    assert client.get("/admin/bills").status_code == 403


@pytest.mark.parametrize("method,url", ADMIN_ROUTES)
def test_signed_out_is_refused_everywhere(world, client, login, method, url):
    login(None)
    assert client.request(method, url, json={}).status_code == 401


def test_revoked_admin_is_refused(world, client, login, table):
    table.update_item(
        Key={"pk": "USER#a1", "sk": "META"}, UpdateExpression="SET active = :f", ExpressionAttributeValues={":f": False}
    )
    login("a1")
    assert client.get("/admin/bills").status_code == 403


def test_me_tells_admins_whether_they_have_an_authenticator(world, client, login):
    login("a1")
    assert client.get("/me").json()["authenticator"] is True
    login("a2")
    assert client.get("/me").json()["authenticator"] is False
    login("w1")
    assert "authenticator" not in client.get("/me").json()


def test_preflight_is_answered_without_a_token(client, login):
    login(None)
    assert client.options("/bills").status_code == 204


# --- bills ---------------------------------------------------------------------------------


def test_admin_sees_everyone_and_filters(world, client, login):
    a = make_bill(client, login, "w1")
    make_bill(client, login, "w2", payment_mode="UPI", phone="9111122222", customer_name="Other")
    login("w1")
    client.post("/calls")

    login("a1")
    items = client.get("/admin/bills").json()["items"]
    assert [i["type"] for i in items].count("bill") == 2 and [i["type"] for i in items].count("call") == 1
    assert {i["worker_name"] for i in items} == {"Ravi K", "Meena T"}

    assert len(client.get("/admin/bills?worker=w2").json()["items"]) == 1
    assert [i["customer_name"] for i in client.get("/admin/bills?payment_mode=UPI").json()["items"]] == ["Other"]
    assert [i["bill_no"] for i in client.get("/admin/bills?q=9111122222").json()["items"]] == ["D-000002"]
    assert [i["bill_no"] for i in client.get(f"/admin/bills?q={a}").json()["items"]] == [a]
    assert client.get("/admin/bills?q=D-999999").json()["items"] == []


def test_range_is_validated_and_capped(world, client, login):
    login("a1")
    assert client.get("/admin/bills?start=2026-02-01&end=2026-01-01").status_code == 422
    assert client.get("/admin/bills?start=2026-01-01&end=2026-12-31").status_code == 422
    assert client.get("/admin/summary?start=2025-01-01&end=2026-12-31").status_code == 422
    assert client.get("/admin/export.csv?start=2025-01-01&end=2026-12-31").status_code == 422


def test_admin_reads_any_bill_log_and_pdf(world, client, login):
    no = make_bill(client, login, "w1")
    login("a1")
    client.patch(f"/admin/bills/{no}", json={"version": 1, "payment_mode": "UPI"})
    assert client.get(f"/admin/bills/{no}").json()["customer_name"] == "Test Customer"
    assert client.get(f"/admin/bills/{no}/log").json()["items"][0]["field"] == "payment_mode"
    pdf = client.get(f"/admin/bills/{no}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert client.get("/admin/bills/D-999999").status_code == 404


def test_cancel_hides_from_worker_keeps_for_admin_and_logs(world, client, login):
    no = make_bill(client, login, "w1")
    login("a1")
    r = client.post(f"/admin/bills/{no}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert client.post(f"/admin/bills/{no}/cancel").status_code == 409  # already cancelled

    login("w1")
    assert client.get(f"/bills/{no}").status_code == 404
    assert client.get("/bills").json()["items"] == []

    login("a1")
    assert (
        client.patch(f"/admin/bills/{no}", json={"version": 2, "payment_mode": "UPI"}).status_code == 409
    )  # cancelled
    assert client.get("/admin/bills").json()["items"] == []
    shown = client.get("/admin/bills?include_cancelled=true").json()["items"]
    assert [(i["bill_no"], i["status"]) for i in shown] == [(no, "cancelled")]
    log = client.get(f"/admin/bills/{no}/log").json()["items"]
    assert (log[0]["field"], log[0]["old"], log[0]["new"], log[0]["by_name"]) == (
        "status",
        "active",
        "cancelled",
        "Admin One",
    )
    assert client.get(f"/admin/bills/{no}/pdf").status_code == 200  # still printable, marked cancelled


def test_cancelled_numbers_are_never_reused(world, client, login):
    no = make_bill(client, login, "w1")
    login("a1")
    client.post(f"/admin/bills/{no}/cancel")
    assert make_bill(client, login, "w1") == "D-000002"


# --- summary ---------------------------------------------------------------------------------


def test_summary_counts_and_leaves_out_cancelled(world, client, login):
    make_bill(client, login, "w1")  # 750.50 cash
    make_bill(client, login, "w1", payment_mode="UPI", items=[{"description": "x", "amount": "100"}])
    gone = make_bill(client, login, "w2", items=[{"description": "y", "amount": "999"}])
    login("w2")
    client.post("/calls")
    client.post("/calls")
    login("a1")
    client.post(f"/admin/bills/{gone}/cancel")

    s = client.get("/admin/summary").json()
    assert (s["amount"], s["billed"], s["no_bill"], s["calls_total"], s["cancelled"]) == ("850.50", 2, 2, 4, 1)
    by_worker = {w["name"]: w for w in s["by_worker"]}
    assert (by_worker["Ravi K"]["bills"], by_worker["Ravi K"]["amount"]) == (2, "850.50")
    assert (by_worker["Meena T"]["bills"], by_worker["Meena T"]["no_bill"], by_worker["Meena T"]["amount"]) == (
        0,
        2,
        "0.00",
    )
    assert {m["mode"]: (m["bills"], m["amount"]) for m in s["by_mode"]} == {"Cash": (1, "750.50"), "UPI": (1, "100.00")}
    assert client.get("/admin/summary?payment_mode=UPI").json()["amount"] == "100.00"


# --- export -----------------------------------------------------------------------------------


def test_export_csv(world, client, login):
    make_bill(client, login, "w1")
    login("a1")
    r = client.get("/admin/export.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
    assert rows[0][0] == "Bill no" and len(rows) == 2
    row = dict(zip(rows[0], rows[1], strict=True))
    assert (row["Bill no"], row["Associate"], row["Total"], row["Payment mode"], row["Status"]) == (
        "D-000001",
        "Ravi K",
        "750.50",
        "Cash",
        "active",
    )
    assert "Capacitor 450.00" in row["Items"]


@pytest.mark.parametrize("evil", ['=HYPERLINK("http://x")', "+1+1", "-2+3", "@SUM(A1)"])
def test_export_blocks_spreadsheet_formulas(world, client, login, evil):
    make_bill(client, login, "w1", customer_name=evil, items=[{"description": evil, "amount": "5"}])
    login("a1")
    rows = list(csv.reader(io.StringIO(client.get("/admin/export.csv").text.lstrip("﻿"))))
    row = dict(zip(rows[0], rows[1], strict=True))
    assert row["Customer"] == "'" + evil
    assert row["Items"].startswith("'")  # also guarded when the cell starts with a formula character


def test_a_busy_month_fits_in_one_response(world, client, login, table):
    """3,000 bills over 30 days: the export must stay well under the ~6 MB Lambda limit and finish quickly."""
    from datetime import UTC, datetime, timedelta
    from decimal import Decimal

    from app import db

    base = datetime(2026, 11, 1, 6, 0, tzinfo=UTC)
    with table.batch_writer() as batch:
        for n in range(3000):
            when = base + timedelta(days=n % 30, minutes=n % 600)
            bill = {
                "pk": f"BILL#D-{n + 1:06d}", "sk": "META", "type": "bill", "bill_no": f"D-{n + 1:06d}", "status": "active",
                "worker_id": f"w{n % 8}", "worker_name": f"Worker {n % 8}", "created_at": db.iso(when), "updated_at": db.iso(when),
                "day": db.ist_day(when), "edited": False, "version": 1, "customer_name": f"Customer {n}", "phone": "9876543210",
                "pin_code": "600001", "address": "12 Sample Road, Sample Layout, Sampletown", "machine_model": "Washer FL-7",
                "machine_serial": "SN12345", "purchase_date": "", "customer_id": "", "payment_mode": "UPI",
                "items": [{"description": "Drum bearing kit", "amount": Decimal("1500")}, {"description": "Inlet hose", "amount": Decimal("500")}],
                "total": Decimal("2000"),
            }  # fmt: skip
            bill.update(db._bill_keys(bill))
            batch.put_item(Item=bill)
    login("a1")
    t = time.perf_counter()
    r = client.get("/admin/export.csv?start=2026-11-01&end=2026-11-30")
    s = client.get("/admin/summary?start=2026-11-01&end=2026-11-30").json()
    elapsed = time.perf_counter() - t
    assert len(r.text.splitlines()) == 3001
    assert len(r.content) < 3_000_000, len(r.content)
    assert s["billed"] == 3000 and s["amount"] == "6000000.00"
    # Moto is an in-memory fake and far slower than DynamoDB, so this bound only catches
    # accidental blow-ups (for example a query per bill). Real timing is checked after deploy.
    assert elapsed < 90, elapsed


# --- users -------------------------------------------------------------------------------------


def test_create_worker_who_can_then_sign_in_to_the_app(world, client, login):
    login("a1")
    r = client.post("/admin/users", json={"username": "Arun.S", "display_name": "Arun S", "password": "Passw0rd123"})
    assert r.status_code == 201 and r.json()["username"] == "arun.s" and r.json()["role"] == "worker"
    assert ("create", "arun.s") in world.calls
    names = [u["display_name"] for u in client.get("/admin/users").json()["items"]]
    assert "Arun S" in names
    login("sub-arun.s")
    assert client.get("/me").json()["name"] == "Arun S"


def test_create_worker_errors(world, client, login):
    login("a1")
    good = {"username": "arun.s", "display_name": "Arun S", "password": "Passw0rd123"}
    assert client.post("/admin/users", json=good).status_code == 201
    assert client.post("/admin/users", json=good).status_code == 409
    world.reject_password = True
    r = client.post("/admin/users", json={**good, "username": "new.one"})
    assert r.status_code == 422
    assert client.post("/admin/users", json={**good, "username": "Bad Name!"}).status_code == 422
    assert client.post("/admin/users", json={**good, "password": "short"}).status_code == 422


def test_user_list_shows_roles_and_authenticator_state(world, client, login):
    login("a1")
    users = {u["id"]: u for u in client.get("/admin/users").json()["items"]}
    assert users["a1"]["authenticator"] is True and users["a2"]["authenticator"] is False
    assert "authenticator" not in users["w1"] and users["w1"]["active"] is True


def test_revoke_locks_out_a_logged_in_worker_at_once(world, client, login):
    login("w1")
    assert client.get("/me").status_code == 200
    login("a1")
    assert client.post("/admin/users/w1/revoke").status_code == 200
    assert ("disable", "w1") in world.calls and ("sign_out", "w1") in world.calls
    login("w1")
    assert client.get("/me").status_code == 403  # same valid token, refused
    login("a1")
    assert client.post("/admin/users/w1/restore").status_code == 200
    assert ("enable", "w1") in world.calls
    login("w1")
    assert client.get("/me").status_code == 200


def test_revoke_guards(world, client, login):
    world.mfa.add("a2")
    login("a1")
    assert client.post("/admin/users/a1/revoke").status_code == 400  # not yourself
    assert client.post("/admin/users/nobody/revoke").status_code == 404
    assert client.post("/admin/users/a2/revoke").status_code == 200  # another admin is fine while one remains
    login("a1")
    assert client.post("/admin/users/a2/restore").status_code == 200


def test_the_only_active_admin_cannot_switch_themselves_off(world, client, login, table):
    table.update_item(
        Key={"pk": "USER#a2", "sk": "META"}, UpdateExpression="SET active = :f", ExpressionAttributeValues={":f": False}
    )
    login("a1")
    # a1 is the only active admin and may not revoke self. (The separate 'last admin' guard is covered below.)
    assert client.post("/admin/users/a1/revoke").status_code == 400


def test_reset_password_signs_the_user_out(world, client, login):
    login("a1")
    assert client.post("/admin/users/w1/password", json={"password": "NewPassw0rd99"}).status_code == 200
    assert ("set_password", "w1") in world.calls and ("sign_out", "w1") in world.calls
    assert client.post("/admin/users/a1/password", json={"password": "NewPassw0rd99"}).status_code == 400
    assert client.post("/admin/users/w1/password", json={"password": "short"}).status_code == 422


def test_reset_authenticator_is_for_the_other_admin_only(world, client, login):
    world.mfa.add("a2")
    login("a1")
    assert client.post("/admin/users/w1/reset-authenticator").status_code == 400  # workers have none
    assert client.post("/admin/users/a1/reset-authenticator").status_code == 400  # not yourself
    assert client.post("/admin/users/a2/reset-authenticator").status_code == 200
    assert ("reset_mfa", "a2") in world.calls
    login("a2")
    assert client.get("/admin/bills").json()["detail"] == "authenticator_required"  # must enrol again


def test_last_admin_guard_blocks_revoking_the_final_active_admin(world, client, login, table, monkeypatch):
    """Reaching the 409 needs a caller who is not the target and is not counted as active: simulate a stale record."""
    from app import db

    real = db.list_users
    login("a1")
    # The caller (a1) is active, so "others" would include a1. Hide a1 from the list to model the last-admin case.
    monkeypatch.setattr(db, "list_users", lambda: [u for u in real() if u["pk"] != "USER#a1"])
    r = client.post("/admin/users/a2/revoke")
    assert r.status_code == 409 and "last active admin" in r.json()["detail"]


def test_admin_finds_a_bill_however_the_number_is_typed(world, client, login):
    no = make_bill(client, login, "w1")
    login("a1")
    for typed in (no, no.lower(), "1", "000001", " " + no + " "):
        assert [i["bill_no"] for i in client.get("/admin/bills", params={"q": typed}).json()["items"]] == [no], typed
    assert client.get("/admin/bills?q=999").json()["items"] == []
    assert [i["bill_no"] for i in client.get("/admin/bills?q=9876543210").json()["items"]] == [no]  # still a phone


# --- admins creating bills -----------------------------------------------------


def test_admin_bill_for_self_is_the_admins_own(world, client, login):
    login("a1")
    r = client.post("/bills", json=BILL)
    assert r.status_code == 201
    bill = r.json()
    assert bill["worker_id"] == "a1"
    assert bill["worker_name"] == "Admin One"
    assert "entered_by" not in bill
    same = client.post("/bills", json={**BILL, "attended_by": "a1"}).json()
    assert same["worker_id"] == "a1" and "entered_by" not in same


def test_admin_bill_for_associate_belongs_to_them(world, client, login):
    login("a1")
    bill = client.post("/bills", json={**BILL, "attended_by": "w1"}).json()
    assert bill["worker_id"] == "w1"
    assert bill["worker_name"] == "Ravi K"
    assert bill["entered_by"] == "a1"
    assert bill["entered_by_name"] == "Admin One"
    # It shows in the associate's own work and they can open it.
    login("w1")
    assert [i["bill_no"] for i in client.get("/bills").json()["items"]] == [bill["bill_no"]]
    assert client.get(f"/bills/{bill['bill_no']}").status_code == 200


def test_admin_can_only_bill_for_an_active_associate(world, client, login):
    add_user(None, "gone", "Revoked", active=False)
    login("a1")
    for target in ("a2", "gone", "nobody"):
        assert client.post("/bills", json={**BILL, "attended_by": target}).status_code == 422


def test_associate_cannot_bill_for_someone_else(world, client, login):
    login("w1")
    assert client.post("/bills", json={**BILL, "attended_by": "w2"}).status_code == 403
    assert client.post("/bills", json={**BILL, "attended_by": "w1"}).status_code == 201


def test_admin_without_authenticator_cannot_create_bills(world, client, login):
    login("a2")
    r = client.post("/bills", json={**BILL, "attended_by": "w1"})
    assert r.status_code == 403
    assert r.json()["detail"] == "authenticator_required"


def test_admin_retry_for_associate_returns_the_same_bill(world, client, login):
    login("a1")
    body = {**BILL, "attended_by": "w1", "client_id": "draft-12345678"}
    first = client.post("/bills", json=body).json()
    again = client.post("/bills", json=body).json()
    assert first["bill_no"] == again["bill_no"]


# --- admin editing (associates cannot edit a saved bill) ------------------------


def test_admin_edit_updates_bill_and_logs_the_admin(world, client, login):
    no = make_bill(client, login, "w1")
    login("a1")
    r = client.patch(
        f"/admin/bills/{no}",
        json={"version": 1, "payment_mode": "UPI", "items": [{"description": "Capacitor", "amount": "500"}]},
    )
    assert r.status_code == 200
    body = r.json()
    assert (body["payment_mode"], body["total"], body["edited"], body["version"]) == ("UPI", "500.00", True, 2)
    assert body["worker_id"] == "w1"  # still the associate's bill
    log = {e["field"]: e for e in client.get(f"/admin/bills/{no}/log").json()["items"]}
    assert set(log) == {"payment_mode", "items"}
    assert log["payment_mode"]["old"] == "Cash" and log["payment_mode"]["new"] == "UPI"
    assert log["payment_mode"]["by_name"] == "Admin One"
    # the associate sees the corrected bill and the edited badge, but cannot edit it
    login("w1")
    assert client.get(f"/bills/{no}").json()["payment_mode"] == "UPI"
    assert client.get("/bills").json()["items"][0]["edited"] is True


def test_admin_edit_with_no_real_change_logs_nothing(world, client, login):
    no = make_bill(client, login, "w1")
    login("a1")
    r = client.patch(f"/admin/bills/{no}", json={"version": 1, "payment_mode": "Cash"})
    assert r.json()["version"] == 1 and r.json()["edited"] is False
    assert client.get(f"/admin/bills/{no}/log").json()["items"] == []


def test_stale_admin_edit_is_rejected(world, client, login):
    no = make_bill(client, login, "w1")
    login("a1")
    assert client.patch(f"/admin/bills/{no}", json={"version": 1, "customer_name": "A"}).status_code == 200
    assert client.patch(f"/admin/bills/{no}", json={"version": 1, "customer_name": "B"}).status_code == 409
    assert client.get(f"/admin/bills/{no}").json()["customer_name"] == "A"


def test_admin_phone_edit_moves_phone_index(world, client, login, table):
    from boto3.dynamodb.conditions import Key

    no = make_bill(client, login, "w1")
    login("a1")
    client.patch(f"/admin/bills/{no}", json={"version": 1, "phone": "9000000000"})
    hit = table.query(IndexName="gsi3", KeyConditionExpression=Key("gsi3pk").eq("PHONE#9000000000"))
    assert [i["bill_no"] for i in hit["Items"]] == [no]
    miss = table.query(IndexName="gsi3", KeyConditionExpression=Key("gsi3pk").eq("PHONE#9876543210"))
    assert miss["Items"] == []


def test_admin_edit_unknown_bill_and_no_authenticator(world, client, login):
    login("a1")
    assert client.patch("/admin/bills/D-999999", json={"version": 1, "customer_name": "X"}).status_code == 404
    no = make_bill(client, login, "w1")
    login("a2")  # an admin without an authenticator is refused like every admin route
    assert client.patch(f"/admin/bills/{no}", json={"version": 1, "customer_name": "X"}).status_code == 403


# --- required fields are configuration -------------------------------------------


@pytest.fixture()
def strict(monkeypatch):
    from app import config

    biz = {
        **config._PLACEHOLDER_BUSINESS,
        "required_fields": ["pin_code", "address", "machine_model", "machine_serial"],
    }
    monkeypatch.setattr(config, "business", lambda: biz)
    from app import main, models

    monkeypatch.setattr(models, "business", lambda: biz)
    monkeypatch.setattr(main, "business", lambda: biz)  # /config reads it too
    return biz


FULL = {"pin_code": "600001", "address": "1 Sample Road", "machine_model": "Model X", "machine_serial": "SN1"}


def test_required_fields_default_is_the_generic_four(world, client, login):
    """No configuration: only name, phone, an item and a payment mode are needed."""
    login("w1")
    assert client.post("/bills", json=BILL).status_code == 201


def test_configured_required_fields_are_enforced_on_create(world, strict, client, login):
    login("w1")
    assert client.post("/bills", json=BILL).status_code == 422
    for missing in FULL:
        body = {**BILL, **{k: v for k, v in FULL.items() if k != missing}}
        r = client.post("/bills", json=body)
        assert r.status_code == 422 and missing in r.text, missing
    assert client.post("/bills", json={**BILL, **FULL, "address": "   "}).status_code == 422  # blanks do not count
    assert client.post("/bills", json={**BILL, **FULL}).status_code == 201


def test_configured_required_fields_are_enforced_on_edit(world, strict, client, login):
    no = make_bill(client, login, "w1", **FULL)
    login("a1")
    assert client.patch(f"/admin/bills/{no}", json={"version": 1, "address": ""}).status_code == 422
    assert (
        client.patch(f"/admin/bills/{no}", json={"version": 1, "customer_name": "Y"}).status_code == 200
    )  # untouched fields are fine
    assert client.get("/config").json()["required_fields"] == list(FULL)
