"""Money: stored and summed as exact decimals (BSON Decimal128), never as float.
A missing amount stays None (it is not zero). Output: decimal string with two places."""
from decimal import Decimal, ROUND_HALF_UP

from bson.decimal128 import Decimal128

_CENT = Decimal("0.01")


def to_decimal128(value):
    """Decimal / str / Decimal128 -> Decimal128; None stays None. Floats are refused."""
    if value is None:
        return None
    if isinstance(value, float):
        raise TypeError("money must not pass through float")
    if isinstance(value, Decimal128):
        return value
    return Decimal128(Decimal(value))


def to_decimal(value):
    if value is None:
        return None
    return value.to_decimal() if isinstance(value, Decimal128) else Decimal(value)


def money_str(value):
    """-> '12.30', '-5.00', '0.00' or None. Rounding half away from zero, like PostgreSQL round()."""
    amount = to_decimal(value)
    if amount is None:
        return None
    text = amount.quantize(_CENT, rounding=ROUND_HALF_UP)
    return format(text.copy_abs() if text.is_zero() else text, "f")   # no '-0.00'
