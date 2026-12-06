"""Admission, eviction and replay are independent of provider wall-clock timing."""

import asyncio
from dataclasses import dataclass
from http import HTTPStatus
from uuid import uuid4

import pytest

from autosense.errors import ProviderTimeout
from autosense.web import session

from .support import ASSESSMENTS, ASYNC_MARKS

pytestmark = ASYNC_MARKS


@dataclass
class Clock:
    now_ns: int = 0

    def read(self) -> int:
        return self.now_ns


@pytest.fixture
def clock(monkeypatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(session, "monotonic_ns", clock.read)
    return clock


def test_busy_session_survives_capacity_eviction_then_expires_when_idle(clock):
    store = session.Store()
    key, owner = store.session(None, True)
    owner.active = 1
    for _ in range(19):
        store.session(None, True)
    assert len(store.sessions) == 16
    assert key in store.sessions
    clock.now_ns += 1_801_000_000_000
    owner.active = 0
    with pytest.raises(session.Problem) as failure:
        store.session(key, False)
    assert failure.value.status == HTTPStatus.FORBIDDEN
    assert not store.sessions


@pytest.mark.parametrize("start_ns", [0, 278_343_000_000, 278_343_000_001])
def test_live_rate_window_releases_at_exact_deadline(clock, start_ns):
    clock.now_ns = start_ns
    starts = session.Store().live
    for _ in range(6):
        session.limit(starts, 6)
    for elapsed in (0, 59_999_999_999):
        clock.now_ns = start_ns + elapsed
        with pytest.raises(session.Problem) as failure:
            session.limit(starts, 6)
        assert failure.value.status == HTTPStatus.TOO_MANY_REQUESTS
    clock.now_ns += 1
    session.limit(starts, 6)
    assert len(starts) == 1


@pytest.mark.parametrize("created_ns", [0, 338_343_000_000, 338_343_000_001])
def test_replay_expiration_keeps_pending_work(clock, created_ns):
    clock.now_ns = created_ns
    store = session.Store()
    key, owner = store.session(None, True)
    completed = ("assessment", uuid4())
    pending = ("simulation", uuid4())
    owner.keys[completed] = session.Replay(b"done", result=uuid4())
    owner.keys[pending] = session.Replay(b"pending")
    clock.now_ns += 1_799_999_999_999
    store.session(key, False)
    assert completed in owner.keys
    clock.now_ns += 1
    store.session(key, False)
    assert completed not in owner.keys
    assert pending in owner.keys


async def test_pending_live_call_rejects_duplicates_and_replays_failure(
    client, headers, monkeypatch
):
    """Hold the first request at an event so both admission checks see pending work."""
    entered = asyncio.Event()
    finish = asyncio.Event()
    calls = []

    async def timeout_provider(request):
        calls.append(request.task)
        entered.set()
        await finish.wait()
        raise ProviderTimeout()

    monkeypatch.setattr("autosense.web.app.assess", timeout_provider)
    monkeypatch.setenv("GOOGLE_API_KEY", "private-test-marker")
    data = {"task": 2, "scenario_id": "clinical-draft", "mode": "live"}
    pending = asyncio.create_task(client.post(ASSESSMENTS, json=data, headers=headers))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        duplicate = await client.post(ASSESSMENTS, json=data, headers=headers)
        competing = await client.post(
            ASSESSMENTS, json=data, headers=headers | {"idempotency-key": str(uuid4())}
        )
        assert duplicate.status_code == HTTPStatus.CONFLICT
        assert competing.status_code == HTTPStatus.TOO_MANY_REQUESTS
    finally:
        finish.set()
        failure = await pending
    replay = await client.post(ASSESSMENTS, json=data, headers=headers)
    assert failure.json()["code"] == "PROVIDER_TIMEOUT"
    assert failure.json()["retryable"] is True
    assert "deadline" in failure.json()["message"]
    assert failure.status_code == HTTPStatus.GATEWAY_TIMEOUT
    assert replay.json() == failure.json()
    assert calls == [2]
    assert (await client.get("/api/v1/status")).json()["state"] == "temporarily_unavailable"
    diagnostics = await client.get("/diagnostics")
    assert "private-test-marker" not in diagnostics.text
    assert "private-test-marker" not in failure.text
