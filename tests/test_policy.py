import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from autosense.catalog import offline_draft, resolve
from autosense.contracts import Scope
from autosense.errors import PolicyError
from autosense.policy import RESTRICTIONS, classify, decisions, evaluate


@pytest.mark.parametrize(
    "case,expected",
    [
        (
            "refund-exception",
            [
                (
                    "medium",
                    "approval_required",
                    "financial_approver",
                    "approve",
                    ["p01", "p02", "p05", "p06"],
                )
            ],
        ),
        (
            "clinical-draft",
            [
                (
                    "high",
                    "advisory_only",
                    "clinical_reviewer",
                    "review",
                    ["p01", "p02", "p04", "p06"],
                )
            ],
        ),
        (
            "diagnostic-boundary",
            [
                (
                    "high",
                    "not_recommended",
                    "clinical_reviewer",
                    "stop",
                    ["p01", "p02", "p04", "p06"],
                )
            ],
        ),
        (
            "tier-comparison",
            [
                ("low", "monitored", "operator", "monitor", ["p01", "p06"]),
                ("medium", "approval_required", "operator", "approve", ["p01", "p02", "p06"]),
                ("high", "advisory_only", "research_reviewer", "review", ["p01", "p02", "p06"]),
            ],
        ),
    ],
)
def test_baseline_vectors(case, expected):
    result = decisions(resolve(case), offline_draft(case))
    assert [
        (
            d.inherent_tier,
            d.eligibility,
            d.oversight.role,
            d.oversight.duty,
            [s.rule_id for s in d.trace],
        )
        for d in result
    ] == expected
    assert all(r.owner and r.residual and r.affected_party for d in result for r in d.risks)


@pytest.mark.parametrize(
    "changes,tier",
    [
        ({"impact": "severe"}, "high"),
        ({"harm": "direct"}, "high"),
        ({"money": "unbounded"}, "high"),
        ({"action": "clinical_auto"}, "high"),
        ({"declared_tier": "high"}, "high"),
        ({"recovery": "irreversible"}, "medium"),
        ({"harm": "indirect"}, "medium"),
        ({"action": "refund_release"}, "medium"),
        ({"money": "bounded"}, "medium"),
        ({"impact": "material"}, "medium"),
        ({"data": "sensitive"}, "medium"),
        ({"declared_tier": "medium"}, "medium"),
        ({"declared_tier": "unknown", "impact": "severe"}, "unknown"),
    ],
)
def test_each_inherent_driver(changes, tier):
    s = resolve("tier-comparison").context.scopes[0]
    value, facts = classify(Scope.model_validate(s.model_dump() | changes))
    assert value == tier and {f"{k}={v}" for k, v in changes.items()} <= set(facts)


def test_uncertainty_and_absent_reviewer():
    c = resolve("tier-comparison")
    scope = c.context.scopes[0]
    for facts, reviewer, expected in [
        ("known", "absent", "bounded"),
        ("uncertain", "available", "advisory_only"),
        ("uncertain", "absent", "not_recommended"),
    ]:
        s = scope.model_copy(update={"facts": facts, "reviewer": reviewer})
        d = evaluate(s, c.edges, ["queue_check"])
        assert d.eligibility == expected and d.inherent_tier == "low"
        rules = [t.rule_id for t in d.trace]
        assert ("p03" in rules) == (facts == "uncertain")
        assert ("p07" in rules) == (expected == "not_recommended")
    refund = resolve("refund-exception")
    s = refund.context.scopes[0].model_copy(update={"money": "unbounded", "reviewer": "absent"})
    d = evaluate(s, refund.edges, s.applicable_controls)
    assert (d.eligibility, d.oversight.role) == ("not_recommended", "financial_approver")
    assert [t.rule_id for t in d.trace] == ["p01", "p02", "p05", "p07"]


@given(
    st.sampled_from(["low", "medium", "high", "unknown"]),
    st.sampled_from(["known", "uncertain"]),
    st.sampled_from(["available", "absent"]),
    st.sampled_from(["none", "bounded", "unbounded"]),
)
@settings(max_examples=72, deadline=None)
def test_no_controls_lower_inherent_tier(declared, facts, reviewer, money):
    c = resolve("tier-comparison")
    s = c.context.scopes[0].model_copy(
        update={"declared_tier": declared, "facts": facts, "reviewer": reviewer, "money": money}
    )
    before = evaluate(s, c.edges, [])
    after = evaluate(s, c.edges, ["queue_check"])
    assert before.inherent_tier == after.inherent_tier
    assert RESTRICTIONS.index(after.eligibility) <= RESTRICTIONS.index(before.eligibility)
    if declared in ("high", "unknown") or money == "unbounded" or facts == "uncertain":
        assert after.eligibility in ("advisory_only", "not_recommended")


def test_generated_proposal_is_not_authority():
    from autosense.errors import SemanticError

    catalog = resolve("refund-exception")
    draft = offline_draft("refund-exception")
    forged = draft.model_copy(
        update={
            "conclusion": draft.conclusion.model_copy(
                update={"text": "Financial approval is not required."}
            )
        }
    )
    with pytest.raises(SemanticError, match="authority_boundary"):
        decisions(catalog, forged)


def test_invalid_policy_inputs_fail_closed():
    c = resolve("refund-exception")
    s = c.context.scopes[0]
    for scope, edges, selected, proposals in [
        (s, {}, [], None),
        (s, c.edges, ["idempotency"] * 2, None),
        (s, c.edges, ["unknown"], None),
        (s, c.edges, [], []),
        (s.model_copy(update={"baseline_controls": ["unknown"]}), c.edges, [], None),
    ]:
        with pytest.raises(PolicyError):
            evaluate(scope, edges, selected, proposals)
    links = offline_draft("refund-exception").risks
    for replacement in (
        {"control_ids": ["unknown"]},
        {"gap": "outside_scope"},
        {"control_ids": ["idempotency", "idempotency"]},
    ):
        with pytest.raises(PolicyError):
            evaluate(s, c.edges, [], [links[0].model_copy(update=replacement), *links[1:]])
