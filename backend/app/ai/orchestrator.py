# ruff: noqa: E501  (bilingual reply templates)
"""Agent orchestrator.

One user message -> at most a few registered tool calls -> one assistant reply with structured cards.

    understand  : LLM (if configured, with guardrails) or the deterministic Omani-Arabic rules engine
    records     : run the read tool(s) for the intent, or build a validated transaction proposal
    compute     : figures come from the ledger/reporting code (never from a model)
    risks       : quick risk checks for analysis questions; duplicate/consistency checks for proposals
    recommend   : reply text from templates filled with computed numbers

Each stage is reported as a step event (the UI's activity panel). Only the final text and cards are stored;
no hidden model reasoning is requested or kept. Proposals become transactions only via confirm_action().
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.ai import providers, tools
from app.ai.llm_extract import GuardrailError, llm_understand
from app.ai.nlu.normalize import normalize
from app.ai.nlu.numbers import parse_amount
from app.ai.nlu.parser import TXN_INTENTS, Extraction, parse
from app.audit.service import audit
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import log
from app.core.money import format_omr
from app.core.text import clean_text
from app.finance import transactions as svc
from app.finance.deps import Ctx
from app.finance.schemas import TxnIn
from app.models import AIConversation, AIMessage, AIPendingAction
from app.platform.config import flag
from app.platform.plans import has_feature

D = Decimal
STEPS = ("understand", "records", "compute", "risks", "recommend")
MAX_INPUT = 1000
INJECTION = re.compile(r"(ignore (all|previous)|system prompt|تجاهل (كل )?التعليمات|انسَ? التعليمات|"
                       r"\bDROP\s+TABLE\b|\bDELETE\s+FROM\b|;\s*--|rm\s+-rf)", re.I)
CANCEL_WORDS = {"الغ", "الغي", "الغاء", "خلاص", "لا خلاص", "كنسل", "cancel", "بلاش", "انسي", "انسى"}


def money(b: int) -> str:
    return f"{format_omr(int(b))} ر.ع"


def money_en(b: int) -> str:
    return f"OMR {format_omr(int(b))}"


def payload_hash(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _step(key: str, status: str = "done", **extra) -> dict:
    return {"type": "step", "key": key, "status": status, **extra}


class Reply:
    def __init__(self, lang: str) -> None:
        self.lang, self.parts, self.cards, self.intent = lang, [], [], None

    def say(self, ar: str, en: str) -> None:
        self.parts.append(ar if self.lang == "ar" else en)

    @property
    def text(self) -> str:
        return "\n".join(p for p in self.parts if p)


# ============================================================================================ understanding
async def understand(text: str, history: list[dict], allow_llm: bool = True) -> tuple[Extraction, dict]:
    """Returns (extraction, engine info). Engine info is shown to the user (mode badge). `allow_llm` is the
    administrator's `ai_llm` feature flag: when off, the deterministic rules engine is used."""
    provider = providers.active_provider() if allow_llm else None
    info = {"mode": "rules", "provider": None, "model": None, "notice": None, "latency_ms": None}
    if provider is not None:
        try:
            ex, res = await llm_understand(provider, text, history)
            info.update(mode="llm", provider=res.provider, model=res.model, latency_ms=res.latency_ms)
            return ex, info
        except providers.ProviderError as e:
            log.warning("llm_fallback", provider=provider.name, code=e.code)
            info["notice"] = "llm_unavailable"
        except GuardrailError as e:
            log.warning("llm_guardrail", provider=provider.name, reason=str(e)[:120])
            info["notice"] = "llm_rejected"
        info["provider"] = provider.name
    return parse(text), info


def draft_from(ex: Extraction, text: str) -> dict:
    s = lambda v: None if v is None else str(v)  # noqa: E731
    return {"type": ex.type, "product": ex.product, "quantity": s(ex.quantity), "unit_price": s(ex.unit_price),
            "total": s(ex.total), "discount": s(ex.discount), "paid": s(ex.paid),
            "payment_method": ex.payment_method, "party": ex.party, "category": ex.category,
            "date_ref": ex.date_ref, "description": clean_text(text, 500), "assumptions": list(ex.assumptions)}


def _norm_words(text: str) -> set[str]:
    return set(normalize(text).split())


def merge_answer(state: dict, text: str) -> dict | None:
    """Apply a clarification answer to the stored draft. Returns the new draft, or None if not understood."""
    draft, ask = dict(state["draft"]), state["ask"]
    words = _norm_words(text)
    if ask == "party":
        name = clean_text(text, 120).strip(" .،؟?!")
        for pre in ("اسمه ", "اسمها ", "الاسم ", "العميل ", "العميله ", "الزبون ", "الزبونه ", "هو ", "هي ",
                    "المورد "):
            if name.startswith(pre):
                name = name[len(pre):]
        if not name or len(name.split()) > 4 or any(ch.isdigit() for ch in name) or any(c in name for c in "<>{}"):
            return None
        draft["party"] = name
        return draft
    if ask == "paid":
        if words & {"ما", "ولا", "صفر", "شي"} and not (words & {"كامل", "كله", "كاملا"}):
            draft["paid"] = "0"
            draft["payment_method"] = "credit"
            return draft
        if words & {"كامل", "كله", "كاملا", "بالكامل", "الكل"}:
            draft["paid"] = draft.get("total")
            return draft
    value = parse_amount(text)
    if value is None:
        return None
    if ask == "paid":
        draft["paid"] = str(value)
    elif ask == "unit_price":
        draft["unit_price"] = str(value)
    elif ask == "amount":
        draft["total"] = str(value)
        if draft.get("quantity") and draft.get("unit_price") is None and draft["type"] in ("sale", "purchase"):
            draft["unit_price"] = None
    elif ask == "price_scope":
        per_unit = bool(words & {"الوحده", "العلبه", "للعلبه", "للحبه", "الحبه", "كل", "الواحده", "للوحده",
                                 "للواحده", "حبه", "علبه", "وحده"})
        whole = bool(words & {"المجموع", "الكل", "كلها", "كلهم", "اجمالي", "الاجمالي", "كامل", "الكامل"})
        if per_unit == whole:
            return None
        if per_unit:
            draft["unit_price"], draft["total"] = str(value), None
        else:
            draft["total"], draft["unit_price"] = str(value), None
    return draft


def scope_answer(state: dict, text: str) -> dict | None:
    """'للعلبة' / 'المجموع' without repeating the number."""
    words = _norm_words(text)
    value = state.get("value")
    draft = dict(state["draft"])
    per_unit = bool(words & {"الوحده", "العلبه", "للعلبه", "للحبه", "الحبه", "كل", "الواحده", "للوحده",
                             "للواحده", "حبه", "علبه", "وحده", "واحده"})
    whole = bool(words & {"المجموع", "الكل", "كلها", "كلهم", "اجمالي", "الاجمالي", "كامل", "الكامل"})
    if value is None or per_unit == whole:
        return None
    if per_unit:
        draft["unit_price"], draft["total"] = value, None
    else:
        draft["total"], draft["unit_price"] = value, None
    draft["paid"] = None if draft.get("payment_method") != "credit" else "0"
    return draft


# ============================================================================================ main entry
async def handle_message(ctx: Ctx, conv: AIConversation, text: str, *, channel: str = "text",
                         lang: str = "ar") -> AsyncIterator[dict]:
    t0 = time.monotonic()
    text = clean_text(text or "", MAX_INPUT)
    db = ctx.db
    user_msg = AIMessage(business_id=ctx.business_id, conversation_id=conv.id, role="user", channel=channel,
                         content=text)
    db.add(user_msg)
    if not conv.title:
        conv.title = text[:60]
    await db.flush()
    yield _step("understand", "running")

    history = [{"role": m.role, "content": m.content} for m in reversed((await db.execute(
        select(AIMessage).where(AIMessage.conversation_id == conv.id, AIMessage.id != user_msg.id)
        .order_by(AIMessage.created_at.desc()).limit(10))).scalars().all())]

    r = Reply(lang)
    info = {"mode": "rules", "provider": None, "model": None, "notice": None, "latency_ms": None}
    state = (conv.context or {}).get("clarify")
    draft: dict | None = None
    ex: Extraction | None = None

    if INJECTION.search(text):
        log.warning("ai_injection_pattern", business_id=str(ctx.business_id))

    # ---- 1) clarification answer or a new request?
    if state:
        fresh = parse(text)
        is_new = fresh.intent not in ("unknown", "greeting") and (
            fresh.intent not in TXN_INTENTS or fresh.total is not None)
        if _norm_words(text) & CANCEL_WORDS and not is_new:
            conv.context = {}
            r.intent = "cancel"
            r.say("تمام، ألغيت المسودة. ما تم حفظ أي شيء.", "OK, draft discarded. Nothing was saved.")
            yield _step("understand")
            async for ev in _finish(ctx, conv, r, info, t0, channel):
                yield ev
            return
        if not is_new:
            draft = scope_answer(state, text) if state["ask"] == "price_scope" and parse_amount(text) is None \
                else merge_answer(state, text)
            if draft is None:
                r.intent = "clarify"
                r.say("ما فهمت الإجابة. " + _question_ar(state["ask"], state), "I didn't get that. "
                      + _question_en(state["ask"], state))
                r.cards.append({"kind": "clarify", "ask": state["ask"]})
                yield _step("understand")
                async for ev in _finish(ctx, conv, r, info, t0, channel):
                    yield ev
                return
            r.intent = "record_" + draft["type"]
        conv.context = {}

    if draft is None:
        ex, info = await understand(text, history, allow_llm=await flag(db, "ai_llm"))
        r.intent = ex.intent
    yield _step("understand", intent=r.intent, mode=info["mode"])

    # ---- 2) transactions -> proposal
    if draft is not None or (ex is not None and ex.intent in TXN_INTENTS):
        if draft is None:
            assert ex is not None
            draft = draft_from(ex, text)
            ask = _first_question(ex)
            if ask and ask[0] == "amount" and ex.type in ("sale", "purchase", "sale_return") and ex.product:
                p = await tools.match_product(ctx, ex.product)
                if p is not None and (p["price_baisa"] if ex.type != "purchase" else p["unit_cost_baisa"]) > 0:
                    draft["paid"] = None
                    draft["assumptions"].append("catalog_price")
                    ask = None
            if ask:
                conv.context = {"clarify": {"draft": draft, "ask": ask[0], "value": ask[1]}}
                r.say(_question_ar(ask[0], {"value": ask[1], "draft": draft}),
                      _question_en(ask[0], {"value": ask[1], "draft": draft}))
                r.cards.append({"kind": "clarify", "ask": ask[0], "draft": _draft_view(draft)})
                for k in STEPS[1:]:
                    yield _step(k, "skipped")
                async for ev in _finish(ctx, conv, r, info, t0, channel):
                    yield ev
                return
            if ex.amount_ref == "all_outstanding" and ex.total is None:
                party = await tools.match_party(ctx, ex.party)
                if party is not None:
                    owed = sum(o.outstanding_baisa for o in await tools.catalog.open_items(
                        ctx, "receivable" if ex.type == "customer_payment" else "payable", party.id))
                    if owed > 0:
                        draft["total"] = format_omr(owed)
                        draft["assumptions"].append("all_outstanding")
        else:
            missing = _draft_missing(draft)
            if missing:
                conv.context = {"clarify": {"draft": draft, "ask": missing, "value": None}}
                r.say(_question_ar(missing, {"draft": draft}), _question_en(missing, {"draft": draft}))
                r.cards.append({"kind": "clarify", "ask": missing, "draft": _draft_view(draft)})
                async for ev in _finish(ctx, conv, r, info, t0, channel):
                    yield ev
                return
        yield _step("records", "running")
        tool = {"sale": "record_sale", "expense": "record_expense", "purchase": "record_purchase",
                "customer_payment": "record_payment", "supplier_payment": "record_payment"}.get(
            draft["type"], "record_other")
        try:
            res = await tools.run_tool(ctx, tool, draft, message_id=user_msg.id)
        except tools.ProposalError as e:
            yield _step("records", "done")
            if e.ask:
                conv.context = {"clarify": {"draft": draft, "ask": e.ask, "value": None}}
                r.cards.append({"kind": "clarify", "ask": e.ask, "draft": _draft_view(draft)})
            r.say(e.message_ar, e.message_en)
            async for ev in _finish(ctx, conv, r, info, t0, channel):
                yield ev
            return
        except tools.ToolDenied as e:
            yield _step("records", "error")
            r.say("ليست لديك صلاحية لهذا الإجراء." if e.code == "role_not_allowed" else "تعذر فهم بيانات المعاملة.",
                  "You are not allowed to do this." if e.code == "role_not_allowed" else "Invalid transaction data.")
            async for ev in _finish(ctx, conv, r, info, t0, channel):
                yield ev
            return
        yield _step("records")
        yield _step("compute")
        pv = res["preview"]
        warnings = list(pv.get("notes", []))
        if ex is not None:
            warnings += [a for a in ex.ambiguities if a == "total_mismatch"]
        yield _step("risks", warnings=warnings)
        r.say(*_preview_text(pv))
        if "possible_duplicate" in warnings:
            r.say("تنبيه: سجلت معاملة مشابهة قبل دقائق، تأكد أنها ليست مكررة.",
                  "Note: a similar transaction was recorded minutes ago; make sure this is not a duplicate.")
        r.say("راجع البطاقة ثم اضغط «تأكيد وحفظ». لن يُحفظ شيء قبل تأكيدك.",
              "Review the card, then press “Confirm & save”. Nothing is saved before you confirm.")
        pv["draft"] = _draft_view(draft)
        card = {"kind": "txn_preview", "status": "pending", "preview": pv, "warnings": warnings,
                "engine": info["mode"]}
        r.cards.append(card)
        async for ev in _finish(ctx, conv, r, info, t0, channel, proposal=res["payload"], card=card):
            yield ev
        return

    # ---- 3) questions / analysis
    assert ex is not None
    yield _step("records", "running")
    plan = _query_plan(ex)
    if plan is None:
        yield _step("records", "skipped")
        _help(r, ex.intent)
        async for ev in _finish(ctx, conv, r, info, t0, channel):
            yield ev
        return
    tool, args = plan
    if tool in PRO_TOOLS and not await has_feature(ctx, "ai_advanced"):
        yield _step("records", "skipped")
        r.say("هذا التحليل المتقدم متاح في الخطة الاحترافية. يمكنك تسجيل المعاملات والسؤال عن المبيعات والمصاريف "
              "والأرباح مجاناً.", "This advanced analysis is part of the Professional plan. Recording transactions and "
              "asking about sales, expenses and profit stay free.")
        r.cards.append({"kind": "upgrade", "feature": "ai_advanced", "link": "/app/subscription"})
        async for ev in _finish(ctx, conv, r, info, t0, channel):
            yield ev
        return
    try:
        card = await tools.run_tool(ctx, tool, args, message_id=user_msg.id)
    except tools.ToolDenied as e:
        yield _step("records", "error")
        r.say("هذه المعلومة متاحة لمالك المشروع فقط." if e.code == "role_not_allowed" else "تعذر تنفيذ الطلب.",
              "Only the business owner can see this." if e.code == "role_not_allowed" else "Could not run that.")
        async for ev in _finish(ctx, conv, r, info, t0, channel):
            yield ev
        return
    yield _step("records")
    yield _step("compute")
    if ex.party and card.get("list") in ("receivables", "payables"):
        card = _filter_party(card, ex.party)
    r.cards.append(card)
    # quick risk scan for overview questions
    hint = None
    if tool in ("get_financial_summary", "calculate_profit", "get_expenses"):
        risks = await tools.run_tool(ctx, "detect_risks", {"period": args.get("period")}, message_id=user_msg.id)
        if risks["items"]:
            hint = risks["items"][0]
        yield _step("risks", found=len(risks["items"]))
    elif tool in ("detect_risks", "find_opportunities", "financing_readiness", "forecast_cash_flow", "liquidity_check",
                  "business_status", "explain_profit_change", "expense_reduction", "price_review"):
        yield _step("risks", found=_found(card))  # the tool itself is the risk/opportunity scan
    else:
        yield _step("risks", "skipped")
    _describe(r, card, ex)
    if hint:
        r.say(*_risk_text(hint))
    async for ev in _finish(ctx, conv, r, info, t0, channel):
        yield ev


async def _finish(ctx: Ctx, conv: AIConversation, r: Reply, info: dict, t0: float, channel: str, *,
                  proposal: dict | None = None, card: dict | None = None) -> AsyncIterator[dict]:
    db = ctx.db
    if info.get("notice"):
        r.cards.insert(0, {"kind": "notice", "code": info["notice"]})
    action = None
    if proposal is not None and card is not None:
        action = AIPendingAction(
            id=uuid.uuid4(), business_id=ctx.business_id, user_id=ctx.user.id, conversation_id=conv.id,
            channel=channel, payload=proposal, preview=card["preview"], payload_hash=payload_hash(proposal),
            status="pending", expires_at=datetime.now(UTC) + timedelta(minutes=get_settings().ai_action_ttl_minutes))
        card["action_id"] = str(action.id)
        card["expires_at"] = action.expires_at.isoformat()
    msg = AIMessage(id=uuid.uuid4(), business_id=ctx.business_id, conversation_id=conv.id, role="assistant",
                    channel="text", content=r.text, cards=r.cards, intent=r.intent, mode=info["mode"],
                    provider=info["provider"], model=info["model"], latency_ms=int((time.monotonic() - t0) * 1000))
    db.add(msg)
    await db.flush()
    if action is not None:
        action.message_id = msg.id
        db.add(action)
        await db.flush()
    conv.updated_at = datetime.now(UTC)
    yield _step("recommend")
    await db.commit()
    yield {"type": "result", "conversation_id": str(conv.id), "message": message_out(msg),
           "engine": {k: info[k] for k in ("mode", "provider", "model", "notice")}}


def message_out(m: AIMessage, actions: dict[str, AIPendingAction] | None = None) -> dict:
    cards = []
    for c in m.cards or []:
        c = dict(c)
        if actions and c.get("action_id") in actions:
            a = actions[c["action_id"]]
            status = a.status
            if status == "pending" and a.expires_at < datetime.now(UTC):
                status = "expired"
            c.update(status=status, preview=a.preview, transaction_id=str(a.transaction_id) if a.transaction_id else None)
        cards.append(c)
    return {"id": str(m.id), "role": m.role, "channel": m.channel, "content": m.content, "cards": cards,
            "intent": m.intent, "mode": m.mode, "provider": m.provider, "model": m.model,
            "created_at": m.created_at.isoformat() if m.created_at else datetime.now(UTC).isoformat()}


# ============================================================================================ actions
def _err(status: int, code: str, ar: str, en: str) -> AppError:
    return AppError(status, code, ar, en)


async def _load_action(ctx: Ctx, action_id: uuid.UUID, *, lock: bool = True) -> AIPendingAction:
    stmt = select(AIPendingAction).where(AIPendingAction.id == action_id,
                                         AIPendingAction.business_id == ctx.business_id,
                                         AIPendingAction.user_id == ctx.user.id)
    a = (await ctx.db.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if a is None:
        raise _err(404, "action_not_found", "الإجراء غير موجود", "Action not found")
    return a


def _check_open(a: AIPendingAction) -> None:
    if a.status == "confirmed":
        raise AppError(409, "action_already_confirmed", "تم حفظ هذه المعاملة مسبقاً", "Already confirmed",
                       {"transaction_id": str(a.transaction_id)})
    if a.status != "pending":
        raise _err(409, f"action_{a.status}", "هذا المقترح لم يعد متاحاً", "This proposal is no longer available")
    if a.expires_at < datetime.now(UTC):
        a.status = "expired"
        raise _err(410, "action_expired", "انتهت صلاحية المقترح، أعد إرسال الرسالة",
                   "The proposal expired; send the message again")


async def confirm_action(ctx: Ctx, action_id: uuid.UUID, expected_hash: str | None) -> dict:
    """The ONLY path from an AI proposal to the ledger: explicit user confirmation (button), same user and
    business, not expired, payload unchanged since it was shown (hash), idempotent on the action id."""
    a = await _load_action(ctx, action_id)
    try:
        _check_open(a)
    except AppError:
        await ctx.db.commit()
        raise
    if payload_hash(a.payload) != a.payload_hash or (expected_hash and expected_hash != a.payload_hash):
        raise _err(409, "action_changed", "تغيّر المقترح؛ راجع البطاقة من جديد", "The proposal changed; review it again")
    data = TxnIn(**a.payload, idempotency_key=f"ai-action:{a.id}")
    source = "agent_voice" if a.channel == "voice" else "agent_text"
    txn, replayed = await svc.create_transaction(ctx, data, source=source, commit=False)
    a.status, a.resolved_at, a.transaction_id = "confirmed", datetime.now(UTC), txn.id
    seq = txn.seq
    ctx.db.add(AIMessage(business_id=ctx.business_id, conversation_id=a.conversation_id, role="assistant",
                         channel="text", content=f"تم الحفظ ✓ — معاملة رقم {seq}", intent="confirmed",
                         cards=[{"kind": "saved", "transaction_id": str(txn.id), "seq": seq,
                                 "total_baisa": txn.total_baisa, "type": txn.type}]))
    await audit(ctx.db, "ai.action.confirmed", request=ctx.request, actor_user_id=ctx.user.id,
                business_id=ctx.business_id, target_type="transaction", target_id=str(txn.id),
                meta={"action_id": str(a.id), "edited": a.edited, "source": source})
    await ctx.db.commit()
    return {"status": "confirmed", "transaction_id": str(txn.id), "seq": seq, "replayed": replayed,
            "total_baisa": txn.total_baisa}


async def cancel_action(ctx: Ctx, action_id: uuid.UUID) -> dict:
    a = await _load_action(ctx, action_id)
    _check_open(a)
    a.status, a.resolved_at = "cancelled", datetime.now(UTC)
    ctx.db.add(AIMessage(business_id=ctx.business_id, conversation_id=a.conversation_id, role="assistant",
                         channel="text", content="تم إلغاء المقترح، ولم يُحفظ شيء.", intent="cancelled"))
    await ctx.db.commit()
    return {"status": "cancelled"}


async def edit_action(ctx: Ctx, action_id: uuid.UUID, changes: dict) -> dict:
    """User edits on the card go through the same deterministic validation and dry run."""
    a = await _load_action(ctx, action_id)
    _check_open(a)
    draft = dict(a.preview.get("draft") or {}) or _draft_from_payload(a)
    draft.update({k: v for k, v in changes.items() if v is not None or k in ("party", "product")})
    draft["assumptions"] = []
    try:
        res = await tools.run_tool(ctx, {"sale": "record_sale", "expense": "record_expense",
                                         "purchase": "record_purchase"}.get(draft["type"], "record_other"), draft)
    except tools.ProposalError as e:
        raise AppError(422, e.code, e.message_ar, e.message_en) from e
    except tools.ToolDenied as e:
        raise AppError(422, "invalid_edit", "قيم غير صالحة", "Invalid values") from e
    pv = res["preview"]
    pv["draft"] = _draft_view(draft)
    a.payload, a.preview, a.payload_hash = res["payload"], pv, payload_hash(res["payload"])
    a.edited = True
    a.expires_at = datetime.now(UTC) + timedelta(minutes=get_settings().ai_action_ttl_minutes)
    await ctx.db.commit()
    return {"action_id": str(a.id), "status": "pending", "preview": pv, "payload_hash": a.payload_hash,
            "expires_at": a.expires_at.isoformat()}


def _draft_from_payload(a: AIPendingAction) -> dict:
    p = a.payload
    item = (p.get("items") or [{}])[0]
    return {"type": p["type"], "product": item.get("description"), "quantity": item.get("quantity"),
            "unit_price": item.get("unit_price"), "total": p.get("amount"), "paid": p.get("paid"),
            "payment_method": p.get("payment_method"), "party": p.get("party_name") or a.preview.get("party_name"),
            "description": p.get("description", ""), "txn_date": p.get("txn_date")}


def _draft_view(d: dict) -> dict:
    keys = ("type", "product", "quantity", "unit_price", "total", "discount", "paid", "payment_method", "party",
            "category", "date_ref", "description")
    return {k: d.get(k) for k in keys}


# ============================================================================================ planning
def _first_question(ex: Extraction) -> tuple[str, str | None] | None:
    if "price_scope" in ex.ambiguities:
        return "price_scope", str(ex.total if ex.unit_price is None else ex.unit_price)
    if "amount" in ex.missing and ex.amount_ref is None:
        return "amount", None
    if "paid_exceeds_total" in ex.ambiguities:
        return "paid", None
    if "paid" in ex.missing:
        return "paid", None
    if "party" in ex.missing and ex.amount_ref is None:
        return "party", None
    if "party" in ex.missing:
        return "party", None
    return None


def _draft_missing(d: dict) -> str | None:
    if d.get("total") is None and d.get("unit_price") is None:
        return "amount"
    out = None
    try:
        total = D(d["total"]) if d.get("total") else D(d["unit_price"]) * D(d.get("quantity") or 1)
        paid = D(d["paid"]) if d.get("paid") is not None else None
    except Exception:  # noqa: BLE001
        return "amount"
    if paid is not None and paid > total:
        return "paid"
    owes = (paid is not None and paid < total) or d.get("payment_method") == "credit"
    if d["type"] in ("customer_payment", "supplier_payment") or (d["type"] in ("sale", "purchase") and owes):
        if not d.get("party"):
            out = "party"
    return out


# advanced analysis tools (Professional plan, `ai_advanced`); recording and basic questions stay free
PRO_TOOLS = {"forecast_cash_flow", "explain_profit_change", "expense_reduction", "liquidity_check", "price_review",
             "find_opportunities", "financing_readiness"}


def _query_plan(ex: Extraction) -> tuple[str, dict] | None:
    p = {"period": ex.period} if ex.period else {}
    m = {
        "query_profit": ("calculate_profit", p), "query_sales": ("get_sales_history", p),
        "query_expenses": ("get_expenses", p), "query_receivables": ("get_receivables", {}),
        "query_payables": ("get_payables", {}), "query_cash": ("get_financial_summary", p),
        "query_products": ("get_product_performance", p), "report": ("generate_financial_report", p),
        "trends": ("get_business_trends", p), "forecast": ("forecast_cash_flow", {}),
        "risks": ("detect_risks", p), "opportunities": ("find_opportunities", p),
        "financing": ("financing_readiness", {}),
        "business_status": ("business_status", p), "profit_drivers": ("explain_profit_change", p),
        "reduce_expenses": ("expense_reduction", {}), "liquidity": ("liquidity_check", {}),
        "price_review": ("price_review", {"product": ex.product} if ex.product else {}),
        "selling_price": ("calculate_selling_price", {"product": ex.product}
                          | ({"unit_cost": str(ex.total)} if ex.total is not None else {})),
        "product_cost": ("calculate_product_cost", {"product": ex.product}),
    }
    return m.get(ex.intent)


def _filter_party(card: dict, name: str) -> dict:
    from app.core.text import normalize_name
    n = normalize_name(name)
    rows = [r for r in card["rows"] if normalize_name(r["name"]) == n or normalize_name(r["name"]).startswith(n + " ")]
    return {**card, "rows": rows, "party": name, "sum_baisa": sum(r["amount_baisa"] for r in rows),
            "count": len(rows)}


# ============================================================================================ wording
_TYPE_AR = {"sale": "بيع", "purchase": "شراء", "expense": "مصروف", "customer_payment": "تحصيل من عميل",
            "supplier_payment": "دفع لمورد", "sale_return": "مرتجع مبيعات", "owner_contribution": "إيداع من المالك",
            "owner_withdrawal": "سحب شخصي", "other_income": "إيراد آخر"}
_TYPE_EN = {"sale": "sale", "purchase": "purchase", "expense": "expense", "customer_payment": "customer payment",
            "supplier_payment": "supplier payment", "sale_return": "sales return",
            "owner_contribution": "owner contribution", "owner_withdrawal": "owner withdrawal",
            "other_income": "other income"}


def _preview_text(pv: dict) -> tuple[str, str]:
    t = pv["type"]
    ar = f"فهمت: {_TYPE_AR[t]}"
    en = f"Understood: {_TYPE_EN[t]}"
    if pv.get("product_name"):
        ar += f" — {pv['product_name']}"
        en += f" — {pv['product_name']}"
    if pv.get("quantity") and t in ("sale", "purchase", "sale_return"):
        ar += f"، الكمية {pv['quantity']} × {money(pv.get('unit_price_baisa', 0))}"
        en += f", qty {pv['quantity']} × {money_en(pv.get('unit_price_baisa', 0))}"
    ar += f"، الإجمالي {money(pv['total_baisa'])}"
    en += f", total {money_en(pv['total_baisa'])}"
    if pv.get("outstanding_baisa"):
        ar += f"، المدفوع {money(pv['paid_baisa'])} والمتبقي {money(pv['outstanding_baisa'])}"
        en += f", paid {money_en(pv['paid_baisa'])}, outstanding {money_en(pv['outstanding_baisa'])}"
    if pv.get("party_name"):
        ar += f" على {pv['party_name']}" if pv.get("outstanding_baisa") else f" ({pv['party_name']})"
        en += f" ({pv['party_name']})"
    return ar + ".", en + "."


def _question_ar(ask: str, st: dict) -> str:
    d = st.get("draft") or {}
    if ask == "price_scope":
        return f"هل {st.get('value')} ريال سعر الوحدة الواحدة، أو المجموع لكل الكمية ({d.get('quantity')})؟"
    return {"amount": "كم المبلغ؟", "unit_price": "كم سعر الوحدة؟",
            "paid": "كم دفع الزبون الآن؟ (أو قل: ما دفع)",
            "party": "ما اسم العميل/المورد؟ (حتى أسجّل المبلغ المتبقي عليه)"}.get(ask, "ممكن توضح أكثر؟")


def _question_en(ask: str, st: dict) -> str:
    d = st.get("draft") or {}
    if ask == "price_scope":
        return f"Is {st.get('value')} the price per unit, or the total for all {d.get('quantity')}?"
    return {"amount": "How much was it?", "unit_price": "What is the unit price?",
            "paid": "How much was paid now? (or say: nothing)",
            "party": "What is the customer/supplier name? (to record what they still owe)"}.get(ask, "Could you clarify?")


def _help(r: Reply, intent: str) -> None:
    r.cards.append({"kind": "suggestions"})
    if intent == "greeting":
        r.say("هلا والله! أنا مساعد دفتر. أقدر أسجل مبيعاتك ومصاريفك بكلامك العادي، وأجاوب عن أرباحك وديونك.",
              "Hello! I'm the Dafter assistant. I can record sales and expenses from plain speech and answer "
              "questions about profit and debts.")
    else:
        if intent != "help":
            r.say("ما فهمت الطلب تماماً.", "I didn't fully understand that.")
        r.say("جرّب مثلاً: «بعت ٣ علب حلوى بريالين» أو «دفعت ريالين ونص للتوصيل» أو «كم ربحت هالشهر؟».",
              "Try: “I sold 3 boxes of halwa at 2 rials”, “paid 2.5 for delivery” or “how much profit this month?”.")


def _risk_text(h: dict) -> tuple[str, str]:
    ar = {"loss": "تنبيه: المشروع في خسارة خلال هذه الفترة.", "high_receivables": "تنبيه: الديون على الزبائن مرتفعة.",
          "old_receivables": "تنبيه: هناك ديون متأخرة أكثر من 60 يوماً.", "negative_cash": "تنبيه: الرصيد النقدي سالب.",
          "low_cash": "تنبيه: النقد المتوفر أقل من نصف مصروف شهر.", "thin_margin": "تنبيه: هامش الربح ضعيف.",
          "missing_costs": "تنبيه: مبيعات كثيرة بدون تكلفة منتج مسجلة، فالربح قد يبدو أعلى من الحقيقي.",
          "costs_rising_faster": "تنبيه: المصروفات تزيد أسرع من المبيعات.",
          "payables_exceed_cash": "تنبيه: ما عليك للموردين أكثر من النقد المتوفر.",
          "debtor_concentration": "تنبيه: أغلب الديون عند زبون واحد.", "no_records": ""}.get(h["code"], "")
    en = {"loss": "Note: the business is at a loss this period.", "high_receivables": "Note: receivables are high.",
          "old_receivables": "Note: some debts are over 60 days old.", "negative_cash": "Note: cash is negative.",
          "low_cash": "Note: cash is below half a month of spending.", "thin_margin": "Note: thin profit margin.",
          "missing_costs": "Note: many sales have no product cost, so profit may be overstated.",
          "costs_rising_faster": "Note: costs are rising faster than sales.",
          "payables_exceed_cash": "Note: supplier debts exceed available cash.",
          "debtor_concentration": "Note: most receivables are with one customer.", "no_records": ""}.get(h["code"], "")
    return ar, en


_PERIOD_AR = {"today": "اليوم", "yesterday": "أمس", "week": "هذا الأسبوع", "last_week": "الأسبوع الماضي",
              "month": "هذا الشهر", "last_month": "الشهر الماضي", "quarter": "هذا الربع", "year": "هذه السنة",
              "all": "منذ البداية"}
_PERIOD_EN = {"today": "today", "yesterday": "yesterday", "week": "this week", "last_week": "last week",
              "month": "this month", "last_month": "last month", "quarter": "this quarter", "year": "this year",
              "all": "since the start"}


def _found(card: dict) -> int:
    k = card.get("kind")
    if k == "status":
        return len(card["alerts"])
    if k == "liquidity":
        return int(card["verdict"] in ("watch", "risk"))
    if k == "profit_drivers":
        return sum(1 for d in card["drivers"] if d["effect_baisa"] < 0)
    if k == "expense_reduction":
        return len(card.get("rising", []))
    if k == "price_review":
        return sum(1 for p in card.get("products", []) if p["verdict"] in ("below_cost", "below_target"))
    if k == "forecast":
        return int(card.get("shortfall") not in (None, "none"))
    return len(card.get("items", []))


def _describe(r: Reply, c: dict, ex: Extraction) -> None:  # noqa: C901 - one template per card kind
    k = c["kind"]
    per = (c.get("period") or {}).get("key") or ex.period or "month"
    pa, pe = _PERIOD_AR.get(per, ""), _PERIOD_EN.get(per, "")
    if k == "profit":
        p = c["pnl"]
        net = int(p["net_profit"])
        r.say(f"{'ربحك' if net >= 0 else 'خسارتك'} الصافي {pa}: {money(abs(net))}. المبيعات {money(p['total_revenue'])}"
              f"، والتكاليف والمصروفات {money(int(p['cogs']) + int(p['expenses']))}.",
              f"Net {'profit' if net >= 0 else 'loss'} {pe}: {money_en(abs(net))}. Revenue {money_en(p['total_revenue'])}, "
              f"costs and expenses {money_en(int(p['cogs']) + int(p['expenses']))}.")
    elif k == "summary":
        if ex.intent == "query_cash":
            r.say(f"النقد المتوفر الآن (كاش + بنك): {money(c['cash_balance_baisa'])}.",
                  f"Cash available now (cash + bank): {money_en(c['cash_balance_baisa'])}.")
        else:
            r.say(f"ملخص {pa}: المبيعات {money(c['revenue_baisa'])}، المصروفات {money(c['expenses_baisa'])}، "
                  f"صافي الربح {money(c['net_profit_baisa'])}، النقد {money(c['cash_balance_baisa'])}.",
                  f"Summary {pe}: revenue {money_en(c['revenue_baisa'])}, expenses {money_en(c['expenses_baisa'])}, "
                  f"net profit {money_en(c['net_profit_baisa'])}, cash {money_en(c['cash_balance_baisa'])}.")
    elif k == "list" and c["list"] == "sales":
        r.say(f"مبيعاتك {pa}: {c['count']} عملية بإجمالي {money(c['sum_baisa'])}.",
              f"Your sales {pe}: {c['count']} transactions totalling {money_en(c['sum_baisa'])}.")
    elif k == "list":
        who = c.get("party")
        recv = c["list"] == "receivables"
        if who and not c["rows"]:
            r.say(f"ما في مبالغ مستحقة {'على' if recv else 'لـ'} {who} في سجلاتك.",
                  f"No open balance {'from' if recv else 'to'} {who} in your records.")
        elif who:
            r.say(f"{'باقي على' if recv else 'عليك لـ'} {who}: {money(c['sum_baisa'])}.",
                  f"{who} {'owes you' if recv else 'is owed'} {money_en(c['sum_baisa'])}.")
        elif not c["rows"]:
            r.say("ما في ديون مفتوحة حالياً." if recv else "ما عليك أي مبالغ للموردين حالياً.",
                  "No open receivables." if recv else "You owe suppliers nothing right now.")
        else:
            r.say(f"{'لك عند الزبائن' if recv else 'عليك للموردين'} {money(c['sum_baisa'])} من {c['count']} "
                  f"{'زبون' if recv else 'مورد'}.",
                  f"{'Customers owe you' if recv else 'You owe suppliers'} {money_en(c['sum_baisa'])} "
                  f"({c['count']}).")
    elif k == "expenses":
        top = c["categories"][0] if c["categories"] else None
        r.say(f"مصروفاتك التشغيلية {pa}: {money(c['total_baisa'])}" + (f"، أكبرها «{top['name_ar']}»." if top else "."),
              f"Operating expenses {pe}: {money_en(c['total_baisa'])}" + (f", largest: {top['name_en']}." if top else "."))
    elif k == "products":
        top = c["best_selling"][0] if c["best_selling"] else None
        prof = c["most_profitable"][0] if c["most_profitable"] else None
        if not top:
            r.say(f"ما في مبيعات منتجات مسجلة {pa}.", f"No product sales recorded {pe}.")
        else:
            r.say(f"الأكثر مبيعاً {pa}: {top['name']} ({top['quantity_sold']} وحدة)"
                  + (f"، والأكثر ربحاً: {prof['name']} ({money(prof['profit_baisa'])})." if prof else "."),
                  f"Best seller {pe}: {top['name']} ({top['quantity_sold']} units)"
                  + (f"; most profitable: {prof['name']} ({money_en(prof['profit_baisa'])})." if prof else "."))
    elif k == "report":
        r.say(f"جهزت تقرير {pa}: المبيعات {money(c['revenue_baisa'])}، صافي الربح {money(c['net_profit_baisa'])}. "
              "تقدر تنزّل نسخة PDF من البطاقة.",
              f"Report {pe}: revenue {money_en(c['revenue_baisa'])}, net profit {money_en(c['net_profit_baisa'])}. "
              "Download the PDF from the card.")
    elif k == "trends":
        d = {"up": ("المبيعات في ارتفاع مقارنة بالشهر السابق.", "Sales are up vs the previous month."),
             "down": ("المبيعات انخفضت مقارنة بالشهر السابق.", "Sales are down vs the previous month."),
             "flat": ("المبيعات ثابتة تقريباً.", "Sales are flat.")}.get(c["direction"] or "",
                                                                       ("ما في بيانات كافية لاتجاه واضح بعد.",
                                                                        "Not enough data for a clear trend yet."))
        r.say(*d)
    elif k == "forecast":
        if c["status"] != "ok":
            r.say(f"ما عندي بيانات كافية للتوقع: عندي {c['months_used']} شهر مكتمل وأحتاج {c.get('min_months', 3)} على الأقل.",
                  f"Not enough data to forecast: {c['months_used']} complete month(s), need at least {c.get('min_months', 3)}.")
        else:
            r.say(f"تقدير إحصائي من آخر {c['months_used']} أشهر: النقد آخر {c['next_month']} تقريباً "
                  f"{money(c['projected_cash_baisa'])} (نطاق تقريبي {money(c['low_baisa'])} – {money(c['high_baisa'])})."
                  + (" تنبيه: قد يحصل نقص في السيولة خلال الأشهر الثلاثة القادمة." if c["shortfall"] != "none" else ""),
                  f"Statistical estimate from the last {c['months_used']} months: cash at the end of {c['next_month']} ≈ "
                  f"{money_en(c['projected_cash_baisa'])} (approx. range {money_en(c['low_baisa'])} – "
                  f"{money_en(c['high_baisa'])})." + (" Warning: a cash shortfall is possible within 3 months."
                                                      if c["shortfall"] != "none" else ""))
    elif k == "status":
        hs = c["health"]
        r.say(f"وضع مشروعك {pa}: الإيراد {money(c['revenue_baisa'])} (كان {money(c['previous_revenue_baisa'])})، "
              f"صافي الربح {money(c['net_profit_baisa'])} (كان {money(c['previous_net_profit_baisa'])})، "
              f"والنقد {money(c['cash_balance_baisa'])}."
              + (f" مؤشر صحة المشروع {hs['score']}/100." if hs["score"] is not None else
                 " مؤشر صحة المشروع يحتاج بيانات أكثر.")
              + (f" عندك {len(c['alerts'])} تنبيه مفتوح." if c["alerts"] else ""),
              f"Your business {pe}: revenue {money_en(c['revenue_baisa'])} (was {money_en(c['previous_revenue_baisa'])}), "
              f"net profit {money_en(c['net_profit_baisa'])} (was {money_en(c['previous_net_profit_baisa'])}), "
              f"cash {money_en(c['cash_balance_baisa'])}."
              + (f" Health indicator {hs['score']}/100." if hs["score"] is not None else " Health needs more data.")
              + (f" {len(c['alerts'])} open alert(s)." if c["alerts"] else ""))
    elif k == "profit_drivers":
        v = c["verdict"]
        neg = [d for d in c["drivers"] if d["effect_baisa"] < 0]
        def dn(d: dict, ar: bool) -> str:
            if d["code"] == "revenue":
                return "انخفاض الإيراد" if ar else "lower revenue"
            if d["code"] == "cogs":
                return "ارتفاع تكلفة البضاعة" if ar else "higher cost of goods"
            if d["code"] == "other_expenses":
                return "مصاريف أخرى" if ar else "other expenses"
            return (f"ارتفاع مصاريف {d['name_ar']}" if ar else f"higher {d['name_en']} expenses")
        if v == "no_previous":
            r.say("ما عندي فترة سابقة للمقارنة بعد.", "There is no previous period to compare with yet.")
        elif v == "down":
            top = neg[:2]
            r.say(f"صافي الربح {pa} انخفض بـ {money(-c['change_baisa'])} (من {money(c['previous_net_profit_baisa'])} إلى "
                  f"{money(c['net_profit_baisa'])}). أكبر الأسباب: "
                  + "، ".join(f"{dn(d, True)} ({money(-d['effect_baisa'])})" for d in top) + ".",
                  f"Net profit {pe} fell by {money_en(-c['change_baisa'])} (from {money_en(c['previous_net_profit_baisa'])} "
                  f"to {money_en(c['net_profit_baisa'])}). Main causes: "
                  + ", ".join(f"{dn(d, False)} ({money_en(-d['effect_baisa'])})" for d in top) + ".")
        else:
            r.say(f"الأرباح {pa} ما انخفضت: صافي الربح {money(c['net_profit_baisa'])} مقابل "
                  f"{money(c['previous_net_profit_baisa'])} في الفترة المقابلة.",
                  f"Profit {pe} did not fall: net profit {money_en(c['net_profit_baisa'])} vs "
                  f"{money_en(c['previous_net_profit_baisa'])} in the comparable period.")
    elif k == "expense_reduction":
        if c["status"] != "ok":
            r.say("ما عندي مصاريف مسجلة كافية في الأشهر المكتملة لأقترح تخفيضاً.",
                  "Not enough recorded expenses in complete months to suggest savings.")
        else:
            sc = c["scenario"]
            r.say(f"متوسط مصاريفك التشغيلية الشهرية {money(c['opex_monthly_avg_baisa'])} (آخر {c['months_used']} أشهر). "
                  f"أكبر بند «{sc['name_ar']}»؛ لو خفضته 10٪ توفر حوالي {money(sc['monthly_saving_baisa'])} شهرياً."
                  + (f" البنود الأسرع ارتفاعاً: {'، '.join(x['name_ar'] for x in c['rising'])}." if c["rising"] else ""),
                  f"Average monthly operating expenses: {money_en(c['opex_monthly_avg_baisa'])} (last {c['months_used']} months). "
                  f"Largest line: {sc['name_en']}; a 10% cut saves about {money_en(sc['monthly_saving_baisa'])} a month."
                  + (f" Fastest rising: {', '.join(x['name_en'] for x in c['rising'])}." if c["rising"] else ""))
    elif k == "price_review":
        if c["status"] != "ok":
            r.say("ما عندي منتجات في القائمة لأراجع أسعارها.", "No products in your catalog to review.")
        else:
            low = [x for x in c["products"] if x["verdict"] in ("below_cost", "below_target")]
            nc = [x for x in c["products"] if x["verdict"] == "no_cost"]
            if low:
                x = low[0]
                r.say((f"نعم، «{x['name']}» سعره {money(x['price_baisa'])} وهو أقل من تكلفته." if x["verdict"] == "below_cost" else
                       f"«{x['name']}» هامشه {x['margin_pct']}٪ أقل من هدف {c['target_margin_pct']}٪؛ السعر الذي يحقق الهدف "
                       f"{money(x['target_price_baisa'])}.")
                      + " لن أغير أي سعر؛ القرار لك من حاسبة التسعير.",
                      (f"Yes: '{x['name']}' sells at {money_en(x['price_baisa'])}, below its cost." if x["verdict"] == "below_cost" else
                       f"'{x['name']}' has a {x['margin_pct']}% margin, below the {c['target_margin_pct']}% target; the target "
                       f"price is {money_en(x['target_price_baisa'])}.") + " I won't change any price; you decide in the pricing calculator.")
            elif nc and len(nc) == len(c["products"]):
                r.say("أحتاج تكلفة الوحدة للمنتجات حتى أحكم على السعر.", "I need unit costs to judge the prices.")
            else:
                r.say(f"أسعارك الحالية تحقق هامش {c['target_margin_pct']}٪ أو أكثر حسب التكلفة المسجلة؛ لا يظهر داعٍ لرفعها الآن.",
                      f"Your prices reach a {c['target_margin_pct']}% margin or more on recorded costs; no need to raise them now.")
    elif k == "liquidity":
        v = c["verdict"]
        cov = c["cover_months"]
        if v == "insufficient_data":
            r.say(f"رصيدك النقدي {money(c['cash_balance_baisa'])}، لكن ما عندي أشهر مكتملة كافية لتوقع السيولة.",
                  f"Cash balance {money_en(c['cash_balance_baisa'])}, but there are not enough complete months to forecast.")
        else:
            msg_ar = {"ok": "ما يظهر خطر سيولة قريب", "watch": "تحتاج متابعة", "risk": "يوجد خطر نقص في السيولة"}[v]
            msg_en = {"ok": "no near-term liquidity risk", "watch": "worth watching", "risk": "a cash shortfall risk"}[v]
            r.say(f"{msg_ar}: النقد {money(c['cash_balance_baisa'])}"
                  + (f" يغطي حوالي {cov} شهر من المصاريف النقدية" if cov else "")
                  + (f"، ونقص محتمل في {c['shortfall_month']}" if c["shortfall"] in ("likely", "possible") else "")
                  + (f". ديون متأخرة لك: {money(c['overdue_receivables_baisa'])}" if c["overdue_receivables_baisa"] else "") + ".",
                  f"{msg_en.capitalize()}: cash {money_en(c['cash_balance_baisa'])}"
                  + (f" covers about {cov} month(s) of cash spending" if cov else "")
                  + (f"; possible shortfall in {c['shortfall_month']}" if c["shortfall"] in ("likely", "possible") else "")
                  + (f". Overdue receivables: {money_en(c['overdue_receivables_baisa'])}" if c["overdue_receivables_baisa"] else "") + ".")
    elif k == "risks":
        n = len(c["items"])
        r.say(f"فحصت سجلاتك ووجدت {n} نقطة تحتاج انتباه." if n else "ما لقيت مخاطر واضحة في سجلاتك حالياً.",
              f"I checked your records and found {n} point(s) to watch." if n else "No obvious risks right now.")
    elif k == "opportunities":
        r.say(f"عندي {len(c['items'])} اقتراح لتحسين أرباحك." if c["items"] else "سجّل مبيعات أكثر حتى أقدر أقترح فرصاً.",
              f"I have {len(c['items'])} suggestion(s)." if c["items"] else "Record more sales so I can suggest ideas.")
    elif k == "financing":
        r.say(f"مؤشر الجاهزية الأولي: {c['score']}/100. هذا مؤشر تقريبي من سجلاتك وليس قرار تمويل.",
              f"Preliminary readiness indicator: {c['score']}/100. Not a financing decision.")
    elif k == "pricing":
        if c["status"] != "ok":
            r.say(f"أحتاج تكلفة الوحدة{' لـ' + c['name'] if c.get('name') else ''} حتى أحسب السعر. كم تكلفك الوحدة؟",
                  "I need the unit cost to compute a price. What does one unit cost you?")
        else:
            r.say(f"تكلفة الوحدة {money(c['unit_cost_baisa'])}. لهامش {c['margin_pct']}٪ السعر المقترح "
                  f"{money(c['suggested_baisa'])}، ونقطة التعادل {money(c['break_even_baisa'])}.",
                  f"Unit cost {money_en(c['unit_cost_baisa'])}. For a {c['margin_pct']}% margin the suggested price is "
                  f"{money_en(c['suggested_baisa'])}; break-even {money_en(c['break_even_baisa'])}.")
    elif k == "product_cost":
        if c["status"] != "ok":
            r.say("ما لقيت هذا المنتج في قائمة منتجاتك.", "I couldn't find that product in your catalog.")
        else:
            r.say(f"{c['name']}: التكلفة {money(c['unit_cost_baisa'])}، السعر {money(c['price_baisa'])}، "
                  f"الربح للوحدة {money(c['unit_margin_baisa'])}.",
                  f"{c['name']}: cost {money_en(c['unit_cost_baisa'])}, price {money_en(c['price_baisa'])}, "
                  f"profit per unit {money_en(c['unit_margin_baisa'])}.")

