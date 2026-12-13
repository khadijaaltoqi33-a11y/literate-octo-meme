"""Deterministic parsing of spoken/written Omani Arabic numbers and money.

Works on text already passed through `normalize` (أ/إ/آ→ا, ة→ه, ى→ي, Arabic digits → ASCII). Every value is a
`Decimal`; money is in OMR with at most 3 decimals (baisa). No floats anywhere.

Examples (normalized input → value):
  "ثلاثه ريالات وربع" → 3.250 · "ريال ونص" → 1.500 · "خمس ميه بيسه" → 0.500 · "بريالين الا ربع" → 1.750
  "ثمانيه عشر ريال وسبع ميه وخمسين بيسه" → 18.750 · "الف وميه" → 1100 · "٢٫٥" → 2.5
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

D = Decimal

UNITS: dict[str, int] = {}
for _v, _forms in {
    1: "واحد واحده وحده",
    2: "اثنين اثنان ثنين اثنتين ثنتين اتنين",
    3: "ثلاث ثلاثه تلات تلاته ثلاثة",
    4: "اربع اربعه",
    5: "خمس خمسه",
    6: "ست سته",
    7: "سبع سبعه",
    8: "ثمان ثماني ثمانيه ثمنيه ثمانه",
    9: "تسع تسعه",
    10: "عشر عشره",
}.items():
    for _f in _forms.split():
        UNITS[_f] = _v

TEENS: dict[str, int] = {}
for _v, _forms in {
    11: "احدعش احدعشر حدعش احدعشره",
    12: "اثنعش اثنعشر ثنعش اطنعش",
    13: "ثلطعش ثلاثطعش ثلتعش تلطعش",
    14: "اربعطعش اربعتعش",
    15: "خمسطعش خمستعش",
    16: "ستطعش سطعش ستعش",
    17: "سبعطعش سبعتعش",
    18: "ثمنطعش ثمانطعش ثمنتعش",
    19: "تسعطعش تسعتعش",
}.items():
    for _f in _forms.split():
        TEENS[_f] = _v

TENS = {"عشرين": 20, "ثلاثين": 30, "تلاتين": 30, "اربعين": 40, "خمسين": 50, "ستين": 60, "سبعين": 70,
        "ثمانين": 80, "ثمنين": 80, "تسعين": 90}
HUNDRED_WORDS = {"ميه", "مئه", "مايه", "مائه", "مية"}
HUNDREDS = {"ميتين": 200, "مئتين": 200, "مائتين": 200, "ميتان": 200}
for _w, _v in [("ثلاث", 3), ("ثلث", 3), ("اربع", 4), ("خمس", 5), ("ست", 6), ("سبع", 7), ("ثمان", 8), ("ثمن", 8),
               ("تسع", 9)]:
    for _h in ("ميه", "مئه", "مايه"):
        HUNDREDS[_w + _h] = _v * 100
THOUSAND_WORDS = {"الف"}
THOUSANDS_PLURAL = {"الاف", "الالاف"}
THOUSANDS = {"الفين": 2000, "الفان": 2000}

RIYAL = {"ريال", "ريالات", "ر.ع", "رع", "omr", "rial", "rials", "ر"}
RIYAL_DUAL = {"ريالين"}
BAISA = {"بيسه", "بيسات", "بيس", "baisa"}
FRACTIONS = {"نص": D("0.5"), "نصف": D("0.5"), "ربع": D("0.25")}

_NUM_TOKEN = re.compile(r"^\d+(?:\.\d+)?$")


def is_number_word(w: str) -> bool:
    return (w in UNITS or w in TEENS or w in TENS or w in HUNDREDS or w in HUNDRED_WORDS or w in THOUSANDS
            or w in THOUSAND_WORDS or w in THOUSANDS_PLURAL or bool(_NUM_TOKEN.match(w)))


def _strip_prefix(w: str, prefixes: tuple[str, ...]) -> tuple[str, str]:
    for p in prefixes:
        if w.startswith(p) and len(w) > len(p):
            rest = w[len(p):]
            if (is_number_word(rest) or rest in RIYAL or rest in RIYAL_DUAL or rest in FRACTIONS or rest in BAISA
                    or rest == "ريال"):
                return p, rest
    return "", w


@dataclass
class NumberSpan:
    start: int            # token index (inclusive)
    end: int              # token index (exclusive)
    value: Decimal        # OMR for money, plain number otherwise
    money: bool           # a currency word was present
    baisa: bool = False   # the currency was baisa
    prefixed_b: bool = False  # written as "ب..." ("بخمسه", "بريالين", "ب ٣")
    words: list[str] = field(default_factory=list)


def _read_int(tokens: list[str], i: int) -> tuple[int | None, int]:
    """Read one integer made of number words joined by 'و' (e.g. 'خمسه وعشرين', 'ميه وخمسين', 'الف وميه').
    Returns (value, next_index) or (None, i)."""
    total = 0
    cur = 0
    j = i
    seen = False
    while j < len(tokens):
        w = tokens[j]
        conj = False
        if seen and w.startswith("و") and len(w) > 1 and is_number_word(w[1:]):
            w, conj = w[1:], True
        elif seen and w == "و" and j + 1 < len(tokens) and is_number_word(tokens[j + 1]):
            j += 1
            continue
        if seen and not conj and tokens[j - 1] != "و" and not (w in TEENS or w in ("عشر", "عشره")):
            # two number words in a row without 'و' only allowed for "X عشر" (teens) and "X ميه"/"X الاف"
            if not (w in HUNDRED_WORDS or w in THOUSAND_WORDS or w in THOUSANDS_PLURAL):
                break
        if _NUM_TOKEN.match(w):
            if seen:
                break
            return None, i  # digits handled by caller
        if w in UNITS:
            v = UNITS[w]
            if seen and not conj and v == 10 and 0 < cur < 10:   # "ثلاثه عشر"
                cur += 10
            elif seen and not conj:
                break
            else:
                cur += v
        elif w in TEENS or w in TENS:
            cur += TEENS.get(w) or TENS[w]
        elif w in HUNDREDS:
            cur += HUNDREDS[w]
        elif w in HUNDRED_WORDS:
            if seen and not conj and 0 < cur < 10:
                cur = cur * 100
            elif seen and not conj:
                break
            else:
                cur += 100
        elif w in THOUSANDS:
            total += THOUSANDS[w]
        elif w in THOUSAND_WORDS:
            total += (cur or 1) * 1000
            cur = 0
        elif w in THOUSANDS_PLURAL and seen and 0 < cur < 11:
            total += cur * 1000
            cur = 0
        else:
            break
        seen = True
        j += 1
    if not seen:
        return None, i
    return total + cur, j


def _read_digits(tokens: list[str], i: int) -> tuple[Decimal | None, int]:
    if i < len(tokens) and _NUM_TOKEN.match(tokens[i]):
        return D(tokens[i]), i + 1
    return None, i


def _read_fraction_tail(tokens: list[str], j: int) -> tuple[Decimal, int]:
    """'ونص' / 'و نص' / 'وربع' / 'الا ربع'."""
    if j < len(tokens):
        w = tokens[j]
        if w.startswith("و") and w[1:] in FRACTIONS:
            return FRACTIONS[w[1:]], j + 1
        if w == "و" and j + 1 < len(tokens) and tokens[j + 1] in FRACTIONS:
            return FRACTIONS[tokens[j + 1]], j + 2
        if w in ("الا", "إلا") and j + 1 < len(tokens) and tokens[j + 1] == "ربع":
            return D("-0.25"), j + 2
    return D(0), j


def read_number_at(tokens: list[str], i: int) -> NumberSpan | None:
    """Try to read a number/money phrase starting at token i."""
    if i >= len(tokens):
        return None
    first = tokens[i]
    prefixed_b = False
    work = list(tokens)
    if first in ("ب", "بـ"):
        if i + 1 < len(tokens):
            span = read_number_at(tokens, i + 1)
            if span:
                span.start, span.prefixed_b = i, True
                return span
        return None
    p, rest = _strip_prefix(first, ("بال", "ب", "و"))
    if p == "ب":
        prefixed_b = True
        work[i] = rest
    elif p == "بال":
        prefixed_b = True
        work[i] = rest
    elif p == "و":
        return None  # a bare 'و...' cannot start a number phrase

    j = i
    whole: Decimal | None = None
    money = baisa = False
    w = work[j]

    # "ريال ونص", "ريالين", "نص ريال"
    if w in RIYAL_DUAL:
        whole, j, money = D(2), j + 1, True
    elif w == "ريال" and not prefixed_b and j + 1 < len(work) and (work[j + 1].startswith("و") or work[j + 1] in ("الا",)):
        whole, j, money = D(1), j + 1, True
    elif w == "ريال":   # a bare "ريال" (not consumed as the currency of a preceding number) means one riyal
        whole, j, money = D(1), j + 1, True
    elif w in FRACTIONS:
        if j + 1 < len(work) and work[j + 1] in RIYAL:
            return NumberSpan(i, j + 2, FRACTIONS[w], True, prefixed_b=prefixed_b, words=tokens[i:j + 2])
        return None
    else:
        dv, j2 = _read_digits(work, j)
        if dv is not None:
            whole, j = dv, j2
        else:
            iv, j2 = _read_int(work, j)
            if iv is None:
                return None
            whole, j = D(iv), j2
        if j < len(work) and work[j] in RIYAL:
            money, j = True, j + 1
        elif j < len(work) and work[j] in RIYAL_DUAL:   # "ثلاثه ريالين" is unusual; treat as riyals
            money, j = True, j + 1
        elif j < len(work) and work[j] in BAISA:
            money, baisa, j = True, True, j + 1

    frac, j = _read_fraction_tail(work, j)
    value = whole + frac
    if baisa:
        value = value / 1000
    elif money and j < len(work):
        # "... ريال و سبع ميه وخمسين بيسه"
        k = j
        if work[k] == "و":
            k += 1
        elif work[k].startswith("و") and is_number_word(work[k][1:]):
            work = work[:k] + [work[k][1:]] + work[k + 1:]
        b_int, k2 = _read_int(work, k)
        if b_int is None:
            bd, k2 = _read_digits(work, k)
            b_int = int(bd) if bd is not None and bd == bd.to_integral_value() else None
        if b_int is not None and k2 < len(work) and work[k2] in BAISA and b_int < 1000:
            value += D(b_int) / 1000
            j = k2 + 1
    if not money and not prefixed_b and frac and j < len(work) and work[j] in RIYAL:
        money, j = True, j + 1
    return NumberSpan(i, j, value.quantize(D("0.001")) if money or value != value.to_integral_value() else value,
                      money, baisa, prefixed_b, words=tokens[i:j])


def find_numbers(tokens: list[str]) -> list[NumberSpan]:
    out: list[NumberSpan] = []
    i = 0
    while i < len(tokens):
        span = read_number_at(tokens, i)
        if span and span.end > span.start:
            out.append(span)
            i = span.end
        else:
            i += 1
    return out


def parse_amount(text: str) -> Decimal | None:
    """Convenience: first money-like value in a short phrase (used for clarification answers and tests)."""
    from app.ai.nlu.normalize import tokenize

    spans = find_numbers(tokenize(text))
    for s in spans:
        if s.money or s.prefixed_b:
            return s.value.quantize(D("0.001"))
    return spans[0].value.quantize(D("0.001")) if spans else None
