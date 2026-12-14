"""Economic development dashboard: aggregates only.

Privacy protections (all applied before anything leaves the server):
1. The database returns only groups covering >= k distinct businesses (k >= 5, enforced in SQL; configurable
   upwards by an administrator). Financing-need figures are blanked unless >= k businesses report a need.
2. Complementary suppression: when a published total minus its published parts leaves a residual group of
   1..k-1 businesses, the smallest published part is suppressed too, so no small group can be derived by
   subtraction (applied to wilayat and sector lists and to the wilayat x sector matrix).
3. Rounding: money totals to the nearest 100 OMR, averages to the nearest 10 OMR, percentages to 0.1.
4. No identifiers: the functions never return business ids, names or individual rows.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.finance.transactions import today_muscat
from app.models.enums import BUSINESS_CATEGORIES, REGION_WILAYATS
from app.platform.config import setting

D = Decimal
TOTAL_STEP = 100_000      # 100 OMR in baisa
AVG_STEP = 10_000         # 10 OMR


def round_to(v: int | None, step: int) -> int | None:
    if v is None:
        return None
    return int((D(v) / step).quantize(D(1), ROUND_HALF_UP)) * step


def growth(cur: int | None, prev: int | None) -> str | None:
    if cur is None or prev is None or prev <= 0:
        return None
    return str(((D(cur) - D(prev)) * 100 / D(prev)).quantize(D("0.1"), ROUND_HALF_UP))


def shift_months(d: date, n: int) -> date:
    y, m = d.year, d.month + n
    while m <= 0:
        y, m = y - 1, m + 12
    while m > 12:
        y, m = y + 1, m - 12
    return date(y, m, 1)


def periods(months: int, today: date | None = None) -> tuple[tuple[date, date], tuple[date, date]]:
    """(current, previous) windows of complete months; dates are month starts (inclusive)."""
    t = today or today_muscat()
    last = shift_months(t.replace(day=1), -1)
    cur_from = shift_months(last, -(months - 1))
    prev_last = shift_months(cur_from, -1)
    return (cur_from, last), (shift_months(prev_last, -(months - 1)), prev_last)


def protect_1d(total_n: int | None, cells: dict[str, dict], k: int) -> set[str]:
    """Complementary suppression for one list; returns the keys to suppress in addition to absent ones."""
    hidden: set[str] = set()
    if total_n is None:
        return hidden
    while True:
        shown = {key: c for key, c in cells.items() if key not in hidden}
        residual = total_n - sum(c["businesses"] for c in shown.values())
        if residual == 0 or residual >= k or not shown:
            return hidden
        hidden.add(min(shown, key=lambda key: (shown[key]["businesses"], key)))


def protect_2d(matrix: dict[tuple[str, str], dict], row_n: dict[str, int], col_n: dict[str, int], k: int) -> set:
    hidden: set = set()
    changed = True
    while changed:
        changed = False
        for axis, totals in ((0, row_n), (1, col_n)):
            for key, total in totals.items():
                cells = {c: v for c, v in matrix.items() if c[axis] == key and c not in hidden}
                residual = total - sum(v["businesses"] for v in cells.values())
                if 0 < residual < k and cells:
                    hidden.add(min(cells, key=lambda c: (cells[c]["businesses"], c)))
                    changed = True
    return hidden


class Econ:
    def __init__(self, db: AsyncSession, source: str, k: int, wilayat: str | None, sector: str | None):
        self.db, self.source, self.k, self.wilayat, self.sector = db, source, k, wilayat, sector

    async def agg(self, group: str, span: tuple[date, date], wilayat: str | None = None, sector: str | None = None,
                  ) -> list[dict]:
        rows = (await self.db.execute(text(
            "SELECT * FROM econ_aggregate(:s, :g, :f, :t, :k, :w, :c)"),
            {"s": self.source, "g": group, "f": span[0], "t": span[1], "k": self.k,
             "w": wilayat if wilayat is not None else self.wilayat, "c": sector if sector is not None else self.sector})
                ).mappings().all()
        return [dict(r) for r in rows]

    async def challenges(self) -> list[dict]:
        rows = (await self.db.execute(text("SELECT * FROM econ_challenges(:s, :k, :w, :c)"), {
            "s": self.source, "k": self.k, "w": self.wilayat, "c": self.sector})).mappings().all()
        return [dict(r) for r in rows]


def _cell(cur: dict | None, prev: dict | None, months: int) -> dict:
    if cur is None:
        return {"suppressed": True}
    rev, exp = cur["revenue_baisa"], cur["expenses_baisa"]
    p_rev = prev["revenue_baisa"] if prev else None
    p_exp = prev["expenses_baisa"] if prev else None
    p_tx = prev["transactions"] if prev else None
    return {"suppressed": False, "businesses": cur["businesses"], "revenue_baisa": round_to(rev, TOTAL_STEP),
            "expenses_baisa": round_to(exp, TOTAL_STEP),
            "avg_monthly_revenue_per_business_baisa": round_to(rev // max(1, cur["businesses"] * months), AVG_STEP),
            "expense_ratio_pct": str((D(exp) * 100 / D(rev)).quantize(D("0.1"), ROUND_HALF_UP)) if rev > 0 else None,
            "revenue_growth_pct": growth(rev, p_rev), "expense_growth_pct": growth(exp, p_exp),
            "transactions_growth_pct": growth(cur["transactions"], p_tx),
            "need_businesses": cur["need_businesses"],
            "financing_need_baisa": round_to(cur["financing_need_baisa"], TOTAL_STEP)}


async def overview(db: AsyncSession, *, source: str, months: int, wilayat: str | None, sector: str | None,
                   today: date | None = None) -> dict:
    """Filters are views into ONE globally protected structure: the suppression decisions (including the
    complementary ones) are computed on the unfiltered region first, so filtering by wilayat or sector can never
    reveal a cell that the unfiltered view hides (no differencing across queries)."""
    k = await setting(db, "econ_min_group")
    g = Econ(db, source, k, None, None)
    e = Econ(db, source, k, wilayat, sector)
    cur, prev = periods(months, today)
    meta = _meta(source, k, cur, prev, months, wilayat, sector)

    async def by(eng: Econ, group: str, span: tuple[date, date]) -> dict:
        rows = await eng.agg(group, span)
        if group == "total":
            return {"_": rows[0]} if rows else {}
        if group == "wilayat_sector":
            return {(r["wilayat"], r["sector"]): r for r in rows}
        return {r[group]: r for r in rows}

    # ---- global structure and its suppression decisions
    gt_c = await by(g, "total", cur)
    if not gt_c:
        return {"meta": meta, "total": {"suppressed": True}, "suppressed_all": True}
    region_n = gt_c["_"]["businesses"]
    w_c, w_p = await by(g, "wilayat", cur), await by(g, "wilayat", prev)
    s_c, s_p = await by(g, "sector", cur), await by(g, "sector", prev)
    m_c, m_p = await by(g, "wilayat_sector", cur), await by(g, "wilayat_sector", prev)
    hide_w, hide_s = protect_1d(region_n, w_c, k), protect_1d(region_n, s_c, k)
    row_n = {w: r["businesses"] for w, r in w_c.items() if w not in hide_w}
    col_n = {x: r["businesses"] for x, r in s_c.items() if x not in hide_s}
    hide_m = protect_2d(m_c, row_n, col_n, k)
    pub_w = {w: r for w, r in w_c.items() if w not in hide_w}
    pub_s = {x: r for x, r in s_c.items() if x not in hide_s}
    pub_m = {c: r for c, r in m_c.items() if c not in hide_m}

    # ---- the filtered total must itself be a published group of the global structure
    if wilayat and sector:
        tot_c, tot_p = pub_m.get((wilayat, sector)), m_p.get((wilayat, sector))
    elif wilayat:
        tot_c, tot_p = pub_w.get(wilayat), w_p.get(wilayat)
    elif sector:
        tot_c, tot_p = pub_s.get(sector), s_p.get(sector)
    else:
        tot_c, tot_p = gt_c["_"], (await by(g, "total", prev)).get("_")
    total = _cell(tot_c, tot_p, months)
    if total["suppressed"]:
        return {"meta": meta, "total": total, "suppressed_all": True}
    total_n = tot_c["businesses"]
    suppressed = 0

    wilayats = []
    for w in REGION_WILAYATS:
        if wilayat and w != wilayat:
            continue
        c, pv = (pub_m.get((w, sector)), m_p.get((w, sector))) if sector else (pub_w.get(w), w_p.get(w))
        cell = _cell(c, pv, months)
        suppressed += cell["suppressed"]
        wilayats.append({"wilayat": w} | cell | (
            {"share_of_businesses_pct": str((D(c["businesses"]) * 100 / total_n).quantize(D("0.1")))} if c else {}))
    sectors = []
    for x in BUSINESS_CATEGORIES:
        if (sector and x != sector) or (x == "other" and x not in s_c):
            continue
        c, pv = (pub_m.get((wilayat, x)), m_p.get((wilayat, x))) if wilayat else (pub_s.get(x), s_p.get(x))
        cell = _cell(c, pv, months)
        suppressed += cell["suppressed"]
        sectors.append({"sector": x} | cell | (
            {"share_of_revenue_pct": str((D(c["revenue_baisa"]) * 100 / D(tot_c["revenue_baisa"])).quantize(D("0.1")))}
            if c and tot_c["revenue_baisa"] > 0 else {}))
    matrix = [{"wilayat": w, "sector": x} | _cell(r, m_p.get((w, x)), months) for (w, x), r in sorted(pub_m.items())
              if (not wilayat or w == wilayat) and (not sector or x == sector)]
    hidden_cells = sum(1 for w in REGION_WILAYATS for x in BUSINESS_CATEGORIES
                       if (not wilayat or w == wilayat) and (not sector or x == sector) and (w, x) not in pub_m)

    monthly = []
    for r in sorted(await e.agg("month", cur), key=lambda r: r["month"]):
        monthly.append({"month": r["month"].isoformat()[:7], "businesses": r["businesses"],
                        "revenue_baisa": round_to(r["revenue_baisa"], TOTAL_STEP),
                        "expenses_baisa": round_to(r["expenses_baisa"], TOTAL_STEP),
                        "expense_ratio_pct": str((D(r["expenses_baisa"]) * 100 / D(r["revenue_baisa"])).quantize(D("0.1")))
                        if r["revenue_baisa"] > 0 else None})
    base_exp = monthly[0]["expenses_baisa"] if monthly and monthly[0]["expenses_baisa"] else None
    for m in monthly:
        m["expense_index"] = str((D(m["expenses_baisa"]) * 100 / D(base_exp)).quantize(D("0.1"))) if base_exp else None

    challenges = sorted(({"challenge": r["challenge"], "businesses": r["businesses"], "base": r["base"],
                          "share_pct": str((D(r["businesses"]) * 100 / D(r["base"])).quantize(D("0.1")))}
                         for r in await e.challenges()), key=lambda r: (-r["businesses"], r["challenge"]))

    regional = _cell(gt_c["_"], (await by(g, "total", prev)).get("_"), months)["revenue_growth_pct"]
    opportunities = []
    for c in matrix:
        gr, tg = c.get("revenue_growth_pct"), c.get("transactions_growth_pct")
        if gr is None or tg is None or regional is None:
            continue
        if D(gr) >= D(regional) + 5 and D(tg) > 0:
            opportunities.append({"wilayat": c["wilayat"], "sector": c["sector"], "businesses": c["businesses"],
                                  "revenue_growth_pct": gr, "transactions_growth_pct": tg, "regional_growth_pct": regional,
                                  "rule": "revenue_growth >= regional + 5pp and transactions growing"})
    opportunities.sort(key=lambda o: -D(o["revenue_growth_pct"]))
    demand = sorted((x for x in sectors if not x["suppressed"]),
                    key=lambda x: -(D(x["transactions_growth_pct"]) if x.get("transactions_growth_pct") else D(-999)))
    return {"meta": meta, "total": total, "suppressed_all": False, "regional_growth_pct": regional,
            "wilayats": wilayats, "sectors": sectors, "matrix": matrix, "monthly": monthly, "challenges": challenges,
            "opportunities": opportunities[:8],
            "demand": [{"sector": x["sector"], "transactions_growth_pct": x.get("transactions_growth_pct"),
                        "revenue_growth_pct": x.get("revenue_growth_pct")} for x in demand],
            "suppression": {"groups_suppressed": suppressed, "matrix_cells_hidden_or_empty": hidden_cells,
                            "complementary": len(hide_w) + len(hide_s) + len(hide_m)}}


def _meta(source: str, k: int, cur: tuple[date, date], prev: tuple[date, date], months: int,
          wilayat: str | None, sector: str | None) -> dict:
    return {"source": source, "synthetic": source == "synthetic", "k": k, "months": months,
            "period": {"from": cur[0].isoformat()[:7], "to": cur[1].isoformat()[:7]},
            "previous_period": {"from": prev[0].isoformat()[:7], "to": prev[1].isoformat()[:7]},
            "filters": {"wilayat": wilayat, "sector": sector},
            "rounding": {"totals_omr": 100, "averages_omr": 10, "percent_decimals": 1},
            "label": {"ar": "مؤشرات اصطناعية للعرض التوضيحي — لا تمثل مشاريع حقيقية" if source == "synthetic"
                      else "بيانات مجمّعة من مشاريع وافقت على التحليل المجمّع (قد تكون تجريبية)",
                      "en": "Synthetic indicators for demonstration — not real businesses" if source == "synthetic"
                      else "Aggregated from businesses that consented to aggregate analytics (may include demo data)"}}


CSV_HEAD = ["level", "wilayat", "sector", "businesses", "revenue_omr", "expenses_omr", "revenue_growth_pct",
            "expense_growth_pct", "transactions_growth_pct", "businesses_with_financing_need", "financing_need_omr"]


def to_csv(o: dict) -> str:
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    m = o["meta"]
    w.writerow([f"# DAFTER AI regional report — source={m['source']} ({m['label']['en']}) — period {m['period']['from']}"
                f"..{m['period']['to']} — k={m['k']} — totals rounded to 100 OMR — suppressed groups left blank"])
    w.writerow(CSV_HEAD)

    def omr(b):  # noqa: ANN001
        return "" if b is None else f"{D(b) / 1000:.0f}"

    def row(level, wl, sc, c):  # noqa: ANN001
        if c.get("suppressed"):
            w.writerow([level, wl, sc, "<k", "", "", "", "", "", "", ""])
            return
        w.writerow([level, wl, sc, c["businesses"], omr(c["revenue_baisa"]), omr(c["expenses_baisa"]),
                    c["revenue_growth_pct"] or "", c["expense_growth_pct"] or "", c["transactions_growth_pct"] or "",
                    c["need_businesses"] or "", omr(c["financing_need_baisa"])])
    row("region", "", "", o["total"])
    for c in o.get("wilayats", []):
        row("wilayat", c["wilayat"], "", c)
    for c in o.get("sectors", []):
        row("sector", "", c["sector"], c)
    for c in o.get("matrix", []):
        row("wilayat_sector", c["wilayat"], c["sector"], c)
    return buf.getvalue()
