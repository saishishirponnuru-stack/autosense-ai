"""Pure policy-v1 evaluator. Generated claims and technology choices do not set floors."""

from collections.abc import Mapping
from typing import Final

from .catalog import Catalog, ControlEdge, validate_links
from .contracts import (
    Draft,
    Eligibility,
    OversightRequirement,
    PolicyDecision,
    QuantumDraft,
    RiskItem,
    RiskLink,
    Scope,
    Tier,
    TraceStep,
)
from .errors import PolicyError

VERSION: Final = "policy-v1"
RESTRICTIONS: tuple[Eligibility, ...] = (
    "bounded",
    "monitored",
    "approval_required",
    "advisory_only",
    "not_recommended",
)
RESIDUAL = {
    "duplicate_payment": "Distinct or incorrectly keyed payments can still duplicate an effect.",
    "unauthorized_release": "An incorrect approver or compromised procedure can defeat a gate.",
    "excess_data": "Unintended access remains possible.",
    "wrong_decision": "A reviewer may accept an incorrect recommendation.",
    "omission": "The reviewer may also miss a missing fact.",
    "overreliance": "Automation bias can persist despite independent review.",
    "wrong_queue": "Some tickets may still require reassignment.",
    "incorrect_allocation": "Forecast error can persist after reconciliation.",
    "stale_inputs": "Data may change after the check.",
    "model_mismatch": "A small benchmark does not establish scalable advantage.",
}
# Accountable owner, affected party, and the failure that the control addresses.
HAZARDS = {
    "duplicate_payment": ("finance", "customer", "A repeated event triggers a second payment."),
    "unauthorized_release": (
        "finance",
        "customer",
        "Funds are released without an authorized approver.",
    ),
    "excess_data": (
        "privacy lead",
        "data subject",
        "More sensitive information is processed than necessary.",
    ),
    "wrong_decision": ("reviewer", "customer", "An incorrect recommendation is accepted."),
    "omission": ("clinician", "care team", "A material source fact is absent from a draft."),
    "overreliance": (
        "reviewer",
        "downstream decision maker",
        "The output is trusted without independent checks.",
    ),
    "wrong_queue": ("operations", "customer", "A ticket is routed to the wrong queue."),
    "incorrect_allocation": (
        "operations",
        "merchant",
        "A proposed allocation violates an operational constraint.",
    ),
    "stale_inputs": ("operations", "merchant", "The allocation relies on an obsolete snapshot."),
    "model_mismatch": (
        "research lead",
        "downstream team",
        "The research model does not represent the intended problem.",
    ),
}


def classify(scope: Scope) -> tuple[Tier, list[str]]:
    high = [
        ("impact", scope.impact == "severe"),
        ("harm", scope.harm == "direct"),
        ("money", scope.money == "unbounded"),
        ("action", scope.action == "clinical_auto"),
    ]
    medium = [
        ("impact", scope.impact == "material"),
        ("harm", scope.harm == "indirect"),
        ("money", scope.money == "bounded"),
        ("recovery", scope.recovery != "easy"),
        ("data", scope.data == "sensitive"),
        ("action", scope.action == "refund_release"),
    ]
    facts = [f"declared_tier={scope.declared_tier}"] + [
        f"{key}={getattr(scope, key)}" for key, matched in high + medium if matched
    ]
    if scope.declared_tier == "unknown":
        return "unknown", facts
    if scope.declared_tier == "high" or any(match for _, match in high):
        return "high", facts
    if scope.declared_tier == "medium" or any(match for _, match in medium):
        return "medium", facts
    return "low", facts


def _ledger(
    scope: Scope,
    edges: Mapping[str, ControlEdge],
    selected: list[str],
    proposals: list[RiskLink] | None,
) -> list[RiskItem]:
    ids = set(scope.hazard_ids)
    if len(ids) != len(scope.hazard_ids) or not ids <= edges.keys() or not ids <= HAZARDS.keys():
        raise PolicyError()
    compatible = {control for h in ids for control in edges[h].effective + edges[h].supplemental}
    if sorted(compatible) != sorted(scope.applicable_controls) or any(
        len(set(group)) != len(group) or not set(group) <= compatible
        for group in (scope.baseline_controls, selected)
    ):
        raise PolicyError()
    by_id = {link.hazard_id: link for link in proposals or []}
    if proposals is not None and sorted(link.hazard_id for link in proposals) != sorted(ids):
        raise PolicyError()
    rows = []
    for h in sorted(ids):
        edge = edges[h]
        required = set(edge.effective)
        aids = set(edge.supplemental)
        if len(required | aids) != len(edge.effective) + len(edge.supplemental):
            raise PolicyError()
        link = by_id.get(h)
        proposed = sorted(link.control_ids if link else required)
        gap = link.gap if link else None if proposed else "no_effective_control"
        if (
            bool(proposed) == bool(gap)
            or len(set(proposed)) != len(proposed)
            or not set(proposed) <= required | aids
            or (proposed and (not required or not required <= set(proposed)))
        ):
            raise PolicyError()
        active = sorted(set(selected) & (required | aids))
        reduced = bool(required) and required.issubset(active)
        owner, party, failure = HAZARDS[h]
        if scope.action.startswith("clinical") and h in ("wrong_decision", "overreliance"):
            owner, party = "clinical reviewer", "care team"
        if scope.action == "research" and h == "overreliance":
            owner = "research lead"
        note = "Required control set assumed present." if reduced else "Not adequately controlled."
        if "audit" in active:
            note += " Audit records events; it does not independently reduce this exposure."
        if "amount_limit" in active:
            note += " An amount limit constrains size, not release authority."
        rows.append(
            RiskItem(
                hazard_id=h,
                owner=owner,
                affected_party=party,
                failure=failure,
                proposed_controls=proposed,
                gap=gap,
                active_controls=active,
                exposure="reduced" if reduced else "open",
                residual=RESIDUAL[h],
                note=note,
            )
        )
    return rows


def evaluate(
    scope: Scope,
    edges: Mapping[str, ControlEdge],
    selected: list[str],
    proposals: list[RiskLink] | None = None,
) -> PolicyDecision:
    risks = _ledger(scope, edges, selected, proposals)
    tier, drivers = classify(scope)
    trace = []

    def floor(rule: str, restriction: Eligibility, facts: list[str], reason: str) -> None:
        trace.append(TraceStep(rule_id=rule, restriction=restriction, facts=facts, reason=reason))

    floor(
        "p01",
        "bounded",
        drivers,
        "Default ceiling for the scoped hypothetical action; inherent consequences do not change with controls.",
    )
    if tier != "low":
        floor(
            "p02",
            "monitored" if tier == "medium" else "advisory_only",
            [f"inherent_tier={tier}"],
            "Consequence floor applies.",
        )
    if scope.facts == "uncertain":
        floor(
            "p03",
            "advisory_only",
            ["facts=uncertain"],
            "Material facts or dependencies are uncertain.",
        )
    if scope.action in ("clinical_auto", "clinical_draft"):
        floor(
            "p04",
            "not_recommended" if scope.action == "clinical_auto" else "advisory_only",
            [f"action={scope.action}"],
            "Clinical decisions remain with an independent clinician.",
        )
    if scope.action == "refund_release":
        floor(
            "p05",
            "approval_required",
            ["action=refund_release"],
            "Financial approval is separately required; no safeguard grants release authority.",
        )
    opened = [r.hazard_id for r in risks if r.exposure == "open"]
    if opened:
        floor(
            "p06",
            "approval_required" if "incorrect_allocation" in opened else "monitored",
            [f"open={h}" for h in opened],
            "Open allocation errors require approval; other open exposures require monitoring.",
        )
    if scope.reviewer == "absent" and len(trace) > 1:
        floor(
            "p07",
            "not_recommended",
            ["reviewer=absent"],
            "The required accountable reviewer is unavailable.",
        )
    eligibility = max((s.restriction for s in trace), key=RESTRICTIONS.index)
    roles = {
        "clinical_draft": "clinical_reviewer",
        "clinical_auto": "clinical_reviewer",
        "refund_release": "financial_approver",
        "research": "research_reviewer",
    }
    role = "none" if eligibility == "bounded" else roles.get(scope.action, "operator")
    oversight = OversightRequirement.model_validate(
        {
            "role": role,
            "duty": {
                "bounded": "none",
                "monitored": "monitor",
                "approval_required": "approve",
                "advisory_only": "review",
                "not_recommended": "stop",
            }[eligibility],
            "basis": f"Most restrictive applicable rule floor; reviewer={scope.reviewer}. This is not a signoff.",
        }
    )
    return PolicyDecision(
        scope_id=scope.scope_id,
        inherent_tier=tier,
        eligibility=eligibility,
        oversight=oversight,
        risks=risks,
        trace=trace,
    )


def decisions(catalog: Catalog, draft: Draft) -> list[PolicyDecision]:
    validate_links(draft, catalog)
    groups = (
        [tier.risks for tier in draft.tiers()] if isinstance(draft, QuantumDraft) else [draft.risks]
    )
    return [
        evaluate(scope, catalog.edges, scope.baseline_controls, links)
        for scope, links in zip(catalog.context.scopes, groups, strict=True)
    ]
