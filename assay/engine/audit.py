"""Audit trail — append-only JSONL event logging (ADR-009).

Records experiment lifecycle events to prove correct process execution,
blindness maintenance, and configuration integrity. The log is append-only
and survives pause/resume cycles.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def compute_hash(text: str) -> str:
    """Compute SHA-256 hash of text, prefixed with 'sha256:'."""
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


class AuditLogger:
    """Append-only JSONL audit logger for experiment events (S2: buffered)."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._handle = open(path, "a", encoding="utf-8")  # noqa: SIM115

    def close(self) -> None:
        """Close the file handle."""
        if self._handle and not self._handle.closed:
            self._handle.close()

    def __enter__(self) -> AuditLogger:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _write_event(self, event: dict) -> None:
        """Append a single event as a JSON line, flushed immediately."""
        event["timestamp"] = datetime.now(timezone.utc).isoformat()
        self._handle.write(json.dumps(event) + "\n")
        self._handle.flush()

    def log_experiment_start(self, config_content: str) -> None:
        """Log experiment_start with config hash."""
        self._write_event(
            {
                "event": "experiment_start",
                "config_hash": compute_hash(config_content),
            }
        )

    def log_pause(self, *, reason: str, progress: int) -> None:
        """Log a pause event."""
        self._write_event(
            {
                "event": "pause",
                "reason": reason,
                "progress": progress,
            }
        )

    def log_resume(self, *, config_content: str, progress: int) -> None:
        """Log a resume event with config hash for change detection."""
        self._write_event(
            {
                "event": "resume",
                "config_hash": compute_hash(config_content),
                "progress": progress,
            }
        )

    def log_error(
        self,
        *,
        item_id: str,
        error_type: str,
        error_message: str,
        retry_count: int,
    ) -> None:
        """Log an error event."""
        self._write_event(
            {
                "event": "error",
                "item_id": item_id,
                "error_type": error_type,
                "error_message": error_message,
                "retry_count": retry_count,
            }
        )

    def log_generate_call(
        self,
        *,
        item_id: str,
        group: str,
        provider: str,
        model: str,
        prompt_hash: str,
        started: str,
        completed: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
    ) -> None:
        """Log a generate_call event for a single artefact API call."""
        self._write_event(
            {
                "event": "generate_call",
                "item_id": item_id,
                "group": group,
                "provider": provider,
                "model": model,
                "prompt_hash": prompt_hash,
                "started": started,
                "completed": completed,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cost_usd": cost_usd,
            }
        )

    def log_review_call(
        self,
        *,
        artefact_id: str,
        review_config: str,
        reviewer_num: int,
        provider: str,
        model: str,
        prompt_hash: str,
        started: str,
        completed: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
        blindness_verified: bool,
    ) -> None:
        """Log a review_call event for a single review API call."""
        self._write_event(
            {
                "event": "review_call",
                "artefact_id": artefact_id,
                "review_config": review_config,
                "reviewer_num": reviewer_num,
                "provider": provider,
                "model": model,
                "prompt_hash": prompt_hash,
                "started": started,
                "completed": completed,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cost_usd": cost_usd,
                "blindness_verified": blindness_verified,
            }
        )

    def log_phase_complete(
        self,
        *,
        phase: str,
        total_items: int,
        total_cost_usd: float,
        total_tokens: int,
    ) -> None:
        """Log a phase_complete event."""
        self._write_event(
            {
                "event": "phase_complete",
                "phase": phase,
                "total_items": total_items,
                "total_cost_usd": total_cost_usd,
                "total_tokens": total_tokens,
            }
        )
