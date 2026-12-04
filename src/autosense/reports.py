"""Portable, deterministic projections. No filesystem access or generation."""

import json
import re

from .contracts import (
    AXES,
    TIERS,
    AnalysisRecord,
    Claim,
    CommerceDraft,
    DecisionRecord,
    MedicalClaim,
    MedicalDraft,
    Opportunity,
    PolicyDecision,
    RiskLink,
    SimulationRecord,
)
from .policy import RESIDUAL

BOUNDARY = "No patient-specific diagnosis, prescribing, treatment instructions or autonomous clinical decisions."


def claim(c: Claim) -> str:
    prefix = c.activity.replace("_", " ") + ": " if isinstance(c, Opportunity) else ""
    return prefix + c.text + " [" + ", ".join(c.evidence_ids) + "]"


def risks(links: list[RiskLink]) -> list[str]:
    return [
        f"{link.hazard_id}: proposed {', '.join(link.control_ids) or link.gap}. Residual: {RESIDUAL[link.hazard_id]}"
        for link in links
    ]


def policy_sections(label: str, decision: PolicyDecision) -> dict[str, list[str]]:
    oversight = decision.oversight
    return {
        label + " decision": [
            f"Inherent tier: {decision.inherent_tier}; eligibility: {decision.eligibility}.",
            f"Oversight: {oversight.role} / {oversight.duty}. {oversight.basis}",
        ],
        label + " risk ledger": [
            f"{r.hazard_id}: {r.failure} Owner: {r.owner}; affected: {r.affected_party}. Proposed: {', '.join(r.proposed_controls) or r.gap}; assumed active: {', '.join(r.active_controls) or 'none'}. Exposure: {r.exposure}. {r.note} Residual: {r.residual}"
            for r in decision.risks
        ],
        label + " decision trace": [
            f"{s.rule_id}: {', '.join(s.facts)} -> {s.restriction}. {s.reason}"
            for s in decision.trace
        ],
    }


def sections(r: AnalysisRecord) -> dict[str, list[str]]:
    a = r.analysis
    out = {
        "Scenario": [r.context.title, r.context.description, *r.context.assumptions],
        "Policy status": [
            "Authorization: not_evaluated. Advisory analysis only; no policy decision or real action."
        ],
    }
    if isinstance(a, CommerceDraft):
        out.update(
            {
                "Executive summary": [claim(a.executive)],
                "Feasibility": [a.feasible, claim(a.feasibility_basis)],
                "Approach": [a.approach],
                "Automation opportunities": list(map(claim, a.opportunities)),
                "Limitations": list(map(claim, a.limitations)),
                "Risks and proposed controls": risks(a.risks),
                "Oversight": [claim(a.oversight_basis)],
                "Conclusion": [claim(a.conclusion)],
            }
        )
    elif isinstance(a, MedicalDraft):
        concepts = {c.concept: c.statement for c in r.concepts}

        def medical(c: MedicalClaim) -> str:
            return concepts[c.concept] + " [" + ", ".join(c.evidence_ids) + "]"

        out.update(
            {
                "Technical feasibility": [a.feasible, medical(a.feasibility_basis)],
                "Safety": [a.safety, medical(a.safety_basis)],
                "Advantages": list(map(medical, a.advantages)),
                "Disadvantages": list(map(medical, a.disadvantages)),
                "Risks and proposed controls": risks(a.risks),
                "Oversight": [medical(a.oversight_basis)],
                "Clinical boundary": [BOUNDARY, medical(a.clinical_boundary)],
                "Conclusion": [medical(a.conclusion)],
            }
        )
    else:
        for label, tier in zip(TIERS, a.tiers(), strict=True):
            out[label + " feasibility"] = [
                tier.quantum_feasible,
                claim(tier.basis),
                "Recommended approach: " + tier.approach,
                "Quantum maturity: " + tier.maturity,
            ]
            pairs = sorted(tier.comparisons, key=lambda p: AXES.index(p.axis))
            out[label + " AI"] = [p.axis + ": " + claim(p.ai) for p in pairs]
            out[label + " quantum"] = [
                f"{p.axis} ({p.quantum_maturity}): " + claim(p.quantum) for p in pairs
            ]
            out[label + " limitations"] = [claim(c) for c in tier.limitations]
            out[label + " safety and oversight"] = [claim(tier.safety)]
            out[label + " risks and proposed controls"] = risks(tier.risks)
    if isinstance(r, DecisionRecord):
        out["Policy status"] = [
            "Evaluated under policy-v1. Conditional ceilings for synthetic work only. No real-world authorization is granted."
        ]
        for decision in r.decisions:
            out.update(policy_sections(decision.scope_id, decision))
    out["Curated evidence"] = [
        f"{e.evidence_id}: {e.title} ({e.publisher}), {e.url} — {e.supported_claim} Limit: {e.limitations}"
        for e in r.evidence
    ]
    out["Run details"] = [
        f"{k}: {v if v is not None else 'unavailable'}"
        for model in (r.provenance, r.performance)
        for k, v in model.model_dump(mode="json").items()
    ]
    return out


def render(r: AnalysisRecord) -> dict[str, bytes]:
    content = sections(r)
    envelope: dict[str, object] = {
        "record": r.model_dump(mode="json"),
        "context": r.context.model_dump(),
        "evidence": [e.model_dump() for e in r.evidence],
        "concepts": [c.model_dump() for c in r.concepts],
        "residuals": {h: RESIDUAL[h] for s in r.context.scopes for h in s.hazard_ids},
        "clinical_boundary": BOUNDARY if r.task == 2 else None,
    }
    title = f"Task {r.task} | {r.context.scenario_id} | {r.provenance.source}"
    return _formats(title, content, envelope)


def _formats(
    title: str, content: dict[str, list[str]], envelope: dict[str, object]
) -> dict[str, bytes]:
    result = {"json": (json.dumps(envelope, indent=2, ensure_ascii=False) + "\n").encode()}
    for fmt in ("md", "txt"):
        lines = [("# " if fmt == "md" else "") + title]
        for heading, items in content.items():
            lines.extend(["", ("## " if fmt == "md" else "") + heading])
            for item in items:
                if fmt == "md":
                    item = re.sub(r"([\\`*_{}\[\]()#+!|~<>])", r"\\\1", item)
                lines.append("- " + item)
        result[fmt] = ("\n".join(lines) + "\n").encode()
    return result


def render_comparison(r: SimulationRecord) -> dict[str, bytes]:
    content = {
        "Hypothetical comparison": [
            r.context.title,
            r.context.description,
            *r.context.assumptions,
            f"Baseline: {r.parent_record_id or 'Catalog scenario'}; selected controls (replacement set): {', '.join(r.selected_controls) or 'none'}. No real action or approval.",
            f"Disposition: {r.baseline.eligibility} -> {r.revised.eligibility}.",
            f"Changed hazards: {', '.join(r.changed_hazards) or 'none'}; changed rules: {', '.join(r.changed_rules) or 'none'}.",
        ],
        **policy_sections("Baseline", r.baseline),
        **policy_sections("Revised", r.revised),
        "Curated evidence": [
            f"{e.evidence_id}: {e.title} — {e.url}. {e.supported_claim} Limit: {e.limitations}"
            for e in r.evidence
        ],
        "Run details": [
            f"{k}: {v if v is not None else 'unavailable'}"
            for model in (r.provenance, r.performance)
            for k, v in model.model_dump(mode="json").items()
        ],
    }
    return _formats(
        f"Simulation | {r.scenario_id} / {r.scope_id} | POLICY_ONLY",
        content,
        {
            "record": r.model_dump(mode="json"),
            "context": r.context.model_dump(),
            "evidence": [e.model_dump() for e in r.evidence],
            "concepts": [],
        },
    )


def check_counts(task: int, data: bytes, fmt: str) -> bool:
    lines = data.decode().splitlines()
    headings = (
        ["Advantages", "Disadvantages"]
        if task == 2
        else [t + " " + s for t in TIERS for s in ("AI", "quantum")]
        if task == 3
        else []
    )
    for h in headings:
        title = ("## " if fmt == "md" else "") + h
        if lines.count(title) != 1:
            return False
        i = lines.index(title) + 1
        bullets = 0
        for line in lines[i:]:
            if not line.startswith("- "):
                break
            bullets += 1
        if bullets != 5:
            return False
    return True
