"""Scores the Omani Arabic understanding agent against a labelled JSONL dataset (deterministic, no network)."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from app.ai.nlu.normalize import stem
from app.ai.nlu.parser import Extraction, parse
from app.core.text import normalize_name

NUM_FIELDS = ("total", "unit_price", "paid", "outstanding", "discount", "quantity")
EXACT_FIELDS = ("category", "period")


def _stems(s: str) -> set[str]:
    return {stem(w) for w in normalize_name(s).split() if len(w) > 1}


def check(ex: Extraction, expect: dict) -> dict[str, bool]:
    res: dict[str, bool] = {}
    for k, v in expect.items():
        if k == "intent":
            res[k] = ex.intent == v
        elif k in NUM_FIELDS:
            got = getattr(ex, k)
            res[k] = got is not None and Decimal(v) == Decimal(got)
        elif k == "product":
            got = ex.product or ""
            a, b = _stems(v), _stems(got)
            res[k] = bool(a) and bool(b) and (a <= b or b <= a)
        elif k == "party":
            got = normalize_name(ex.party or "").removeprefix("ال")
            res[k] = got == normalize_name(v).removeprefix("ال")
        elif k == "method":
            res[k] = ex.payment_method == v
        elif k == "date":
            res[k] = ex.date_ref == v
        elif k == "missing":
            res[k] = set(v) <= set(ex.missing)
        elif k in EXACT_FIELDS:
            res[k] = getattr(ex, k) == v
        else:
            raise KeyError(k)
    return res


@dataclass
class Report:
    total: int = 0
    exact: int = 0
    intent_ok: int = 0
    field_ok: Counter = field(default_factory=Counter)
    field_n: Counter = field(default_factory=Counter)
    failures: list[dict] = field(default_factory=list)

    def summary(self) -> dict:
        return {"cases": self.total, "exact_match": self.exact,
                "exact_match_pct": round(100 * self.exact / self.total, 1) if self.total else 0,
                "intent_accuracy_pct": round(100 * self.intent_ok / self.total, 1) if self.total else 0,
                "fields": {k: {"correct": self.field_ok[k], "of": n, "pct": round(100 * self.field_ok[k] / n, 1)}
                           for k, n in sorted(self.field_n.items())}}


def evaluate(path: Path, parser=parse) -> Report:
    rep = Report()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        ex = parser(case["text"])
        res = check(ex, case["expect"])
        rep.total += 1
        rep.intent_ok += res.get("intent", False)
        for k, ok in res.items():
            rep.field_n[k] += 1
            rep.field_ok[k] += ok
        if all(res.values()):
            rep.exact += 1
        else:
            rep.failures.append({"id": case["id"], "text": case["text"],
                                 "wrong": {k: {"expected": case["expect"][k], "got": _got(ex, k)}
                                           for k, ok in res.items() if not ok}})
    return rep


def _got(ex: Extraction, k: str):
    d = ex.as_dict()
    return {"method": d["payment_method"], "date": d["date_ref"]}.get(k, d.get(k))
