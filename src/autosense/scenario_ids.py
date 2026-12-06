"""Scenario choices shared by the CLI parser and validated catalog loader."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .contracts import Task

DEFAULTS: dict[Task, str] = {1: "refund-exception", 2: "clinical-draft", 3: "tier-comparison"}
TASKS: dict[str, Task] = {**{s: t for t, s in DEFAULTS.items()}, "diagnostic-boundary": 2}
