"""Provider CONTRACT tests with a MOCKED HTTP transport (httpx.MockTransport).

These prove that each provider sends the documented request shape (URL, auth header, JSON-schema output
config, temperature 0, phone redaction for cloud providers) and parses the documented response shape, and that
failures/hallucinations fall back to the rules engine. They do NOT prove that a live Ollama/OpenAI/Gemini model
understands Omani Arabic: no live model was reachable when this was built, and the responses below are canned.
"""

import json
from decimal import Decimal as D

import httpx
import pytest

from app.ai import llm_extract, providers, speech
from app.ai.orchestrator import understand
from app.core.config import Settings

BASE = dict(dafter_app_password="x", dafter_migrator_password="x", jwt_secret="x" * 40)
TEXT = "بعت بخمسة وعشرين ريال، بس الزبونة دفعت عشرة والباقي بعدين. رقمها 92123456"
GOOD = {"intent": "record_sale", "product": None, "quantity": None, "unit_price": None, "total": "25",
        "paid": "10", "payment_method": None, "party": None, "category": None, "date_ref": None, "period": None}


@pytest.fixture
def mock():
    calls: list[httpx.Request] = []
    responses: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        for key, resp in responses.items():
            if key in str(req.url):
                return resp(req) if callable(resp) else resp
        return httpx.Response(404)

    providers.set_transport(httpx.MockTransport(handler))
    yield calls, responses
    providers.set_transport(None)


def test_registry_defaults_to_rules_without_configuration():
    assert providers.active_provider(Settings(**BASE, llm_provider="auto")) is None
    assert providers.active_provider(Settings(**BASE, llm_provider="rules", openai_api_key="k")) is None
    p = providers.active_provider(Settings(**BASE, llm_provider="auto", ollama_base_url="http://o:11434",
                                           gemini_api_key="g"))
    assert p is not None and p.name == "ollama"
    p = providers.active_provider(Settings(**BASE, llm_provider="auto", llm_provider_order="gemini,ollama",
                                           ollama_base_url="http://o:11434", gemini_api_key="g"))
    assert p.name == "gemini"
    assert providers.active_provider(Settings(**BASE, llm_provider="openai")) is None  # no key -> not configured


async def test_ollama_request_and_response_shape(mock):
    calls, responses = mock
    responses["/api/chat"] = httpx.Response(200, json={"message": {"role": "assistant", "content": json.dumps(GOOD)}})
    p = providers.OllamaProvider("http://ollama:11434", "qwen2.5:7b-instruct", 5)
    ex, res = await llm_extract.llm_understand(p, TEXT)
    body = json.loads(calls[0].content)
    assert calls[0].url.path == "/api/chat" and body["model"] == "qwen2.5:7b-instruct" and body["stream"] is False
    assert body["options"]["temperature"] == 0 and body["format"]["properties"]["intent"]["enum"]
    assert "92123456" in body["messages"][-1]["content"]  # local provider: text stays as is
    assert (ex.engine, ex.intent, ex.total, ex.paid, ex.outstanding) == ("llm", "record_sale", 25, 10, 15)
    assert "party" in ex.missing and res.provider == "ollama"


async def test_openai_request_shape_and_redaction(mock):
    calls, responses = mock
    responses["/chat/completions"] = httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(GOOD)}}]})
    p = providers.OpenAIProvider("sk-test", "gpt-4o-mini", "https://api.openai.com/v1", 5)
    ex, _ = await llm_extract.llm_understand(p, TEXT)
    req = calls[0]
    body = json.loads(req.content)
    assert req.headers["authorization"] == "Bearer sk-test"
    assert body["response_format"]["type"] == "json_schema" and body["temperature"] == 0
    assert "92123456" not in body["messages"][-1]["content"] and "[هاتف]" in body["messages"][-1]["content"]
    assert ex.outstanding == 15


async def test_gemini_request_shape(mock):
    calls, responses = mock
    responses[":generateContent"] = httpx.Response(200, json={
        "candidates": [{"content": {"parts": [{"text": json.dumps(GOOD)}]}}]})
    p = providers.GeminiProvider("g-key", "gemini-1.5-flash", "https://generativelanguage.googleapis.com/v1beta", 5)
    ex, _ = await llm_extract.llm_understand(p, TEXT)
    req = calls[0]
    body = json.loads(req.content)
    assert req.headers["x-goog-api-key"] == "g-key" and "key=" not in str(req.url)
    gc = body["generationConfig"]
    assert gc["responseMimeType"] == "application/json" and gc["responseSchema"]["type"] == "OBJECT"
    assert gc["responseSchema"]["properties"]["total"]["nullable"] is True
    assert "92123456" not in json.dumps(body, ensure_ascii=False)
    assert ex.total == 25


async def test_hallucinated_amount_is_rejected(mock):
    _, responses = mock
    responses["/api/chat"] = httpx.Response(200, json={"message": {"content": json.dumps({**GOOD, "total": "250"})}})
    p = providers.OllamaProvider("http://ollama:11434", "m", 5)
    with pytest.raises(llm_extract.GuardrailError):
        await llm_extract.llm_understand(p, TEXT)


async def test_invented_party_and_bad_values_are_rejected():
    with pytest.raises(llm_extract.GuardrailError):
        llm_extract.to_extraction({**GOOD, "party": "محمد"}, TEXT)
    with pytest.raises(llm_extract.GuardrailError):
        llm_extract.to_extraction({**GOOD, "total": "-25"}, TEXT)
    with pytest.raises(llm_extract.GuardrailError):
        llm_extract.to_extraction({**GOOD, "intent": "drop_table"}, TEXT)
    with pytest.raises(llm_extract.GuardrailError):
        llm_extract.to_extraction({**GOOD, "total": "25.0001"}, TEXT)


def test_model_arithmetic_is_recomputed():
    text = "بعت عشر علب حلوى كل علبة بثلاثة ريالات"
    ex = llm_extract.to_extraction({"intent": "record_sale", "product": "حلوى", "quantity": "10",
                                    "unit_price": "3", "total": "3"}, text)
    assert ex.total == 30 and "total_mismatch" in ex.ambiguities


@pytest.mark.parametrize("status,code", [(500, "http_error"), (401, "auth"), (429, "rate_limited")])
async def test_provider_http_failures(mock, status, code):
    _, responses = mock
    responses["/api/chat"] = httpx.Response(status)
    p = providers.OllamaProvider("http://ollama:11434", "m", 5)
    with pytest.raises(providers.ProviderError) as e:
        await p.complete_json("s", "u", {})
    assert e.value.code == code


async def test_invalid_json_from_model(mock):
    _, responses = mock
    responses["/api/chat"] = httpx.Response(200, json={"message": {"content": "sure! the total is 25"}})
    with pytest.raises(providers.ProviderError) as e:
        await providers.OllamaProvider("http://o", "m", 5).complete_json("s", "u", {})
    assert e.value.code == "invalid_json"


async def test_orchestrator_falls_back_to_rules_and_says_so(mock, monkeypatch):
    _, responses = mock
    responses["/api/chat"] = httpx.Response(503)
    monkeypatch.setattr(providers, "active_provider", lambda s=None: providers.OllamaProvider("http://o", "m", 5))
    ex, info = await understand("دفعت ريالين ونص للتوصيل", [])
    assert info["mode"] == "rules" and info["notice"] == "llm_unavailable" and info["provider"] == "ollama"
    assert ex.engine == "rules" and ex.total == D("2.5")

    responses["/api/chat"] = httpx.Response(200, json={"message": {"content": json.dumps(
        {"intent": "record_expense", "total": "2.5", "category": "transport"})}})
    ex, info = await understand("دفعت ريالين ونص للتوصيل", [])
    assert info["mode"] == "llm" and ex.engine == "llm" and ex.total == D("2.5") and ex.category == "transport"


async def test_unreachable_provider(monkeypatch):
    def boom(req):
        raise httpx.ConnectError("refused")
    providers.set_transport(httpx.MockTransport(boom))
    try:
        with pytest.raises(providers.ProviderError) as e:
            await providers.OllamaProvider("http://o", "m", 5).complete_json("s", "u", {})
        assert e.value.code == "unreachable"
        assert await providers.OllamaProvider("http://o", "m", 5).health() is False
    finally:
        providers.set_transport(None)


# ------------------------------------------------------------------------------------------- speech (mocked)
async def test_stt_openai_compatible_contract(mock):
    calls, responses = mock
    responses["/audio/transcriptions"] = httpx.Response(200, json={"text": "دفعت ريالين ونص للتوصيل"})
    s = Settings(**BASE, stt_provider="openai_compatible", stt_base_url="http://whisper:9000/v1")
    t = await speech.transcribe(b"RIFFfake", "audio/wav", s)
    req = calls[0]
    assert req.url.path == "/v1/audio/transcriptions" and b'name="language"' in req.content and b"ar" in req.content
    assert "authorization" not in req.headers
    assert t.text == "دفعت ريالين ونص للتوصيل" and t.provider == "openai_compatible"


async def test_stt_not_configured_and_validation():
    s = Settings(**BASE)
    assert speech.stt_status(s)["configured"] is False
    with pytest.raises(speech.SpeechError) as e:
        await speech.transcribe(b"x", "audio/webm", s)
    assert e.value.code == "stt_not_configured"
    with pytest.raises(speech.SpeechError):
        speech.validate_audio(b"x", "application/pdf")
    with pytest.raises(speech.SpeechError):
        speech.validate_audio(b"", "audio/webm")
    assert speech.validate_audio(b"x", "audio/webm;codecs=opus") == "audio/webm"


async def test_stt_failure_maps_to_error(mock):
    _, responses = mock
    responses["/audio/transcriptions"] = httpx.Response(500)
    s = Settings(**BASE, stt_provider="openai", openai_api_key="sk-x")
    with pytest.raises(speech.SpeechError) as e:
        await speech.transcribe(b"x", "audio/webm", s)
    assert e.value.code == "stt_failed"

