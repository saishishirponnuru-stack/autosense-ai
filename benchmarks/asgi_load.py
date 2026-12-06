"""Offline, in-process ASGI assessment bursts; application limits remain unchanged."""

import asyncio
import math
import re
from contextlib import AsyncExitStack
from statistics import median
from time import perf_counter, process_time
from uuid import uuid4

import httpx

from autosense.web.app import create_app

ORIGIN = "http://127.0.0.1:8765"
ASSESSMENT = {"task": 1, "scenario_id": "refund-exception", "mode": "offline"}


async def measure(width):
    app = create_app()
    async with AsyncExitStack() as stack:
        sessions = []
        for _ in range(10):
            client = await stack.enter_async_context(
                httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN)
            )
            page = await client.get("/")
            page.raise_for_status()
            token = re.search(r'name="csrf-token" content="([^"]+)', page.text)
            assert token
            sessions.append((client, {"origin": ORIGIN, "x-csrf-token": token[1]}))

        async def submit(index):
            client, headers = sessions[index % len(sessions)]
            start = perf_counter()
            try:
                response = await client.post(
                    "/api/v1/assessments",
                    json=ASSESSMENT,
                    headers=headers | {"idempotency-key": str(uuid4())},
                )
                body = response.json()
                success = (
                    response.status_code == 201
                    and body.get("authorization") == "not_granted"
                    and body.get("provenance", {}).get("source") == "OFFLINE_FIXTURE"
                )
                busy = response.status_code == 429 and body.get("code") == "BUSY"
            except (httpx.HTTPError, ValueError):
                success = busy = False
            return success, busy, (perf_counter() - start) * 1000

        if not (await submit(0))[0]:
            raise RuntimeError("Offline warmup failed")
        samples = []
        cpu = process_time()
        start = perf_counter()
        for offset in range(0, 100, width):
            samples.extend(
                await asyncio.gather(*(submit(i) for i in range(offset, offset + width)))
            )
        elapsed = perf_counter() - start
        cpu_ms = (process_time() - cpu) * 1000
    successes, rejections, latency = zip(*samples, strict=True)
    count = len(latency)
    failures = count - sum(successes) - sum(rejections)
    print(
        f"{width:5} {count:5} {sum(successes):5} {sum(rejections):5} {failures:5} "
        f"{count / elapsed:7.1f} {median(latency):8.2f} "
        f"{sorted(latency)[math.ceil(0.95 * count) - 1]:8.2f} {cpu_ms:8.1f}"
    )
    return failures


async def main():
    print("In-process ASGI, offline; latencies and process CPU in ms")
    print("width total    ok  busy other   req/s   median      p95      CPU")
    failures = 0
    for width in (1, 10, 25, 50):
        failures += await measure(width)
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
