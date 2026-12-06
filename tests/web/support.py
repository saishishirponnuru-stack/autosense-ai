"""Session bootstrap through public HTML, not direct mutation of server state."""

import re
import sys
from http import HTTPStatus
from uuid import UUID, uuid4

import httpx
import pytest

ORIGIN = "http://127.0.0.1:8765"
ASSESSMENTS = "/api/v1/assessments"
SIMULATIONS = "/api/v1/simulations"
COMMERCE = {"task": 1, "scenario_id": "refund-exception", "mode": "offline"}

# Windows asyncio uses a loopback wakeup socket. HTTP requests still use ASGITransport.
ASYNC_MARKS = [pytest.mark.anyio]
if sys.platform == "win32":
    ASYNC_MARKS.append(pytest.mark.allow_hosts(["127.0.0.1", "::1"]))


async def open_session(client: httpx.AsyncClient, path: str = "/") -> dict[str, str]:
    page = await client.get(path)
    assert page.status_code == HTTPStatus.OK
    token = re.search(r'name="csrf-token" content="([^"]+)', page.text)
    assert token, "A new workspace needs a CSRF token for its forms"
    return {"origin": ORIGIN, "x-csrf-token": token[1], "idempotency-key": str(uuid4())}


def assert_public_error(response: httpx.Response, status: HTTPStatus, code: str) -> None:
    """Check the client's recovery contract, not just transport-level rejection."""
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/json")
    error = response.json()
    assert error["code"] == code
    assert UUID(error["error_id"]).version == 4
    assert error["message"]
    assert "location" not in response.headers
    assert response.headers["cache-control"] == "no-store"
