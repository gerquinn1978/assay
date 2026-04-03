"""Tests for audit trail — JSONL event logging (P3-C03).

Test cases: TC-AU-1-01, -02, -03, TC-AU-2-01, -02, TC-AU-3-01,
            TC-AU-4-01, -02, TC-AU-5-01
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def _read_events(audit_path: Path) -> list[dict]:
    """Read all events from an audit log file."""
    events = []
    for line in audit_path.read_text().strip().splitlines():
        events.append(json.loads(line))
    return events


# --- experiment_start ---


def test_experiment_start_records_config_hash(tmp_path):
    """TC-AU-2-01: experiment_start event contains SHA-256 config hash."""
    from assay.engine.audit import AuditLogger

    audit_path = tmp_path / "audit.jsonl"
    config_content = "name: test\ndefault_provider: anthropic\n"
    expected_hash = "sha256:" + hashlib.sha256(config_content.encode()).hexdigest()

    logger = AuditLogger(audit_path)
    logger.log_experiment_start(config_content)

    events = _read_events(audit_path)
    assert len(events) == 1
    assert events[0]["event"] == "experiment_start"
    assert events[0]["config_hash"] == expected_hash
    assert "timestamp" in events[0]


# --- generate_call ---


def test_generate_call_records_all_fields(tmp_path):
    """TC-AU-1-01: generate_call event has all required fields."""
    from assay.engine.audit import AuditLogger

    audit_path = tmp_path / "audit.jsonl"
    logger = AuditLogger(audit_path)

    started = datetime.now(timezone.utc)
    completed = datetime.now(timezone.utc)

    logger.log_generate_call(
        item_id="control-01",
        group="control",
        provider="anthropic",
        model="claude-sonnet-4-6",
        prompt="Write something about cats.",
        started=started,
        completed=completed,
        input_tokens=1200,
        output_tokens=15000,
        cost_usd=0.24,
    )

    events = _read_events(audit_path)
    assert len(events) == 1
    e = events[0]
    assert e["event"] == "generate_call"
    assert e["item_id"] == "control-01"
    assert e["group"] == "control"
    assert e["provider"] == "anthropic"
    assert e["model"] == "claude-sonnet-4-6"
    assert e["prompt_hash"].startswith("sha256:")
    assert e["input_tokens"] == 1200
    assert e["output_tokens"] == 15000
    assert e["cost_usd"] == 0.24
    assert "started" in e
    assert "completed" in e


# --- review_call ---


def test_review_call_records_all_fields(tmp_path):
    """TC-AU-1-02: review_call event has all required fields."""
    from assay.engine.audit import AuditLogger

    audit_path = tmp_path / "audit.jsonl"
    logger = AuditLogger(audit_path)

    started = datetime.now(timezone.utc)
    completed = datetime.now(timezone.utc)

    logger.log_review_call(
        artefact_id="artefact-042",
        review_config="expert-grounded",
        reviewer=2,
        provider="anthropic",
        model="claude-sonnet-4-6",
        prompt="Rate quality 1-5\n---\nContent here.",
        started=started,
        completed=completed,
        input_tokens=18000,
        output_tokens=800,
        cost_usd=0.07,
    )

    events = _read_events(audit_path)
    assert len(events) == 1
    e = events[0]
    assert e["event"] == "review_call"
    assert e["artefact_id"] == "artefact-042"
    assert e["review_config"] == "expert-grounded"
    assert e["reviewer"] == 2
    assert e["prompt_hash"].startswith("sha256:")
    assert e["input_tokens"] == 18000
    assert e["output_tokens"] == 800
    assert e["cost_usd"] == 0.07


def test_review_call_has_blindness_verified(tmp_path):
    """TC-AU-3-01: Every review_call event contains blindness_verified: true."""
    from assay.engine.audit import AuditLogger

    audit_path = tmp_path / "audit.jsonl"
    logger = AuditLogger(audit_path)

    started = datetime.now(timezone.utc)
    completed = datetime.now(timezone.utc)

    logger.log_review_call(
        artefact_id="artefact-001",
        review_config="quality",
        reviewer=1,
        provider="anthropic",
        model="claude-sonnet-4-6",
        prompt="Rate 1-5\n---\nContent.",
        started=started,
        completed=completed,
        input_tokens=100,
        output_tokens=50,
        cost_usd=0.01,
    )

    events = _read_events(audit_path)
    assert events[0]["blindness_verified"] is True


# --- append-only ---


def test_audit_log_is_append_only(tmp_path):
    """TC-AU-1-03: Events survive close and reopen (append-only)."""
    from assay.engine.audit import AuditLogger

    audit_path = tmp_path / "audit.jsonl"

    # First session
    logger1 = AuditLogger(audit_path)
    logger1.log_experiment_start("config: v1")

    # Second session (simulating resume)
    logger2 = AuditLogger(audit_path)
    logger2.log_resume(config_content="config: v1", progress=5)

    events = _read_events(audit_path)
    assert len(events) == 2
    assert events[0]["event"] == "experiment_start"
    assert events[1]["event"] == "resume"


# --- pause and resume ---


def test_pause_and_resume_logged(tmp_path):
    """TC-AU-4-02: Pause and resume events recorded."""
    from assay.engine.audit import AuditLogger

    audit_path = tmp_path / "audit.jsonl"
    logger = AuditLogger(audit_path)

    logger.log_pause(reason="user", progress=3)
    logger.log_resume(config_content="config: v1", progress=3)

    events = _read_events(audit_path)
    assert len(events) == 2

    assert events[0]["event"] == "pause"
    assert events[0]["reason"] == "user"
    assert events[0]["progress"] == 3

    assert events[1]["event"] == "resume"
    assert events[1]["progress"] == 3
    assert events[1]["config_hash"].startswith("sha256:")


def test_resume_records_config_hash(tmp_path):
    """TC-AU-2-02: Resume event contains config hash for change detection."""
    from assay.engine.audit import AuditLogger

    audit_path = tmp_path / "audit.jsonl"
    logger = AuditLogger(audit_path)

    config_v1 = "name: test\nbudget: 1.0"
    config_v2 = "name: test\nbudget: 5.0"

    logger.log_experiment_start(config_v1)
    logger.log_resume(config_content=config_v2, progress=5)

    events = _read_events(audit_path)
    # Hashes should differ because config changed
    assert events[0]["config_hash"] != events[1]["config_hash"]


# --- error logging ---


def test_error_logged_with_details(tmp_path):
    """TC-AU-4-01: Error events contain item_id, error_type, message, retry_count."""
    from assay.engine.audit import AuditLogger

    audit_path = tmp_path / "audit.jsonl"
    logger = AuditLogger(audit_path)

    logger.log_error(
        item_id="control-03",
        error_type="provider_error",
        error_message="Rate limit exceeded",
        retry_count=3,
    )

    events = _read_events(audit_path)
    assert len(events) == 1
    e = events[0]
    assert e["event"] == "error"
    assert e["item_id"] == "control-03"
    assert e["error_type"] == "provider_error"
    assert e["error_message"] == "Rate limit exceeded"
    assert e["retry_count"] == 3


# --- prompt hash ---


def test_prompt_hash_is_sha256(tmp_path):
    """TC-AU-5-01: Prompt hash is SHA-256 of the prompt text."""
    from assay.engine.audit import compute_hash

    prompt = "Rate quality 1-5\n---\nContent here."
    expected = "sha256:" + hashlib.sha256(prompt.encode()).hexdigest()

    assert compute_hash(prompt) == expected


# --- phase_complete ---


def test_phase_complete_logged(tmp_path):
    """Phase complete event recorded with summary."""
    from assay.engine.audit import AuditLogger

    audit_path = tmp_path / "audit.jsonl"
    logger = AuditLogger(audit_path)

    logger.log_phase_complete(
        phase="generate",
        total_items=10,
        total_cost_usd=1.50,
        total_tokens=50000,
    )

    events = _read_events(audit_path)
    assert len(events) == 1
    e = events[0]
    assert e["event"] == "phase_complete"
    assert e["phase"] == "generate"
    assert e["total_items"] == 10
    assert e["total_cost_usd"] == 1.50
    assert e["total_tokens"] == 50000
