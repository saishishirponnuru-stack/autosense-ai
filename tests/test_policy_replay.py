"""A plausible forged ledger with matching report bytes and hashes must still fail replay."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

from autosense.cli import main
from autosense.contracts import DecisionRecord
from autosense.publication import VerificationError, verify
from autosense.reports import render

if sys.platform == "win32":
    pytestmark = pytest.mark.allow_hosts(["127.0.0.1", "::1"])


@pytest.mark.parametrize(
    "mutation",
    [
        "eligibility",
        "exposure",
        "trace",
        "oversight",
        "policy_version",
        "criticality",
        "scope",
        "controls",
        "evidence",
        "source",
    ],
)
def test_consistent_rehashed_forgery_is_not_a_replay(mutation):
    assert main(["--task", "1", "--offline"]) == 0
    manifest = verify(None)
    folder = Path("outputs/runs") / str(manifest.run_id)
    path = folder / "task-1-commerce.json"
    r = DecisionRecord.model_validate_json(json.dumps(json.loads(path.read_bytes())["record"]))
    decision = r.decisions[0]
    if mutation == "eligibility":
        r.decisions[0] = decision.model_copy(update={"eligibility": "bounded"})
    elif mutation == "exposure":
        decision.risks[0] = decision.risks[0].model_copy(update={"exposure": "reduced"})
    elif mutation == "criticality":
        r.decisions[0] = decision.model_copy(update={"inherent_tier": "low"})
    elif mutation == "scope":
        r.decisions[0] = decision.model_copy(update={"scope_id": "other"})
    elif mutation == "controls":
        decision.risks[0].active_controls.append("other")
    elif mutation == "evidence":
        r.evidence.pop()
    elif mutation == "source":
        r = r.model_copy(
            update={"provenance": r.provenance.model_copy(update={"source": "LIVE_GEMINI"})}
        )
    elif mutation == "trace":
        decision.trace.pop()
    elif mutation == "oversight":
        r.decisions[0] = decision.model_copy(
            update={
                "oversight": decision.oversight.model_copy(update={"role": "none", "duty": "none"})
            }
        )
    else:
        r = r.model_copy(
            update={"provenance": r.provenance.model_copy(update={"policy_version": None})}
        )
    mp = folder / "manifest.json"
    metadata = json.loads(mp.read_bytes())
    for ext, data in render(r).items():
        target = path.with_suffix("." + ext)
        target.write_bytes(data)
        metadata["outcomes"][0]["files"][target.name] = hashlib.sha256(data).hexdigest()
    mp.write_text(json.dumps(metadata), encoding="utf8")
    with pytest.raises(VerificationError):
        verify(manifest.run_id)


def test_publication_failure_leaves_last_complete_run(monkeypatch):
    assert main(["--all", "--offline"]) == 0
    previous = verify(None).run_id
    write = Path.write_bytes

    def interrupted(path, data):
        if path.name == "task-2-medical.md":
            raise OSError("simulated write interruption")
        return write(path, data)

    monkeypatch.setattr(Path, "write_bytes", interrupted)
    assert main(["--all", "--offline"]) == 5
    assert verify(None).run_id == previous
    assert [p.name for p in Path("outputs/runs").iterdir()] == [str(previous)]
