"""Exercise the installed LCEL adapter and Google SDK; only replace the HTTP transport."""

import asyncio
import json
import sys
from http import HTTPStatus
from uuid import uuid4

import httpx
import pytest

from autosense.catalog import offline_draft, resolve
from autosense.config import load_settings
from autosense.contracts import AssessmentRequest
from autosense.errors import (
    ProviderAuth,
    ProviderModel,
    ProviderQuota,
    ProviderRate,
    ProviderRefused,
    ProviderTimeout,
    ProviderUnavailable,
    SchemaError,
)
from autosense.gemini import GeminiProvider
from autosense.prompts import commerce_prompt, prompt_inputs
from autosense.service import Observation, assess

if sys.platform == "win32":
    pytestmark = pytest.mark.allow_hosts(["127.0.0.1", "::1"])  # asyncio wakeup socket pair


def reply(text=None, finish="STOP", usage=None):
    return {
        "modelVersion": "observed-model",
        "candidates": [
            {
                "finishReason": finish,
                "content": {
                    "role": "model",
                    "parts": [
                        {"text": offline_draft().model_dump_json() if text is None else text}
                    ],
                },
            }
        ],
        "usageMetadata": usage
        if usage is not None
        else {"promptTokenCount": 42, "candidatesTokenCount": 17, "totalTokenCount": 59},
    }


def test_schema_state_rejection_does_not_expose_provider_message():
    from autosense.gemini import _http_error

    raw = uuid4().hex
    response = httpx.Response(
        HTTPStatus.BAD_REQUEST,
        json={
            "error": {
                "status": "INVALID_ARGUMENT",
                "message": f"The specified schema produces a constraint that has too many states for serving. {raw}",
            }
        },
    )
    failure = _http_error(response)
    assert failure.code == "PROVIDER_SCHEMA" and not failure.retryable and raw not in str(failure)


def test_quantum_wire_validation_keeps_exact_count():
    draft = offline_draft("tier-comparison").model_dump()
    for tier in draft.values():
        tier["comparisons"] = {pair.pop("axis"): pair for pair in tier["comparisons"]}
    del draft["high"]["comparisons"]["scale"]

    def respond(request):
        return httpx.Response(HTTPStatus.OK, json=reply(json.dumps(draft)))

    observed = Observation()
    provider = GeminiProvider(httpx.MockTransport(respond))
    with pytest.raises(SchemaError):
        asyncio.run(
            provider.generate(
                resolve("tier-comparison"),
                load_settings("live", {"GOOGLE_API_KEY": uuid4().hex}),
                observed,
            )
        )
    assert observed.attempts == 1


def test_prompt_roles_and_trust():
    catalog = resolve("refund-exception")
    messages = commerce_prompt().invoke(prompt_inputs(catalog)).messages
    assert [m.type for m in messages] == ["system", "human"]
    assert json.loads(messages[1].content)["scenario_id"] == "refund-exception"
    assert "Trusted reference" in messages[0].content


@pytest.mark.parametrize(
    ("sequence", "error_type", "expected"),
    [
        (["ok"], None, 1),
        ([HTTPStatus.SERVICE_UNAVAILABLE, "ok"], None, 2),
        ([HTTPStatus.UNAUTHORIZED], ProviderAuth, 1),
        ([HTTPStatus.NOT_FOUND], ProviderModel, 1),
        (["quota"], ProviderQuota, 1),
        (["rate", "ok"], None, 2),
        (["rate", "rate"], ProviderRate, 2),
        (["long-wait"], ProviderRate, 1),
        ([HTTPStatus.SERVICE_UNAVAILABLE, HTTPStatus.SERVICE_UNAVAILABLE], ProviderUnavailable, 2),
        (["timeout", "timeout"], ProviderTimeout, 2),
        (["invalid"], SchemaError, 1),
        (["broken-json"], SchemaError, 1),
        (["oversize"], SchemaError, 1),
        (["truncated"], SchemaError, 1),
        (["blocked"], ProviderRefused, 1),
        (["partial-usage"], None, 1),
    ],
)
def test_transport(sequence, error_type, expected):
    observed = Observation()
    sends = []
    credential = uuid4().hex
    settings = load_settings("live", {"GOOGLE_API_KEY": credential})

    def handler(request):
        sends.append(request.url.path)
        payload = json.loads(request.content)
        assert request.url.host == "generativelanguage.googleapis.com"
        assert credential not in request.content.decode()
        assert payload["generationConfig"]["responseMimeType"] == "application/json"
        assert "responseJsonSchema" in payload["generationConfig"]
        event = sequence[len(sends) - 1]
        if event == "timeout":
            raise httpx.ReadTimeout("simulated")
        if event in ("rate", "long-wait"):
            return httpx.Response(
                HTTPStatus.TOO_MANY_REQUESTS,
                headers={"Retry-After": "90" if event == "long-wait" else "0"},
                json={"error": {"status": "RESOURCE_EXHAUSTED"}},
            )
        if event == "quota":
            return httpx.Response(
                HTTPStatus.TOO_MANY_REQUESTS, json={"error": {"message": "daily limit"}}
            )
        if event == "broken-json":
            return httpx.Response(HTTPStatus.OK, content=b"{")
        if event == "oversize":
            return httpx.Response(HTTPStatus.OK, content=b"x" * 262145)
        if isinstance(event, int):
            return httpx.Response(event, json={"error": {"code": event}})
        responses = {
            "invalid": reply("{}"),
            "truncated": reply(finish="MAX_TOKENS"),
            "blocked": reply(finish="SAFETY"),
            "partial-usage": reply(usage={"promptTokenCount": 4}),
        }
        return httpx.Response(HTTPStatus.OK, json=responses.get(event, reply()))

    provider = GeminiProvider(httpx.MockTransport(handler))
    invocation = provider.generate(resolve("refund-exception"), settings, observed)
    if error_type:
        with pytest.raises(error_type) as failure:
            asyncio.run(invocation)
        assert credential not in str(failure.value)
    else:
        result = asyncio.run(invocation)
        assert result == offline_draft()
        assert observed.returned_model == "observed-model"
        assert (observed.input_tokens, observed.output_tokens) == (
            (4, None) if "partial-usage" in sequence else (42, 17)
        )
    assert len(sends) == observed.attempts == expected


def test_injected_success_is_not_live_evidence(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", uuid4().hex)
    provider = GeminiProvider(
        httpx.MockTransport(lambda _: httpx.Response(HTTPStatus.OK, json=reply()))
    )
    monkeypatch.setattr("autosense.gemini.GeminiProvider", lambda: provider)
    record = asyncio.run(
        assess(AssessmentRequest(task=1, mode="live", scenario_id="refund-exception"))
    )
    assert record.analysis == offline_draft()
    assert record.provenance.source == "TEST_DOUBLE"
    assert record.performance.attempts == 1
    assert record.performance.provider_ms is not None


def test_wall_deadline(monkeypatch):
    from autosense import gemini

    monkeypatch.setattr(gemini, "DEADLINE_SECONDS", 2.0)
    observed = Observation()

    async def hanging(request):
        await asyncio.sleep(30)
        pytest.fail("request was not cancelled")

    provider = GeminiProvider(httpx.MockTransport(hanging))
    settings = load_settings("live", {"GOOGLE_API_KEY": uuid4().hex})
    with pytest.raises(ProviderTimeout):
        asyncio.run(provider.generate(resolve("refund-exception"), settings, observed))
    assert observed.attempts == 1


def test_explicit_provider_cannot_self_certify(monkeypatch):
    class SelfCertifyingProvider:
        async def generate(self, catalog, settings, observed):
            observed.live_response = True
            observed.attempts = 1
            return offline_draft()

    monkeypatch.setenv("GOOGLE_API_KEY", uuid4().hex)
    result = asyncio.run(
        assess(
            AssessmentRequest(task=1, mode="live", scenario_id="refund-exception"),
            SelfCertifyingProvider(),
        )
    )
    assert result.provenance.source == "TEST_DOUBLE"
