from decimal import Decimal

import pytest

from app.core.money import MoneyError, format_omr, mul_qty, parse_omr


@pytest.mark.parametrize("raw,baisa", [
    ("12.5", 12500), ("12.500", 12500), ("0.001", 1), ("3", 3000), (3, 3000), (Decimal("0.125"), 125),
    ("١٢٫٥", 12500), ("1,284.750", 1284750), ("12.5000", 12500), ("-2.250", -2250), ("0", 0),
])
def test_parse_omr(raw, baisa):
    assert parse_omr(raw) == baisa


@pytest.mark.parametrize("raw", [1.5, "1.2345", "abc", "", "NaN", "Infinity", True, None, "1e30"])
def test_parse_omr_rejects(raw):
    with pytest.raises(MoneyError):
        parse_omr(raw)


@pytest.mark.parametrize("baisa,text", [(12500, "12.500"), (1, "0.001"), (0, "0.000"), (-2250, "-2.250"),
                                        (1284750, "1284.750")])
def test_format_omr(baisa, text):
    assert format_omr(baisa) == text


def test_roundtrip_and_no_float_drift():
    # 0.1 + 0.2 style drift cannot happen with integer baisa
    assert parse_omr("0.100") + parse_omr("0.200") == parse_omr("0.300")
    assert sum(parse_omr("0.001") for _ in range(1000)) == 1000


def test_mul_qty_half_up():
    assert mul_qty(2000, "5") == 10000
    assert mul_qty(333, "1.5") == 500   # 499.5 -> 500
    assert mul_qty(1250, Decimal("0.333")) == 416  # 416.25 -> 416


def test_format_rejects_float():
    with pytest.raises(MoneyError):
        format_omr(1.5)  # type: ignore[arg-type]
