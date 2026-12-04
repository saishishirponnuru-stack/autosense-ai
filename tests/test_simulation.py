import asyncio
import json
import sys
from itertools import combinations
from uuid import uuid4

import pytest

from autosense.catalog import TASKS, resolve
from autosense.contracts import AssessmentRequest, SimulationRequest
from autosense.errors import InputError, PolicyError
from autosense.policy import decisions
from autosense.reports import render_comparison
from autosense.service import assess, simulate
from autosense.simulation import replay_comparison

if sys.platform == "win32":
    pytestmark = pytest.mark.allow_hosts(["127.0.0.1", "::1"])

# Independent acceptance vectors from the simulator specification.
REQUIRES = {
    "duplicate_payment": {"idempotency"},
    "unauthorized_release": {"approval_gate"},
    "excess_data": {"minimize"},
    "wrong_decision": {"independent_review"},
    "omission": {"independent_review"},
    "overreliance": {"independent_review"},
    "incorrect_allocation": {"reconcile", "independent_review"},
    "stale_inputs": {"reconcile"},
    "model_mismatch": {"classical_baseline"},
    "wrong_queue": {"queue_check"},
}


@pytest.mark.parametrize("sid", list(TASKS))
def test_all_replacement_sets(sid):
    for s in resolve(sid).context.scopes:
        for size in range(len(s.applicable_controls) + 1):
            for chosen in combinations(s.applicable_controls, size):
                req = SimulationRequest(
                    scenario_id=sid, scope_id=s.scope_id, selected_controls=list(chosen)
                )
                r = simulate(req)
                expected = {h for h in s.hazard_ids if REQUIRES[h] <= set(chosen)}
                assert {
                    risk.hazard_id for risk in r.revised.risks if risk.exposure == "reduced"
                } == expected
                ceiling = {
                    "refund": "approval_required",
                    "documentation": "advisory_only",
                    "diagnosis": "not_recommended",
                    "molecule": "advisory_only",
                    "ticket": "bounded" if "wrong_queue" in expected else "monitored",
                    "slots": "monitored"
                    if "incorrect_allocation" in expected
                    else "approval_required",
                }[s.scope_id]
                assert r.revised.eligibility == ceiling
                assert r.revised.inherent_tier == s.declared_tier
                assert (
                    r.performance.attempts == 0
                    and r.performance.provider_ms is None
                    and r.provenance.source == "POLICY_ONLY"
                )
                if set(chosen) == set(s.baseline_controls):
                    assert r.baseline == r.revised and not r.changed_hazards and not r.changed_rules
                reordered = simulate(
                    req.model_copy(update={"selected_controls": list(reversed(chosen))})
                )
                assert reordered.revised == r.revised


def test_ledger_diff_and_snapshot():
    req = SimulationRequest(
        scenario_id="refund-exception", scope_id="refund", selected_controls=["audit"]
    )
    r = simulate(req)
    assert r.changed_hazards == ["wrong_decision"] and not r.changed_rules
    assert all(h.exposure == "open" for h in r.revised.risks)
    r = simulate(req.model_copy(update={"selected_controls": ["idempotency"]}))
    assert r.changed_hazards == ["duplicate_payment"] and r.changed_rules == ["p06"]
    files = render_comparison(r)
    assert set(files) == {"json", "md", "txt"}
    record = json.loads(files["json"])["record"]
    assert record["baseline"] != record["revised"] and record["parent_record_id"] is None
    for fmt in ("md", "txt"):
        assert b"Catalog scenario" in files[fmt] and b"Revised decision trace" in files[fmt]
    replay_comparison(r)
    with pytest.raises(PolicyError):
        replay_comparison(r.model_copy(update={"changed_hazards": []}))
    removal = simulate(
        SimulationRequest(
            scenario_id="clinical-draft", scope_id="documentation", selected_controls=[]
        )
    )
    assert removal.changed_hazards == ["excess_data"]
    assert next(r for r in removal.revised.risks if r.hazard_id == "excess_data").exposure == "open"


def test_parent_is_scoped_validated_and_unchanged(monkeypatch):
    parent = asyncio.run(
        assess(AssessmentRequest(task=1, scenario_id="refund-exception", mode="offline"))
    )
    c = resolve(parent.context.scenario_id)
    draft = parent.analysis.model_copy(deep=True)
    draft.risks[0] = draft.risks[0].model_copy(
        update={"control_ids": [], "gap": "no_effective_control"}
    )
    parent = parent.model_copy(update={"analysis": draft, "decisions": decisions(c, draft)})
    with pytest.raises(PolicyError):
        simulate(
            SimulationRequest(
                scenario_id="refund-exception",
                scope_id="refund",
                parent_record_id=parent.record_id,
                selected_controls=[],
            ),
            {parent.record_id: parent},
        )
    # Explicit synthetic fixture for this test: a parent may propose a gap.
    monkeypatch.setattr("autosense.catalog.offline_draft", lambda sid: draft)
    snapshot = parent.model_dump_json()
    req = SimulationRequest(
        scenario_id="refund-exception",
        scope_id="refund",
        parent_record_id=parent.record_id,
        selected_controls=["idempotency"],
    )
    session = {parent.record_id: parent}
    r = simulate(req, session)
    assert (
        r.baseline == parent.decisions[0]
        and r.parent_record_id == parent.record_id
        and parent.model_dump_json() == snapshot
    )
    replay_comparison(r, session)
    for bad in (
        req.model_copy(update={"parent_record_id": uuid4()}),
        req.model_copy(update={"scope_id": "ticket"}),
        req.model_copy(update={"selected_controls": ["unknown"]}),
        req.model_copy(update={"selected_controls": ["audit", "audit"]}),
        req.model_copy(
            update={"scenario_id": "tier-comparison", "scope_id": "ticket", "selected_controls": []}
        ),
    ):
        with pytest.raises(InputError):
            simulate(bad, session)
    with pytest.raises(InputError):
        simulate(req, {})
    with pytest.raises(PolicyError):
        simulate(req, {parent.record_id: parent.model_copy(update={"decisions": []})})
