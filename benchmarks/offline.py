"""Local median timings, using packaged fixtures and a mock Gemini endpoint."""

import asyncio
import platform
import subprocess
import sys
from contextlib import chdir
from datetime import UTC, datetime
from http import HTTPStatus
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch
from uuid import UUID

import httpx

from autosense import gemini
from autosense.catalog import DEFAULTS, _validated_catalog, offline_draft, resolve
from autosense.config import load_settings
from autosense.contracts import AssessmentRequest
from autosense.policy import decisions
from autosense.publication import Outcome, publish, verify
from autosense.reports import render
from autosense.service import Observation, assess
from autosense.web.app import create_app


def sample(label, operation, count=25):
    operation()
    elapsed = []
    for _ in range(count):
        start = perf_counter_ns()
        operation()
        elapsed.append((perf_counter_ns() - start) / 1e6)
    print(f"{label}: {median(elapsed):.3f} ms (n={count})", flush=True)


async def asample(label, operation, count):
    await operation()
    elapsed = []
    for _ in range(count):
        start = perf_counter_ns()
        await operation()
        elapsed.append((perf_counter_ns() - start) / 1e6)
    print(f"{label}: {median(elapsed):.3f} ms (n={count})", flush=True)


async def provider_bench(catalog):
    # Measure the real constructor inside generate(), not an alternative model configuration.
    settings = load_settings("live", {"GOOGLE_API_KEY": "benchmark-only"})
    payload = {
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
    setup = []
    constructor = gemini.ChatGoogleGenerativeAI

    def timed_model(**kwargs):
        start = perf_counter_ns()
        model = constructor(**kwargs)
        setup.append((perf_counter_ns() - start) / 1e6)
        return model

    async def generate():
        observed = Observation()
        async with httpx.MockTransport(
            lambda _: httpx.Response(HTTPStatus.OK, json=payload)
        ) as mock:
            await gemini.GeminiProvider(mock).generate(catalog, settings, observed)
        assert observed.attempts == 1 and not observed.live_response

    with patch.object(gemini, "ChatGoogleGenerativeAI", timed_model):
        await asample("mock SDK generation including setup", generate, 5)
    print(f"model constructor within mock call: {median(setup[1:]):.3f} ms (n=5)")

    async def pool():
        async with httpx.AsyncHTTPTransport(retries=0, trust_env=False):
            pass

    await asample("unconnected HTTP transport setup + close", pool, 10)


async def run():
    print(platform.system(), platform.machine(), platform.python_version())
    sample(
        "cold CLI help",
        lambda: subprocess.run(
            [sys.executable, "-Im", "autosense", "--help"], check=True, stdout=subprocess.DEVNULL
        ),
        5,
    )

    def uncached():
        _validated_catalog.cache_clear()
        resolve("refund-exception")

    sample("catalog miss", uncached)
    sample("catalog hit", lambda: resolve("refund-exception"))
    started = datetime.now(UTC)
    outcomes = []
    records = {}
    for task, scenario in DEFAULTS.items():
        request = AssessmentRequest(task=task, scenario_id=scenario, mode="offline")
        await asample(f"offline assessment {task}", lambda request=request: assess(request), 15)
        record = await assess(request)
        records[task] = record
        outcomes.append(
            Outcome(task=task, scenario_id=scenario, status="success", record_id=record.record_id)
        )
    catalog = resolve("refund-exception")
    sample("commerce validate + policy", lambda: decisions(catalog, records[1].analysis))
    sample("quantum render", lambda: render(records[3]))

    def publication():
        return publish("offline", started, outcomes, records)

    sample("three-task publication", publication, 10)
    run_id = UUID(publication().name)
    sample("verify and replay by ID", lambda: verify(run_id))

    with patch("autosense.web.app.load_settings", side_effect=lambda mode: load_settings(mode, {})):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()), base_url="http://127.0.0.1:8765"
        ) as client:
            (await client.get("/")).raise_for_status()

            async def lab():
                (await client.get("/lab")).raise_for_status()

            async def reject():
                response = await client.post(
                    "/api/v1/assessments",
                    content=b"x" * 65536,
                    headers={"origin": "http://127.0.0.1:8765", "content-type": "application/json"},
                )
                assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE

            await asample("ASGI Lab", lab, 25)
            await asample("ASGI reject 64 KiB", reject, 25)
    await provider_bench(catalog)


if __name__ == "__main__":
    with TemporaryDirectory() as directory, chdir(directory):
        asyncio.run(run())
