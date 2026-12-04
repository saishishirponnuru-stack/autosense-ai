"""Local counterfactuals over one catalog scope. Parent lookup is caller/session scoped."""

from collections.abc import Mapping
from datetime import UTC, datetime
from importlib.metadata import version
from time import monotonic
from uuid import UUID, uuid4

from .catalog import resolve, source_matches
from .contracts import (
    ComparisonProvenance,
    DecisionRecord,
    PerformanceMetadata,
    RiskLink,
    SimulationRecord,
    SimulationRequest,
)
from .errors import InputError, PolicyError
from .policy import VERSION, decisions, evaluate


def replay_comparison(
    record: SimulationRecord, session_records: Mapping[UUID, DecisionRecord] | None = None
) -> None:
    request = SimulationRequest(
        scenario_id=record.scenario_id,
        scope_id=record.scope_id,
        parent_record_id=record.parent_record_id,
        selected_controls=record.selected_controls,
    )
    expected = simulate(request, session_records)
    # Identity and observed local timings vary; the substantive record must reproduce exactly.
    volatile = {"comparison_id", "performance", "provenance"}
    provenance = record.provenance
    metrics = record.performance
    if (
        record.model_dump(exclude=volatile) != expected.model_dump(exclude=volatile)
        or provenance.catalog_version != expected.provenance.catalog_version
        or provenance.evidence_version != expected.provenance.evidence_version
        or provenance.policy_version != VERSION
        or provenance.source != "POLICY_ONLY"
        or not provenance.started_at.tzinfo
        or not provenance.finished_at.tzinfo
        or provenance.started_at > provenance.finished_at
        or metrics.attempts != 0
        or any(
            v is not None
            for v in (metrics.provider_ms, metrics.input_tokens, metrics.output_tokens)
        )
    ):
        raise PolicyError()


def simulate(
    request: SimulationRequest, session_records: Mapping[UUID, DecisionRecord] | None = None
) -> SimulationRecord:
    start = monotonic()
    started_at = datetime.now(UTC)
    catalog = resolve(request.scenario_id)
    context = catalog.context
    scope = next((s for s in context.scopes if s.scope_id == request.scope_id), None)
    if (
        scope is None
        or len(set(request.selected_controls)) != len(request.selected_controls)
        or not set(request.selected_controls) <= set(scope.applicable_controls)
    ):
        raise InputError()
    proposals = None
    if request.parent_record_id is not None:
        parent = (session_records or {}).get(request.parent_record_id)
        if (
            parent is None
            or parent.record_id != request.parent_record_id
            or parent.context != context
            or parent.task != catalog.task
        ):
            raise InputError()
        if (
            not source_matches(
                parent, "live" if parent.provenance.source == "LIVE_GEMINI" else "offline"
            )
            or parent.provenance.policy_version != VERSION
            or parent.provenance.catalog_version != context.catalog_version
            or parent.provenance.evidence_version != "evidence-v2"
            or parent.evidence != catalog.evidence
            or parent.concepts != catalog.concepts
            or parent.decisions != decisions(catalog, parent.analysis)
        ):
            raise PolicyError()
        decision = next(d for d in parent.decisions if d.scope_id == scope.scope_id)
        proposals = [
            RiskLink(hazard_id=r.hazard_id, control_ids=r.proposed_controls, gap=r.gap)
            for r in decision.risks
        ]
    baseline = evaluate(scope, catalog.edges, scope.baseline_controls, proposals)
    revised = evaluate(scope, catalog.edges, request.selected_controls, proposals)
    old = {s.rule_id: s for s in baseline.trace}
    new = {s.rule_id: s for s in revised.trace}
    return SimulationRecord(
        comparison_id=uuid4(),
        parent_record_id=request.parent_record_id,
        scenario_id=context.scenario_id,
        scope_id=scope.scope_id,
        context=context,
        evidence=catalog.evidence,
        selected_controls=sorted(request.selected_controls),
        baseline=baseline,
        revised=revised,
        changed_hazards=[
            b.hazard_id for b, r in zip(baseline.risks, revised.risks, strict=True) if b != r
        ],
        changed_rules=sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k)),
        provenance=ComparisonProvenance(
            policy_version=VERSION,
            catalog_version=context.catalog_version,
            evidence_version="evidence-v2",
            app_version=version("autosense-ai"),
            started_at=started_at,
            finished_at=datetime.now(UTC),
        ),
        performance=PerformanceMetadata(
            attempts=0,
            duration_ms=round((monotonic() - start) * 1000),
            provider_ms=None,
            input_tokens=None,
            output_tokens=None,
        ),
    )
