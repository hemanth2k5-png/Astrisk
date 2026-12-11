"""A5 'Invoice cum Receipt' PDF. Generated on demand, never stored.

Mostly black on white so it prints well. No watermark, developer credit or brand
names. Built-in PDF fonts only (no font files to ship), so text is limited to
Latin-1; anything else is replaced with '?' instead of failing the request.
"""

import base64
import binascii
import io
from datetime import UTC, datetime

from fpdf import FPDF

from .db import IST
from .money import amount_in_words, format_inr


def _t(value) -> str:
    return str(value).encode("latin-1", "replace").decode("latin-1")


def _fmt_date(iso_utc: str) -> str:
    dt = datetime.fromisoformat(iso_utc.replace("Z", "+00:00")).replace(tzinfo=UTC)
    return dt.astimezone(IST).strftime("%d-%m-%Y")


def _logo(encoded):
    """The company logo as a PIL image, or None (no logo, or one that cannot be read: the bill still prints)."""
    if not encoded:
        return None
    try:
        from PIL import Image

        img = Image.open(io.BytesIO(base64.b64decode(encoded)))
        img.load()
        return img
    except (binascii.Error, ValueError, OSError):
        return None


def render_bill(bill: dict, biz: dict) -> bytes:
    """biz is the company's settings (db.company_settings)."""
    pdf = FPDF(orientation="P", unit="mm", format="A5")
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.set_margins(10, 10, 10)
    pdf.add_page()
    width = pdf.w - 20

    # Header (all from configuration). A logo that already carries the name replaces the text name.
    logo = _logo(biz.get("logo"))
    if logo:
        img_w = min(width * 0.6, 56)
        pdf.image(logo, x=10 + (width - img_w) / 2, y=pdf.get_y(), w=img_w)
        pdf.ln(img_w * logo.height / logo.width + 1)
    else:
        pdf.set_font("Helvetica", "B", 15)
        pdf.cell(width, 7, _t(biz["name"]), align="C", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 8)
        if biz.get("tagline"):
            pdf.cell(width, 4, _t(biz["tagline"]), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8)
    if biz.get("address"):
        pdf.multi_cell(width, 4, _t(biz["address"]), align="C", new_x="LMARGIN", new_y="NEXT")
    if biz.get("phones"):
        pdf.cell(width, 4, _t("Ph: " + ", ".join(biz["phones"])), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    pdf.line(10, pdf.get_y(), 10 + width, pdf.get_y())
    pdf.ln(2)

    if bill.get("status") == "cancelled":
        pdf.set_text_color(185, 28, 28)
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(width, 7, "CANCELLED - NOT VALID", align="C", new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)

    # Title, number, date
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(width, 6, _t(biz["bill_title"]), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(width / 2, 5, _t(f"No: {bill['bill_no']}"))
    pdf.cell(width / 2, 5, _t(f"Date: {_fmt_date(bill['created_at'])}"), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)

    # Customer and machine
    address = ", ".join(p for p in (bill.get("address"), bill.get("pin_code")) if p)
    rows = [
        ("Customer", bill["customer_name"]),
        ("Phone", bill["phone"]),
        ("Address", address or "-"),
        ("Machine model", bill.get("machine_model") or "-"),
        ("Machine serial", bill.get("machine_serial") or "-"),
        ("Customer ID", bill.get("customer_id") or "-"),
        ("Date of purchase", bill.get("purchase_date") or "-"),
    ]
    for label, value in rows:
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(32, 4.5, _t(label))
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(width - 32, 4.5, _t(value), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    # Particulars
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_fill_color(235, 235, 235)
    pdf.cell(8, 6, "#", border=1, fill=True)
    pdf.cell(width - 8 - 28, 6, "Particulars", border=1, fill=True)
    pdf.cell(28, 6, "Amount (Rs.)", border=1, align="R", fill=True, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    for n, item in enumerate(bill["items"], start=1):
        y = pdf.get_y()
        pdf.set_xy(18, y)
        pdf.multi_cell(width - 8 - 28, 5, _t(item["description"]), border="LR")
        height = pdf.get_y() - y
        pdf.set_xy(10, y)
        pdf.cell(8, height, str(n), border="LR")
        pdf.set_xy(10 + width - 28, y)
        pdf.cell(28, height, format_inr(item["amount"]), border="LR", align="R")
        pdf.set_xy(10, y + height)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(width - 28, 6, "Total", border=1, align="R")
    pdf.cell(28, 6, format_inr(bill["total"]), border=1, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "I", 8)
    pdf.cell(width, 5, _t(amount_in_words(bill["total"])), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    # Footer
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(width, 5, _t(f"Payment mode: {bill['payment_mode']}"), new_x="LMARGIN", new_y="NEXT")
    pdf.cell(width, 5, _t(f"Attended by: {bill.get('worker_name') or '-'}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 7)
    if biz.get("bill_note"):
        pdf.multi_cell(width, 4, _t(biz["bill_note"]), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(width, 5, _t(f"For {biz['name']}"), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 7)
    pdf.cell(width, 4, "Computer-generated bill", align="R", new_x="LMARGIN", new_y="NEXT")

    return bytes(pdf.output())
