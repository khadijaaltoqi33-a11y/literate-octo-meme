"""AI assistant API. Every business route is scoped to /businesses/{business_id}/ai and goes through
`business_ctx` (membership check + tenant switch for RLS). Writes to the ledger happen only in
POST /ai/actions/{id}/confirm."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.ai import orchestrator, providers, speech
from app.ai.nlu.parser import parse
from app.ai.tools import REGISTRY
from app.auth.deps import get_current_user
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.errors import AppError
from app.core.logging import log
from app.core.ratelimit import limiter
from app.finance.deps import Ctx, business_ctx, open_business
from app.models import AIConversation, AIMessage, AIPendingAction, User
from app.platform.config import require_flag

router = APIRouter(prefix="/api/v1/businesses/{business_id}/ai", tags=["ai"])
status_router = APIRouter(prefix="/api/v1/ai", tags=["ai"])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ChatIn(Strict):
    message: str = Field(min_length=1, max_length=1000)
    conversation_id: uuid.UUID | None = None
    channel: Literal["text", "voice"] = "text"
    lang: Literal["ar", "en"] = "ar"


class ConfirmIn(Strict):
    payload_hash: str | None = Field(None, max_length=64)


class EditIn(Strict):
    type: Literal["sale", "purchase", "expense", "customer_payment", "supplier_payment", "sale_return",
                  "owner_contribution", "owner_withdrawal", "other_income"] | None = None
    product: str | None = Field(None, max_length=120)
    quantity: str | None = Field(None, max_length=20)
    unit_price: str | None = Field(None, max_length=20)
    total: str | None = Field(None, max_length=20)
    paid: str | None = Field(None, max_length=20)
    payment_method: Literal["cash", "bank_transfer", "credit"] | None = None
    party: str | None = Field(None, max_length=120)
    category: str | None = Field(None, max_length=30)


class ExtractIn(Strict):
    text: str = Field(min_length=1, max_length=1000)


class SpeakIn(Strict):
    text: str = Field(min_length=1, max_length=1000)


# ============================================================================================ status
@status_router.get("/status")
async def ai_status(check: bool = False, user: User = Depends(get_current_user)):  # noqa: ARG001
    s = get_settings()
    active = providers.active_provider(s)
    out = {
        "mode": "llm" if active else "rules",
        "configured_setting": s.llm_provider,
        "active_provider": active.name if active else None,
        "active_model": active.model if active else None,
        "providers": [p.__dict__ for p in providers.describe(s)],
        "stt": speech.stt_status(s), "tts": speech.tts_status(s),
        "rules_engine": {"name": "dafter-omani-rules", "version": "1"},
        "tools": sorted(REGISTRY),
    }
    if check:
        out["health"] = await providers.check_health(s)
    return out


# ============================================================================================ conversations
async def _conversation(ctx: Ctx, cid: uuid.UUID) -> AIConversation:
    c = (await ctx.db.execute(select(AIConversation).where(
        AIConversation.id == cid, AIConversation.business_id == ctx.business_id,
        AIConversation.user_id == ctx.user.id))).scalar_one_or_none()
    if c is None:
        raise AppError(404, "conversation_not_found", "المحادثة غير موجودة", "Conversation not found")
    return c


@router.get("/conversations")
async def list_conversations(ctx: Ctx = Depends(business_ctx)):
    rows = (await ctx.db.execute(select(AIConversation).where(
        AIConversation.business_id == ctx.business_id, AIConversation.user_id == ctx.user.id)
        .order_by(AIConversation.updated_at.desc()).limit(50))).scalars().all()
    return [{"id": str(c.id), "title": c.title, "updated_at": c.updated_at.isoformat()} for c in rows]


@router.post("/conversations", status_code=201)
async def create_conversation(ctx: Ctx = Depends(business_ctx)):
    c = AIConversation(business_id=ctx.business_id, user_id=ctx.user.id, title="", context={})
    ctx.db.add(c)
    await ctx.db.commit()
    return {"id": str(c.id), "title": c.title, "updated_at": c.updated_at.isoformat()}


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: uuid.UUID, ctx: Ctx = Depends(business_ctx)):
    c = await _conversation(ctx, conversation_id)
    msgs = (await ctx.db.execute(select(AIMessage).where(AIMessage.conversation_id == c.id)
                                 .order_by(AIMessage.created_at, AIMessage.role.desc()).limit(200))).scalars().all()
    actions = {str(a.id): a for a in (await ctx.db.execute(select(AIPendingAction).where(
        AIPendingAction.conversation_id == c.id))).scalars()}
    return {"id": str(c.id), "title": c.title, "pending_question": (c.context or {}).get("clarify", {}).get("ask"),
            "messages": [orchestrator.message_out(m, actions) for m in msgs]}


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: uuid.UUID, ctx: Ctx = Depends(business_ctx)):
    c = await _conversation(ctx, conversation_id)
    await ctx.db.delete(c)
    await ctx.db.commit()
    return Response(status_code=204)


# ============================================================================================ chat
@router.post("/chat")
@limiter.limit(lambda: get_settings().ai_chat_rate_limit)
async def chat(request: Request, business_id: uuid.UUID, data: ChatIn, stream: bool = Query(True),
               ctx: Ctx = Depends(business_ctx)):
    """Streams NDJSON: {"type":"step",...} events (activity panel), then one {"type":"result",...}.
    With ?stream=false returns {"steps": [...], "result": {...}} in one JSON body."""
    if data.channel == "voice":
        await require_flag(ctx.db, "ai_voice")
    if data.conversation_id:
        conv_id = (await _conversation(ctx, data.conversation_id)).id
    else:
        conv = AIConversation(business_id=ctx.business_id, user_id=ctx.user.id, title="", context={})
        ctx.db.add(conv)
        await ctx.db.commit()
        conv_id = conv.id
    user = ctx.user

    async def events() -> AsyncIterator[dict]:
        # A dedicated session for the stream's lifetime (independent of the request dependency's teardown).
        async with get_sessionmaker()() as db:
            sctx = await open_business(db, user, business_id, request)
            conv = (await db.execute(select(AIConversation).where(AIConversation.id == conv_id))).scalar_one()
            try:
                async for ev in orchestrator.handle_message(sctx, conv, data.message, channel=data.channel,
                                                            lang=data.lang):
                    yield ev
            except AppError as e:
                await db.rollback()
                yield {"type": "error", "code": e.code, "message_ar": e.message_ar, "message_en": e.message_en}
            except Exception as e:  # noqa: BLE001 - never leak internals into the chat
                await db.rollback()
                log.error("ai_chat_failed", error_type=type(e).__name__)
                yield {"type": "error", "code": "assistant_error", "message_ar": "حدث خطأ، حاول مرة أخرى",
                       "message_en": "Something went wrong, please try again"}

    if not stream:
        steps, result = [], None
        async for ev in events():
            if ev["type"] == "step":
                steps.append(ev)
            else:
                result = ev
        if result and result["type"] == "error":
            return JSONResponse({"error": {k: result[k] for k in ("code", "message_ar", "message_en")} | {
                "details": None}}, status_code=500 if result["code"] == "assistant_error" else 422)
        return {"steps": steps, "result": result}

    async def ndjson() -> AsyncIterator[bytes]:
        async for ev in events():
            yield (json.dumps(ev, ensure_ascii=False) + "\n").encode()

    return StreamingResponse(ndjson(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/extract")
async def extract(data: ExtractIn, ctx: Ctx = Depends(business_ctx)):  # noqa: ARG001 - auth + tenant
    """Deterministic understanding only (no DB writes, no LLM): useful to inspect what the engine reads."""
    return parse(data.text).as_dict()


# ============================================================================================ actions
@router.post("/actions/{action_id}/confirm")
async def confirm(action_id: uuid.UUID, data: ConfirmIn | None = None, ctx: Ctx = Depends(business_ctx)):
    return await orchestrator.confirm_action(ctx, action_id, data.payload_hash if data else None)


@router.post("/actions/{action_id}/cancel")
async def cancel(action_id: uuid.UUID, ctx: Ctx = Depends(business_ctx)):
    return await orchestrator.cancel_action(ctx, action_id)


@router.patch("/actions/{action_id}")
async def edit(action_id: uuid.UUID, data: EditIn, ctx: Ctx = Depends(business_ctx)):
    return await orchestrator.edit_action(ctx, action_id, data.model_dump(exclude_unset=True))


# ============================================================================================ voice
@router.post("/voice/transcribe")
@limiter.limit(lambda: get_settings().ai_voice_rate_limit)
async def transcribe(request: Request, audio: UploadFile = File(...), lang: str = Form("ar"),  # noqa: ARG001
                     ctx: Ctx = Depends(business_ctx)):
    await require_flag(ctx.db, "ai_voice")
    raw = await audio.read(speech.MAX_AUDIO_BYTES + 1)
    try:
        ct = speech.validate_audio(raw, audio.content_type)
        t = await speech.transcribe(raw, ct)
    except speech.SpeechError as e:
        status = 503 if e.code == "stt_not_configured" else 422 if e.code in (
            "unsupported_audio", "empty_audio", "audio_too_large", "empty_transcript") else 502
        msgs = {"stt_not_configured": ("التعرف الصوتي على الخادم غير مفعّل؛ استخدم تعرّف المتصفح أو اكتب رسالتك",
                                       "Server speech recognition is not configured; use browser recognition or type"),
                "unsupported_audio": ("صيغة الصوت غير مدعومة", "Unsupported audio format"),
                "audio_too_large": ("التسجيل طويل جداً", "Recording is too large"),
                "empty_audio": ("التسجيل فارغ", "Empty recording"),
                "empty_transcript": ("لم أسمع كلاماً واضحاً", "No speech detected")}
        ar, en = msgs.get(e.code, ("تعذر تحويل الصوت إلى نص", "Speech recognition failed"))
        raise AppError(status, e.code, ar, en) from None
    return {"text": t.text, "provider": t.provider, "model": t.model, "language": t.language}


@router.post("/voice/speak")
@limiter.limit(lambda: get_settings().ai_voice_rate_limit)
async def speak(request: Request, data: SpeakIn, ctx: Ctx = Depends(business_ctx)):  # noqa: ARG001
    try:
        audio = await speech.speak(data.text)
    except speech.SpeechError as e:
        status = 503 if e.code == "tts_not_configured" else 502
        raise AppError(status, e.code, "النطق على الخادم غير مفعّل؛ يستخدم المتصفح صوته",
                       "Server text-to-speech is not configured; the browser voice is used") from None
    return Response(audio, media_type="audio/mpeg")
