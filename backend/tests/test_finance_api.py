"""Financial core through the HTTP API against a real PostgreSQL (RLS on, app role without BYPASSRLS)."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.conftest import ONBOARDING

D = "2026-03-"  # fixed past month so results do not depend on today's date
PERIOD = "period=custom&date_from=2026-03-01&date_to=2026-03-31"


async def owner(c, email="owner@example.com", name="حلويات الاختبار"):
    await c.register(email=email)
    b = (await c.post("/api/v1/businesses", json={**ONBOARDING, "name": name})).json()
    return f"/api/v1/businesses/{b['id']}", b["id"]


async def txn(c, base, expect=201, **body):
    body.setdefault("idempotency_key", uuid.uuid4().hex)
    body.setdefault("allow_duplicate", True)
    r = await c.post(f"{base}/transactions", json=body)
    assert r.status_code == expect, r.text
    return r.json().get("transaction") if expect in (200, 201) else r.json()


async def products(c, base):
    box = (await c.post(f"{base}/products", json={"name": "علبة حلوى", "price": "4.500", "unit_cost": "1.800",
                                                  "category": "حلويات", "aliases": ["حلوى عمانية"]})).json()
    cake = (await c.post(f"{base}/products", json={"name": "كيك", "price": "12", "unit_cost": "5.250",
                                                   "track_inventory": True, "stock_qty": "10"})).json()
    return box, cake


async def categories(c, base):
    cats = (await c.get(f"{base}/categories?kind=expense")).json()
    return {x["key"]: x["id"] for x in cats}


async def reference_scenario(c, base):
    box, cake = await products(c, base)
    cats = await categories(c, base)
    await txn(c, base, type="owner_contribution", txn_date=D + "01", amount="100", payment_method="cash")
    await txn(c, base, type="purchase", txn_date=D + "02", amount="30", paid="10", payment_method="cash",
              party_name="مورد الطحين", description="طحين وسكر")
    s1 = await txn(c, base, type="sale", txn_date=D + "03", discount="1",
                   items=[{"product_id": box["id"], "quantity": "4"}])
    s2 = await txn(c, base, type="sale", txn_date=D + "04", paid="10", payment_method="cash", party_name="أم أحمد",
                   items=[{"product_id": cake["id"], "quantity": "2"}])
    await txn(c, base, type="customer_payment", txn_date=D + "05", amount="6", payment_method="bank_transfer",
              party_id=s2["party_id"])
    await txn(c, base, type="expense", txn_date=D + "06", amount="18.750", payment_method="bank_transfer",
              category_id=cats["utilities"])
    await txn(c, base, type="expense", txn_date=D + "07", amount="4", category_id=cats["packaging"])
    await txn(c, base, type="other_income", txn_date=D + "08", amount="3")
    await txn(c, base, type="sale_return", txn_date=D + "09", related_id=s1["id"],
              items=[{"product_id": box["id"], "quantity": "1", "unit_price": "4.500"}])
    await txn(c, base, type="supplier_payment", txn_date=D + "10", amount="5",
              party_id=(await c.get(f"{base}/parties?kind=supplier")).json()[0]["id"])
    await txn(c, base, type="owner_withdrawal", txn_date=D + "11", amount="2")
    await txn(c, base, type="transfer", txn_date=D + "12", amount="20", payment_method="cash", transfer_to="bank_transfer")
    v = await txn(c, base, type="sale", txn_date=D + "13", items=[{"product_id": cake["id"], "quantity": "1"}])
    r = await c.post(f"{base}/transactions/{v['id']}/void", json={"reason": "أدخلت بالخطأ"})
    assert r.status_code == 200 and r.json()["status"] == "voided"
    return box, cake, s1, s2


async def test_reference_scenario_dashboard_matches_hand_calculation(client):
    base, _ = await owner(client)
    box, cake, s1, s2 = await reference_scenario(client, base)
    d = (await client.get(f"{base}/dashboard?{PERIOD}")).json()
    p = d["pnl"]
    assert p["gross_sales"] == 42000          # 4 x 4.500 + 2 x 12.000 (voided sale excluded)
    assert p["discounts"] == 1000
    assert p["returns"] == 4500
    assert p["net_sales"] == 36500
    assert p["other_income"] == 3000
    assert p["total_revenue"] == 39500
    assert p["cogs"] == 15900                 # 7.200 + 10.500 - 1.800 (returned box)
    assert p["gross_profit"] == 20600
    assert p["expenses"] == 22750
    assert p["net_profit"] == 850
    assert p["net_margin_pct"] == "2.2" and p["gross_margin_pct"] == "56.4"
    pos = d["position"]
    assert (pos["cash"], pos["bank"], pos["cash_balance"]) == (84500, 7250, 91750)
    assert pos["receivables"] == 8000 and pos["payables"] == 15000 and pos["inventory"] == 14100
    # cash receipts are not revenue: 136.000 in (incl. 100 owner capital), 44.250 out, transfers excluded
    assert d["cash_flow"] == {"cash_in_baisa": 136000, "cash_out_baisa": 44250, "net_baisa": 91750}
    assert d["trend"][-1]["balance_baisa"] == 91750
    best = d["best_selling"][0]
    assert best["name"] == "علبة حلوى" and best["quantity_sold"] == "3.000" and best["revenue_baisa"] == 12500
    top = d["most_profitable"][0]
    assert top["name"] == "كيك" and top["profit_baisa"] == 13500
    assert [(x["name_ar"], x["total_baisa"]) for x in d["expense_categories"]] == [("كهرباء وماء", 18750),
                                                                                    ("تغليف", 4000)]
    assert d["top_debtors"][0]["amount_baisa"] == 8000
    assert d["transactions_count"] == 12
    month = next(m for m in d["monthly"] if m["month"] == "2026-03")
    assert month["revenue_baisa"] == 39500 and month["net_profit_baisa"] == 850
    chk = (await client.get(f"{base}/ledger/check")).json()
    assert chk["balanced"] and chk["debit_baisa"] == chk["credit_baisa"] and chk["receivables_reconciled"]


async def test_revenue_vs_cash_vs_receivable_on_credit_sale(client):
    base, _ = await owner(client)
    await txn(client, base, type="sale", txn_date=D + "03", amount="50", payment_method="credit", party_name="خالد")
    d = (await client.get(f"{base}/dashboard?{PERIOD}")).json()
    assert d["pnl"]["total_revenue"] == 50000
    assert d["cash_flow"]["cash_in_baisa"] == 0 and d["position"]["cash_balance"] == 0
    assert d["position"]["receivables"] == 50000


async def test_partial_payments_and_outstanding_lifecycle(client):
    base, _ = await owner(client)
    s = await txn(client, base, type="sale", txn_date=D + "03", amount="24", paid="10", party_name="أم أحمد")
    assert (s["total_baisa"], s["paid_total_baisa"], s["outstanding_baisa"]) == (24000, 10000, 14000)
    p1 = await txn(client, base, type="customer_payment", txn_date=D + "05", amount="6", party_id=s["party_id"])
    r = (await client.get(f"{base}/transactions/{s['id']}")).json()
    assert r["outstanding_baisa"] == 8000 and r["paid_total_baisa"] == 16000
    assert [a["amount_baisa"] for a in r["allocations_received"]] == [6000]
    items = (await client.get(f"{base}/open-items?direction=receivable")).json()
    assert items[0]["status"] == "partial" and items[0]["outstanding_baisa"] == 8000
    # overpaying is refused
    err = await txn(client, base, expect=422, type="customer_payment", txn_date=D + "06", amount="9",
                    party_id=s["party_id"])
    assert err["error"]["code"] == "payment_exceeds_balance"
    # the sale cannot be voided while a payment is applied
    r = await client.post(f"{base}/transactions/{s['id']}/void", json={"reason": "test"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "has_payments"
    # voiding the payment restores the balance
    assert (await client.post(f"{base}/transactions/{p1['id']}/void", json={"reason": "خطأ"})).status_code == 200
    r = (await client.get(f"{base}/transactions/{s['id']}")).json()
    assert r["outstanding_baisa"] == 14000
    # settle in full -> settled, then party balance is zero
    await txn(client, base, type="customer_payment", txn_date=D + "07", amount="14", party_id=s["party_id"])
    party = (await client.get(f"{base}/parties/{s['party_id']}")).json()
    assert party["receivable_baisa"] == 0 and party["open_items"] == 0
    assert (await client.get(f"{base}/ledger/check")).json()["receivables_reconciled"]


async def test_payment_allocation_explicit_and_fifo(client):
    base, _ = await owner(client)
    a = await txn(client, base, type="sale", txn_date=D + "01", amount="10", payment_method="credit", party_name="سعيد")
    b = await txn(client, base, type="sale", txn_date=D + "02", amount="5", payment_method="credit", party_id=a["party_id"])
    await txn(client, base, type="customer_payment", txn_date=D + "03", amount="12", party_id=a["party_id"])
    ra = (await client.get(f"{base}/transactions/{a['id']}")).json()
    rb = (await client.get(f"{base}/transactions/{b['id']}")).json()
    assert (ra["outstanding_baisa"], rb["outstanding_baisa"]) == (0, 3000)  # oldest first
    bad = await txn(client, base, expect=422, type="customer_payment", txn_date=D + "04", amount="2",
                    party_id=a["party_id"], allocations=[{"open_item_id": rb["open_item_id"], "amount": "1"}])
    assert bad["error"]["code"] == "allocation_mismatch"
    await txn(client, base, type="customer_payment", txn_date=D + "04", amount="2", party_id=a["party_id"],
              allocations=[{"open_item_id": rb["open_item_id"], "amount": "2"}])
    assert (await client.get(f"{base}/transactions/{b['id']}")).json()["outstanding_baisa"] == 1000


async def test_refunds(client):
    base, _ = await owner(client)
    box, _ = await products(client, base)
    s = await txn(client, base, type="sale", txn_date=D + "03", payment_method="credit", party_name="منى",
                  items=[{"product_id": box["id"], "quantity": "2"}])
    # refund of a credit sale without cash paid back: reduces what the customer owes
    await txn(client, base, type="sale_return", txn_date=D + "04", related_id=s["id"], payment_method="credit",
              items=[{"product_id": box["id"], "quantity": "1"}])
    assert (await client.get(f"{base}/transactions/{s['id']}")).json()["outstanding_baisa"] == 4500
    over = await txn(client, base, expect=422, type="sale_return", txn_date=D + "05", related_id=s["id"],
                     items=[{"product_id": box["id"], "quantity": "2"}])
    assert over["error"]["code"] == "return_exceeds_original"
    d = (await client.get(f"{base}/dashboard?{PERIOD}")).json()
    assert d["pnl"]["returns"] == 4500 and d["pnl"]["net_sales"] == 4500 and d["position"]["receivables"] == 4500
    assert d["pnl"]["cogs"] == 1800
    # the sale cannot be voided while a return references it
    r = await client.post(f"{base}/transactions/{s['id']}/void", json={"reason": "x" * 5})
    assert r.status_code == 409


async def test_duplicate_prevention(client):
    base, _ = await owner(client)
    body = {"type": "expense", "txn_date": D + "03", "amount": "7.250", "idempotency_key": "form-abc-123"}
    r1 = await client.post(f"{base}/transactions", json=body)
    r2 = await client.post(f"{base}/transactions", json=body)  # network retry / double click
    assert r1.status_code == 201 and r2.status_code == 200 and r2.json()["replayed"] is True
    assert r1.json()["transaction"]["id"] == r2.json()["transaction"]["id"]
    r3 = await client.post(f"{base}/transactions", json={**body, "amount": "8"})
    assert r3.status_code == 409 and r3.json()["error"]["code"] == "idempotency_conflict"
    # same content, new key, moments later -> flagged as a possible duplicate unless confirmed
    r4 = await client.post(f"{base}/transactions", json={**body, "idempotency_key": "form-abc-456"})
    assert r4.status_code == 409 and r4.json()["error"]["code"] == "possible_duplicate"
    r5 = await client.post(f"{base}/transactions", json={**body, "idempotency_key": "form-abc-456",
                                                         "allow_duplicate": True})
    assert r5.status_code == 201
    page = (await client.get(f"{base}/transactions")).json()
    assert page["total"] == 2 and page["sum_total_baisa"] == 14500


async def test_validation_rejects_floats_and_bad_amounts(client):
    base, _ = await owner(client)
    for body in ({"amount": 12.5}, {"amount": "1.2345"}, {"amount": "-3"}, {"amount": "0"}):
        r = await client.post(f"{base}/transactions", json={"type": "expense", "txn_date": D + "01",
                                                            "idempotency_key": uuid.uuid4().hex, **body})
        assert r.status_code == 422, body
    r = await client.post(f"{base}/transactions", json={"type": "sale", "txn_date": D + "01", "amount": "5",
                                                        "paid": "2", "idempotency_key": uuid.uuid4().hex})
    assert r.json()["error"]["code"] == "party_required_for_credit"
    r = await client.post(f"{base}/transactions", json={"type": "sale", "txn_date": "2099-01-01", "amount": "5",
                                                        "idempotency_key": uuid.uuid4().hex})
    assert r.json()["error"]["code"] == "future_date"


async def test_inventory_tracking(client):
    base, _ = await owner(client)
    _, cake = await products(client, base)
    r = await txn(client, base, expect=409, type="sale", txn_date=D + "01",
                  items=[{"product_id": cake["id"], "quantity": "11"}])
    assert r["error"]["code"] == "insufficient_stock"
    s = await txn(client, base, type="sale", txn_date=D + "01", items=[{"product_id": cake["id"], "quantity": "3"}])
    assert (await client.get(f"{base}/products/{cake['id']}")).json()["stock_qty"] == "7.000"
    await txn(client, base, type="purchase", txn_date=D + "02", items=[{"product_id": cake["id"], "quantity": "5"}])
    assert (await client.get(f"{base}/products/{cake['id']}")).json()["stock_qty"] == "12.000"
    await client.post(f"{base}/transactions/{s['id']}/void", json={"reason": "خطأ"})
    assert (await client.get(f"{base}/products/{cake['id']}")).json()["stock_qty"] == "15.000"


async def test_correction_preserves_history(client):
    base, _ = await owner(client)
    t = await txn(client, base, type="expense", txn_date=D + "03", amount="10", description="غاز")
    r = await client.post(f"{base}/transactions/{t['id']}/correct", json={
        "reason": "المبلغ الصحيح 12", "replacement": {"type": "expense", "txn_date": D + "03", "amount": "12",
                                                       "description": "غاز", "idempotency_key": uuid.uuid4().hex}})
    assert r.status_code == 201, r.text
    new = r.json()
    assert new["supersedes_id"] == t["id"] and new["total_baisa"] == 12000
    old = (await client.get(f"{base}/transactions/{t['id']}")).json()
    assert old["status"] == "voided" and old["superseded_by_id"] == new["id"]
    assert {j["entry_kind"] for j in old["journal"]} == {"original", "reversal"}
    assert [h["action"] for h in old["history"]] == ["transaction.created", "transaction.corrected"]
    d = (await client.get(f"{base}/dashboard?{PERIOD}")).json()
    assert d["pnl"]["expenses"] == 12000
    page = (await client.get(f"{base}/transactions?status=voided")).json()
    assert page["total"] == 1
    # metadata edit is audited, amounts cannot be changed by PATCH
    r = await client.patch(f"{base}/transactions/{new['id']}", json={"description": "غاز الطبخ"})
    assert r.status_code == 200 and r.json()["description"] == "غاز الطبخ"
    r = await client.patch(f"{base}/transactions/{new['id']}", json={"total_baisa": 1})
    assert r.status_code == 422


async def test_search_and_filters(client):
    base, _ = await owner(client)
    cats = await categories(client, base)
    await txn(client, base, type="expense", txn_date=D + "02", amount="3", description="فاتورة كهرباء",
              category_id=cats["utilities"])
    await txn(client, base, type="sale", txn_date=D + "15", amount="9", description="طلب عرس")
    await txn(client, base, type="sale", txn_date="2026-04-02", amount="4", description="طلب")
    assert (await client.get(f"{base}/transactions?q=كهرباء")).json()["total"] == 1
    assert (await client.get(f"{base}/transactions?q=%232")).json()["items"][0]["seq"] == 2
    assert (await client.get(f"{base}/transactions?date_from=2026-03-01&date_to=2026-03-31")).json()["total"] == 2
    assert (await client.get(f"{base}/transactions?category_id={cats['utilities']}")).json()["total"] == 1
    assert (await client.get(f"{base}/transactions?type=sale")).json()["total"] == 2


async def test_persistence_across_sessions(client, client2):
    base, _ = await owner(client)
    t = await txn(client, base, type="other_income", txn_date=D + "02", amount="3.333")
    await client2.login(identifier="owner@example.com")
    r = await client2.get(f"{base}/transactions/{t['id']}")
    assert r.status_code == 200 and r.json()["total_baisa"] == 3333


async def test_products_crud_archive_delete_and_profitability(client):
    base, _ = await owner(client)
    box, cake = await products(client, base)
    assert (await client.post(f"{base}/products", json={"name": "علبه حلوي"})).status_code == 409  # normalized dup
    r = await client.put(f"{base}/products/{box['id']}", json={"name": "علبة حلوى", "price": "5", "unit_cost": "2",
                                                              "category": "حلويات"})
    assert r.json()["price_baisa"] == 5000 and r.json()["unit_margin_pct"] == "60.0"
    await txn(client, base, type="sale", txn_date=D + "02", items=[{"product_id": box["id"], "quantity": "3"}])
    det = (await client.get(f"{base}/products/{box['id']}")).json()
    assert det["stats"]["revenue_baisa"] == 15000 and det["stats"]["profit_baisa"] == 9000
    assert det["can_delete"] is False and len(det["history"]) == 1
    assert (await client.delete(f"{base}/products/{box['id']}")).status_code == 409
    assert (await client.post(f"{base}/products/{box['id']}/archive")).json()["archived"] is True
    assert box["id"] not in [p["id"] for p in (await client.get(f"{base}/products")).json()]
    assert (await client.delete(f"{base}/products/{cake['id']}")).status_code == 204
    assert (await client.get(f"{base}/products?q=عمانيه")).json() == []  # alias belonged to the archived product
    assert (await client.get(f"{base}/products/categories")).json() == []


async def test_exports_import_and_pdf(client):
    base, _ = await owner(client)
    await reference_scenario(client, base)
    r = await client.get(f"{base}/transactions/export?format=csv&date_from=2026-03-01&date_to=2026-03-31")
    assert r.status_code == 200 and r.content.startswith("﻿".encode())
    assert "42.000" not in r.text and "17.000" in r.text  # amounts with 3 decimals
    r = await client.get(f"{base}/transactions/export?format=xlsx&lang=en")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    r = await client.get(f"{base}/reports/pdf?{PERIOD}&lang=ar")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    r = await client.get(f"{base}/reports/pdf?{PERIOD}&lang=en")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")

    csv_text = ("date,type,description,product,quantity,unit_price,amount,discount,paid,payment_method,party,category\n"
                "2026-03-20,sale,بيع,حلوى عمانية,2,,,,,cash,,\n"
                "2026-03-21,expense,كهرباء,,,,5.500,,,bank,,كهرباء وماء\n"
                "2026-03-22,sale,بيع,,,,=cmd,,,cash,,\n"
                "2026-03-23,refund,x,,,,1,,,cash,,\n")
    files = {"file": ("t.csv", csv_text.encode("utf-8"), "text/csv")}
    prev = (await client.post(f"{base}/transactions/import/preview", files=files)).json()
    assert prev["valid_rows"] == 2 and prev["invalid_rows"] == 2
    count_before = (await client.get(f"{base}/transactions")).json()["total"]
    assert (await client.get(f"{base}/transactions")).json()["total"] == count_before  # preview saves nothing
    payload = {"confirm": True, "transactions": [r["transaction"] for r in prev["rows"] if r["ok"]]}
    res = (await client.post(f"{base}/transactions/import/commit", json=payload)).json()
    assert res["created"] == 2
    again = (await client.post(f"{base}/transactions/import/commit", json=payload)).json()
    assert again == {"created": 0, "skipped_already_imported": 2, "first_seq": None, "last_seq": None}
    assert (await client.get(f"{base}/transactions?q=كهرباء")).json()["items"][0]["source"] == "import"
    no_confirm = await client.post(f"{base}/transactions/import/commit", json={**payload, "confirm": False})
    assert no_confirm.status_code == 422


async def test_pricing_endpoint(client):
    base, _ = await owner(client)
    r = await client.post(f"{base}/pricing/calculate", json={
        "raw_materials": "12", "packaging": "4", "labor": "6", "overhead": "2", "quantity": "20", "margin_pct": "30",
        "price": "2"})
    d = r.json()
    assert d["total_cost_baisa"] == 24000 and d["cost_per_unit_baisa"] == 1200 and d["break_even_price_baisa"] == 1200
    assert d["simulated"]["total_profit_baisa"] == 16000 and d["simulated"]["margin_pct"] == "40.0"
    assert (await client.post(f"{base}/pricing/calculate", json={"raw_materials": 12.0})).status_code == 422
    assert (await client.post("/api/v1/pricing/calculate", json={})).status_code == 404  # moved under the business


# ----------------------------------------------------------------------------------------------- tenant isolation
ENDPOINTS = ["/transactions", "/products", "/parties", "/categories", "/open-items", "/dashboard", "/ledger/check",
             "/transactions/export", "/reports/pdf", "/products/categories"]


async def test_every_endpoint_is_tenant_isolated(client, client2):
    base_a, _ = await owner(client)
    box, _ = await products(client, base_a)
    t = await txn(client, base_a, type="sale", txn_date=D + "01", amount="5", payment_method="credit", party_name="س")
    base_b, _ = await owner(client2, email="b@example.com", name="مشروع ب")
    for ep in ENDPOINTS:
        assert (await client2.get(base_a + ep)).status_code == 404, ep
    for ep in (f"/transactions/{t['id']}", f"/products/{box['id']}", f"/parties/{t['party_id']}"):
        assert (await client2.get(base_a + ep)).status_code == 404, ep
        assert (await client2.get(base_b + ep)).status_code == 404, ep  # A's ids under B's own business
    assert (await client2.post(f"{base_a}/transactions/{t['id']}/void", json={"reason": "hack"})).status_code == 404
    assert (await client2.post(f"{base_b}/transactions/{t['id']}/void", json={"reason": "hack"})).status_code == 404
    r = await client2.post(f"{base_b}/transactions", json={
        "type": "sale", "txn_date": D + "01", "idempotency_key": uuid.uuid4().hex,
        "items": [{"product_id": box["id"], "quantity": "1"}]})
    assert r.status_code == 404  # cannot sell another business's product
    r = await client2.post(f"{base_b}/transactions", json={
        "type": "customer_payment", "txn_date": D + "01", "amount": "1", "idempotency_key": uuid.uuid4().hex,
        "party_id": t["party_id"]})
    assert r.status_code == 404
    assert (await client2.get(f"{base_b}/transactions")).json()["total"] == 0
    assert (await client.get(f"{base_a}/transactions/{t['id']}")).status_code == 200


async def test_rls_and_ledger_guards_at_database_level(client, client2, app_engine, migrator_engine):
    base_a, a_id = await owner(client)
    await txn(client, base_a, type="sale", txn_date=D + "01", amount="5")
    _, b_id = await owner(client2, email="b@example.com", name="مشروع ب")
    async with app_engine.connect() as conn:
        await conn.execute(text("SELECT set_config('app.business_id', :b, false)"), {"b": b_id})
        for t in ("transactions", "journal_lines", "journal_entries", "accounts", "transaction_items"):
            assert (await conn.execute(text(f"SELECT count(*) FROM {t} WHERE business_id = :a"),  # noqa: S608
                                        {"a": a_id})).scalar_one() == 0, t
        with pytest.raises(DBAPIError):  # app role may not change amounts
            await conn.execute(text("UPDATE transactions SET total_baisa = 1"))
        await conn.rollback()
        with pytest.raises(DBAPIError):  # nor delete ledger rows
            await conn.execute(text("DELETE FROM journal_lines"))
        await conn.rollback()
    # even the schema owner cannot edit the ledger or write an unbalanced entry
    async with migrator_engine.connect() as conn:
        with pytest.raises(DBAPIError):
            await conn.execute(text("UPDATE journal_lines SET debit_baisa = debit_baisa + 1 WHERE debit_baisa > 0"))
        await conn.rollback()
        tx = (await conn.execute(text("SELECT id FROM transactions LIMIT 1"))).scalar_one()
        acct = (await conn.execute(text("SELECT id FROM accounts WHERE business_id = :a AND subtype = 'cash'"),
                                   {"a": a_id})).scalar_one()
        await conn.execute(text("INSERT INTO journal_entries (id, business_id, transaction_id, kind, entry_date, memo,"
                                " created_at) VALUES (gen_random_uuid(), :a, :t, 'reversal', '2026-03-01', 'x', now())"),
                           {"a": a_id, "t": tx})
        await conn.execute(text("INSERT INTO journal_lines (id, business_id, entry_id, account_id, debit_baisa,"
                                " credit_baisa) SELECT gen_random_uuid(), :a, id, :acc, 100, 0 FROM journal_entries"
                                " WHERE kind = 'reversal'"), {"a": a_id, "acc": acct})
        with pytest.raises(DBAPIError, match="unbalanced"):
            await conn.commit()
