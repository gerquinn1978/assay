"""Experiment state persistence with atomic writes.

State is persisted as a JSON file that records completed items per phase,
enabling pause/resume across process boundaries. Writes use the
write-to-temp-then-rename pattern (ADR-004) to prevent corruption on crash.
"""

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from assay.errors import StateError


@dataclass
class PhaseState:
    """State for a single experiment phase (generate or review)."""

    status: str = "not_started"
    completed: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    total: int = 0

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "completed": list(self.completed),
            "failed": dict(self.failed),
            "total": self.total,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "PhaseState":
        return cls(
            status=d.get("status", "not_started"),
            completed=list(d.get("completed", [])),
            failed=dict(d.get("failed", {})),
            total=d.get("total", 0),
        )


@dataclass
class ExperimentState:
    """Full experiment state, persisted to state.json."""

    experiment_id: str
    generate: PhaseState = field(default_factory=PhaseState)
    review: PhaseState = field(default_factory=PhaseState)
    cost: dict = field(default_factory=dict)
    shuffle_mapping: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "experiment_id": self.experiment_id,
            "generate": self.generate.to_dict(),
            "review": self.review.to_dict(),
            "cost": dict(self.cost),
            "shuffle_mapping": dict(self.shuffle_mapping),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ExperimentState":
        if "experiment_id" not in d:
            raise StateError("State file missing required field: experiment_id")
        return cls(
            experiment_id=d["experiment_id"],
            generate=PhaseState.from_dict(d.get("generate", {})),
            review=PhaseState.from_dict(d.get("review", {})),
            cost=d.get("cost", {}),
            shuffle_mapping=d.get("shuffle_mapping", {}),
        )


def save_state(state: ExperimentState, path: Path) -> None:
    """Atomically write state to disk.

    Uses write-to-temp-then-rename to guarantee the state file is always
    either the previous valid state or the new valid state — never partial.
    """
    data = state.to_dict()
    fd, tmp_path = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
        os.rename(tmp_path, str(path))
    except BaseException:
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
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, ValueError) as e:
        raise StateError(f"Corrupt state file {path}: {e}") from e
    return ExperimentState.from_dict(data)
