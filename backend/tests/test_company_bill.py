"""The company-bill script: validation rules and the preview it draws. Fake details only."""

import importlib.util
import json
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "company_bill", Path(__file__).resolve().parent.parent / "scripts" / "company_bill.py"
)
company_bill = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(company_bill)

GOOD = {
    "name": "Example Traders",
    "tagline": "Fair prices, fast service",
    "address": "5 Sample Street, Sampletown",
    "phones": "11111 11111, 22222 22222",
    "code": "INV",
    "bill_title": "Tax Invoice",
    "bill_note": "Returns within 7 days with this bill.",
    "payment_modes": ["Cash", "Card"],
}


def test_good_details_pass_and_comma_lists_are_split():
    config, errors, warnings = company_bill.validate(GOOD)
    assert errors == [] and warnings == []
    assert config["phones"] == ["11111 11111", "22222 22222"]
    assert config["payment_modes"] == ["Cash", "Card"]


@pytest.mark.parametrize(
    "change,fragment",
    [
        ({"name": ""}, "name is required"),
        ({"name": "x" * 61}, "name is 61 characters"),
        ({"phones": ["1", "2", "3", "4"]}, "At most 3"),
        ({"phones": ["not a phone"]}, "does not look like a phone"),
        ({"code": "TOOLONG1"}, "code must be"),
        ({"code": "a b"}, "code must be"),
        ({"code": "acme"}, "code must be"),
        ({"payment_modes": []}, "between 1 and 6"),
        ({"payment_modes": ["Cash", "cash"]}, "duplicate"),
        ({"colour": "red"}, "Unknown key"),
    ],
)
def test_bad_details_are_refused(change, fragment):
    _, errors, _ = company_bill.validate({**GOOD, **change})
    assert any(fragment in e for e in errors), errors


def test_non_latin_text_is_a_warning_not_an_error():
    _, errors, warnings = company_bill.validate({**GOOD, "name": "மாதிரி Traders"})
    assert errors == [] and any("Latin-1" in w for w in warnings)


def test_partial_details_are_valid_but_name_is_needed():
    config, errors, _ = company_bill.validate({"name": "Only A Name"})
    assert errors == [] and config == {"name": "Only A Name"}


def test_script_writes_config_and_a_preview_pdf(tmp_path, monkeypatch):
    monkeypatch.setattr(company_bill, "_tracked_path", lambda path: False)  # tmp_path is outside any repo
    details = tmp_path / "details.json"
    details.write_text(json.dumps(GOOD), encoding="utf-8")
    assert company_bill.main(["company_bill.py", str(details)]) == 0
    assert json.loads((tmp_path / "business.json").read_text(encoding="utf-8"))["code"] == "INV"
    pdf = (tmp_path / "preview.pdf").read_bytes()
    assert pdf.startswith(b"%PDF")


def test_script_refuses_to_write_where_git_would_track(tmp_path, monkeypatch):
    monkeypatch.setattr(company_bill, "_tracked_path", lambda path: True)
    details = tmp_path / "details.json"
    details.write_text(json.dumps(GOOD), encoding="utf-8")
    assert company_bill.main(["company_bill.py", str(details)]) == 1
    assert not (tmp_path / "business.json").exists()


def test_invalid_details_write_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(company_bill, "_tracked_path", lambda path: False)
    details = tmp_path / "details.json"
    details.write_text(json.dumps({**GOOD, "name": ""}), encoding="utf-8")
    assert company_bill.main(["company_bill.py", str(details)]) == 1
    assert not (tmp_path / "business.json").exists()


def test_required_fields_accepts_known_fields_as_list_or_string():
    config, errors, _ = company_bill.validate({"name": "Acme", "required_fields": ["pin_code", "machine_serial"]})
    assert not errors and config["required_fields"] == ["pin_code", "machine_serial"]
    config, errors, _ = company_bill.validate({"name": "Acme", "required_fields": "address, machine_model"})
    assert not errors and config["required_fields"] == ["address", "machine_model"]


def test_required_fields_rejects_unknown_names():
    _, errors, _ = company_bill.validate({"name": "Acme", "required_fields": ["pin_code", "colour"]})
    assert any("colour" in e for e in errors)


def _fake_logo(path):
    """A pale canvas with a dark shape in the middle: stands in for a real logo (no client artwork in tests)."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (1200, 700), (244, 246, 250))
    ImageDraw.Draw(img).ellipse((450, 200, 750, 500), outline=(20, 50, 100), width=14)
    img.save(path, "JPEG")


def test_logo_file_is_trimmed_shrunk_and_drawn_on_the_bill(tmp_path, monkeypatch):
    monkeypatch.setattr(company_bill, "_tracked_path", lambda path: False)
    _fake_logo(tmp_path / "logo.jpg")
    details = tmp_path / "details.json"
    details.write_text(json.dumps({**GOOD, "logo_file": "logo.jpg"}), encoding="utf-8")
    assert company_bill.main(["company_bill.py", str(details)]) == 0
    config = json.loads((tmp_path / "business.json").read_text(encoding="utf-8"))
    assert "logo_file" not in config and config["logo"].startswith("iVBORw0KGgo")
    assert len(config["logo"]) < 100_000
    # The stored config is accepted again by create_company's validation, and the bill uses the logo.
    _, errors, _ = company_bill.validate(config)
    assert errors == []
    with_logo = (tmp_path / "preview.pdf").read_bytes()
    assert with_logo.startswith(b"%PDF") and b"/Subtype /Image" in with_logo


def test_a_broken_logo_never_stops_a_bill_printing():
    from app import config as app_config
    from app import pdf

    biz = {**app_config.DEFAULT_COMPANY_SETTINGS, "logo": "bm90IGFuIGltYWdl"}  # base64 of 'not an image'
    out = pdf.render_bill(company_bill.sample_bill("ACME", ["Cash"]), biz)
    assert out.startswith(b"%PDF") and b"/Subtype /Image" not in out


def test_logo_must_be_the_prepared_png():
    _, errors, _ = company_bill.validate({**GOOD, "logo": "bm90IGFuIGltYWdl"})
    assert any("logo" in e for e in errors)


def test_support_contact_is_checked():
    config, errors, _ = company_bill.validate(
        {**GOOD, "support_phone": "+91 90000 00000", "support_email": "help@example.com"}
    )
    assert errors == [] and config["support_phone"] == "+91 90000 00000"
    _, errors, _ = company_bill.validate({**GOOD, "support_phone": "call me", "support_email": "not-an-email"})
    assert len(errors) == 2
