"""Pluggable speech-to-text / text-to-speech.

STT_PROVIDER:
* none (default)      -> the server has no STT. The web app then uses the browser's own speech recognition when
                          available (Chrome/Edge/Safari, language ar-OM) or lets the user type. Nothing is faked.
* openai              -> OpenAI /v1/audio/transcriptions (whisper-1 or newer), language "ar", with a prompt of
                          Omani money/dialect words to bias recognition.
* openai_compatible   -> the same API shape served locally (e.g. faster-whisper-server) at STT_BASE_URL.
* gemini              -> Gemini generateContent with inline audio and a "transcribe verbatim" instruction.
TTS_PROVIDER: browser (default, Web Speech API in the user's browser) | openai (/v1/audio/speech).

Like the LLM providers, these are covered by mocked-transport contract tests only; no live speech service was
reachable while building Phase 3.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass

import httpx

from app.ai import providers
from app.core.config import Settings, get_settings

MAX_AUDIO_BYTES = 10 * 1024 * 1024
ALLOWED_AUDIO = {"audio/webm", "audio/ogg", "audio/wav", "audio/x-wav", "audio/mpeg", "audio/mp4", "audio/m4a",
                 "audio/x-m4a", "audio/aac"}
OMANI_PROMPT = ("بعت، خذيت، دفعت، ريال، ريالين، ريال ونص، بيسة، خمس مية بيسة، باقي عليه، ما دفع للحين، "
                "حولولي المبلغ، حلوى، كيكة، لقيمات، توصيل")


class SpeechError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class Transcript:
    text: str
    provider: str
    model: str
    language: str = "ar"


def stt_status(s: Settings | None = None) -> dict:
    s = s or get_settings()
    configured = s.stt_provider != "none" and (
        (s.stt_provider == "openai" and bool(_key(s)))
        or (s.stt_provider == "openai_compatible" and bool(s.stt_base_url))
        or (s.stt_provider == "gemini" and bool(s.gemini_api_key and s.gemini_api_key.get_secret_value())))
    return {"provider": s.stt_provider if configured else "none", "configured": configured,
            "model": s.stt_model if configured else None, "browser_fallback": True}


def tts_status(s: Settings | None = None) -> dict:
    s = s or get_settings()
    server = s.tts_provider == "openai" and bool(s.openai_api_key and s.openai_api_key.get_secret_value())
    return {"provider": "openai" if server else "browser", "server": server}


def _key(s: Settings) -> str:
    if s.stt_api_key and s.stt_api_key.get_secret_value():
        return s.stt_api_key.get_secret_value()
    if s.openai_api_key and s.openai_api_key.get_secret_value():
        return s.openai_api_key.get_secret_value()
    return ""


def validate_audio(data: bytes, content_type: str | None) -> str:
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct not in ALLOWED_AUDIO:
        raise SpeechError("unsupported_audio")
    if not data:
        raise SpeechError("empty_audio")
    if len(data) > MAX_AUDIO_BYTES:
        raise SpeechError("audio_too_large")
    return ct


async def transcribe(data: bytes, content_type: str, s: Settings | None = None) -> Transcript:
    s = s or get_settings()
    st = stt_status(s)
    if not st["configured"]:
        raise SpeechError("stt_not_configured")
    ext = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/wav": "wav", "audio/x-wav": "wav", "audio/mpeg": "mp3",
           "audio/mp4": "m4a", "audio/m4a": "m4a", "audio/x-m4a": "m4a", "audio/aac": "aac"}[content_type]
    try:
        async with providers._client(60.0) as c:  # noqa: SLF001 - shared (mockable) transport
            if s.stt_provider in ("openai", "openai_compatible"):
                base = (s.stt_base_url or s.openai_base_url).rstrip("/")
                headers = {"Authorization": f"Bearer {_key(s)}"} if _key(s) else {}
                r = await c.post(f"{base}/audio/transcriptions", headers=headers,
                                 data={"model": s.stt_model, "language": "ar", "prompt": OMANI_PROMPT,
                                       "response_format": "json", "temperature": "0"},
                                 files={"file": (f"audio.{ext}", data, content_type)})
                if r.status_code >= 400:
                    raise SpeechError("stt_failed")
                text = (r.json() or {}).get("text", "")
                model = s.stt_model
            else:  # gemini
                body = {"contents": [{"role": "user", "parts": [
                    {"text": "Transcribe this Arabic (Omani dialect) audio verbatim. Output only the transcript."},
                    {"inline_data": {"mime_type": content_type, "data": base64.b64encode(data).decode()}}]}],
                        "generationConfig": {"temperature": 0}}
                r = await c.post(f"{s.gemini_base_url.rstrip('/')}/models/{s.gemini_model}:generateContent",
                                 json=body, headers={"x-goog-api-key": s.gemini_api_key.get_secret_value()})  # type: ignore[union-attr]
                if r.status_code >= 400:
                    raise SpeechError("stt_failed")
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                model = s.gemini_model
    except httpx.HTTPError as e:
        raise SpeechError("stt_unreachable") from e
    except (KeyError, IndexError, ValueError, TypeError) as e:
        raise SpeechError("stt_invalid_response") from e
    text = (text or "").strip()
    if not text:
        raise SpeechError("empty_transcript")
    return Transcript(text=text[:2000], provider=st["provider"], model=model)


async def speak(text: str, s: Settings | None = None) -> bytes:
    s = s or get_settings()
    if not tts_status(s)["server"]:
        raise SpeechError("tts_not_configured")
    try:
        async with providers._client(30.0) as c:  # noqa: SLF001
            r = await c.post(f"{s.openai_base_url.rstrip('/')}/audio/speech",
                             headers={"Authorization": f"Bearer {s.openai_api_key.get_secret_value()}"},  # type: ignore[union-attr]
                             json={"model": s.tts_model, "voice": s.tts_voice, "input": text[:1000],
                                   "response_format": "mp3"})
    except httpx.HTTPError as e:
        raise SpeechError("tts_unreachable") from e
    if r.status_code >= 400:
        raise SpeechError("tts_failed")
    return r.content
