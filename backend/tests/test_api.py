import json

from conftest import add_user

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
    assert client.patch(f"/bills/{no}", json={"version": 1, "payment_mode": "UPI"}).status_code == 404
    assert client.get("/bills").json()["items"] == []


def test_edit_updates_bill_and_writes_log(table, client, login):
    setup_users(table)
    login("w1")
    no = client.post("/bills", json=BILL).json()["bill_no"]
    r = client.patch(
        f"/bills/{no}",
        json={"version": 1, "payment_mode": "UPI", "items": [{"description": "Capacitor", "amount": "500"}]},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["payment_mode"] == "UPI"
    assert body["total"] == "500.00"
    assert body["edited"] is True
    assert body["version"] == 2

    log = client.get(f"/bills/{no}/log").json()["items"]
    by_field = {e["field"]: e for e in log}
    assert set(by_field) == {"payment_mode", "items"}
    assert by_field["payment_mode"]["old"] == "Cash" and by_field["payment_mode"]["new"] == "UPI"
    assert by_field["payment_mode"]["by_name"] == "Worker One"
    assert json.loads(by_field["items"]["old"])[0]["amount"] == "450.00"


def test_edit_with_no_real_change_logs_nothing(table, client, login):
    setup_users(table)
    login("w1")
    no = client.post("/bills", json=BILL).json()["bill_no"]
    r = client.patch(f"/bills/{no}", json={"version": 1, "payment_mode": "Cash"})
    assert r.json()["version"] == 1 and r.json()["edited"] is False
    assert client.get(f"/bills/{no}/log").json()["items"] == []


def test_stale_edit_is_rejected(table, client, login):
    setup_users(table)
    login("w1")
    no = client.post("/bills", json=BILL).json()["bill_no"]
    assert client.patch(f"/bills/{no}", json={"version": 1, "customer_name": "A"}).status_code == 200
    assert client.patch(f"/bills/{no}", json={"version": 1, "customer_name": "B"}).status_code == 409
    assert client.get(f"/bills/{no}").json()["customer_name"] == "A"


def test_phone_edit_moves_phone_index(table, client, login):
    setup_users(table)
    login("w1")
    no = client.post("/bills", json=BILL).json()["bill_no"]
    client.patch(f"/bills/{no}", json={"version": 1, "phone": "9000000000"})
    from boto3.dynamodb.conditions import Key

    hit = table.query(IndexName="gsi3", KeyConditionExpression=Key("gsi3pk").eq("PHONE#9000000000"))
    assert [i["bill_no"] for i in hit["Items"]] == [no]
    miss = table.query(IndexName="gsi3", KeyConditionExpression=Key("gsi3pk").eq("PHONE#9876543210"))
    assert miss["Items"] == []


def test_cancelled_bill_is_hidden_from_worker(table, client, login):
    setup_users(table)
    login("w1")
    no = client.post("/bills", json=BILL).json()["bill_no"]
    table.update_item(
        Key={"pk": f"BILL#{no}", "sk": "META"},
        UpdateExpression="SET #s = :c",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":c": "cancelled"},
    )
    assert client.get(f"/bills/{no}").status_code == 404
    assert client.get("/bills").json()["items"] == []
    assert client.patch(f"/bills/{no}", json={"version": 1, "customer_name": "X"}).status_code == 404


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


def test_public_config_needs_no_login(table, client, login):
    login(None)
    body = client.get("/config").json()
    assert body["business_name"] and body["payment_modes"] == ["Cash", "UPI", "Cheque"]


def test_payment_modes_and_bill_text_come_from_config(table, client, login, monkeypatch):
    from app import config, pdf

    custom = {
        **config._PLACEHOLDER_BUSINESS,
        "payment_modes": ["Cash", "Card"],
        "bill_title": "Tax Bill",
        "bill_note": "Thanks!",
    }
    monkeypatch.setattr(config, "business", lambda: custom)
    monkeypatch.setattr("app.models.business", lambda: custom)
    monkeypatch.setattr(pdf, "business", lambda: custom)
    setup_users(table)
    login("w1")
    assert client.post("/bills", json={**BILL, "payment_mode": "UPI"}).status_code == 422
    no = client.post("/bills", json={**BILL, "payment_mode": "Card"}).json()["bill_no"]
    assert client.get(f"/bills/{no}/pdf").status_code == 200
