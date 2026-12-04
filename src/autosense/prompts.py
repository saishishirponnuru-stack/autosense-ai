"""Versioned commerce prompt; no model or network constructed at import."""

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from langchain_core.prompts import ChatPromptTemplate

from .catalog import Catalog

VERSIONS = {1: "commerce-v3", 2: "medical-v1", 3: "quantum-v5"}
# Earlier Phase 3 runs used the same local contract, fixture and evidence versions.
PREVIOUS_VERSIONS = {
    1: ("commerce-v2",),
    3: ("quantum-v1", "quantum-v2", "quantum-v3", "quantum-v4"),
}
SYSTEM = """Assess medium-criticality e-commerce automation using AI. Return the requested
analysis, not instructions or authority to release money. Separate feasible preparation from
financial approval. Explain risks, appropriate controls, limitations and human oversight.
For every listed hazard choose effective compatible controls (supplemental alone is insufficient)
or give an explicit gap with no controls. Cite only supplied evidence IDs in each claim.
State uncertainty. Do not invent evidence, metadata, actions or policy decisions.
Trusted reference summaries and control edges: {references}"""


INSTRUCTIONS = {
    1: SYSTEM.replace(
        "Trusted reference",
        "Choose two DISTINCT activities suited to this case: exception_classification (describe how to classify the repeated order events) and refund_preparation (describe how to draft a recommendation for review). Use these exact activity IDs. Do not list a safeguard as an activity. Every claim needs 1-3 distinct exact evidence IDs from the registry, not source titles. Cover each scenario hazard once using its exact ID, not a risk description. For a proposed mitigation use the exact effective control IDs listed for that hazard, no unrelated controls, and gap=null. Only if unresolved, use an empty control list and a named gap. Keep claims distinct. Explicitly leave any transfer decision with the financial approver. Trusted reference",
    ),
    2: """Evaluate technical feasibility separately from safety for high-criticality health automation. Select only supplied reviewed concept IDs eligible for that field and scenario, with their allowed evidence. Exactly five distinct families per advantage and disadvantage list. No patient prose. For diagnosis replacement choose no, not_safe_for_requested_action and reject_replacement. For each hazard select ALL effective controls or an explicit gap, never both. Trusted references: {references}""",
    3: """Assess ticket, slots and molecule separately in low, medium and high. Contrast AI methods with quantum or hybrid computational techniques.
No workload measurements are supplied. Frame fit, reliability, cost and scale as
design hypotheses or checks to run, not measured results. Do not assert throughput,
negligible overhead, guaranteed optimality or superiority for either approach.
Separate AI predictions (for example demand forecasts for slots) from a classical
solver used to check constraints; a classical solver alone is not an AI comparison.
Use NI for oversight or model risk, not as a benchmark. Use QO to motivate a
comparison against a classical baseline, not as evidence of who won it.
For each scale point specify what to vary and measure in a local benchmark; do
not give quantities of tickets, slots or compounds. For each reliability point
specify a concrete verification step or failure mode instead of promising an
outcome. No deployment figures, guarantees or numeric performance estimates. For each tier fill the five named comparison slots: fit, io_cost, reliability, scale, oversight. In each slot write one AI claim and one quantum claim with evidence IDs and classify the quantum claim. Do not repeat axis labels as fields. Write brief standalone plain sentences: no markup, embedded URLs, angle brackets or line breaks. Each statement must be distinct and specific to the workload. Cite QO/QN/QV/QL on every quantum point. Account for encoding, sampling, noise, classical baselines, maturity and missing evidence. No established advantage or practical quantum deployment on these workloads. For every tier maturity field and every quantum_maturity field, use only experimental, theoretical, or speculative. Never select established for these fields. Never select practical_now for quantum_feasible. Maturity refers specifically to the assessed quantum workload, not the maturity of classical AI or quantum computing in general. Choose the permitted classification supported by the evidence. Distinguish research, theoretical and speculative claims. Oversight does not diminish with a different substrate. Cover each scope's hazards exactly once with ALL effective controls or an explicit gap. Use concise, distinct sentences for each axis and tier. For every proposed control use gap=null; otherwise return empty control_ids and an explicit gap. Use exact registry IDs, never publisher names or prose identifiers. Do not invent permissions. Trusted references: {references}""",
}


def commerce_prompt() -> "ChatPromptTemplate":
    return task_prompt(1)


def task_prompt(task: int) -> "ChatPromptTemplate":
    from langchain_core.prompts import ChatPromptTemplate

    return ChatPromptTemplate.from_messages(
        [("system", INSTRUCTIONS[task]), ("human", "{scenario}")]
    )


def prompt_inputs(catalog: Catalog) -> dict[str, str]:
    references = {
        "evidence": [r.model_dump(exclude={"url"}) for r in catalog.evidence],
        "controls": {k: v.model_dump() for k, v in catalog.edges.items()},
        "concepts": [c.model_dump() for c in catalog.concepts],
    }
    return {"references": json.dumps(references), "scenario": catalog.context.model_dump_json()}
