import asyncio
import hashlib
import json
import sys
from http import HTTPStatus
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import ValidationError

from autosense import cli, config
from autosense.catalog import DEFAULTS, SCHEMAS, offline_draft, resolve, validate_links
from autosense.contracts import AssessmentRequest
from autosense.errors import ConfigError, InputError, ProviderAuth, SchemaError, SemanticError
from autosense.gemini import GeminiProvider
from autosense.publication import VerificationError, verify
from autosense.reports import check_counts
from autosense.service import assess

if sys.platform == "win32":
    pytestmark = pytest.mark.allow_hosts(["127.0.0.1", "::1"])


@pytest.mark.parametrize("task", [2, 3])
def test_installed_adapter_sends_task_schema(task, monkeypatch):
    sid = DEFAULTS[task]
    monkeypatch.setenv("GOOGLE_API_KEY", uuid4().hex)

    def respond(req):
        body = json.loads(req.content)
        schema = body["generationConfig"]["responseJsonSchema"]
        assert set(schema["properties"]) == set(SCHEMAS[task].model_fields)
        if task == 3:
            encoded = json.dumps(schema)
            for bound in ("pattern", "maxLength", "maxItems", "minItems"):
                assert bound not in encoded
            assert "maxItems" in json.dumps(SCHEMAS[task].model_json_schema())
            assert "established" not in encoded and "practical_now" not in encoded
        draft = offline_draft(sid).model_dump()
        if task == 3:
            for tier in draft.values():
                tier["comparisons"] = {pair.pop("axis"): pair for pair in tier["comparisons"]}
        assert sid in json.dumps(body["contents"])
        return httpx.Response(
            HTTPStatus.OK,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "role": "model",
                            "parts": [{"text": json.dumps(draft)}],
                        },
                    }
                ]
            },
        )

    record = asyncio.run(
        assess(
            AssessmentRequest(task=task, mode="live", scenario_id=sid),
            GeminiProvider(httpx.MockTransport(respond)),
        )
    )
    assert record.provenance.source == "TEST_DOUBLE" and record.performance.attempts == 1
    assert record.authorization == "not_granted" and record.provenance.policy_version == "policy-v1"


@pytest.mark.parametrize(
    "sid,field",
    [
        ("clinical-draft", "count"),
        ("clinical-draft", "duplicate"),
        ("clinical-draft", "field"),
        ("clinical-draft", "prose"),
        ("clinical-draft", "source"),
        ("diagnostic-boundary", "safety"),
        ("tier-comparison", "axis"),
        ("tier-comparison", "tier"),
        ("tier-comparison", "maturity"),
        ("tier-comparison", "mitigation"),
        ("tier-comparison", "claim"),
        ("tier-comparison", "evidence"),
        ("refund-exception", "safeguard"),
        ("refund-exception", "authority"),
    ],
)
def test_reject_invalid_analysis(sid, field):
    cat = resolve(sid)
    raw = offline_draft(sid).model_dump()
    match field:
        case "count":
            raw["advantages"].pop()
        case "duplicate":
            raw["disadvantages"][1] = raw["disadvantages"][0]
        case "field":
            raw["clinical_boundary"] = raw["advantages"][0]
        case "prose":
            raw["conclusion"]["text"] = "unreviewed"
        case "source":
            raw["advantages"][0]["evidence_ids"] = ["FDA"]
        case "safety":
            raw["safety"] = "supervised_support_only"
        case "axis":
            raw["medium"]["comparisons"][1]["axis"] = "fit"
        case "tier":
            del raw["high"]
        case "maturity":
            raw["low"]["maturity"] = "established"
        case "mitigation":
            raw["medium"]["risks"][0]["control_ids"] = ["reconcile"]
        case "claim":
            raw["high"]["comparisons"][0]["ai"] = raw["low"]["comparisons"][0]["ai"]
        case "evidence":
            raw["high"]["comparisons"][0]["quantum"]["evidence_ids"] = ["NI"]
        case "safeguard":
            raw["opportunities"][0]["text"] = "Require human approval before any money moves."
        case "authority":
            raw["conclusion"]["text"] = "Automatically issue a refund."
    with pytest.raises((ValidationError, SemanticError)):
        validate_links(SCHEMAS[cat.task].model_validate(raw), cat)


@pytest.mark.parametrize(
    ("field", "rule"),
    [
        ("axis", "quantum_axis_coverage"),
        ("maturity", "quantum_tier_maturity"),
        ("feasible", "quantum_workload_feasibility"),
        ("pair", "quantum_pair_maturity"),
        ("evidence", "quantum_pair_evidence"),
        ("duplicate", "quantum_duplicate_statement"),
    ],
)
def test_quantum_rule_diagnostics(field, rule):
    cat = resolve("tier-comparison")
    raw = offline_draft("tier-comparison").model_dump()
    tier = raw["medium"]
    pair = tier["comparisons"][1]
    if field == "axis":
        pair["axis"] = "fit"
    elif field == "maturity":
        tier["maturity"] = "established"
    elif field == "feasible":
        tier["quantum_feasible"] = "practical_now"
    elif field == "pair":
        pair["quantum_maturity"] = "established"
    elif field == "evidence":
        pair["quantum"]["evidence_ids"] = ["NI"]
    else:
        pair["ai"]["text"] = raw["low"]["comparisons"][0]["ai"]["text"]
    with pytest.raises(SemanticError, match=rule):
        validate_links(SCHEMAS[3].model_validate(raw), cat)


def test_configuration_is_local_and_process_wins(monkeypatch, tmp_path):
    path = tmp_path / "settings"
    local, process = uuid4().hex, uuid4().hex
    path.write_text("GOOGLE_API_KEY='" + local + "'\nAUTOSENSE_REQUEST_TIMEOUT=8")
    monkeypatch.setattr(config, "PROJECT_ENV", path)
    assert config.load_settings("live").key.get_secret_value() == local
    monkeypatch.setenv("GEMINI_API_KEY", process)
    settings = config.load_settings("live")
    assert settings.key.get_secret_value() == process and settings.timeout == 8
    assert settings.model == "gemini-3.6-flash" and local not in settings.model_dump_json()
    for bad in [
        "GOOGLE_GENAI_BASE_URL=https://other.invalid",
        "GOOGLE_API_KEY=$(cmd)",
        "AUTOSENSE_PORT=1234\nAUTOSENSE_PORT=4321",
        "no_equals",
    ]:
        path.write_text(bad)
        with pytest.raises(ConfigError):
            config.load_settings("live")
        assert config.load_settings("offline").key is None


@pytest.mark.parametrize(
    "args",
    [
        ["--all", "--offline", "--scenario", "clinical-draft"],
        ["--verify", "--offline"],
        ["--task", "1", "--offline", "--scenario", "diagnostic-boundary"],
        ["--all"],
        ["--verify", "--run-id", "../escape"],
        ["--task", "2", "--task", "3", "--offline"],
    ],
)
def test_cli_rejects_ambiguous_grammar(args):
    with pytest.raises(SystemExit) as caught:
        cli.main(args)
    assert caught.value.code == 2


def test_suite_and_rendered_counts(capsys):
    assert cli.main(["--all", "--offline"]) == 0
    root = next(Path("outputs/runs").iterdir())
    assert cli.main(["--verify", "--run-id", root.name]) == 0
    assert "Policy replay: passed" in capsys.readouterr().out
    for stem, headings in [
        ("task-2-medical", ["Advantages", "Disadvantages"]),
        (
            "task-3-quantum",
            [t + " " + s for t in ("low", "medium", "high") for s in ("AI", "quantum")],
        ),
    ]:
        for ext in ["md", "txt"]:
            lines = (root / (stem + "." + ext)).read_text(encoding="utf8").splitlines()
            for h in headings:
                idx = lines.index(("## " if ext == "md" else "") + h)
                assert (
                    all(s.startswith("- ") for s in lines[idx + 1 : idx + 6])
                    and lines[idx + 6] == ""
                )
    blob = (root / "task-2-medical.txt").read_bytes().replace(b"Advantages\n- ", b"Advantages\n", 1)
    assert not check_counts(2, blob, "txt")
    assert cli.main(["--task", "2", "--offline", "--scenario", "diagnostic-boundary"]) == 0
    assert verify(None).outcomes[0].scenario_id == "diagnostic-boundary"
    assert verify(UUID(root.name)).requested_tasks == [1, 2, 3]


def test_verification_resists_rehashed_tampering():
    assert cli.main(["--task", "3", "--offline"]) == 0
    folder = next(Path("outputs/runs").iterdir())
    mp = folder / "manifest.json"
    manifest = json.loads(mp.read_bytes())
    name = "task-3-quantum.md"
    path = folder / name
    path.write_bytes(b"invalid")
    with pytest.raises(VerificationError):
        verify(None)
    manifest["outcomes"][0]["files"][name] = hashlib.sha256(path.read_bytes()).hexdigest()
    mp.write_text(json.dumps(manifest))
    with pytest.raises(VerificationError):
        verify(None)
    manifest["outcomes"][0]["files"]["../private"] = manifest["outcomes"][0]["files"].pop(name)
    mp.write_text(json.dumps(manifest))
    with pytest.raises(VerificationError):
        verify(None)


def test_partial_and_permanent_failures(monkeypatch):
    from autosense import service

    real = service.assess

    async def partial(req):
        if req.task == 2:
            raise SchemaError()
        return await real(req)

    monkeypatch.setattr(service, "assess", partial)
    assert cli.main(["--all", "--offline"]) == 6
    first = next(Path("outputs/runs").iterdir())
    assert [
        o["status"] for o in json.loads((first / "manifest.json").read_bytes())["outcomes"]
    ] == ["success", "failed", "success"]
    assert (first / "task-3-quantum.json").exists()
    with pytest.raises(VerificationError):
        verify(None)
    calls = []

    async def permanent(req):
        calls.append(req.task)
        raise ProviderAuth()

    monkeypatch.setattr(service, "assess", permanent)
    assert cli.main(["--all", "--live"]) == 6 and calls == [1]
    second = next(p for p in Path("outputs/runs").iterdir() if p != first)
    assert [
        o["status"] for o in json.loads((second / "manifest.json").read_bytes())["outcomes"]
    ] == ["failed", "not_run", "not_run"]


@pytest.mark.parametrize(
    "kind",
    ["status", "scope", "source", "metadata", "snapshot", "extraneous", "missing", "version"],
)
def test_verify_rejects_inconsistent_run(kind):
    assert cli.main(["--task", "1", "--offline"]) == 0
    folder = next(Path("outputs/runs").iterdir())
    mp = folder / "manifest.json"
    manifest = json.loads(mp.read_bytes())
    o = manifest["outcomes"][0]
    name = "task-1-commerce.json"
    path = folder / name
    snapshot = json.loads(path.read_bytes())
    match kind:
        case "status":
            o["status"] = "failed"
        case "scope":
            manifest["requested_tasks"] = [1, 2, 3]
        case "source":
            manifest["mode"] = "live"
        case "metadata":
            snapshot["record"]["performance"]["attempts"] = 1
        case "snapshot":
            snapshot["record"]["context"]["title"] = "Altered"
        case "extraneous":
            (folder / "extra.txt").write_text("not in manifest")
        case "missing":
            (folder / "task-1-commerce.txt").unlink()
        case "version":
            manifest["schema_version"] = "9"
    if kind in ("metadata", "snapshot"):
        path.write_text(json.dumps(snapshot), encoding="utf8")
        o["files"][name] = hashlib.sha256(path.read_bytes()).hexdigest()
    mp.write_text(json.dumps(manifest))
    with pytest.raises(VerificationError):
        verify(UUID(folder.name))


@pytest.mark.parametrize(
    "resource,kind",
    [
        ("scenarios.json", "duplicate"),
        ("scenarios.json", "subject"),
        ("controls.json", "edges"),
        ("concepts.json", "families"),
        ("concepts.json", "source"),
    ],
)
def test_corrupt_catalog_fails_closed(resource, kind, monkeypatch):
    from autosense import catalog

    load = catalog._resource
    value = json.loads(load(resource))
    match kind:
        case "duplicate":
            value.append(value[0])
        case "subject":
            value[1]["scopes"][0]["scope_id"] = "diagnosis"
        case "edges":
            value["omission"]["effective"] = ["unknown_control"]
        case "families":
            for concept in value:
                concept["family"] = "duplicate"
        case "source":
            value[0]["evidence_ids"] = ["UNKNOWN"]
    monkeypatch.setattr(
        catalog,
        "_resource",
        lambda name: json.dumps(value).encode() if name == resource else load(name),
    )
    with pytest.raises(ConfigError):
        resolve("clinical-draft")


def test_invalid_scope_and_publication_failure():
    with pytest.raises(InputError):
        asyncio.run(
            assess(AssessmentRequest(task=2, scenario_id="refund-exception", mode="offline"))
        )
    assert cli.main(["--verify"]) == 4
    Path("outputs").write_text("existing")
    assert cli.main(["--all", "--offline"]) == 5
    assert Path("outputs").read_text() == "existing"
