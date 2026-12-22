from decimal import Decimal, InvalidOperation


class DonationValidationError(ValueError):
    pass


def amount_to_minor_units(amount, currency):
    try:
        value = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise DonationValidationError("Enter a valid donation amount.") from error
    if not value.is_finite() or value <= 0:
        raise DonationValidationError("Donation amount must be greater than zero.")
    exponent = 0 if currency.upper() in {"JPY", "KRW"} else 2
    multiplier = Decimal(10) ** exponent
    minor = value * multiplier
    if minor != minor.to_integral_value():
        raise DonationValidationError("Amount has too many decimal places.")
    return int(minor)
