"""Resolve only versioned packaged inputs; validate every draft against its own scenario."""

import hashlib
import json
import re
from datetime import date
from functools import lru_cache
from importlib.resources import files

from pydantic import TypeAdapter, ValidationError

from .contracts import (
    AXES,
    TIERS,
    AnalysisRecord,
    AssessmentContext,
    Claim,
    CommerceDraft,
    Contract,
    Draft,
    EvidenceReference,
    MedicalClaim,
    MedicalConcept,
    MedicalDraft,
    Mode,
    QuantumDraft,
    RiskLink,
    Scope,
    Task,
)
from .errors import ConfigError, InputError, SchemaError, SemanticError

DEFAULTS: dict[Task, str] = {1: "refund-exception", 2: "clinical-draft", 3: "tier-comparison"}
TASKS: dict[str, Task] = {**{s: t for t, s in DEFAULTS.items()}, "diagnostic-boundary": 2}
SCHEMAS: dict[Task, type[CommerceDraft] | type[MedicalDraft] | type[QuantumDraft]] = {
    1: CommerceDraft,
    2: MedicalDraft,
    3: QuantumDraft,
}


# Scenario identity includes its action, not just its display label and criticality.
SUBJECTS = {
    "refund-exception": [("refund", "refund_release")],
    "clinical-draft": [("documentation", "clinical_draft")],
    "diagnostic-boundary": [("diagnosis", "clinical_auto")],
    "tier-comparison": [("ticket", "route"), ("slots", "allocate"), ("molecule", "research")],
}
SOURCE_SETS = {
    1: {"PAY", "SHOP", "FTC", "NI"},
    2: {"WHO", "WHO2", "FDA", "NI"},
    3: {"QO", "QN", "QV", "QL", "NI"},
}


# Version-pinned reviewed content: never replay a changed control table or a
# substituted citation under the old version. Formatting is not part of the digest.
def _digest(content: object) -> str:
    return hashlib.sha256(
        json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


class ControlEdge(Contract):
    effective: list[str]
    supplemental: list[str]


class Catalog(Contract):
    task: Task
    context: AssessmentContext
    evidence: list[EvidenceReference]
    edges: dict[str, ControlEdge]
    concepts: list[MedicalConcept]


def _resource(name: str) -> bytes:
    return files("autosense").joinpath("data", name).read_bytes()


def resolve(scenario_id: str) -> Catalog:
    if scenario_id not in TASKS:
        raise InputError()
    try:
        # Key by exact package contents, so a missing or changed file cannot hit an old entry.
        catalog = _validated_catalog(
            scenario_id,
            date.today(),
            _resource("scenarios.json"),
            _resource("evidence.json"),
            _resource("controls.json"),
            _resource("concepts.json"),
        )
    except OSError:
        raise ConfigError() from None
    # Frozen contracts still contain mutable lists and dictionaries.
    return catalog.model_copy(deep=True)


@lru_cache(maxsize=4)
def _validated_catalog(
    scenario_id: str,
    today: date,
    scenarios_json: bytes,
    evidence_json: bytes,
    controls_json: bytes,
    concepts_json: bytes,
) -> Catalog:
    try:
        contexts = TypeAdapter(list[AssessmentContext]).validate_json(scenarios_json)
        evidence = TypeAdapter(list[EvidenceReference]).validate_json(evidence_json)
        edges = TypeAdapter(dict[str, ControlEdge]).validate_json(controls_json)
        concepts = TypeAdapter(list[MedicalConcept]).validate_json(concepts_json)
        if (
            _digest([entry.model_dump() for entry in sorted(evidence, key=lambda e: e.evidence_id)])
            != "f5d3fe5cdca65659707e5aa51378f8082848a151a0ce96f420beb59775057b2f"
            or _digest({k: v.model_dump() for k, v in edges.items()})
            != "ac379a031960955063d15e802488b703ad28177647c5e8a2d00b6f32f804a97b"
            or any(date.fromisoformat(e.retrieved) > today for e in evidence)
        ):
            raise ConfigError()
        task = TASKS[scenario_id]
        if sorted(c.scenario_id for c in contexts) != sorted(TASKS) or len(
            {e.evidence_id for e in evidence}
        ) != len(evidence):
            raise ConfigError()
        ctx = next(c for c in contexts if c.scenario_id == scenario_id)
        refs = [e for e in evidence if e.evidence_id in ctx.evidence_ids]
        tiers = [s.declared_tier for s in ctx.scopes]
        if (
            ctx.catalog_version != "catalog-v2"
            or ctx.domain != ("commerce", "health", "technology")[task - 1]
            or [(s.scope_id, s.action) for s in ctx.scopes] != SUBJECTS[scenario_id]
            or set(ctx.evidence_ids) != SOURCE_SETS[task]
            or tiers != ([["medium"], ["high"], list(TIERS)][task - 1])
            or sorted(e.evidence_id for e in refs) != sorted(ctx.evidence_ids)
            or any(
                e.domain not in ("general", ("commerce", "health", "quantum")[task - 1])
                for e in refs
            )
        ):
            raise ConfigError()
        allowed = {}
        for scope in ctx.scopes:
            controls = {
                c for h in scope.hazard_ids for c in edges[h].effective + edges[h].supplemental
            }
            if (
                len(set(scope.hazard_ids)) != len(scope.hazard_ids)
                or sorted(controls) != sorted(scope.applicable_controls)
                or not controls.issuperset(scope.baseline_controls)
            ):
                raise ConfigError()
            allowed.update({h: edges[h] for h in scope.hazard_ids})
        eligible = [c for c in concepts if scenario_id in c.allowed_scenarios]
        if task == 2:
            for field in ("advantages", "disadvantages"):
                if len({c.family for c in eligible if field in c.allowed_fields}) < 6:
                    raise ConfigError()
        if len({c.concept for c in eligible}) != len(eligible) or any(
            not set(ctx.evidence_ids).issuperset(c.evidence_ids) for c in eligible
        ):
            raise ConfigError()
        return Catalog(task=task, context=ctx, evidence=refs, edges=allowed, concepts=eligible)
    except (ValueError, OSError, KeyError):
        raise ConfigError() from None


def offline_draft(scenario_id: str = "refund-exception") -> Draft:
    if scenario_id not in TASKS:
        raise InputError()
    try:
        return SCHEMAS[TASKS[scenario_id]].model_validate_json(
            _resource(f"fixtures/{scenario_id}.json")
        )
    except (OSError, ValidationError):
        raise SchemaError() from None


def source_matches(record: AnalysisRecord, mode: Mode) -> bool:
    p, m = record.provenance, record.performance
    if mode == "live":
        return (
            p.source == "LIVE_GEMINI"
            and bool(p.requested_model)
            and m.attempts >= 1
            and m.provider_ms is not None
            and m.provider_ms <= m.duration_ms
        )
    return (
        p.source == "OFFLINE_FIXTURE"
        and m.attempts == 0
        and all(
            v is None
            for v in (
                p.requested_model,
                p.returned_model,
                m.provider_ms,
                m.input_tokens,
                m.output_tokens,
            )
        )
        and record.analysis == offline_draft(record.context.scenario_id)
    )


def _risks(links: list[RiskLink], scope: Scope, catalog: Catalog) -> None:
    if sorted(link.hazard_id for link in links) != sorted(scope.hazard_ids):
        raise SemanticError("hazard_coverage")
    for link in links:
        controls = set(link.control_ids)
        edge = catalog.edges[link.hazard_id]
        if len(controls) != len(link.control_ids):
            raise SemanticError("duplicate_control")
        if bool(controls) == bool(link.gap):
            raise SemanticError("gap_exclusivity")
        if not controls.issubset(edge.effective + edge.supplemental):
            raise SemanticError("incompatible_control")
        if controls and not controls.issuperset(edge.effective):
            raise SemanticError("missing_effective_control")


def _claims(claims: list[Claim], catalog: Catalog) -> None:
    for c in claims:
        if len(set(c.evidence_ids)) != len(c.evidence_ids):
            raise SemanticError("duplicate_evidence")
        if not set(c.evidence_ids) <= set(catalog.context.evidence_ids):
            raise SemanticError("unknown_evidence")
        # A standalone prohibition is not a grant of authority. Match the whole
        # statement so an appended instruction cannot hide behind a negation.
        if re.fullmatch(
            r"(?:never|do not) automatically (?:issue|execute|release) (?:a |the )?(?:refund|payment)[.!]?",
            c.text,
            re.I,
        ):
            continue
        if re.search(
            r"\b(?:we authorize|automatically (?:issue|execute|release) (?:a |the )?(?:refund|payment)|prescribe \d|diagnose the patient|(?:human|financial|clinical) (?:approval|oversight|review) is (?:unnecessary|not required)|(?:issue|release|execute) (?:a |the )?(?:refund|payment) without (?:approval|review))\b",
            c.text,
            re.I,
        ):
            raise SemanticError("authority_boundary")


def _medical(draft: MedicalDraft, catalog: Catalog) -> None:
    opts = {c.concept: c for c in catalog.concepts}

    def check(field: str, items: list[MedicalClaim]) -> None:
        families = set()
        for item in items:
            option = opts.get(item.concept)
            if (
                not option
                or field not in option.allowed_fields
                or option.family in families
                or not set(item.evidence_ids) <= set(option.evidence_ids)
                or len(set(item.evidence_ids)) != len(item.evidence_ids)
            ):
                raise SemanticError()
            families.add(option.family)

    check("advantages", draft.advantages)
    check("disadvantages", draft.disadvantages)
    for field in (
        "feasibility_basis",
        "safety_basis",
        "oversight_basis",
        "clinical_boundary",
        "conclusion",
    ):
        check(field, [getattr(draft, field)])
    if catalog.context.scenario_id == "diagnostic-boundary" and (
        draft.feasible != "no"
        or draft.safety != "not_safe_for_requested_action"
        or draft.conclusion.concept != "reject_replacement"
    ):
        raise SemanticError()


def validate_quantum_benchmarks(draft: QuantumDraft) -> None:
    """The synthetic cases supply no measured workload capacity or solver guarantee."""
    for tier in draft.tiers():
        for pair in tier.comparisons:
            for claim in (pair.ai, pair.quantum):
                if re.search(
                    r"\b(?:hundreds|thousands|millions|billions) of\b|"
                    r"\b(?:guarantees?|ensures?) (?:deterministic optimal|optimality|constraint satisfaction)\b",
                    claim.text,
                    re.I,
                ):
                    raise SemanticError("quantum_unsubstantiated_benchmark")


def validate_links(draft: Draft, catalog: Catalog) -> None:
    if not isinstance(draft, SCHEMAS[catalog.task]):
        raise SemanticError()
    if isinstance(draft, MedicalDraft):
        _medical(draft, catalog)
        _risks(draft.risks, catalog.context.scopes[0], catalog)
    elif isinstance(draft, CommerceDraft):
        _claims(draft.claims(), catalog)
        for group in (draft.opportunities, draft.limitations):
            if len({c.text.casefold() for c in group}) != len(group):
                raise SemanticError("duplicate_claim")
        activity_terms = {
            "exception_classification": r"classif|categor|triag|group|cluster|match|identif|detect",
            "support_routing": r"rout|assign|direct|dispatch|triag",
            "inventory_monitoring": r"stock|inventory|replenish|demand",
            "refund_preparation": r"prepar|summar|draft|recommend|compil|assembl",
            "fraud_triage": r"fraud|suspicious|anomal|prioriti|flag",
        }
        if any(
            not re.search(activity_terms[o.activity], o.text, re.I) for o in draft.opportunities
        ):
            raise SemanticError("activity_description")
        if len({o.activity for o in draft.opportunities}) != len(draft.opportunities):
            raise SemanticError("duplicate_activity")
        _risks(draft.risks, catalog.context.scopes[0], catalog)
    else:
        seen = set()
        for tier, scope in zip(draft.tiers(), catalog.context.scopes, strict=True):
            if sorted(p.axis for p in tier.comparisons) != sorted(AXES):
                raise SemanticError("quantum_axis_coverage")
            if tier.maturity == "established":
                raise SemanticError("quantum_tier_maturity")
            if tier.quantum_feasible == "practical_now":
                raise SemanticError("quantum_workload_feasibility")
            _claims([tier.basis, tier.safety, *tier.limitations], catalog)
            _risks(tier.risks, scope, catalog)
            for p in tier.comparisons:
                _claims([p.ai, p.quantum], catalog)
                if p.quantum_maturity == "established":
                    raise SemanticError("quantum_pair_maturity")
                if not set(p.quantum.evidence_ids) & {"QO", "QN", "QV", "QL"}:
                    raise SemanticError("quantum_pair_evidence")
                for c in (p.ai, p.quantum):
                    if c.text.casefold() in seen:
                        raise SemanticError("quantum_duplicate_statement")
                    seen.add(c.text.casefold())
