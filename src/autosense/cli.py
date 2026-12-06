"""Non-interactive challenge CLI; verification never calls a provider."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Never
from uuid import UUID, uuid4

from .scenario_ids import DEFAULTS, TASKS

if TYPE_CHECKING:
    from .contracts import Mode, Task


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid arguments. Use --help for supported tasks, scenarios and modes.\n")


async def _run(tasks: list[Task], mode: Mode, scenario: str | None) -> int:
    from .contracts import AssessmentError, AssessmentRequest, DecisionRecord
    from .errors import AutoSenseError
    from .publication import Outcome, publish
    from .service import assess

    started = datetime.now(UTC)
    outcomes = []
    records: dict[int, DecisionRecord] = {}
    codes = []
    stop = False
    for task in tasks:
        sid = scenario or DEFAULTS[task]
        if stop:
            outcomes.append(Outcome(task=task, scenario_id=sid, status="not_run"))
            continue
        try:
            record = await assess(AssessmentRequest(task=task, scenario_id=sid, mode=mode))
            records[task] = record
            outcomes.append(
                Outcome(task=task, scenario_id=sid, status="success", record_id=record.record_id)
            )
        except AutoSenseError as exc:
            detail = exc.detail or AssessmentError(
                error_id=uuid4(),
                code=exc.code,
                message=exc.message,
                retryable=exc.retryable,
                task=task,
                provenance=None,
                performance=None,
            )
            outcomes.append(Outcome(task=task, scenario_id=sid, status="failed", error=detail))

            stop = mode == "live" and exc.code in {
                "CONFIG",
                "PROVIDER_AUTH",
                "PROVIDER_QUOTA",
                "PROVIDER_MODEL",
            }
            codes.append(exc.exit_code)
    dest = publish(mode, started, outcomes, records)
    # Preserve the single task JSON stdout used by Phase 2 callers.
    if len(tasks) == 1 and records:
        print(records[tasks[0]].model_dump_json(indent=2))
    stream = sys.stderr if len(tasks) == 1 else sys.stdout
    print(f"Run {dest.name}: {dest}", file=stream)
    for outcome in outcomes:
        completed = records.get(outcome.task)
        print(
            f"Task {outcome.task}: {outcome.status} {completed.provenance.source if completed else ''}",
            file=stream,
        )
    for outcome in outcomes:
        if outcome.error:
            print(outcome.error.model_dump_json(), file=sys.stderr)
    if not codes:
        return 0
    return codes[0] if len(codes) == len(tasks) and len(set(codes)) == 1 else 6


def main(argv: Sequence[str] | None = None) -> int:
    parser = _Parser(
        allow_abbrev=False,
        description="AutoSense AI: 1 e-commerce feasibility; 2 supervised medical automation; 3 AI and quantum by criticality.",
    )
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--task", type=int, choices=(1, 2, 3))
    selection.add_argument("--all", action="store_true")
    selection.add_argument(
        "--verify",
        action="store_true",
        help="Verify newest or selected run without generation; replay versioned policy decisions.",
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--live", action="store_true")
    modes.add_argument("--offline", action="store_true")
    parser.add_argument("--scenario", choices=sorted(TASKS))
    parser.add_argument("--run-id", type=UUID)
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        parser.print_help()
        return 0
    flags = [arg.split("=", 1)[0] for arg in args if arg.startswith("--")]
    if len(flags) != len(set(flags)):
        parser.error("duplicate option")
    a = parser.parse_args(args)
    from .errors import AutoSenseError

    try:
        if a.verify:
            if a.live or a.offline or a.scenario:
                parser.error("verification options")
            from .publication import verify

            result = verify(a.run_id)
            replay = (
                "passed"
                if result.schema_version == "1.1"
                else "not available (legacy analysis only)"
            )
            print(
                f"Verified run {result.run_id}: {result.mode}, tasks {result.requested_tasks}. Policy replay: {replay}."
            )
            return 0
        if a.run_id or not (a.live or a.offline) or (a.scenario and TASKS[a.scenario] != a.task):
            parser.error("run options")
        import asyncio

        return asyncio.run(
            _run([1, 2, 3] if a.all else [a.task], "live" if a.live else "offline", a.scenario)
        )
    except AutoSenseError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return exc.exit_code
