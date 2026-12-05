import json

import httpx
import pytest

from app import config
from app.extraction import FallbackExtractor, LocalMarkdownExtractor, build_extractor
from app.llm_extractor import LLMCVExtractor
from app.models import CVProfile


def _reply(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


async def test_llm_extractor_posts_ollama_payload_and_validates(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(config, "LLM_MODEL", "llama3.1")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["payload"] = json.loads(request.content)
        return _reply('{"email":"jane@example.com","skills":["Python"]}')

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        extractor = LLMCVExtractor(client=client)
        profile = await extractor.extract("cv text")

    assert profile.email == "jane@example.com"
    assert profile.skills == ["Python"]
    assert seen["url"].endswith("/v1/chat/completions")
    assert seen["payload"]["model"] == "llama3.1"
    assert seen["payload"]["messages"][0]["role"] == "system"
    prompt = seen["payload"]["messages"][0]["content"]
    assert '"certifications"' in prompt
    assert "company is often on the line above" in prompt
    assert "cv text" in seen["payload"]["messages"][1]["content"]


async def test_llm_extractor_parses_and_clamps_quality(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "ollama")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["prompt"] = json.loads(request.content)["messages"][0]["content"]
        return _reply(
            '{"email":"jane@example.com","quality":{"score":14,"verdict":"Roles lack dates",'
            '"gaps":["no summary"],"flags":["role at Acme has no dates"]}}'
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        profile = await LLMCVExtractor(client=client).extract("cv text")

    assert profile.quality is not None
    assert profile.quality.score == 10  # a 0-10 badge must never show the model's overshoot
    assert profile.quality.gaps == ["no summary"]
    assert "usable this CV is for pre-screening" in seen["prompt"]
    # A reply without the block stays unknown, never a invented score.
    assert CVProfile(email="jane@example.com").quality is None


async def test_llm_extractor_reports_token_usage(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(config, "LLM_MODEL", "llama3.1")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"email":"jane@example.com"}'}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        extractor = LLMCVExtractor(client=client)
        await extractor.extract("cv text")
        assert extractor.tokens_used == 15


async def test_llm_extractor_uses_openrouter_auth(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "secret")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["payload"] = json.loads(request.content)
        return _reply('```json\n{"email":"jane@example.com"}\n```')

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        profile = await LLMCVExtractor(client=client).extract("cv text")

    assert profile.email == "jane@example.com"
    assert seen["url"].endswith("/chat/completions")
    assert seen["auth"] == "Bearer secret"
    # Reasoning tokens would eat the whole budget and return no content.
    assert seen["payload"]["reasoning"] == {"effort": "none"}


async def test_llm_extractor_raises_when_the_model_returns_no_content(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "ollama")

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"choices": [{"finish_reason": "length", "message": {"content": None}}]}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RuntimeError, match="no content"):
            await LLMCVExtractor(client=client).extract("cv text")


async def test_llm_extractor_rejects_invalid_json():
    def handler(_: httpx.Request) -> httpx.Response:
        return _reply("not json")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(json.JSONDecodeError):
            await LLMCVExtractor(client=client).extract("cv text")


class _FailingExtractor:
    model = "llm-model"
    prompt_version = "v2"

    async def extract(self, markdown: str) -> CVProfile:
        raise RuntimeError("provider down")


class _BrokenPayloadExtractor:
    model = "llm-model"
    prompt_version = "v2"

    async def extract(self, markdown: str) -> CVProfile:
        # A JSON/validation error quotes the model's reply, i.e. CV text: it must never be logged.
        raise ValueError("Invalid JSON: Jane Doe jane@example.com")


class _LocalExtractor:
    model = "local-markdown-v1"
    prompt_version = "v1"

    async def extract(self, markdown: str) -> CVProfile:
        return CVProfile(email="local@example.com")


async def test_fallback_reports_extractor_actually_used():
    extractor = FallbackExtractor(_FailingExtractor(), _LocalExtractor())

    profile = await extractor.extract("cv text")

    assert profile.email == "local@example.com"
    assert extractor.model == "local-markdown-v1"
    assert extractor.prompt_version == "v1"
    assert extractor.used_fallback is True


async def test_llm_extractor_retries_a_transient_status(monkeypatch):
    """402/429 clear on their own; one retry must not send the CV to the offline parser."""
    monkeypatch.setattr(config, "LLM_PROVIDER", "ollama")
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, text="busy")
        return _reply('{"email":"jane@example.com"}')

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        profile = await LLMCVExtractor(client=client).extract("cv text")

    assert profile.email == "jane@example.com"
    assert len(calls) == 2


async def test_llm_extractor_error_carries_status_and_body(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(config, "LLM_MODEL", "some/model")
    calls = []

    def handler(_: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(400, text='{"error":{"message":"bad schema"}}')

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RuntimeError, match=r"HTTP 400.*bad schema"):
            await LLMCVExtractor(client=client).extract("cv text")

    assert len(calls) == 1  # a 400 is permanent: retrying it only wastes tokens


async def test_build_extractor_respects_llm_toggle(monkeypatch, caplog):
    monkeypatch.setattr(config, "LLM_ENABLED", False)
    assert isinstance(build_extractor(), LocalMarkdownExtractor)

    monkeypatch.setattr(config, "LLM_ENABLED", True)
    monkeypatch.setattr("app.llm_extractor.LLMCVExtractor", lambda: _FailingExtractor())
    extractor = build_extractor()
    try:
        assert isinstance(extractor, FallbackExtractor)
        with caplog.at_level("WARNING"):
            await extractor.extract("cv text")
        # The HTTP status + provider body is logged so an outage is diagnosable.
        assert "provider down" in caplog.text
        assert "LLM extraction failed" in caplog.text
    finally:
        await extractor.aclose()

    # A parse/validation error embeds the model's reply (CV text), so only its type is logged.
    caplog.clear()
    extractor = FallbackExtractor(_BrokenPayloadExtractor(), _LocalExtractor())
    with caplog.at_level("WARNING"):
        await extractor.extract("cv text")
    assert "jane@example.com" not in caplog.text
    assert "ValueError" in caplog.text
