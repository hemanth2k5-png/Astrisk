"""Two companies share one table. Nothing one company does may reach the other's data.

Section 7 of docs/plans/multi-company.md: a two-company world, every route tried from the other
company, a guard that fails if a route is added without being listed here, and a scan that
fails if key text is built anywhere but app/keys.py.
"""

import json
import re
from pathlib import Path

import pytest
from conftest import OTHER_COMPANY, TEST_COMPANY, add_user

from app import db
from app.main import app

BILL = {
    "customer_name": "Test Customer",
    "phone": "9876543210",
    "items": [{"description": "Capacitor", "amount": "450"}],
    "payment_mode": "Cash",
}


@pytest.fixture()
def world(table, other_company, fake_idp, client, login):
    """Company D: admin a1 (with authenticator), associate w1, bill D-000001.
    Company ACME: admin xa (with authenticator), associate xw, bill ACME-000001 for the same phone number."""
    add_user(table, "a1", "Admin One", role="admin")
    add_user(table, "w1", "Ravi K")
    add_user(table, "xa", "Acme Admin", role="admin", company=OTHER_COMPANY)
    add_user(table, "xw", "Acme Associate", company=OTHER_COMPANY)
    fake_idp.mfa.update({"a1", "xa"})
    login("w1")
    assert client.post("/bills", json=BILL).json()["bill_no"] == "D-000001"
    login("xw")
    assert client.post("/bills", json={**BILL, "payment_mode": "Card"}).json()["bill_no"] == "ACME-000001"
    client.post("/calls")
    return fake_idp


# --- the other company's records read as missing, and stay untouched ------------------------------


THEIR_BILL = "D-000001"
ADMIN_VS_THEIRS = [
    ("GET", f"/admin/bills/{THEIR_BILL}", None),
    ("GET", f"/admin/bills/{THEIR_BILL}/log", None),
    ("GET", f"/admin/bills/{THEIR_BILL}/pdf", None),
    ("PATCH", f"/admin/bills/{THEIR_BILL}", {"version": 1, "customer_name": "Changed"}),
    ("POST", f"/admin/bills/{THEIR_BILL}/cancel", None),
    ("POST", "/admin/users/w1/password", {"password": "NewPassw0rd99"}),
    ("POST", "/admin/users/w1/revoke", None),
    ("POST", "/admin/users/w1/restore", None),
    ("POST", "/admin/users/a1/reset-authenticator", None),
]
WORKER_VS_THEIRS = [
    ("GET", f"/bills/{THEIR_BILL}"),
    ("GET", f"/bills/{THEIR_BILL}/log"),
    ("GET", f"/bills/{THEIR_BILL}/pdf"),
]


@pytest.mark.parametrize("method,url,body", ADMIN_VS_THEIRS)
def test_an_admin_cannot_reach_another_companys_bills_or_people(world, client, login, method, url, body):
    login("xa")
    assert client.request(method, url, json=body).status_code == 404, url
    login("a1")  # and nothing of D's changed
    assert client.get(f"/admin/bills/{THEIR_BILL}").json()["status"] == "active"
    assert client.get(f"/admin/bills/{THEIR_BILL}").json()["customer_name"] == "Test Customer"
    assert db.get_user("w1")["active"] is True
    assert world.calls == []  # no Cognito call was made for the other company's user


@pytest.mark.parametrize("method,url", WORKER_VS_THEIRS)
def test_an_associate_cannot_reach_another_companys_bills(world, client, login, method, url):
    login("xw")
    assert client.request(method, url).status_code == 404


def test_lists_search_summary_and_export_show_only_the_callers_company(world, client, login):
    login("xa")
    rows = client.get("/admin/bills").json()["items"]
    assert sorted(r.get("bill_no", "call") for r in rows) == ["ACME-000001", "call"]
    for q in ("9876543210", "1", "000001", "test customer"):  # same phone and same digits in both companies
        found = [r["bill_no"] for r in client.get("/admin/bills", params={"q": q}).json()["items"]]
        assert "D-000001" not in found, q
    assert [r["bill_no"] for r in client.get("/admin/bills", params={"q": "1"}).json()["items"]] == ["ACME-000001"]
    assert client.get("/admin/bills", params={"q": "D-000001"}).json()["items"] == []

    s = client.get("/admin/summary").json()
    assert (s["billed"], s["no_bill"], s["amount"]) == (1, 1, "450.00")
    assert [w["worker_id"] for w in s["by_worker"]] == ["xw"]

    csv_text = client.get("/admin/export.csv").text
    assert "ACME-000001" in csv_text and "D-000001" not in csv_text

    people = [u["id"] for u in client.get("/admin/users").json()["items"]]
    assert sorted(people) == ["xa", "xw"]

    assert [i["type"] for i in client.get("/bills").json()["items"]] == []  # xa has no bills of their own
    login("xw")
    assert sorted(i["type"] for i in client.get("/bills").json()["items"]) == ["bill", "call"]


def test_each_company_has_its_own_numbers_and_code(world, client, login):
    login("w1")
    assert client.post("/bills", json=BILL).json()["bill_no"] == "D-000002"
    login("xw")
    assert client.post("/bills", json={**BILL, "payment_mode": "Card"}).json()["bill_no"] == "ACME-000002"
    assert client.get("/admin/bills/ACME-000002").status_code == 403  # an associate, not an admin


def test_an_admin_cannot_bill_for_another_companys_associate(world, client, login):
    login("xa")
    r = client.post("/bills", json={**BILL, "payment_mode": "Card", "attended_by": "w1"})
    assert r.status_code == 422
    r = client.post("/bills", json={**BILL, "payment_mode": "Card", "attended_by": "xw"})
    assert r.status_code == 201 and r.json()["worker_id"] == "xw" and r.json()["company_id"] == OTHER_COMPANY


def test_the_same_retry_id_in_two_companies_gives_each_its_own_bill(world, client, login):
    login("w1")
    a = client.post("/bills", json={**BILL, "client_id": "draft-12345678"}).json()
    login("xw")
    b = client.post("/bills", json={**BILL, "payment_mode": "Card", "client_id": "draft-12345678"}).json()
    assert (a["bill_no"], b["bill_no"]) == ("D-000002", "ACME-000002")


def test_a_company_cannot_supply_its_own_company_id(world, client, login):
    login("w1")
    r = client.post("/bills", json={**BILL, "company_id": OTHER_COMPANY})
    assert r.status_code == 201 and r.json()["company_id"] == TEST_COMPANY
    assert client.get("/bills?company_id=" + OTHER_COMPANY).json()["items"][0]["bill_no"].startswith("D-")


# --- settings are per company ------------------------------------------------------------------


def test_payment_modes_and_required_fields_follow_the_company(world, client, login):
    db.update_company(OTHER_COMPANY, {"required_fields": ["pin_code"]})
    login("w1")
    assert client.post("/bills", json={**BILL, "payment_mode": "Card"}).status_code == 422  # D has no Card
    assert client.post("/bills", json=BILL).status_code == 201  # D does not need a pin code
    login("xw")
    assert client.post("/bills", json=BILL).status_code == 422  # ACME has no UPI/Cash... and needs a pin code
    assert client.post("/bills", json={**BILL, "payment_mode": "Card"}).status_code == 422
    assert client.post("/bills", json={**BILL, "payment_mode": "Card", "pin_code": "600001"}).status_code == 201


def test_pdf_uses_the_callers_company_details(world, client, login):
    login("xw")
    assert client.get("/bills/ACME-000001/pdf").content.startswith(b"%PDF")


def test_new_associates_get_the_company_code_in_their_username(world, client, login):
    login("xa")
    r = client.post("/admin/users", json={"username": "ravi", "display_name": "Ravi", "password": "Passw0rd123"})
    assert r.status_code == 201 and r.json()["username"] == "acme.ravi"
    assert ("create", "acme.ravi") in world.calls
    again = client.post("/admin/users", json={"username": "acme.meena", "display_name": "M", "password": "Passw0rd123"})
    assert again.json()["username"] == "acme.meena"  # an already-prefixed name is not doubled
    login("a1")
    assert [u["username"] for u in client.get("/admin/users").json()["items"] if "ravi" in u["username"]] == []


def test_audit_lines_say_which_company(world, client, login, caplog):
    login("xa")
    client.get("/admin/export.csv")
    lines = [json.loads(r.getMessage()) for r in caplog.records if r.name == "astrisk.audit"]
    assert lines and all(line["company"] == OTHER_COMPANY for line in lines)


# --- fail closed ---------------------------------------------------------------------------------


def test_a_user_with_no_company_is_refused(table, client, login):
    table.put_item(Item={"pk": "USER#lost", "sk": "META", "sub": "lost", "role": "worker", "active": True})
    login("lost")
    assert client.get("/me").status_code == 403
    assert client.get("/bills").status_code == 403


def test_a_user_whose_company_has_no_settings_is_refused(table, client, login):
    add_user(table, "orphan", "Orphan", company="co_missing000")
    login("orphan")
    assert client.get("/me").status_code == 403
    assert client.post("/bills", json=BILL).status_code == 403


# --- companies --------------------------------------------------------------------------------------


def test_company_codes_are_unique_and_fixed(table, other_company):
    with pytest.raises(db.Conflict):
        db.create_company("ACME", {"name": "Imposter"})
    assert db.get_company_by_code("ACME")["company_id"] == OTHER_COMPANY
    assert db.get_company_by_code("NOPE") is None
    db.update_company(OTHER_COMPANY, {"name": "Acme Renamed", "code": "HIJACK"})  # the code is not a setting
    assert db.company_settings(OTHER_COMPANY)["name"] == "Acme Renamed"
    assert db.company_settings(OTHER_COMPANY)["code"] == "ACME"


def test_company_ids_are_opaque_and_random():
    ids = {db.new_company_id() for _ in range(50)}
    assert len(ids) == 50 and all(re.fullmatch(r"co_[a-z0-9]{10}", i) for i in ids)


def test_every_record_sits_under_its_own_companys_key(world, client, login, table):
    login("a1")
    client.patch("/admin/bills/D-000001", json={"version": 1, "customer_name": "Edited"})
    client.post("/admin/bills/D-000001/cancel")
    items = table.scan()["Items"]
    assert any(i.get("type") == "log" for i in items)
    for item in items:
        if item.get("type") in ("bill", "call", "log"):
            assert item["pk"].startswith(f"CO#{item['company_id']}#"), item["pk"]
            for gsi in ("gsi1pk", "gsi2pk", "gsi3pk"):
                if gsi in item:
                    assert item[gsi].startswith(f"CO#{item['company_id']}#"), (item["pk"], gsi)


# --- guards ----------------------------------------------------------------------------------------


# Every route the app serves, and how it is covered above or in test_admin / test_api.
COVERED_ROUTES = {
    ("GET", "/config"),  # test_config_needs_login_and_is_the_callers_company
    ("GET", "/me"),
    ("POST", "/bills"),
    ("GET", "/bills"),
    ("GET", "/bills/{bill_no}"),
    ("GET", "/bills/{bill_no}/log"),
    ("GET", "/bills/{bill_no}/pdf"),
    ("POST", "/calls"),
    ("GET", "/admin/bills"),
    ("GET", "/admin/bills/{bill_no}"),
    ("PATCH", "/admin/bills/{bill_no}"),
    ("GET", "/admin/bills/{bill_no}/log"),
    ("GET", "/admin/bills/{bill_no}/pdf"),
    ("POST", "/admin/bills/{bill_no}/cancel"),
    ("GET", "/admin/summary"),
    ("GET", "/admin/export.csv"),
    ("GET", "/admin/users"),
    ("POST", "/admin/users"),
    ("POST", "/admin/users/{user_id}/password"),
    ("POST", "/admin/users/{user_id}/revoke"),
    ("POST", "/admin/users/{user_id}/restore"),
    ("POST", "/admin/users/{user_id}/reset-authenticator"),
}


def _served_routes(routes, prefix=""):
    for r in routes:
        if hasattr(r, "original_router"):  # an included router: look inside it
            yield from _served_routes(r.original_router.routes, prefix + r.include_context.prefix)
        elif hasattr(r, "methods"):
            for m in r.methods:
                if m not in ("OPTIONS", "HEAD"):
                    yield m, prefix + r.path


def test_every_route_is_covered_by_the_cross_company_tests():
    served = set(_served_routes(app.routes))
    assert served == COVERED_ROUTES, "a route was added or removed: add it to the cross-company tests and this list"


def test_the_parametrised_cases_cover_every_route_that_takes_an_id():
    tried = {
        (m, re.sub(r"D-000001", "{bill_no}", re.sub(r"/users/[a-z0-9]+/", "/users/{user_id}/", u)))
        for m, u, _ in ADMIN_VS_THEIRS
    }
    tried |= {(m, u.replace(THEIR_BILL, "{bill_no}")) for m, u in WORKER_VS_THEIRS}
    id_routes = {(m, p) for m, p in COVERED_ROUTES if "{" in p}
    assert id_routes <= tried, id_routes - tried


RAW_KEY = re.compile(r"""["']\s*(BILL|CALL|WORKER|DAY|PHONE|IDEM|COUNTER|USERS?|COMPANY|COMPANYCODE|CO)#""")


def test_keys_are_built_only_in_keys_py():
    offenders = []
    for path in sorted((Path(__file__).resolve().parent.parent / "app").glob("*.py")):
        if path.name == "keys.py":
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if RAW_KEY.search(line) or re.search(r'f["\'](BILL|CALL|WORKER|DAY|PHONE|IDEM|USER|COMPANY|CO)#', line):
                offenders.append(f"{path.name}:{n}: {line.strip()}")
    assert offenders == [], "build keys with app/keys.py:\n" + "\n".join(offenders)
