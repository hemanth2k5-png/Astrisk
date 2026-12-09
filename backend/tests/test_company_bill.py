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
    "bill_prefix": "INV-",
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
        ({"bill_prefix": "TOO-LONG-1"}, "bill_prefix must be"),
        ({"bill_prefix": "A B"}, "bill_prefix must be"),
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


def test_lowercase_prefix_is_a_warning():
    _, errors, warnings = company_bill.validate({**GOOD, "bill_prefix": "inv-"})
    assert errors == [] and any("upper case" in w for w in warnings)


def test_partial_details_are_valid_but_name_is_needed():
    config, errors, _ = company_bill.validate({"name": "Only A Name"})
    assert errors == [] and config == {"name": "Only A Name"}


def test_script_writes_config_and_a_preview_pdf(tmp_path, monkeypatch):
    monkeypatch.setattr(company_bill, "_tracked_path", lambda path: False)  # tmp_path is outside any repo
    details = tmp_path / "details.json"
    details.write_text(json.dumps(GOOD), encoding="utf-8")
    assert company_bill.main(["company_bill.py", str(details)]) == 0
    assert json.loads((tmp_path / "business.json").read_text(encoding="utf-8"))["bill_prefix"] == "INV-"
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
