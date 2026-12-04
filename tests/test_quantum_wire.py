import json

import pytest
from langchain_core.messages import AIMessage

from autosense.catalog import offline_draft
from autosense.errors import SchemaError
from autosense.quantum_wire import parse_response


@pytest.mark.parametrize(
    ("issue", "expected"),
    [
        ("finish", "finish=MAX_TOKENS; category=incomplete_generation"),
        ("json", "finish=STOP; category=invalid_json"),
        ("adapter", "category=adapter_parse"),
        ("unknown", "low.comparisons.0.ai.?:extra_forbidden"),
        ("empty_evidence", "high.comparisons.2.quantum.evidence_ids:too_short"),
        ("unsafe_text", "medium.basis.text:value_error"),
        ("axis", "category=axis_keys"),
        ("duplicate", "category=duplicate_json_field"),
    ],
)
def test_quantum_diagnostics_do_not_disclose_payload(issue, expected):
    wire = offline_draft("tier-comparison").model_dump()
    private = "private-sentinel"
    for tier in wire.values():
        tier["comparisons"] = {p.pop("axis"): p for p in tier["comparisons"]}
    if issue == "unknown":
        wire["low"]["comparisons"]["fit"]["ai"][private] = private
    if issue == "empty_evidence":
        wire["high"]["comparisons"]["reliability"]["quantum"]["evidence_ids"] = []
    if issue == "unsafe_text":
        wire["medium"]["basis"]["text"] = "<" + private + ">"
    if issue == "axis":
        del wire["high"]["comparisons"]["scale"]
    content = json.dumps(wire)
    if issue == "json":
        content = content[:-2]
    if issue == "duplicate":
        content = '{"low":0,"low":1}'
    msg = AIMessage(
        content=content,
        response_metadata={"finish_reason": "MAX_TOKENS" if issue == "finish" else "STOP"},
    )
    with pytest.raises(SchemaError) as exc:
        parse_response(
            {
                "parsed": wire,
                "parsing_error": RuntimeError(private) if issue == "adapter" else None,
            },
            msg,
        )
    assert expected in exc.value.message and private not in exc.value.message


def test_quantum_prompt_separates_method_from_performance_evidence():
    from autosense.prompts import task_prompt

    message = (
        task_prompt(3)
        .format_messages(scenario="Synthetic workload", references="Registry")[0]
        .content
    )
    assert "No workload measurements are supplied" in message
    assert "a classical solver alone is not an AI comparison" in message
    assert "not as a benchmark" in message


@pytest.mark.parametrize(
    "statement",
    [
        "Classical heuristics scale effectively across thousands of delivery windows.",
        "Deterministic solvers guarantee constraint satisfaction for allocated slots.",
    ],
)
def test_no_unsourced_capacity_or_solver_promises(statement):
    from autosense.catalog import validate_quantum_benchmarks
    from autosense.errors import SemanticError

    draft = offline_draft("tier-comparison")
    validate_quantum_benchmarks(draft)
    pair = draft.medium.comparisons[3]
    draft.medium.comparisons[3] = pair.model_copy(
        update={"ai": pair.ai.model_copy(update={"text": statement})}
    )
    with pytest.raises(SemanticError, match="quantum_unsubstantiated_benchmark"):
        validate_quantum_benchmarks(draft)
