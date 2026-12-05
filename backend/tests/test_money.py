from decimal import Decimal

import pytest

from app.money import amount_in_words, format_inr


@pytest.mark.parametrize(
    "amount, words",
    [
        (0, "Rupees zero only"),
        (2000, "Rupees two thousand only"),
        (1250, "Rupees one thousand two hundred fifty only"),
        (99, "Rupees ninety-nine only"),
        (100000, "Rupees one lakh only"),
        (123456, "Rupees one lakh twenty-three thousand four hundred fifty-six only"),
        (10000000, "Rupees one crore only"),
        (Decimal("10.50"), "Rupees ten and fifty paise only"),
    ],
)
def test_amount_in_words(amount, words):
    assert amount_in_words(amount) == words


@pytest.mark.parametrize(
    "amount, text",
    [(5, "5.00"), (999, "999.00"), (1000, "1,000.00"), (123456.5, "1,23,456.50"), (12345678, "1,23,45,678.00")],
)
def test_format_inr(amount, text):
    assert format_inr(amount) == text
