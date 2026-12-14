"""Money handling for OMR.

All amounts are stored and computed as integer *baisa* (1 OMR = 1000 baisa).
Conversion to/from human strings goes through Decimal; floats are rejected.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

BAISA_PER_OMR = 1000
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
MAX_BAISA = 10**15  # sanity ceiling (1 trillion OMR)
# Plain decimal notation only: optional sign, digits (optionally grouped by thousands with commas), optional fraction.
# Scientific notation ("1e3"), "NaN", "Infinity" and odd groupings ("1,0,0") are rejected before Decimal sees them.
PLAIN_DECIMAL = re.compile(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d+)?")


class MoneyError(ValueError):
    pass


def parse_omr(value: str | int | Decimal) -> int:
    """Parse an OMR amount ("12.5", "١٢٫٥٠٠", 3, Decimal("0.125")) into integer baisa.

    Rejects floats, more than 3 decimal places, and non-numeric input.
    """
    if isinstance(value, bool) or isinstance(value, float):
        raise MoneyError("float amounts are not accepted; pass a string or Decimal")
    if isinstance(value, int):
        d = Decimal(value)
    elif isinstance(value, Decimal):
        d = value
    elif isinstance(value, str):
        s = value.strip().translate(_ARABIC_DIGITS).replace(" ", "")
        if not s or not any(ch.isdigit() for ch in s):
            raise MoneyError("empty amount")
        if not PLAIN_DECIMAL.fullmatch(s):
            raise MoneyError(f"invalid amount: {value!r}")
        s = s.replace(",", "")
        try:
            d = Decimal(s)
        except InvalidOperation as e:
            raise MoneyError(f"invalid amount: {value!r}") from e
    else:
        raise MoneyError(f"unsupported type: {type(value).__name__}")
    if not d.is_finite():
        raise MoneyError("amount must be finite")
    exp = d.as_tuple().exponent
    if isinstance(exp, int) and exp < -3 and d != d.quantize(Decimal("0.001")):
        raise MoneyError("OMR supports at most 3 decimal places")
    baisa = int((d * BAISA_PER_OMR).to_integral_exact())
    if abs(baisa) > MAX_BAISA:
        raise MoneyError("amount out of range")
    return baisa


def format_omr(baisa: int) -> str:
    """Format integer baisa as a plain OMR string with 3 decimals: 12500 -> "12.500"."""
    if not isinstance(baisa, int) or isinstance(baisa, bool):
        raise MoneyError("baisa must be int")
    sign = "-" if baisa < 0 else ""
    q, r = divmod(abs(baisa), BAISA_PER_OMR)
    return f"{sign}{q}.{r:03d}"


def mul_qty(unit_baisa: int, quantity: str | Decimal | int) -> int:
    """unit price x quantity, rounded half-up to the nearest baisa."""
    q = Decimal(str(quantity)) if not isinstance(quantity, Decimal) else quantity
    return int((Decimal(unit_baisa) * q).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def sum_baisa(values: list[int]) -> int:
    return sum(values, 0)
