"""business(): reads the SSM parameter, and picks up a change within a few minutes."""

import json

import boto3
import pytest
from moto import mock_aws

from app import config


@pytest.fixture
def param(monkeypatch):
    monkeypatch.setenv("BUSINESS_PARAM", "/astrisk/test/business")
    config.reset_business_cache()
    with mock_aws():
        ssm = boto3.client("ssm", region_name="ap-south-1")

        def put(**values):
            ssm.put_parameter(Name="/astrisk/test/business", Value=json.dumps(values), Type="String", Overwrite=True)

        yield put
    config.reset_business_cache()


def test_parameter_overrides_defaults_and_keeps_the_rest(param):
    param(name="Example Traders", bill_prefix="INV-")
    biz = config.business()
    assert biz["name"] == "Example Traders" and biz["bill_prefix"] == "INV-"
    assert biz["payment_modes"] == ["Cash", "UPI", "Cheque"]  # default kept


def test_a_change_shows_after_the_cache_expires_not_before(param, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(config.time, "monotonic", lambda: now[0])
    param(name="Old Name")
    assert config.business()["name"] == "Old Name"
    param(name="New Name")
    now[0] += config.BUSINESS_CACHE_SECONDS - 1
    assert config.business()["name"] == "Old Name"
    now[0] += 2
    assert config.business()["name"] == "New Name"


def test_a_failed_read_falls_back_and_is_retried_soon(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(config.time, "monotonic", lambda: now[0])
    monkeypatch.setenv("BUSINESS_PARAM", "/astrisk/test/missing")
    config.reset_business_cache()
    with mock_aws():
        assert config.business()["name"] == "Sample Service Co."
        boto3.client("ssm", region_name="ap-south-1").put_parameter(
            Name="/astrisk/test/missing", Value=json.dumps({"name": "Late Arrival"}), Type="String"
        )
        now[0] += config._RETRY_SECONDS + 1
        assert config.business()["name"] == "Late Arrival"
    config.reset_business_cache()
