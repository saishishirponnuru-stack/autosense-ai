"""Compose validated assessments with independent deterministic policy."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from time import monotonic
from typing import Protocol
from uuid import uuid4

from .catalog import Catalog, offline_draft, resolve
from .config import Settings, load_settings
from .contracts import (
    AnalysisProvenance,
    AnalysisSource,
    AssessmentError,
    AssessmentRequest,
    DecisionRecord,
    Draft,
    PerformanceMetadata,
)
from .errors import AutoSenseError, InputError
from .policy import VERSION, decisions
from .prompts import VERSIONS
from .simulation import simulate as simulate

log = logging.getLogger("autosense")
APP_VERSION = version("autosense-ai")


@dataclass
class Observation:
    attempts: int = 0
    live_response: bool = False
    returned_model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    provider_ms: int | None = None


class Generator(Protocol):
    async def generate(
        self, catalog: Catalog, settings: Settings, observed: Observation
    ) -> Draft: ...


async def assess(request: AssessmentRequest, provider: Generator | None = None) -> DecisionRecord:
    """Validate the draft before issuing policy; injected generators cannot certify a live run."""
    start = monotonic()
    started_at = datetime.now(UTC)
    catalog = resolve(request.scenario_id)
    if catalog.task != request.task:
        raise InputError()
    production_provider = provider is None
    observed = Observation()
    settings = None
    failure: AutoSenseError | None = None
    draft = None
    try:
        settings = load_settings(request.mode)
        if request.mode == "offline":
            draft = offline_draft(request.scenario_id)
        else:
            if provider is None:
                from .gemini import GeminiProvider

                provider = GeminiProvider()
            before = monotonic()
            try:
                draft = await provider.generate(catalog, settings, observed)
            finally:
                observed.provider_ms = (
                    round((monotonic() - before) * 1000) if observed.attempts else None
                )
        evaluated = decisions(catalog, draft)
    except AutoSenseError as exc:
        failure = exc
    except Exception as exc:
        log.error("event=unexpected exception_type=%s", type(exc).__name__)
        failure = AutoSenseError()
    live = request.mode == "live"
    source: AnalysisSource
    if not live:
        source = "OFFLINE_FIXTURE"
    elif failure:
        source = "FAILED_LIVE_ATTEMPT"
    else:
        source = (
            "LIVE_GEMINI"
            if production_provider and observed.live_response and observed.attempts
            else "TEST_DOUBLE"
        )
    provenance = AnalysisProvenance(
        source=source,
        requested_model=settings.model if settings and live else None,
        returned_model=observed.returned_model,
        prompt_version=VERSIONS[request.task],
        app_version=APP_VERSION,
        policy_version=None if failure else VERSION,
        evidence_version="evidence-v2",
        catalog_version=catalog.context.catalog_version,
        started_at=started_at,
        finished_at=datetime.now(UTC),
    )
    metrics = PerformanceMetadata(
        attempts=observed.attempts,
        duration_ms=round((monotonic() - start) * 1000),
        provider_ms=observed.provider_ms,
        input_tokens=observed.input_tokens,
        output_tokens=observed.output_tokens,
    )
    if failure:
        failure.detail = AssessmentError(
            error_id=uuid4(),
            code=failure.code,
            message=failure.message,
            retryable=failure.retryable,
            task=request.task,
            provenance=provenance,
            performance=metrics,
        )
        log.warning(
            "event=failed id=%s mode=%s code=%s attempts=%d",
            failure.detail.error_id,
            request.mode,
            failure.code,
            observed.attempts,
        )
        raise failure
    if draft is None:
        raise AutoSenseError()
    log.info(
        "event=complete mode=%s attempts=%d duration_ms=%d",
        request.mode,
        observed.attempts,
        metrics.duration_ms,
    )
    return DecisionRecord(
        decisions=evaluated,
        task=request.task,
        record_id=uuid4(),
        concepts=catalog.concepts,
        context=catalog.context,
        analysis=draft,
        evidence=catalog.evidence,
        provenance=provenance,
        performance=metrics,
    )
