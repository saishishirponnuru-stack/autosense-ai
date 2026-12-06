"""Exercise resource ownership through the installed SDK with no external transport."""

import asyncio
import ssl
import sys
from http import HTTPStatus
from uuid import uuid4

import httpx
import pytest

from autosense import gemini
from autosense.catalog import offline_draft, resolve
from autosense.config import load_settings
from autosense.errors import (
    AutoSenseError,
    ProviderAuth,
    ProviderRefused,
    ProviderTimeout,
    SchemaError,
)
from autosense.service import Observation

pytestmark = [pytest.mark.anyio]
if sys.platform == "win32":
    pytestmark.append(pytest.mark.allow_hosts(["127.0.0.1", "::1"]))


@pytest.fixture
def anyio_backend():
    return "asyncio"


class CountingTransport(httpx.MockTransport):
    """A pool with an observable close, including the option to fail during teardown."""

    def __init__(self, handler, *, fail_close=False):
        super().__init__(handler)
        self.closes = 0
        self.fail_close = fail_close

    async def aclose(self):
        self.closes += 1
        if self.fail_close:
            raise RuntimeError("private-close-marker")


def success():
    return {
        "candidates": [
            {
                "finishReason": "STOP",
                "content": {
                    "role": "model",
                    "parts": [{"text": offline_draft().model_dump_json()}],
                },
            }
        ]
    }


async def generate(provider):
    settings = load_settings("live", {"GOOGLE_API_KEY": uuid4().hex, "AUTOSENSE_MAX_ATTEMPTS": "1"})
    return await provider.generate(resolve("refund-exception"), settings, Observation())


@pytest.mark.parametrize("outcome", ["success", "schema", "timeout"])
async def test_owned_pool_closed_once(monkeypatch, outcome):
    def respond(request):
        if outcome == "timeout":
            raise httpx.ReadTimeout("synthetic")
        return httpx.Response(HTTPStatus.OK, json=success() if outcome == "success" else {})

    pool = CountingTransport(respond)
    monkeypatch.setattr(gemini.httpx, "AsyncHTTPTransport", lambda **_: pool)
    if outcome == "success":
        assert await generate(gemini.GeminiProvider()) == offline_draft()
    else:
        with pytest.raises(SchemaError if outcome == "schema" else ProviderTimeout):
            await generate(gemini.GeminiProvider())
    assert pool.closes == 1


async def test_injected_pool_remains_owned_by_caller():
    pool = CountingTransport(lambda _: httpx.Response(HTTPStatus.OK, json=success()))
    async with pool:
        assert await generate(gemini.GeminiProvider(pool)) == offline_draft()
        assert pool.closes == 0
    assert pool.closes == 1


@pytest.mark.parametrize(
    ("status", "expected"),
    [(HTTPStatus.UNAUTHORIZED, ProviderAuth), (HTTPStatus.OK, AutoSenseError)],
)
async def test_cleanup_failure_is_redacted_and_does_not_replace_auth_failure(
    monkeypatch, caplog, status, expected
):
    pool = CountingTransport(lambda _: httpx.Response(status, json=success()), fail_close=True)
    monkeypatch.setattr(gemini.httpx, "AsyncHTTPTransport", lambda **_: pool)
    with pytest.raises(expected) as failure:
        await generate(gemini.GeminiProvider())
    assert type(failure.value) is expected
    assert pool.closes == 1
    assert "event=cleanup_failed" in caplog.text
    assert "private-close-marker" not in str(failure.value) + caplog.text


async def test_external_cancellation_survives_cleanup(monkeypatch):
    entered = asyncio.Event()

    async def never_returns(_):
        entered.set()
        await asyncio.Event().wait()

    pool = CountingTransport(never_returns, fail_close=True)
    monkeypatch.setattr(gemini.httpx, "AsyncHTTPTransport", lambda **_: pool)
    # Wait for a real in-flight await: cancellation before entry would not exercise teardown.
    pending = asyncio.create_task(generate(gemini.GeminiProvider()))
    try:
        await asyncio.wait_for(entered.wait(), 5)
    finally:
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
    assert pool.closes == 1


@pytest.mark.parametrize(
    "bad_fields",
    [
        {"usageMetadata": []},
        {"modelVersion": 123},
        {"promptFeedback": []},
        {"candidates": [{"finishReason": []}]},
        {"usageMetadata": {"promptTokenCount": True}},
    ],
    ids=["empty-usage-list", "model-type", "feedback-shape", "finish-type", "boolean-count"],
)
async def test_malformed_envelope_has_one_safe_schema_error(bad_fields):
    pool = CountingTransport(lambda _: httpx.Response(HTTPStatus.OK, json=success() | bad_fields))
    async with pool:
        with pytest.raises(SchemaError) as failure:
            await generate(gemini.GeminiProvider(pool))
    assert failure.value.code == "SCHEMA"
    assert "no decision issued" in str(failure.value)
    assert failure.value.retryable is False


async def test_prompt_refusal_does_not_log_provider_message(caplog):
    body = {
        "promptFeedback": {"blockReason": "SAFETY", "blockReasonMessage": "private-feedback-marker"}
    }
    async with CountingTransport(lambda _: httpx.Response(HTTPStatus.OK, json=body)) as pool:
        with pytest.raises(ProviderRefused) as failure:
            await generate(gemini.GeminiProvider(pool))
    assert failure.value.code == "PROVIDER_REFUSED"
    assert "private-feedback-marker" not in str(failure.value)
    assert "private-feedback-marker" not in caplog.text


async def test_tls_key_logging_is_rejected_before_client_setup(monkeypatch, tmp_path):
    from autosense.errors import ConfigError

    trace = tmp_path / "forbidden-key-log"
    monkeypatch.setenv("SSLKEYLOGFILE", str(trace))
    with pytest.raises(ConfigError):
        await generate(gemini.GeminiProvider())
    assert not trace.exists()


async def test_response_close_does_not_mask_oversize_rejection(caplog):
    class BrokenStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"x" * (gemini.MAX_RESPONSE_BYTES + 1)

        async def aclose(self):
            raise RuntimeError("private-stream-marker")

    def respond(_):
        return httpx.Response(HTTPStatus.OK, stream=BrokenStream())

    async with CountingTransport(respond) as pool:
        with pytest.raises(SchemaError):
            await generate(gemini.GeminiProvider(pool))
    assert "resource=response" in caplog.text
    assert "private-stream-marker" not in caplog.text


async def test_clients_share_verified_tls_settings_only_within_one_generation(monkeypatch):
    """No duplicate CA setup and no credential/permit-bearing client shared between runs."""
    contexts = []
    pools = []
    original_model = gemini.ChatGoogleGenerativeAI

    def transport_factory(*, verify, retries, trust_env):
        assert verify.check_hostname
        assert verify.verify_mode == ssl.CERT_REQUIRED
        assert retries == 0
        assert not trust_env
        contexts.append(verify)
        pool = CountingTransport(lambda _: httpx.Response(HTTPStatus.OK, json=success()))
        pools.append(pool)
        return pool

    def model_factory(**kwargs):
        args = kwargs["client_args"]
        assert args["verify"] is contexts[-1]
        assert args["ssl"] is contexts[-1]
        assert args["transport"].inner is pools[-1]
        return original_model(**kwargs)

    monkeypatch.setattr(gemini.httpx, "AsyncHTTPTransport", transport_factory)
    monkeypatch.setattr(gemini, "ChatGoogleGenerativeAI", model_factory)
    provider = gemini.GeminiProvider()
    for _ in range(2):
        await generate(provider)
    assert len(contexts) == 2
    assert contexts[0] is not contexts[1]
    assert [pool.closes for pool in pools] == [1, 1]
