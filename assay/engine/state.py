"""Experiment state persistence with atomic writes.

State is persisted as a JSON file that records completed items per phase,
enabling pause/resume across process boundaries. Writes use the
write-to-temp-then-rename pattern (ADR-004) to prevent corruption on crash.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from assay.errors import StateError


class PhaseStatus(StrEnum):
    """Valid statuses for experiment phases (I4)."""

    NOT_STARTED = "not_started"
    RUNNING = "running"
    PAUSED_USER = "paused_user"
    PAUSED_BUDGET = "paused_budget"
    PAUSED_ERROR = "paused_error"
    COMPLETED = "completed"


@dataclass
class PhaseState:
    """State for a single experiment phase (generate or review)."""

    status: PhaseStatus = PhaseStatus.NOT_STARTED
    completed: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    total: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "completed": list(self.completed),
            "failed": dict(self.failed),
            "total": self.total,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> PhaseState:
        raw_status = d.get("status", PhaseStatus.NOT_STARTED)
        try:
            status = PhaseStatus(raw_status)
        except ValueError:
            raise StateError(f"Invalid phase status: {raw_status!r}")
        completed = list(d.get("completed", []))
        if not all(isinstance(x, str) for x in completed):
            raise StateError("completed list must contain only strings")
        failed = dict(d.get("failed", {}))
        if not all(isinstance(k, str) and isinstance(v, str) for k, v in failed.items()):
            raise StateError("failed dict must contain only string keys and values")
        total = d.get("total", 0)
        if isinstance(total, bool) or not isinstance(total, int) or total < 0:
            raise StateError(f"Invalid total: {total!r}")
        return cls(
            status=status,
            completed=completed,
            failed=failed,
            total=total,
        )


@dataclass
class ExperimentState:
    """Full experiment state, persisted to state.json."""

    experiment_id: str
    generate: PhaseState = field(default_factory=PhaseState)
    review: PhaseState = field(default_factory=PhaseState)
    cost: dict[str, Any] = field(default_factory=dict)
    shuffle_mapping: dict[str, str] = field(default_factory=dict)
    artefact_groups: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "experiment_id": self.experiment_id,
            "generate": self.generate.to_dict(),
            "review": self.review.to_dict(),
            "cost": dict(self.cost),
            "shuffle_mapping": dict(self.shuffle_mapping),
        }
        if self.artefact_groups:
            d["artefact_groups"] = dict(self.artefact_groups)
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ExperimentState:
        if "experiment_id" not in d:
            raise StateError("State file missing required field: experiment_id")
        exp_id = d["experiment_id"]
        if not isinstance(exp_id, str) or not exp_id:
            raise StateError(f"experiment_id must be a non-empty string, got {exp_id!r}")
        shuffle = d.get("shuffle_mapping", {})
        if not all(isinstance(k, str) and isinstance(v, str) for k, v in shuffle.items()):
            raise StateError("shuffle_mapping must contain only string keys and values")
        artefact_groups = d.get("artefact_groups", {})
        if not all(isinstance(k, str) and isinstance(v, str) for k, v in artefact_groups.items()):
            raise StateError("artefact_groups must contain only string keys and values")
        return cls(
            experiment_id=exp_id,
            generate=PhaseState.from_dict(d.get("generate", {})),
            review=PhaseState.from_dict(d.get("review", {})),
            cost=d.get("cost", {}),
            shuffle_mapping=shuffle,
            artefact_groups=artefact_groups,
        )


def save_state(state: ExperimentState, path: Path) -> None:
    """Atomically write state to disk.

    Uses write-to-temp-then-rename to guarantee the state file is always
    either the previous valid state or the new valid state — never partial.
    """
    data = state.to_dict()
    fd, tmp_path = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        Path(tmp_path).replace(path)
    except BaseException:
        # fd already closed by os.fdopen context manager
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def load_state(path: Path) -> ExperimentState | None:
    """Load experiment state from disk.

    Returns None if the state file does not exist.
    Raises StateError if the file exists but is corrupt or missing required fields.
    """
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, ValueError) as e:
        raise StateError(f"Corrupt state file {path}: {e}") from e
    return ExperimentState.from_dict(data)
