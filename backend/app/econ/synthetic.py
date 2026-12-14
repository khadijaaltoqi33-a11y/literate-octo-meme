"""SYNTHETIC demonstration panel for the economic development dashboard of North Al Sharqiyah.

Generated deterministically (fixed seed). It represents NO real business: counts, sector mixes, seasonality and
trends are plausible assumptions chosen for the demonstration and are labelled "synthetic" everywhere they appear.
Some wilayat x sector groups are intentionally smaller than the k = 5 threshold so the dashboard demonstrates
small-group suppression.
"""

from __future__ import annotations

import math
import random
from datetime import date

from app.models.econ import CHALLENGES

SEED = 2026
# businesses per wilayat and sector (assumed, not census data)
MIX: dict[str, dict[str, int]] = {
    "ibra": {"small_store": 22, "clothing_fashion": 18, "cafe": 14, "sweets_bakery": 14, "services": 12, "home_food": 12,
             "perfume_incense": 10, "handicrafts": 4, "agriculture": 4},
    "al_mudhaibi": {"agriculture": 20, "small_store": 14, "home_food": 12, "sweets_bakery": 10, "clothing_fashion": 7,
                    "services": 5, "cafe": 3},
    "bidiyah": {"handicrafts": 14, "cafe": 12, "home_food": 10, "perfume_incense": 8, "small_store": 7, "agriculture": 4},
    "al_qabil": {"handicrafts": 12, "agriculture": 11, "sweets_bakery": 9, "small_store": 8, "home_food": 5},
    "wadi_bani_khalid": {"cafe": 12, "home_food": 11, "handicrafts": 8, "small_store": 6, "agriculture": 3},
    "dima_wa_attaiyin": {"agriculture": 13, "small_store": 9, "home_food": 8, "sweets_bakery": 5, "services": 3},
    "sinaw": {"small_store": 18, "agriculture": 14, "clothing_fashion": 11, "home_food": 10, "perfume_incense": 6,
              "sweets_bakery": 6},
}
BASE_OMR = {"sweets_bakery": 1500, "home_food": 1100, "perfume_incense": 1800, "clothing_fashion": 2200,
            "handicrafts": 900, "cafe": 2600, "small_store": 3200, "agriculture": 1700, "services": 1300, "other": 1000}
TICKET_OMR = {"sweets_bakery": 6, "home_food": 5, "perfume_incense": 14, "clothing_fashion": 18, "handicrafts": 12,
              "cafe": 3, "small_store": 4, "agriculture": 9, "services": 15, "other": 8}
EXPENSE_RATIO = {"sweets_bakery": 0.68, "home_food": 0.66, "perfume_incense": 0.62, "clothing_fashion": 0.72,
                 "handicrafts": 0.55, "cafe": 0.74, "small_store": 0.82, "agriculture": 0.7, "services": 0.58, "other": 0.7}
# assumed annual revenue trend by (wilayat, sector); default 4 %
TREND = {("bidiyah", "cafe"): 0.24, ("wadi_bani_khalid", "cafe"): 0.19, ("bidiyah", "handicrafts"): 0.15,
         ("ibra", "perfume_incense"): 0.17, ("sinaw", "small_store"): 0.11, ("al_qabil", "handicrafts"): 0.12,
         ("al_mudhaibi", "agriculture"): -0.04, ("ibra", "clothing_fashion"): 0.01,
         ("dima_wa_attaiyin", "agriculture"): -0.02,
         ("wadi_bani_khalid", "home_food"): 0.13}
COST_TREND = {"sweets_bakery": 0.09, "home_food": 0.08, "cafe": 0.08}   # assumed input-cost inflation
TOURISM = {"bidiyah", "wadi_bani_khalid"}
CHALLENGE_WEIGHTS = {
    "agriculture": {"supplier_delays": 3, "low_demand": 2, "cash_shortage": 3, "late_payments": 2, "rising_costs": 2},
    "small_store": {"late_payments": 4, "competition": 3, "cash_shortage": 2, "record_keeping": 1},
    "cafe": {"rising_costs": 4, "competition": 2, "pricing_pressure": 2, "cash_shortage": 1},
    "sweets_bakery": {"rising_costs": 4, "pricing_pressure": 3, "record_keeping": 2, "late_payments": 1},
    "home_food": {"rising_costs": 3, "pricing_pressure": 2, "record_keeping": 3, "low_demand": 1},
    "handicrafts": {"low_demand": 3, "record_keeping": 3, "cash_shortage": 2, "supplier_delays": 1},
    "clothing_fashion": {"competition": 4, "late_payments": 2, "cash_shortage": 2},
    "perfume_incense": {"competition": 2, "supplier_delays": 2, "pricing_pressure": 2, "cash_shortage": 1},
    "services": {"late_payments": 3, "low_demand": 2, "record_keeping": 1},
}


def months_back(last: date, n: int) -> list[date]:
    out, y, m = [], last.year, last.month
    for _ in range(n):
        out.append(date(y, m, 1))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(out))


def season(month: date, wilayat: str, sector: str) -> float:
    f = 1.0
    eid = {(2025, 3): 1.22, (2025, 6): 1.12, (2026, 3): 1.24, (2026, 5): 1.12, (2024, 4): 1.2, (2024, 6): 1.1}
    if sector in ("sweets_bakery", "clothing_fashion", "perfume_incense", "home_food"):
        f *= eid.get((month.year, month.month), 1.0)
    if wilayat in TOURISM and sector in ("cafe", "handicrafts", "home_food"):
        f *= 1.25 if month.month in (11, 12, 1, 2) else 0.75 if month.month in (6, 7, 8) else 1.0
    if sector == "agriculture":
        f *= 1.3 if month.month in (5, 6, 7) else 0.9   # assumed date harvest season
    return f


def generate(last_complete_month: date, months: int = 24) -> tuple[list[dict], list[dict]]:
    """Returns (businesses, monthly rows). Amounts in integer baisa."""
    rnd = random.Random(SEED)  # noqa: S311 - synthetic demonstration data, not security
    ms = months_back(last_complete_month, months)
    businesses, rows = [], []
    ref = 0
    for w, sectors in MIX.items():
        for s, count in sectors.items():
            for _ in range(count):
                ref += 1
                base = BASE_OMR[s] * math.exp(rnd.gauss(0, 0.45))
                ratio = min(0.97, max(0.35, EXPENSE_RATIO[s] + rnd.gauss(0, 0.07)))
                trend = TREND.get((w, s), 0.04) + rnd.gauss(0, 0.04)
                cost_trend = COST_TREND.get(s, 0.04)
                weights = CHALLENGE_WEIGHTS.get(s, {c: 1 for c in CHALLENGES})
                k = 1 + (rnd.random() < 0.55) + (rnd.random() < 0.2)
                ch: list[str] = []
                while len(ch) < min(k, len(weights)):
                    c = rnd.choices(list(weights), weights=list(weights.values()))[0]
                    if c not in ch:
                        ch.append(c)
                need = int(rnd.randrange(2, 31) * 500_000) if rnd.random() < 0.36 else 0
                businesses.append({"ref": ref, "wilayat": w, "sector": s, "challenges": ch, "financing_need_baisa": need})
                for i, m in enumerate(ms):
                    t = i / 12
                    rev = base * (1 + trend) ** t * season(m, w, s) * math.exp(rnd.gauss(0, 0.12))
                    exp = rev * ratio * (1 + cost_trend - 0.04) ** t * math.exp(rnd.gauss(0, 0.05))
                    rows.append({"ref": ref, "month": m, "revenue_baisa": int(round(rev * 1000)),
                                 "expenses_baisa": int(round(exp * 1000)),
                                 "transactions": max(1, int(rev / TICKET_OMR[s] * math.exp(rnd.gauss(0, 0.1))))})
    return businesses, rows
