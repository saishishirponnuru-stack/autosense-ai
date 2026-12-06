"""Async clients drive ASGI streams and cancellation on the app's loop, without a server.
Each test owns a fresh app; the visitor shares its store, but not its cookies.
"""

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI

from autosense.web.app import create_app

from .support import ORIGIN, open_session


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def app() -> FastAPI:
    return create_app()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=ORIGIN, transport=httpx.ASGITransport(app=app)) as owner:
        yield owner


@pytest.fixture
async def visitor(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=ORIGIN, transport=httpx.ASGITransport(app=app)) as other:
        yield other


@pytest.fixture
async def headers(client: httpx.AsyncClient) -> dict[str, str]:
    return await open_session(client)
