"""Deterministic Omani-Arabic understanding: number reading, the four required examples, required phrases, and
measured accuracy on the dialect datasets.

Dataset protocol (see docs/AI_AGENT_DESIGN.md §4): `omani_dialect_test.jsonl` (80 cases) was written and committed
BEFORE the parser existed and was not used for tuning; its first and only clean run scored 77/80 exact. Two generic
bugs found by that run were fixed afterwards, so the current score is no longer a clean held-out number.
`omani_dialect_dev.jsonl` (104 cases) is the tuning set. The thresholds below guard against regressions; the
printed report gives the measured values.
"""

import json
from decimal import Decimal as D
from pathlib import Path

import pytest

from app.ai.nlu.evaluate import evaluate
from app.ai.nlu.numbers import parse_amount
from app.ai.nlu.parser import parse

DATA = Path(__file__).parent / "data"


@pytest.mark.parametrize("text,value", [
    ("ريال ونص", "1.500"), ("خمس مية بيسة", "0.500"), ("ثلاثة ريالات وربع", "3.250"), ("ريالين ونص", "2.500"),
    ("ثمانية ريالات ونص", "8.500"), ("خمسة وعشرين ريال", "25.000"), ("مية بيسة", "0.100"), ("٢.٥", "2.500"),
    ("ريال و ٢٥٠ بيسة", "1.250"), ("عشرين", "20.000"), ("الف ومية", "1100.000"), ("ثلاث مية وخمسين بيسة", "0.350"),
])
def test_amounts(text, value):
    assert parse_amount(text) == D(value)


def test_required_examples():
    e = parse("اليوم بعت عشر علب حلوى، كل علبة بثلاثة ريالات.")
    assert (e.intent, e.product, e.quantity, e.unit_price, e.total) == ("record_sale", "حلوى", 10, D("3"), D("30"))
    e = parse("خذيت اليوم طحين وسكر بثمانية ريالات ونص.")
    assert (e.intent, e.category, e.total) == ("record_purchase", "raw_materials", D("8.5"))
    e = parse("بعت بخمسة وعشرين ريال، بس الزبونة دفعت عشرة والباقي بعدين.")
    assert (e.total, e.paid, e.outstanding) == (D(25), D(10), D(15)) and "party" in e.missing
    e = parse("دفعت ريالين ونص للتوصيل.")
    assert (e.intent, e.category, e.total) == ("record_expense", "transport", D("2.5"))


@pytest.mark.parametrize("text,check", [
    ("ام سالم ما دفع للحين", lambda e: e.intent == "query_receivables"),
    ("بعت لخالد كيكة بسبعة ريال ودفع جزء من المبلغ", lambda e: "paid" in e.missing),
    ("خذيت بضاعة بعشرين ريال", lambda e: e.intent == "record_purchase" and e.total == 20),
    ("بعت اليوم ثلاث كيكات بريالين", lambda e: e.intent == "record_sale"),
    ("حولولي المبلغ عشرين ريال من أم أحمد", lambda e: e.intent == "record_customer_payment"
     and e.payment_method == "bank_transfer" and e.party == "أم أحمد"),
    ("خالد باقي عليه فلوس؟", lambda e: e.intent == "query_receivables" and e.party == "خالد"),
])
def test_required_phrases(text, check):
    assert check(parse(text)), parse(text).as_dict()


def test_display_letters_are_kept():
    e = parse("بعت لأم سالم كيكة بخمسة ريالات وما دفعت")
    assert e.product == "كيكة" and e.party == "أم سالم" and e.paid == 0 and e.outstanding == 5


def test_dialect_dataset_accuracy(capsys):
    reports = {}
    for name in ("dev", "test"):
        rep = evaluate(DATA / f"omani_dialect_{name}.jsonl")
        reports[name] = rep.summary()
        with capsys.disabled():
            print(f"\n[dialect {name}] " + json.dumps({k: reports[name][k] for k in
                                                       ("cases", "exact_match", "exact_match_pct", "intent_accuracy_pct")}))
            for f in rep.failures:
                print("   FAIL", f["id"], f["text"], f["wrong"])
    assert reports["dev"]["exact_match_pct"] >= 95
    assert reports["test"]["exact_match_pct"] >= 95
    assert reports["test"]["intent_accuracy_pct"] >= 97
