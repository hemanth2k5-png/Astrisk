"""Turn one company's details into its bill configuration, and preview the bill.

    python scripts/company_bill.py local/acme/details.json

Reads a JSON file of company details, checks them, then writes next to it:

  business.json   the company's settings, ready for scripts/create_company.py
  preview.pdf     a sample bill drawn by the real renderer (app/pdf.py), with fake customer data

Company details are real data: keep the files under local/ (git-ignored), never in a tracked path.
The script refuses to write anywhere git would track. It never talks to AWS; it prints the command
to run once you have looked at the preview.

Accepted keys (all optional except name; the rest fall back to the generic defaults):
  name, code, tagline, address, phones (list, or one comma-separated string),
  bill_title, bill_note, payment_modes, required_fields (lists, or comma-separated strings),
  logo_file (an image file next to details.json: the bill header shows it instead of the text name;
  blank margins are trimmed and it is shrunk before it is stored),
  support_phone, support_email (who the company's people contact for help; shown in the Account menu)
  code is the company's permanent short code (1-6 capital letters or digits). It starts every bill
  number (ACME-000124) and every username (acme.ravi), and cannot be changed once the company exists.
"""

import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

os.environ.setdefault("AWS_DEFAULT_REGION", "ap-south-1")
os.environ.setdefault("TABLE_NAME", "preview-only")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

KEYS = {
    "name",
    "tagline",
    "address",
    "phones",
    "code",
    "bill_title",
    "bill_note",
    "payment_modes",
    "required_fields",
    "logo_file",  # path to an image next to details.json; becomes "logo" in business.json
    "logo",  # the processed logo (base64 PNG), as written to business.json
    "support_phone",  # shown in the app's Account menu as "Need help?"
    "support_email",
}
REQUIRED_CHOICES = ("pin_code", "address", "machine_model", "machine_serial", "purchase_date", "customer_id")
LIMITS = {"name": 60, "tagline": 80, "address": 200, "bill_title": 40, "bill_note": 200}
LOGO_MAX_BYTES = 150_000  # the whole settings record must stay far below DynamoDB's 400 KB item limit
LOGO_WIDTH = 600  # pixels: sharp enough for a 56 mm print


def prepare_logo(path: Path) -> str:
    """Read an image, trim its blank margins, shrink it, and return a base64 PNG for the settings record."""
    import base64
    import io

    from PIL import Image, ImageChops

    img = Image.open(path).convert("RGB")
    # Trim the near-white border (many logos come on a big pale canvas).
    background = Image.new("RGB", img.size, (255, 255, 255))
    diff = ImageChops.difference(img, background).convert("L").point(lambda v: 255 if v > 60 else 0)
    box = diff.getbbox()
    if box:
        pad = 12
        left, top, right, bottom = box
        img = img.crop(
            (max(left - pad, 0), max(top - pad, 0), min(right + pad, img.width), min(bottom + pad, img.height))
        )
    if img.width > LOGO_WIDTH:
        img = img.resize((LOGO_WIDTH, round(img.height * LOGO_WIDTH / img.width)), Image.LANCZOS)
    # Pale background shading would make the PNG huge: snap near-white to white, then use a small palette.
    img = img.point(lambda v: 255 if v > 232 else v)
    img = img.quantize(colors=48, dither=Image.Dither.NONE)
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return base64.b64encode(out.getvalue()).decode("ascii")


def _listish(value) -> list[str]:
    if isinstance(value, str):
        value = value.split(",")
    return [str(v).strip() for v in value if str(v).strip()]


def validate(details: dict) -> tuple[dict, list[str], list[str]]:
    """Return (config, errors, warnings). The config is only meant to be used if errors is empty."""
    errors: list[str] = []
    warnings: list[str] = []

    unknown = sorted(set(details) - KEYS)
    if unknown:
        errors.append(f"Unknown key(s): {', '.join(unknown)}. Allowed: {', '.join(sorted(KEYS))}.")

    config: dict = {}
    for key in ("name", "tagline", "address", "bill_title", "bill_note"):
        if key in details:
            config[key] = str(details[key]).strip()
            if len(config[key]) > LIMITS[key]:
                errors.append(f"{key} is {len(config[key])} characters; the bill has room for {LIMITS[key]}.")
    if not config.get("name"):
        errors.append("name is required: it is the bill header and the 'For ...' line.")

    if "phones" in details:
        phones = _listish(details["phones"])
        config["phones"] = phones
        if len(phones) > 3:
            errors.append("At most 3 phone numbers fit in the bill header.")
        for p in phones:
            if not re.fullmatch(r"[+\d][\d\s-]{5,17}", p):
                errors.append(f"Phone '{p}' does not look like a phone number.")

    if "code" in details:
        code = str(details["code"]).strip()
        config["code"] = code
        if not re.fullmatch(r"[A-Z0-9]{1,6}", code):
            errors.append("code must be 1-6 capital letters or digits, e.g. 'ACME'. It cannot be changed later.")

    if "logo" in details:
        logo = str(details["logo"])
        config["logo"] = logo
        if len(logo) > LOGO_MAX_BYTES * 4 // 3:
            errors.append("The logo is too big once prepared; use a simpler or smaller image.")
        elif logo and not logo.startswith("iVBORw0KGgo"):  # base64 of the PNG signature
            errors.append("logo must be the prepared PNG made by this script (use logo_file instead).")

    if "support_phone" in details:
        config["support_phone"] = str(details["support_phone"]).strip()
        if config["support_phone"] and not re.fullmatch(r"[+\d][\d\s-]{5,17}", config["support_phone"]):
            errors.append(f"support_phone '{config['support_phone']}' does not look like a phone number.")
    if "support_email" in details:
        config["support_email"] = str(details["support_email"]).strip()
        if config["support_email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", config["support_email"]):
            errors.append(f"support_email '{config['support_email']}' does not look like an email address.")

    if "payment_modes" in details:
        modes = _listish(details["payment_modes"])
        config["payment_modes"] = modes
        if not 1 <= len(modes) <= 6:
            errors.append("payment_modes needs between 1 and 6 entries.")
        if len({m.lower() for m in modes}) != len(modes):
            errors.append("payment_modes has a duplicate.")
        for m in modes:
            if len(m) > 20:
                errors.append(f"Payment mode '{m}' is longer than 20 characters.")

    if "required_fields" in details:
        required = _listish(details["required_fields"])
        config["required_fields"] = required
        bad = [f for f in required if f not in REQUIRED_CHOICES]
        if bad:
            errors.append(f"required_fields can only be: {', '.join(REQUIRED_CHOICES)} (got {', '.join(bad)}).")

    for key, value in config.items():
        if key in ("required_fields", "logo", "support_phone", "support_email"):
            continue
        for text in value if isinstance(value, list) else [value]:
            if text.encode("latin-1", "replace").decode("latin-1") != text:
                warnings.append(
                    f"{key} has characters outside Latin-1 (e.g. Tamil). The PDF cannot draw them; they print as '?'."
                )
                break
    return config, errors, warnings


def _tracked_path(path: Path) -> bool:
    """True if git would track this path (i.e. it is not ignored). False when not in a repo."""
    try:
        r = subprocess.run(["git", "check-ignore", "-q", str(path)], cwd=path.parent, capture_output=True, check=False)
    except FileNotFoundError:
        return False
    return r.returncode == 1  # 0 = ignored, 1 = not ignored, 128 = not a repo


def sample_bill(code: str, modes: list[str]) -> dict:
    return {
        "bill_no": f"{code}-000124",
        "status": "active",
        "created_at": datetime.now(UTC).isoformat(),
        "customer_name": "Sample Customer",
        "phone": "00000 00000",
        "address": "12 Sample Road, Sample Layout",
        "pin_code": "000000",
        "machine_model": "Model X-100",
        "machine_serial": "SN-0001",
        "customer_id": "C-0001",
        "purchase_date": "01-01-2026",
        "items": [
            {"description": "Service visit and inspection", "amount": Decimal("350.00")},
            {"description": "Replacement part (sample)", "amount": Decimal("1250.00")},
        ],
        "total": Decimal("1600.00"),
        "payment_mode": modes[0],
        "worker_name": "Sample Associate",
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    source = Path(argv[1]).resolve()
    try:
        details = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"Cannot read {source}: {e}")
        return 2

    logo_file = details.pop("logo_file", None)
    if logo_file:
        try:
            details["logo"] = prepare_logo(source.parent / logo_file)
        except (OSError, ValueError) as e:
            print(f"error:   cannot read the logo {logo_file}: {e}")
            return 1

    config, errors, warnings = validate(details)
    for w in warnings:
        print("warning:", w)
    for e in errors:
        print("error:  ", e)
    if errors:
        return 1

    out = source.parent
    if _tracked_path(out / "business.json"):
        print(f"error:   {out} is not git-ignored. Company details are real data: use a folder under local/.")
        return 1

    from app import config as app_config
    from app import pdf

    merged = {**app_config.DEFAULT_COMPANY_SETTINGS, **config}
    preview = pdf.render_bill(sample_bill(config.get("code", "ACME"), merged["payment_modes"]), merged)
    (out / "business.json").write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "preview.pdf").write_bytes(preview)

    print(f"Wrote {out / 'business.json'}")
    print(f"Wrote {out / 'preview.pdf'}  (sample customer, fake data)")
    print("\nWhen the preview looks right, create the company (or update its settings) in an environment.")
    print("This changes live data, so run it only when you mean to:")
    value = (out / "business.json").as_posix()
    print(f"  python scripts/create_company.py --table astrisk-<env>-main --details {value}")
    print("A new company needs a code in the details. An existing company is found by its code and its")
    print("settings are updated (the code itself never changes). The API picks up changed settings within")
    print("about 5 minutes.")
    print()
    print("If the company already has bills:")
    print("  - Removing a payment mode: old bills that used it cannot be edited until an admin picks a current one.")
    print("  - required_fields applies to new bills and to any field an admin changes; bills saved earlier keep")
    print("    their blanks until someone edits that field.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
