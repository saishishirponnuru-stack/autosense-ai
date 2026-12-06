"""Exercise shared admission state through real ASGI clients on one event loop."""

import asyncio
from http import HTTPStatus
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from autosense.errors import ProviderTimeout
from autosense.service import assess
from autosense.web.app import MAX_BODY_BYTES, WRITES_PER_MINUTE
from autosense.web.session import MAX_RECORDS

from .support import ASSESSMENTS, ASYNC_MARKS, COMMERCE, assert_public_error, open_session

pytestmark = ASYNC_MARKS


async def test_shared_key_is_owned_by_session_even_while_pending(
    client, visitor, headers, monkeypatch
):
    other = await open_session(visitor) | {"idempotency-key": headers["idempotency-key"]}
    both_entered, release = asyncio.Event(), asyncio.Event()
    calls = 0

    async def coordinated(request):
        nonlocal calls
        calls += 1
        if calls == 2:
            both_entered.set()
        if calls <= 2:
            await release.wait()
        return await assess(request)

    monkeypatch.setattr("autosense.web.app.assess", coordinated)
    owners = [(client, headers), (visitor, other)]
    pending = asyncio.gather(*(c.post(ASSESSMENTS, json=COMMERCE, headers=h) for c, h in owners))
    try:
        await asyncio.wait_for(both_entered.wait(), 5)
        collisions = await asyncio.gather(
            *(
                c.post(ASSESSMENTS, json=COMMERCE | {"mode": mode}, headers=h)
                for c, h in owners
                for mode in ("offline", "live")
            )
        )
        for response in collisions:
            assert_public_error(response, HTTPStatus.CONFLICT, "CONFLICT")
    finally:
        release.set()
        originals = await pending
    assert originals[0].headers["location"] != originals[1].headers["location"]
    for i, (c, h) in enumerate(owners):
        record = originals[i].json()
        refund = next(d for d in record["decisions"] if d["scope_id"] == "refund")
        assert record["authorization"] == "not_granted"
        assert (refund["eligibility"], refund["oversight"]["role"]) == (
            "approval_required",
            "financial_approver",
        )
        replay, foreign = await asyncio.gather(
            c.post(ASSESSMENTS, json=COMMERCE, headers=h),
            c.get(originals[1 - i].headers["location"]),
        )
        assert replay.json() == record
        assert_public_error(foreign, HTTPStatus.NOT_FOUND, "NOT_FOUND")
    assert calls == 2


async def test_invalid_bursts_count_toward_quota_without_reserving_keys(
    client, headers, monkeypatch
):
    execute = AsyncMock(wraps=assess)
    monkeypatch.setattr("autosense.web.app.assess", execute)
    # Leave room for one more success than the record store can retain.
    invalid = WRITES_PER_MINUTE - MAX_RECORDS - 1
    for offset in range(0, invalid, 8):
        bodies = [
            b"{" if i % 2 else b"x" * (MAX_BODY_BYTES + 1)
            for i in range(offset, min(offset + 8, invalid))
        ]
        rejected = await asyncio.gather(
            *(
                client.post(
                    ASSESSMENTS, content=b, headers=headers | {"content-type": "application/json"}
                )
                for b in bodies
            )
        )
        for body, response in zip(bodies, rejected, strict=True):
            if body == b"{":
                assert_public_error(response, HTTPStatus.BAD_REQUEST, "BAD_REQUEST")
            else:
                assert_public_error(response, HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "TOO_LARGE")
    execute.assert_not_awaited()
    # Reuse the invalid input's key first; parsing must not have claimed it.
    first = await client.post(ASSESSMENTS, json=COMMERCE, headers=headers)
    assert first.status_code == HTTPStatus.CREATED
    burst = await asyncio.gather(
        *(
            client.post(
                ASSESSMENTS, json=COMMERCE, headers=headers | {"idempotency-key": str(uuid4())}
            )
            for _ in range(MAX_RECORDS + 2)
        )
    )
    saved = [r.headers["location"] for r in burst if r.status_code == HTTPStatus.CREATED]
    assert len(set(saved)) == len(saved) == MAX_RECORDS
    for response in burst:
        if response.status_code != HTTPStatus.CREATED:
            assert_public_error(response, HTTPStatus.TOO_MANY_REQUESTS, "BUSY")
    assert execute.await_count == MAX_RECORDS + 1
    assert_public_error(
        await client.get(first.headers["location"]), HTTPStatus.NOT_FOUND, "NOT_FOUND"
    )
    for path in saved:
        assert (await client.get(path)).json()["record_id"] == path.rsplit("/", 1)[1]


async def test_cancelled_live_request_releases_capacity_without_resending(
    client, headers, monkeypatch
):
    entered = asyncio.Event()
    calls = 0

    async def provider(*args):
        nonlocal calls
        calls += 1
        if calls == 1:
            entered.set()
            await asyncio.Event().wait()
        raise ProviderTimeout()

    monkeypatch.setenv("GOOGLE_API_KEY", "test-only")
    monkeypatch.setattr("autosense.gemini.GeminiProvider.generate", provider)
    data = COMMERCE | {"mode": "live"}
    pending = asyncio.create_task(client.post(ASSESSMENTS, json=data, headers=headers))
    try:
        await asyncio.wait_for(entered.wait(), 5)
    finally:
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
    replay = await client.post(ASSESSMENTS, json=data, headers=headers)
    assert_public_error(replay, HTTPStatus.INTERNAL_SERVER_ERROR, "INTERNAL")
    fresh = await client.post(
        ASSESSMENTS, json=data, headers=headers | {"idempotency-key": str(uuid4())}
    )
    assert_public_error(fresh, HTTPStatus.GATEWAY_TIMEOUT, "PROVIDER_TIMEOUT")
    assert calls == 2
    assert "No assessments in this session." in (await client.get("/")).text
