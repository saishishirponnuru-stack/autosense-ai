"""The only external generation boundary. One transport permit per application attempt."""

import asyncio
import json
import logging
import math
import os
import re
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http import HTTPStatus
from time import monotonic

import httpx
from langchain_core.messages import AIMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langsmith import tracing_context
from pydantic import ValidationError

from .catalog import SCHEMAS, Catalog, validate_quantum_benchmarks
from .config import Settings
from .contracts import Draft
from .errors import (
    AutoSenseError,
    ConfigError,
    ProviderAuth,
    ProviderModel,
    ProviderQuota,
    ProviderRate,
    ProviderRefused,
    ProviderSchema,
    ProviderTimeout,
    ProviderUnavailable,
    SchemaError,
)
from .prompts import prompt_inputs, task_prompt
from .quantum_wire import generation_schema, parse_response
from .service import Observation

HOST = "generativelanguage.googleapis.com"
DEADLINE_SECONDS = 65.0
MAX_RESPONSE_BYTES = 262144
BLOCKED_FINISH_REASONS = {"SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "RECITATION"}


def _retry_delay(header: str | None) -> float | None:
    if not header:
        return None
    try:
        delay = float(header)
    except ValueError:
        try:
            delay = (parsedate_to_datetime(header) - datetime.now(UTC)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return None
    return max(0.0, delay) if math.isfinite(delay) else None


def _http_error(response: httpx.Response) -> AutoSenseError:
    status = response.status_code
    if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
        return ProviderAuth()
    if status == HTTPStatus.TOO_MANY_REQUESTS:
        delay = _retry_delay(response.headers.get("retry-after"))
        details = response.text.casefold()
        if (
            "perday" in details
            or "per day" in details
            or "daily" in details
            or "billing" in details
        ):
            return ProviderQuota()
        if delay is not None or "perminute" in details or "per minute" in details:
            error = ProviderRate()
            error.retry_after = delay
            return error
        return ProviderQuota()  # ambiguous quota; do not retry
    if status in (
        HTTPStatus.INTERNAL_SERVER_ERROR,
        HTTPStatus.BAD_GATEWAY,
        HTTPStatus.SERVICE_UNAVAILABLE,
        HTTPStatus.GATEWAY_TIMEOUT,
    ):
        transient = ProviderUnavailable()
        transient.retry_after = _retry_delay(response.headers.get("retry-after"))
        return transient
    if status == HTTPStatus.REQUEST_TIMEOUT:
        return ProviderTimeout()
    if (
        status == HTTPStatus.BAD_REQUEST
        and "too many states for serving" in response.text.casefold()
        and "invalid_argument" in response.text.casefold()
    ):
        return ProviderSchema()
    if status == HTTPStatus.BAD_REQUEST and "api_key_invalid" in response.text.casefold():
        return ProviderAuth()
    return (
        ProviderModel()
        if status in (HTTPStatus.BAD_REQUEST, HTTPStatus.NOT_FOUND)
        else AutoSenseError()
    )


@asynccontextmanager
async def _closing(close: Callable[[], Awaitable[None]], resource: str) -> AsyncIterator[None]:
    """Always attempt release. Only turn a close failure into INTERNAL after a successful body."""
    try:
        yield
    finally:
        close_failed = False
        try:
            await close()
        except Exception as exc:
            logging.getLogger("autosense").error(
                "event=cleanup_failed resource=%s exception_type=%s", resource, type(exc).__name__
            )
            close_failed = True
    if close_failed:
        raise AutoSenseError()


class GenerationTransport(httpx.AsyncBaseTransport):
    """Count real outbound handoffs; prevent SDK-level retries, redirects and foreign destinations."""

    def __init__(
        self,
        inner: httpx.AsyncBaseTransport,
        observed: Observation,
        limit: int,
        *,
        owns_inner: bool = True,
    ):
        self._owns_inner = owns_inner
        self._closed = False
        self.inner = inner
        self.observed = observed
        self.limit = limit
        self.permit = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        if not (
            not self._closed
            and self.permit
            and self.observed.attempts < self.limit
            and url.scheme == "https"
            and url.host == HOST
            and url.port in (None, 443)
            and request.method == "POST"
            and url.path.endswith(":generateContent")
        ):
            raise ConfigError()
        self.permit = False
        self.observed.attempts += 1
        response = await self.inner.handle_async_request(request)
        async with _closing(response.aclose, "response"):
            data = bytearray()
            async for chunk in response.aiter_bytes():
                if len(data) + len(chunk) > MAX_RESPONSE_BYTES:
                    raise SchemaError()
                data.extend(chunk)
            # The SDK still needs a readable response after this stream is closed.
            buffered = httpx.Response(
                response.status_code,
                content=bytes(data),
                request=request,
                headers={
                    "content-type": "application/json",
                    "retry-after": response.headers.get("retry-after", ""),
                },
            )
            if not buffered.is_success:
                raise _http_error(buffered)
            _observe_envelope(buffered.content, self.observed)
            return buffered

    def close(self) -> None:
        """SDK also attaches this transport to its unused synchronous client."""

    async def aclose(self) -> None:
        if not self._closed:
            self._closed = True
            if self._owns_inner:
                await self.inner.aclose()


def _unique_fields(items: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(items)
    if len(fields) != len(items):
        raise SchemaError()
    return fields


def _observe_envelope(content: bytes, observed: Observation) -> None:
    """Check wire types before SDK coercion or diagnostics can expose an unsafe response."""
    try:
        body = json.loads(content, object_pairs_hook=_unique_fields)
    except (ValueError, RecursionError):
        raise SchemaError() from None
    if not isinstance(body, dict):
        raise SchemaError()
    usage = body.get("usageMetadata")
    if usage is None:
        usage = {}
    if not isinstance(usage, dict):
        raise SchemaError()
    counts = usage.get("promptTokenCount"), usage.get("candidatesTokenCount")
    if any(value is not None and (type(value) is not int or value < 0) for value in counts):
        raise SchemaError()
    returned_model = body.get("modelVersion")
    if returned_model is not None and (
        not isinstance(returned_model, str) or not re.fullmatch(r"[\w./-]{1,120}", returned_model)
    ):
        raise SchemaError()
    observed.input_tokens, observed.output_tokens = counts
    observed.returned_model = returned_model
    feedback = body.get("promptFeedback")
    if feedback is None:
        feedback = {}
    if not isinstance(feedback, dict):
        raise SchemaError()
    block_reason = feedback.get("blockReason")
    if block_reason is not None and not isinstance(block_reason, str):
        raise SchemaError()
    if block_reason and block_reason != "BLOCK_REASON_UNSPECIFIED":
        raise ProviderRefused()
    candidates = body.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise SchemaError()
    for candidate in candidates:
        if not isinstance(candidate, dict) or not isinstance(candidate.get("finishReason"), str):
            raise SchemaError()
        if candidate["finishReason"] in BLOCKED_FINISH_REASONS:
            raise ProviderRefused()


class GeminiProvider:
    """One SDK client and gated transport per assessment; injected transports are borrowed."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self._transport = transport

    async def generate(self, catalog: Catalog, settings: Settings, observed: Observation) -> Draft:
        if not settings.key or os.environ.get("GOOGLE_GENAI_HTTP_CLIENT", "auto") not in (
            "",
            "auto",
            "httpx",
        ):
            raise ConfigError()
        deadline = monotonic() + DEADLINE_SECONDS
        # The SDK constructs sync, async and websocket clients. Reuse only the TLS trust
        # configuration within this assessment, not a socket pool, credential or permit.
        if os.environ.get("SSLKEYLOGFILE"):
            raise ConfigError()
        tls = httpx.create_ssl_context(trust_env=False)
        transport = GenerationTransport(
            self._transport
            if self._transport is not None
            else httpx.AsyncHTTPTransport(verify=tls, retries=0, trust_env=False),
            observed,
            settings.max_attempts,
            owns_inner=self._transport is None,
        )
        cleanup = AsyncExitStack()
        cleanup.push_async_callback(transport.aclose)
        async with _closing(cleanup.aclose, "client"):
            model = ChatGoogleGenerativeAI(
                model=settings.model,
                api_key=settings.key,
                vertexai=False,
                client_options={"api_endpoint": f"https://{HOST}"},
                client_args={
                    "transport": transport,
                    "trust_env": False,
                    "follow_redirects": False,
                    "verify": tls,
                    "ssl": tls,
                },
                timeout=settings.timeout,
                max_retries=1,
                max_tokens=8192,
                streaming=False,
                cache=False,
            )
            if model.client is not None:
                cleanup.callback(model.client.close)
                cleanup.push_async_callback(model.client.aio.aclose)
            return await self._invoke(catalog, settings, model, transport, observed, deadline)

    async def _invoke(
        self,
        catalog: Catalog,
        settings: Settings,
        model: ChatGoogleGenerativeAI,
        transport: GenerationTransport,
        observed: Observation,
        deadline: float,
    ) -> Draft:
        schema = SCHEMAS[catalog.task]
        chain = task_prompt(catalog.task) | model.with_structured_output(
            generation_schema(catalog.context.evidence_ids) if catalog.task == 3 else schema,
            method="json_schema",
            include_raw=True,
        )
        inputs = prompt_inputs(catalog)
        with tracing_context(enabled=False):
            for attempt in range(settings.max_attempts):
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise ProviderTimeout()
                transport.permit = True
                try:
                    async with asyncio.timeout(min(settings.timeout, remaining)):
                        result = await chain.ainvoke(inputs)
                    break
                except (httpx.TimeoutException, TimeoutError):
                    failure: AutoSenseError = ProviderTimeout()
                except ValidationError:
                    raise SchemaError() from None
                except httpx.TransportError:
                    failure = ProviderUnavailable()
                except AutoSenseError as exc:
                    failure = exc
                delay = (
                    failure.retry_after
                    if failure.retry_after is not None
                    else (250 + secrets.randbelow(751)) / 1000
                )
                if (
                    not failure.retryable
                    or attempt + 1 >= settings.max_attempts
                    or delay >= deadline - monotonic()
                ):
                    raise failure
                logging.getLogger("autosense").info(
                    "event=retry code=%s attempts=%d", failure.code, observed.attempts
                )
                await asyncio.sleep(delay)
        if not isinstance(result, dict):
            raise SchemaError()
        raw = result.get("raw")
        if not isinstance(raw, AIMessage):
            raise SchemaError()
        reason = raw.response_metadata.get("finish_reason")
        if reason in BLOCKED_FINISH_REASONS or raw.response_metadata.get("prompt_feedback", {}).get(
            "block_reason"
        ):
            raise ProviderRefused()
        if catalog.task == 3:
            quantum = parse_response(result, raw)
            validate_quantum_benchmarks(quantum)
            observed.live_response = self._transport is None
            return quantum
        if (
            reason != "STOP"
            or result.get("parsing_error")
            or not isinstance(result.get("parsed"), schema)
        ):
            raise SchemaError()
        # LangChain parsers can repair partial JSON; require the exact wire text too.
        try:
            draft = schema.model_validate(json.loads(raw.text, object_pairs_hook=_unique_fields))
        except (ValidationError, ValueError):
            raise SchemaError() from None
        observed.live_response = self._transport is None
        return draft
