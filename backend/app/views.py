"""JSON shapes shared by the worker and admin APIs."""


def bill_view(bill: dict) -> dict:
    view = {k: v for k, v in bill.items() if not k.startswith(("pk", "sk", "gsi"))}
    view["total"] = f"{view['total']:.2f}"  # money travels as strings, never floats
    view["items"] = [{"description": i["description"], "amount": f"{i['amount']:.2f}"} for i in view["items"]]
    return view


def summary(item: dict) -> dict:
    if item["type"] == "call":
        return {
            "type": "call",
            "id": item["id"],
            "created_at": item["created_at"],
            "day": item["day"],
            "product": item.get("product", ""),  # calls saved before these fields existed have none
            "location": item.get("location", ""),
        }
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


def admin_row(item: dict) -> dict:
    """List row for admins: the worker's view plus who did it and whether it is cancelled."""
    row = summary(item)
    row["worker_id"] = item["worker_id"]
    row["worker_name"] = item.get("worker_name", "")
    if item["type"] == "bill":
        row["status"] = item["status"]
    return row
