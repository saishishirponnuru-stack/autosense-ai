"""Negative boundaries that a valid fixture and a happy-path SDK test cannot prove."""

import asyncio
import subprocess
import sys
from http import HTTPStatus

import httpx
import pytest

from autosense.errors import ConfigError
from autosense.gemini import GenerationTransport
from autosense.service import Observation

if sys.platform == "win32":
    pytestmark = pytest.mark.allow_hosts(["127.0.0.1", "::1"])


def test_transport_rejects_foreign_destination_and_extra_send():
    requests = []

    def respond(request):
        requests.append(request.url.host)
        return httpx.Response(HTTPStatus.OK, json={"candidates": [{"finishReason": "STOP"}]})

    async def exercise():
        obs = Observation()
        transport = GenerationTransport(httpx.MockTransport(respond), obs, 1)
        transport.permit = True
        with pytest.raises(ConfigError):
            await transport.handle_async_request(
                httpx.Request("POST", "https://untrusted.invalid/x:generateContent")
            )
        valid = httpx.Request(
            "POST", "https://generativelanguage.googleapis.com/v1beta/models/test:generateContent"
        )
        await transport.handle_async_request(valid)
        transport.permit = True
        with pytest.raises(ConfigError):
            await transport.handle_async_request(valid)
        assert requests == ["generativelanguage.googleapis.com"] and obs.attempts == 1

    asyncio.run(exercise())


def test_cold_import_help_and_offline_without_external_network(tmp_path):
    script = """
import sys
def audit(event, args):
    if event == 'socket.getaddrinfo' or (event == 'socket.connect' and isinstance(args[1],tuple) and args[1][0] not in ('127.0.0.1','::1')):
        raise AssertionError('external network attempted')
sys.addaudithook(audit)
from autosense.cli import main
assert main([]) == 0
assert 'autosense.service' not in sys.modules and 'pydantic' not in sys.modules
assert main(['--task','1','--offline']) == 0
assert 'langchain_google_genai' not in sys.modules
assert 'google.genai' not in sys.modules
assert not {'fastapi', 'uvicorn', 'jinja2'}.intersection(sys.modules)
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", script],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "OFFLINE_FIXTURE" in result.stdout


def test_unexpected_provider_failure_does_not_leak_its_text(monkeypatch, capsys):
    from uuid import uuid4

    from autosense.cli import main

    marker = uuid4().hex
    monkeypatch.setenv("GOOGLE_API_KEY", marker)

    def broken_provider():
        raise RuntimeError(marker)

    monkeypatch.setattr("autosense.gemini.GeminiProvider", broken_provider)
    assert main(["--task", "1", "--live"]) == 1
    output = capsys.readouterr()
    assert not output.out and marker not in output.err
    assert "INTERNAL" in output.err and "FAILED_LIVE_ATTEMPT" in output.err
