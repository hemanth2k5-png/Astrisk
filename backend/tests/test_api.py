from conftest import TEST_COMPANY, add_user

from app import keys

BILL = {
    "customer_name": "Test Customer",
    "phone": "98765 43210",
    "pin_code": "600001",
    "address": "12 Sample Road",
    "items": [{"description": "Capacitor", "amount": "450"}, {"description": "Labour", "amount": "300.50"}],
    "payment_mode": "Cash",
}


def setup_users(table):
    add_user(table, "w1", "Worker One")
    add_user(table, "w2", "Worker Two")
    add_user(table, "gone", "Revoked Worker", active=False)


def test_requires_login(table, client, login):
    login(None)
    assert client.get("/me").status_code == 401


def test_revoked_user_is_locked_out_even_with_valid_token(table, client, login):
    setup_users(table)
    login("gone")
    assert client.get("/me").status_code == 403
    login("nobody")  # valid token, no user record
    assert client.get("/me").status_code == 403


def test_create_bill_assigns_sequential_numbers_and_total(table, client, login):
    setup_users(table)
    login("w1")
    first = client.post("/bills", json=BILL)
    second = client.post("/bills", json=BILL)
    assert first.status_code == 201
    assert first.json()["bill_no"] == "D-000001"
    assert second.json()["bill_no"] == "D-000002"
    assert first.json()["total"] == "750.50"
    assert first.json()["phone"] == "9876543210"
    assert first.json()["worker_name"] == "Worker One"


def test_total_cannot_be_supplied_by_client(table, client, login):
    setup_users(table)
    login("w1")
    r = client.post("/bills", json={**BILL, "total": "1"})
    assert r.json()["total"] == "750.50"


def test_validation(table, client, login):
    setup_users(table)
    login("w1")
    assert client.post("/bills", json={**BILL, "items": []}).status_code == 422
    assert client.post("/bills", json={**BILL, "phone": "123"}).status_code == 422
    assert client.post("/bills", json={**BILL, "payment_mode": "Bitcoin"}).status_code == 422
    assert client.post("/bills", json={**BILL, "items": [{"description": "x", "amount": "-5"}]}).status_code == 422


def test_retry_with_same_client_id_does_not_duplicate(table, client, login):
    setup_users(table)
    login("w1")
    a = client.post("/bills", json={**BILL, "client_id": "draft-12345678"})
    b = client.post("/bills", json={**BILL, "client_id": "draft-12345678"})
    assert a.json()["bill_no"] == b.json()["bill_no"] == "D-000001"
    assert client.post("/bills", json=BILL).json()["bill_no"] == "D-000002"


def test_worker_cannot_see_or_edit_others_bills(table, client, login):
    setup_users(table)
    login("w1")
    no = client.post("/bills", json=BILL).json()["bill_no"]
    login("w2")
    assert client.get(f"/bills/{no}").status_code == 404
    assert client.get(f"/bills/{no}/pdf").status_code == 404
    assert client.get(f"/bills/{no}/log").status_code == 404
    assert client.get("/bills").json()["items"] == []


def test_associates_cannot_edit_a_saved_bill(table, client, login):
    """Client decision (2026-12-09): once saved, only admins change a bill."""
    setup_users(table)
    login("w1")
    no = client.post("/bills", json=BILL).json()["bill_no"]
    assert client.patch(f"/bills/{no}", json={"version": 1, "payment_mode": "UPI"}).status_code == 405  # no such route
    assert client.patch(f"/admin/bills/{no}", json={"version": 1, "payment_mode": "UPI"}).status_code == 403
    assert client.get(f"/bills/{no}").json()["payment_mode"] == "Cash"


def test_cancelled_bill_is_hidden_from_worker(table, client, login):
    setup_users(table)
    login("w1")
    no = client.post("/bills", json=BILL).json()["bill_no"]
    table.update_item(
        Key={"pk": keys.bill(TEST_COMPANY, no), "sk": "META"},
        UpdateExpression="SET #s = :c",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":c": "cancelled"},
    )
    assert client.get(f"/bills/{no}").status_code == 404
    assert client.get("/bills").json()["items"] == []


def test_history_filters_and_search(table, client, login):
    setup_users(table)
    login("w1")
    client.post("/bills", json=BILL)
    client.post("/bills", json={**BILL, "customer_name": "Another Person", "phone": "9111122222"})
    client.post("/calls")
    login("w2")
    client.post("/calls")

    login("w1")
    everything = client.get("/bills").json()["items"]
    assert [i["type"] for i in everything] == ["call", "bill", "bill"]  # newest first, own only
    assert [i["type"] for i in client.get("/bills?kind=call").json()["items"]] == ["call"]
    assert len(client.get("/bills?kind=bill").json()["items"]) == 2
    assert [i["customer_name"] for i in client.get("/bills?q=another").json()["items"]] == ["Another Person"]
    assert len(client.get("/bills?q=98765").json()["items"]) == 1
    assert len(client.get("/bills?q=D-000002").json()["items"]) == 1
    assert client.get("/bills?kind=nope").status_code == 422


def test_pdf(table, client, login):
    setup_users(table)
    login("w1")
    no = client.post("/bills", json=BILL).json()["bill_no"]
    r = client.get(f"/bills/{no}/pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")


def test_pdf_survives_non_latin_text(table, client, login):
    setup_users(table)
    login("w1")
    no = client.post("/bills", json={**BILL, "customer_name": "தமிழ் Customer"}).json()["bill_no"]
    assert client.get(f"/bills/{no}/pdf").status_code == 200


def test_config_needs_login_and_is_the_callers_company(table, other_company, client, login):
    login(None)
    assert client.get("/config").status_code == 401
    add_user(table, "w1", "Worker One")
    add_user(table, "x1", "Acme Person", company=other_company)
    login("w1")
    body = client.get("/config").json()
    assert body["business_name"] == "Test Co" and body["payment_modes"] == ["Cash", "UPI", "Cheque"]
    login("x1")
    body = client.get("/config").json()
    assert body["business_name"] == "Acme Repairs" and body["payment_modes"] == ["Cash", "Card"]


def test_payment_modes_and_bill_text_come_from_config(table, client, login):
    from app import db

    db.update_company(
        TEST_COMPANY, {"payment_modes": ["Cash", "Card"], "bill_title": "Tax Bill", "bill_note": "Thanks!"}
    )
    setup_users(table)
    login("w1")
    assert client.post("/bills", json={**BILL, "payment_mode": "UPI"}).status_code == 422
    no = client.post("/bills", json={**BILL, "payment_mode": "Card"}).json()["bill_no"]
    assert client.get(f"/bills/{no}/pdf").status_code == 200


def test_no_bill_call_keeps_product_and_location(table, client, login):
    setup_users(table)
    login("w1")
    r = client.post("/calls", json={"product": "  Washing machine ", "location": "Adyar"})
    assert r.status_code == 201 and (r.json()["product"], r.json()["location"]) == ("Washing machine", "Adyar")
    assert client.post("/calls").status_code == 201  # an older phone posts no body: still fine
    items = client.get("/bills?kind=call").json()["items"]
    assert [(i["product"], i["location"]) for i in items] == [("", ""), ("Washing machine", "Adyar")]
    assert client.post("/calls", json={"product": "x" * 101}).status_code == 422


def test_config_carries_the_support_contact(table, client, login):
    setup_users(table)
    login("w1")
    cfg = client.get("/config").json()
    assert cfg["support_phone"] == "" and cfg["support_email"] == ""
