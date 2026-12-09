"""Turn one company's details into its bill configuration, and preview the bill.

    python scripts/company_bill.py local/acme/details.json

Reads a JSON file of company details, checks them, then writes next to it:

  business.json   what goes into the SSM parameter /astrisk/<env>/business
  preview.pdf     a sample bill drawn by the real renderer (app/pdf.py), with fake customer data

Company details are real data: keep the files under local/ (git-ignored), never in a tracked path.
The script refuses to write anywhere git would track. It never talks to AWS; it prints the command
to run once you have looked at the preview.

Accepted keys (all optional except name; the rest fall back to the generic defaults):
  name, tagline, address, phones (list, or one comma-separated string), bill_prefix,
  bill_title, bill_note, payment_modes, required_fields (lists, or comma-separated strings)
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
    "bill_prefix",
    "bill_title",
    "bill_note",
    "payment_modes",
    "required_fields",
}
REQUIRED_CHOICES = ("pin_code", "address", "machine_model", "machine_serial", "purchase_date", "customer_id")
LIMITS = {"name": 60, "tagline": 80, "address": 200, "bill_title": 40, "bill_note": 200}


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

    if "bill_prefix" in details:
        prefix = str(details["bill_prefix"]).strip()
        config["bill_prefix"] = prefix
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,5}", prefix):
            errors.append("bill_prefix must be 1-6 letters, digits or dashes, e.g. 'INV-'.")
        elif prefix != prefix.upper():
            warnings.append(
                f"bill_prefix '{prefix}' is not upper case. Search accepts any case, but capitals look neater."
            )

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
        if key == "required_fields":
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


def sample_bill(prefix: str, modes: list[str]) -> dict:
    return {
        "bill_no": f"{prefix}000124",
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

    merged = {**app_config._PLACEHOLDER_BUSINESS, **config}
    original = pdf.business
    pdf.business = lambda: merged  # draw with these details instead of reading SSM
    try:
        preview = pdf.render_bill(sample_bill(merged["bill_prefix"], merged["payment_modes"]))
    finally:
        pdf.business = original
    (out / "business.json").write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "preview.pdf").write_bytes(preview)

    print(f"Wrote {out / 'business.json'}")
    print(f"Wrote {out / 'preview.pdf'}  (sample customer, fake data)")
    print("\nWhen the preview looks right, apply it to an environment (this changes a live setting):")
    value = (out / "business.json").as_posix()
    print(f'  aws ssm put-parameter --name /astrisk/<env>/business --type String --overwrite --value "file://{value}"')
    print("The API re-reads the parameter every 5 minutes, so the change shows within about that long.")
    print()
    print("If this environment already has bills:")
    print("  - A new bill_prefix applies to new bills only. Typing just the digits in admin search (124) looks")
    print("    for the NEW prefix, so older bills must be searched with their full number.")
    print("  - Removing a payment mode: old bills that used it cannot be edited until an admin picks a current one.")
    print("  - required_fields applies to new bills and to any field an admin changes; bills saved earlier keep")
    print("    their blanks until someone edits that field.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
