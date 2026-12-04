"""Exercise public ASGI endpoints with socket isolation; no paid connectivity checks."""

import asyncio
import re
import sys
from http import HTTPStatus
from uuid import uuid4

import httpx
import pytest

from autosense.errors import ProviderTimeout
from autosense.web.app import create_app
from autosense.web.session import Problem, Store

ORIGIN = "http://127.0.0.1:8765"
if sys.platform == "win32":
    pytestmark = pytest.mark.allow_hosts(["127.0.0.1", "::1"])


def client(app):
    return httpx.AsyncClient(base_url=ORIGIN, transport=httpx.ASGITransport(app=app))


async def start(c, path="/"):
    page = await c.get(path)
    assert page.status_code == HTTPStatus.OK
    return {
        "origin": ORIGIN,
        "x-csrf-token": re.search(r'name="csrf-token" content="([^"]+)', page.text)[1],
        "idempotency-key": str(uuid4()),
    }


def test_workspace_apis_and_exports():
    async def exercise():
        app = create_app()
        async with client(app) as c, client(app) as other:
            assert (await c.get("/api/v1/health")).json()["status"] == "ok" and not c.cookies
            assert (await c.get("/api/v1/status")).status_code == HTTPStatus.FORBIDDEN
            headers = await start(c)
            await start(other)
            assert (await c.get("/api/v1/status")).json()["state"] == "untested"
            assert len((await c.get("/api/v1/scenarios")).json()["scenarios"]) == 4
            for task, sid in [
                (1, "refund-exception"),
                (2, "clinical-draft"),
                (3, "tier-comparison"),
            ]:
                headers["idempotency-key"] = str(uuid4())
                data = {"task": task, "scenario_id": sid, "mode": "offline"}
                response = await c.post("/api/v1/assessments", json=data, headers=headers)
                assert response.status_code == HTTPStatus.CREATED, response.text
                r = response.json()
                path = response.headers["location"]
                assert (
                    r["performance"]["attempts"] == 0
                    and r["provenance"]["source"] == "OFFLINE_FIXTURE"
                )
                assert (await c.post("/api/v1/assessments", json=data, headers=headers)).json() == r
                assert (
                    await c.post(
                        "/api/v1/assessments", json=data | {"mode": "live"}, headers=headers
                    )
                ).status_code == HTTPStatus.CONFLICT
                assert (await other.get(path)).status_code == HTTPStatus.NOT_FOUND
                assert (await c.get(path)).json() == r
                html = await c.get(path.removeprefix("/api/v1"))
                assert html.status_code == HTTPStatus.OK and "decision trace" in html.text.lower()
                for fmt in ("json", "txt", "md"):
                    exported = await c.get(path + "/export", params={"format": fmt})
                    assert (
                        exported.status_code == HTTPStatus.OK
                        and r["record_id"] in exported.headers["content-disposition"]
                    )
                    if fmt == "json":
                        assert exported.json()["record"] == r
                    else:
                        assert b"OFFLINE_FIXTURE" in exported.content
                if task == 1:
                    parent = r["record_id"]
            sim = {
                "scenario_id": "refund-exception",
                "scope_id": "refund",
                "parent_record_id": parent,
                "selected_controls": ["idempotency"],
            }
            headers["idempotency-key"] = str(uuid4())
            res = await c.post("/api/v1/simulations", json=sim, headers=headers)
            assert res.status_code == HTTPStatus.CREATED and res.json()["changed_hazards"] == [
                "duplicate_payment"
            ]
            assert (await c.get(res.headers["location"] + "/export?format=json")).json()[
                "record"
            ] == res.json()
            assert (
                await other.post("/api/v1/simulations", json=sim, headers=await start(other))
            ).status_code == HTTPStatus.NOT_FOUND
            assert (
                await c.get(res.headers["location"] + "/export?format=pdf")
            ).status_code == HTTPStatus.UNPROCESSABLE_ENTITY
            assert (
                await c.get("/api/v1/records/not-a-uuid")
            ).status_code == HTTPStatus.UNPROCESSABLE_ENTITY
            for page in (
                "/",
                "/studio",
                "/studio?task=2&scenario=diagnostic-boundary",
                "/lab?scenario=tier-comparison&scope=slots",
                "/diagnostics",
            ):
                assert (await c.get(page)).status_code == HTTPStatus.OK
            assert (
                await c.get("/lab?parent=" + parent + "&scenario=clinical-draft")
            ).status_code == HTTPStatus.UNPROCESSABLE_ENTITY

    asyncio.run(exercise())


def test_guardrails_and_form_binding():
    async def exercise():
        async with client(create_app()) as c:
            h = await start(c, "/studio")
            data = {"task": 1, "scenario_id": "refund-exception", "mode": "offline"}
            route = "/api/v1/assessments"
            for changes, status in [
                ({"origin": "http://elsewhere.invalid"}, HTTPStatus.FORBIDDEN),
                ({"origin": "null"}, HTTPStatus.FORBIDDEN),
                ({"x-csrf-token": "wrong"}, HTTPStatus.FORBIDDEN),
                ({"idempotency-key": "bad"}, HTTPStatus.UNPROCESSABLE_ENTITY),
                ({"host": "elsewhere.invalid"}, HTTPStatus.BAD_REQUEST),
            ]:
                assert (await c.post(route, json=data, headers=h | changes)).status_code == status
            assert (
                await c.post(
                    route, content="x" * 8193, headers=h | {"content-type": "application/json"}
                )
            ).status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
            assert (
                await c.post(route, content=b"{", headers=h | {"content-type": "application/json"})
            ).status_code == HTTPStatus.BAD_REQUEST
            assert (
                await c.post(route, content=b"{}", headers=h | {"content-type": "text/plain"})
            ).status_code == HTTPStatus.UNSUPPORTED_MEDIA_TYPE
            assert (
                await c.post(route, json=data | {"scenario_id": "clinical-draft"}, headers=h)
            ).status_code == HTTPStatus.UNPROCESSABLE_ENTITY
            assert (
                await c.post(route, json=data | {"override": "no"}, headers=h)
            ).status_code == HTTPStatus.UNPROCESSABLE_ENTITY
            assert (
                await c.post(route, json=data | {"mode": "live"}, headers=h)
            ).status_code == HTTPStatus.SERVICE_UNAVAILABLE
            response = await c.post(
                "/studio",
                data={
                    "key": str(uuid4()),
                    "csrf": h["x-csrf-token"],
                    "task": "1",
                    "scenario_id": "refund-exception",
                    "mode": "offline",
                },
                headers={"origin": ORIGIN},
            )
            assert response.status_code == HTTPStatus.SEE_OTHER and response.headers[
                "location"
            ].startswith("/records/")
            for header in ("Content-Security-Policy", "X-Content-Type-Options", "Cache-Control"):
                assert header in response.headers

    asyncio.run(exercise())


def test_live_admission_idempotency_and_passive_diagnostics(monkeypatch):
    async def exercise():
        entered = asyncio.Event()
        finish = asyncio.Event()
        calls = []

        async def fake(request):
            calls.append(request.task)
            entered.set()
            await finish.wait()
            raise ProviderTimeout()

        monkeypatch.setattr("autosense.web.app.assess", fake)
        monkeypatch.setenv("GOOGLE_API_KEY", "private-test-marker")
        async with client(create_app()) as c:
            h = await start(c)
            data = {"task": 2, "scenario_id": "clinical-draft", "mode": "live"}

            async def send(headers):
                return await c.post("/api/v1/assessments", json=data, headers=headers)

            pending = asyncio.create_task(send(h))
            await asyncio.wait_for(entered.wait(), 2)
            assert (await send(h)).status_code == HTTPStatus.CONFLICT
            assert (
                await send(h | {"idempotency-key": str(uuid4())})
            ).status_code == HTTPStatus.TOO_MANY_REQUESTS
            finish.set()
            result = await pending
            assert (
                result.status_code == HTTPStatus.GATEWAY_TIMEOUT
                and (await send(h)).json() == result.json()
            )
            assert (
                calls == [2]
                and (await c.get("/api/v1/status")).json()["state"] == "temporarily_unavailable"
            )
            assert "private-test-marker" not in (await c.get("/diagnostics")).text + result.text

    asyncio.run(exercise())


def test_bounded_session_and_record_lifetimes(monkeypatch):
    now = 10_000_000_000_000
    import autosense.web.session as module

    monkeypatch.setattr(module, "monotonic_ns", lambda: now)
    store = Store()
    key, s = store.session(None, True)
    s.active = 1
    for _ in range(19):
        store.session(None, True)
    assert len(store.sessions) == 16 and key in store.sessions
    now += 1_801_000_000_000
    s.active = 0
    with pytest.raises(Problem):
        store.session(key, False)
    assert not store.sessions


def test_html_autoescape_and_evicted_replay(monkeypatch):
    async def exercise():
        from autosense.service import assess

        async def fake(req):
            r = await assess(req)
            return r.model_copy(
                update={"context": r.context.model_copy(update={"title": "<em>literal test</em>"})}
            )

        monkeypatch.setattr("autosense.web.app.assess", fake)
        async with client(create_app()) as c:
            h = await start(c)
            data = {"task": 1, "mode": "offline", "scenario_id": "refund-exception"}
            res = await c.post("/api/v1/assessments", headers=h, json=data)
            loc = res.headers["location"]
            html = (await c.get(loc.removeprefix("/api/v1"))).text
            assert (
                "&lt;em&gt;literal test&lt;/em&gt;" in html and "<em>literal test</em>" not in html
            )
            for _ in range(12):
                res = await c.post(
                    "/api/v1/assessments", headers=h | {"idempotency-key": str(uuid4())}, json=data
                )
                assert res.status_code == HTTPStatus.CREATED
            assert (await c.get(loc)).status_code == HTTPStatus.NOT_FOUND
            assert (
                await c.post("/api/v1/assessments", headers=h, json=data)
            ).status_code == HTTPStatus.GONE

    asyncio.run(exercise())


def test_stream_limits_and_safe_form_recovery(monkeypatch):
    async def send_chunks(slow=False):
        yield b"x" * 4096
        if slow:
            await asyncio.sleep(0.1)
        yield b"x" * 4097

    async def exercise():
        async with client(create_app()) as c:
            h = await start(c)
            api = "/api/v1/assessments"
            headers = h | {"content-type": "application/json"}
            with monkeypatch.context() as timeout:
                timeout.setattr("autosense.web.app.BODY_TIMEOUT_SECONDS", 0.025)
                response = await c.post(api, headers=headers, content=send_chunks(slow=True))
                assert response.status_code == HTTPStatus.REQUEST_TIMEOUT
            response = await c.post(api, headers=headers, content=send_chunks())
            assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
            fields = {"csrf": h["x-csrf-token"], "key": h["idempotency-key"]}
            response = await c.post(
                "/studio",
                data=fields
                | {"task": "2", "scenario_id": "diagnostic-boundary", "mode": "invalid"},
                headers={"origin": ORIGIN},
            )
            assert (
                response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
                and 'value="diagnostic-boundary"' in response.text
            )
            assert 'role="alert"' in response.text
            response = await c.post(
                "/lab",
                data=fields
                | {
                    "scenario_id": "refund-exception",
                    "scope_id": "refund",
                    "selected_controls": ["idempotency", "not-applicable"],
                },
                headers={"origin": ORIGIN},
            )
            assert (
                response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
                and 'value="idempotency" checked' in response.text
            )
            assert "not-applicable" not in response.text

    asyncio.run(exercise())


@pytest.mark.parametrize("start_ns", [0, 278_343_000_000, 278_343_000_001])
def test_rate_and_replay_windows(monkeypatch, start_ns):
    import autosense.web.session as module

    now = start_ns
    monkeypatch.setattr(module, "monotonic_ns", lambda: now)
    store = Store()
    key, s = store.session(None, True)
    for _ in range(6):
        module.limit(store.live, 6)
    with pytest.raises(Problem) as failure:
        module.limit(store.live, 6)
    assert failure.value.status == HTTPStatus.TOO_MANY_REQUESTS
    now += 59_999_999_999
    with pytest.raises(Problem) as failure:
        module.limit(store.live, 6)
    assert failure.value.status == HTTPStatus.TOO_MANY_REQUESTS
    now += 1
    module.limit(store.live, 6)
    assert len(store.live) == 1
    store.session(key, False)
    done, pending = ("assessment", uuid4()), ("simulation", uuid4())
    s.keys[done] = module.Replay(b"done", created_ns=now, result=uuid4())
    s.keys[pending] = module.Replay(b"pending", created_ns=now)
    now += 1_799_999_999_999
    store.session(key, False)
    assert done in s.keys
    now += 1
    store.session(key, False)
    assert done not in s.keys and pending in s.keys


def test_body_rejects_declared_oversize_without_read_and_maps_disconnect():
    from starlette.requests import Request

    from autosense.web.app import payload

    async def run():
        reads = 0

        async def disconnected():
            nonlocal reads
            reads += 1
            return {"type": "http.disconnect"}

        for length, status in [
            (b"8193", HTTPStatus.REQUEST_ENTITY_TOO_LARGE),
            (b"invalid", HTTPStatus.BAD_REQUEST),
            (b"10", HTTPStatus.BAD_REQUEST),
        ]:
            req = Request(
                {
                    "type": "http",
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", length),
                    ],
                },
                disconnected,
            )
            with pytest.raises(Problem) as error:
                await payload(req, True)
            assert error.value.status == status
            assert reads == (1 if length == b"10" else 0)

    asyncio.run(run())


def test_unexpected_failure_is_traceable_without_payload(monkeypatch, caplog):
    async def broken(_):
        raise RuntimeError("secret-test-marker")

    async def exercise():
        monkeypatch.setattr("autosense.web.app.assess", broken)
        async with client(create_app()) as c:
            headers = await start(c)
            data = {"task": 1, "scenario_id": "refund-exception", "mode": "offline"}
            r = await c.post("/api/v1/assessments", json=data, headers=headers)
            assert r.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
            assert r.json()["error_id"] in caplog.text
            assert "secret-test-marker" not in r.text + caplog.text
            assert (
                await c.post("/api/v1/assessments", json=data, headers=headers)
            ).json() == r.json()
            r = await c.post("/api/v1/status", headers=headers)
            assert r.status_code == HTTPStatus.METHOD_NOT_ALLOWED
            assert r.json()["code"] == "METHOD_NOT_ALLOWED"
            assert "GET" in r.headers["allow"]

    asyncio.run(exercise())
