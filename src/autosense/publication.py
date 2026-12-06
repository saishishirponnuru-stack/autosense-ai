"""Create immutable run directories and verify their bytes against trusted local inputs."""

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from .catalog import TASKS, resolve, source_matches, validate_links, validate_quantum_benchmarks
from .contracts import (
    AssessmentError,
    Contract,
    DecisionRecord,
    FoundationalAnalysis,
    Mode,
    QuantumDraft,
    Task,
)
from .errors import AutoSenseError
from .policy import VERSION, decisions
from .prompts import PREVIOUS_VERSIONS, VERSIONS
from .reports import check_counts, render

STEMS = {1: "task-1-commerce", 2: "task-2-medical", 3: "task-3-quantum"}


# Decode only the record here. The complete envelope and every projection are
# checked byte-for-byte against an independent render later in verify().
class _DecisionEnvelope(BaseModel):
    record: DecisionRecord


class _LegacyEnvelope(BaseModel):
    record: FoundationalAnalysis


class VerificationError(AutoSenseError):
    code, message, exit_code = (
        "VERIFY",
        "Run missing, incomplete or inconsistent. Run --all --offline to create a complete example.",
        4,
    )


class ExportError(AutoSenseError):
    code, message, exit_code = "EXPORT", "Could not safely publish the run under outputs/runs.", 5


class Outcome(Contract):
    task: Task
    scenario_id: str
    status: Literal["success", "failed", "not_run"]
    record_id: UUID | None = None
    error: AssessmentError | None = None
    files: dict[str, str] = Field(default_factory=dict)


class Manifest(Contract):
    schema_version: Literal["1.0", "1.1"] = "1.0"
    run_id: UUID
    mode: Mode
    requested_tasks: list[Task]
    started_at: datetime
    finished_at: datetime
    outcomes: list[Outcome]


def _safe(path: Path) -> Path:
    if path.is_symlink() or path.is_junction():
        raise ValueError("linked path")
    return path


def _base() -> Path:
    return _safe(_safe(Path.cwd() / "outputs") / "runs")


def publish(
    mode: Mode, started: datetime, outcomes: list[Outcome], records: dict[int, DecisionRecord]
) -> Path:
    run = uuid4()
    try:
        base = _base()
        base.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".stage-", dir=base) as stage:
            folder = Path(stage) / str(run)
            folder.mkdir()
            ready = []
            for outcome in outcomes:
                hashes = {}
                if outcome.status == "success":
                    record = records[outcome.task]
                    required_source = "LIVE_GEMINI" if mode == "live" else "OFFLINE_FIXTURE"
                    if record.provenance.source != required_source:
                        raise ValueError("source mismatch")
                    for fmt, data in render(record).items():
                        if fmt != "json" and not check_counts(record.task, data, fmt):
                            raise ValueError("incomplete render")
                        name = f"{STEMS[record.task]}.{fmt}"
                        (folder / name).write_bytes(data)
                        hashes[name] = hashlib.sha256(data).hexdigest()
                ready.append(outcome.model_copy(update={"files": hashes}))
            manifest = Manifest(
                schema_version="1.1",
                run_id=run,
                mode=mode,
                requested_tasks=[o.task for o in ready],
                started_at=started,
                finished_at=datetime.now(UTC),
                outcomes=ready,
            )
            (folder / "manifest.json").write_text(
                manifest.model_dump_json(indent=2), encoding="utf8"
            )
            dest = base / str(run)
            if dest.exists() or dest.is_symlink():
                raise ValueError("destination exists")
            folder.rename(dest)
            return dest
    except (ValueError, OSError):
        raise ExportError() from None


def _read(path: Path, limit: int = 524288) -> bytes:
    if not _safe(path).is_file() or path.stat().st_size > limit:
        raise ValueError("unexpected file")
    with path.open("rb") as handle:
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise ValueError("oversized file")
    return data


def _manifest(folder: Path) -> Manifest:
    manifest = Manifest.model_validate_json(_read(_safe(folder) / "manifest.json"))
    if (
        str(manifest.run_id) != folder.name
        or manifest.run_id.version != 4
        or manifest.finished_at < manifest.started_at
        or not manifest.finished_at.tzinfo
        or not manifest.started_at.tzinfo
    ):
        raise ValueError("invalid manifest")
    return manifest


def verify(run_id: UUID | None) -> Manifest:
    try:
        base = _base()
        if run_id:
            manifest = _manifest(base / str(run_id))
        else:
            manifests = (
                _manifest(p) for p in base.iterdir() if not p.name.startswith(".") and p.is_dir()
            )
            manifest = max(manifests, key=lambda m: (m.finished_at, m.run_id))
        folder = base / str(manifest.run_id)
        tasks = manifest.requested_tasks
        if tasks not in ([1], [2], [3], [1, 2, 3]) or [o.task for o in manifest.outcomes] != tasks:
            raise ValueError("scope mismatch")
        if len({o.record_id for o in manifest.outcomes}) != len(tasks):
            raise ValueError("duplicate record identity")
        expected = {"manifest.json"}
        for o in manifest.outcomes:
            if o.status != "success" or o.error or TASKS.get(o.scenario_id) != o.task:
                raise ValueError("unsuccessful run")
            stem = STEMS[o.task]
            names = {stem + "." + fmt for fmt in ("json", "md", "txt")}
            if set(o.files) != names:
                raise ValueError("invalid file set")
            expected.update(names)
            data = {name: _read(folder / name) for name in names}
            if any(
                hashlib.sha256(blob).hexdigest() != o.files[name] for name, blob in data.items()
            ):
                raise ValueError("digest mismatch")
            report = data[stem + ".json"]
            c = resolve(o.scenario_id)
            r: DecisionRecord | FoundationalAnalysis
            if manifest.schema_version == "1.1":
                r = _DecisionEnvelope.model_validate_json(report).record
                if r.provenance.policy_version != VERSION or r.decisions != decisions(
                    c, r.analysis
                ):
                    raise ValueError("policy replay mismatch")
            else:
                r = _LegacyEnvelope.model_validate_json(report).record
                if r.provenance.policy_version is not None:
                    raise ValueError("unexpected legacy policy")
                validate_links(r.analysis, c)
            p = r.provenance
            if (
                r.task != o.task
                or r.record_id != o.record_id
                or r.context != c.context
                or r.evidence != c.evidence
                or r.concepts != c.concepts
                or p.prompt_version not in (VERSIONS[o.task], *PREVIOUS_VERSIONS.get(o.task, ()))
                or p.catalog_version != c.context.catalog_version
                or p.evidence_version != "evidence-v2"
                or not p.started_at.tzinfo
                or not p.finished_at.tzinfo
                or not manifest.started_at <= p.started_at <= p.finished_at <= manifest.finished_at
            ):
                raise ValueError("invalid record")
            if isinstance(r.analysis, QuantumDraft) and p.prompt_version == "quantum-v5":
                validate_quantum_benchmarks(r.analysis)
            if not source_matches(r, manifest.mode):
                raise ValueError("execution source mismatch")
            for fmt, blob in render(r).items():
                actual = data[stem + "." + fmt]
                if blob != actual or (fmt != "json" and not check_counts(o.task, actual, fmt)):
                    raise ValueError("render mismatch")
        if {p.name for p in folder.iterdir()} != expected:
            raise ValueError("unexpected files")
        return manifest
    except (OSError, ValueError, TypeError, KeyError, RecursionError, AutoSenseError):
        raise VerificationError() from None
