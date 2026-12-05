"""Submit through public routes; only the disconnect tests replace ASGI receive."""

import asyncio
from http import HTTPStatus

import pytest
from starlette.requests import Request

from autosense.web.app import payload
from autosense.web.session import Problem

from .support import ASSESSMENTS, ASYNC_MARKS, COMMERCE, ORIGIN

pytestmark = ASYNC_MARKS


@pytest.mark.parametrize(
    ("overrides", "status"),
    [
        ({"origin": "http://elsewhere.invalid"}, HTTPStatus.FORBIDDEN),
        ({"origin": "null"}, HTTPStatus.FORBIDDEN),
        ({"x-csrf-token": "wrong"}, HTTPStatus.FORBIDDEN),
        ({"idempotency-key": "bad"}, HTTPStatus.UNPROCESSABLE_ENTITY),
        ({"host": "elsewhere.invalid"}, HTTPStatus.BAD_REQUEST),
    ],
)
async def test_request_headers_are_bound_to_workspace(client, headers, overrides, status):
    response = await client.post(ASSESSMENTS, json=COMMERCE, headers=headers | overrides)
    assert response.status_code == status


@pytest.mark.parametrize(
    ("body", "media_type", "status"),
    [
        (b"x" * 8193, "application/json", HTTPStatus.REQUEST_ENTITY_TOO_LARGE),
        (b"{", "application/json", HTTPStatus.BAD_REQUEST),
        (b"{}", "text/plain", HTTPStatus.UNSUPPORTED_MEDIA_TYPE),
    ],
    ids=["oversize", "malformed-json", "wrong-media-type"],
)
async def test_invalid_body_rejected(client, headers, body, media_type, status):
    response = await client.post(
        ASSESSMENTS, content=body, headers=headers | {"content-type": media_type}
    )
    assert response.status_code == status


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"scenario_id": "clinical-draft"}, HTTPStatus.UNPROCESSABLE_ENTITY),
        ({"override": "no"}, HTTPStatus.UNPROCESSABLE_ENTITY),
        ({"mode": "live"}, HTTPStatus.SERVICE_UNAVAILABLE),
    ],
    ids=["mismatched-domain", "unknown-field", "unconfigured-live"],
)
async def test_invalid_assessment_does_not_generate(client, headers, change, status):
    response = await client.post(ASSESSMENTS, json=COMMERCE | change, headers=headers)
    assert response.status_code == status


@pytest.fixture
def form_tokens(headers):
    return {"csrf": headers["x-csrf-token"], "key": headers["idempotency-key"]}


async def test_form_redirect_includes_protection_headers(client, form_tokens):
    response = await client.post("/studio", data=form_tokens | COMMERCE, headers={"origin": ORIGIN})
    assert response.status_code == HTTPStatus.SEE_OTHER
    assert response.headers["location"].startswith("/records/")
    for name in ("Content-Security-Policy", "X-Content-Type-Options", "Cache-Control"):
        assert name in response.headers


async def test_invalid_studio_form_preserves_safe_scenario(client, form_tokens):
    response = await client.post(
        "/studio",
        headers={"origin": ORIGIN},
        data=form_tokens | {"task": "2", "scenario_id": "diagnostic-boundary", "mode": "invalid"},
    )
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert 'value="diagnostic-boundary"' in response.text
    assert 'role="alert"' in response.text


async def test_invalid_lab_form_preserves_only_compatible_controls(client, form_tokens):
    response = await client.post(
        "/lab",
        headers={"origin": ORIGIN},
        data=form_tokens
        | {
            "scenario_id": "refund-exception",
            "scope_id": "refund",
            "selected_controls": ["idempotency", "not-applicable"],
        },
    )
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert 'value="idempotency" checked' in response.text
    assert "not-applicable" not in response.text


async def test_incomplete_stream_expires(client, headers, monkeypatch):
    async def stalled_body():
        yield b"x" * 4096
        await asyncio.Event().wait()

    monkeypatch.setattr("autosense.web.app.BODY_TIMEOUT_SECONDS", 0.025)
    response = await client.post(
        ASSESSMENTS, headers=headers | {"content-type": "application/json"}, content=stalled_body()
    )
    assert response.status_code == HTTPStatus.REQUEST_TIMEOUT


async def test_chunked_body_limit_does_not_depend_on_declared_length(client, headers):
    async def chunks():
        yield b"x" * 4096
        yield b"x" * 4097

    response = await client.post(
        ASSESSMENTS, headers=headers | {"content-type": "application/json"}, content=chunks()
    )
    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE


@pytest.mark.parametrize(
    ("length", "status", "expected_reads"),
    [
        (b"8193", HTTPStatus.REQUEST_ENTITY_TOO_LARGE, 0),
        (b"invalid", HTTPStatus.BAD_REQUEST, 0),
        (b"10", HTTPStatus.BAD_REQUEST, 1),
    ],
    ids=["declared-oversize", "invalid-length", "disconnected"],
)
async def test_length_checks_precede_stream_reads(length, status, expected_reads):
    reads = 0

    async def disconnect():
        nonlocal reads
        reads += 1
        return {"type": "http.disconnect"}

    request = Request(
        {
            "type": "http",
            "headers": [(b"content-type", b"application/json"), (b"content-length", length)],
        },
        disconnect,
    )
    with pytest.raises(Problem) as failure:
        await payload(request, True)
    assert failure.value.status == status
    assert reads == expected_reads


async def test_internal_failure_replays_same_redacted_id(client, headers, monkeypatch, caplog):
    async def broken(_):
        raise RuntimeError("secret-test-marker")

    monkeypatch.setattr("autosense.web.app.assess", broken)
    response = await client.post(ASSESSMENTS, json=COMMERCE, headers=headers)
    replay = await client.post(ASSESSMENTS, json=COMMERCE, headers=headers)
    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert response.json()["error_id"] in caplog.text
    assert "secret-test-marker" not in caplog.text
    assert "secret-test-marker" not in response.text
    assert replay.json() == response.json()


async def test_wrong_method_advertises_allowed_method(client, headers):
    response = await client.post("/api/v1/status", headers=headers)
    assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED
    assert response.json()["code"] == "METHOD_NOT_ALLOWED"
    assert "GET" in response.headers["allow"]
