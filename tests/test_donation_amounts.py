import pytest

from app.donations.service import DonationValidationError, amount_to_minor_units


def test_amount_to_minor_units_uses_currency_precision():
    assert amount_to_minor_units("1000.50", "NGN") == 100050
    assert amount_to_minor_units("5", "JPY") == 5


@pytest.mark.parametrize("value", ["0", "-1", "NaN", "invalid"])
def test_amount_to_minor_units_rejects_non_positive_or_invalid_values(value):
    with pytest.raises(DonationValidationError):
        amount_to_minor_units(value, "NGN")

