"""Tests for P5-C02 hardening: security, correctness, and test gaps.

Covers: path traversal (C1, C2), budget bypass (I7), atomic writes (I14),
extract preconditions (I13), refusal markers (M9), pricing import (S5),
token format assertion (S6), provider factory, PhaseStatus enum,
and .last-experiment pointer (I6).
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from assay.engine.cost import CostTracker, PRICING
from assay.engine.state import PhaseStatus, save_state, ExperimentState
from assay.output.writer import sanitise_name, write_artefact, atomic_write_text, validate_path


# --- Security: C1 path traversal experiment name ---


def test_sanitise_name_removes_traversal():
    """Experiment names with path traversal characters are sanitised (C1)."""
    assert "/" not in sanitise_name("../evil/name")
    assert sanitise_name("../evil/name") == "___evil_name"


def test_sanitise_name_preserves_safe():
    """Normal names pass through sanitise unchanged."""
    assert sanitise_name("my-experiment_v2") == "my-experiment_v2"


# --- Security: C2 path traversal on artefact writes ---


def test_write_artefact_sanitises_traversal(tmp_path):
    """write_artefact sanitises IDs with path traversal characters (C1+C2)."""
    artefacts_dir = tmp_path / "artefacts"
    artefacts_dir.mkdir()
    # The ID gets sanitised, so the file is written safely inside artefacts/
    path = write_artefact(artefacts_dir, "../escape", "content")
    assert path.parent == artefacts_dir
    assert ".." not in path.name


def test_validate_path_rejects_traversal_direct(tmp_path):
    """validate_path catches a path that escapes the parent dir (C2)."""
    artefacts_dir = tmp_path / "artefacts"
    artefacts_dir.mkdir()
    bad_path = artefacts_dir / ".." / "escape.txt"
    with pytest.raises(ValueError, match="Path traversal"):
        validate_path(bad_path, artefacts_dir)


def test_validate_path_accepts_child(tmp_path):
    """validate_path accepts a path inside the parent."""
    child = tmp_path / "file.txt"
    validate_path(child, tmp_path)  # Should not raise


def test_validate_path_rejects_escape(tmp_path):
    """validate_path rejects a path outside the parent."""
    outside = tmp_path.parent / "escape.txt"
    with pytest.raises(ValueError, match="Path traversal"):
        validate_path(outside, tmp_path)


# --- Security: I7 budget bypass via state ---


def test_cost_tracker_rejects_negative_total():
    """CostTracker.from_dict rejects negative total_usd (I7)."""
    from assay.errors import StateError

    with pytest.raises(StateError, match="Invalid total_usd"):
        CostTracker.from_dict({"total_usd": -1.0})


def test_cost_tracker_rejects_inf_total():
    """CostTracker.from_dict rejects infinite total_usd (I7)."""
    from assay.errors import StateError

    with pytest.raises(StateError, match="Invalid total_usd"):
        CostTracker.from_dict({"total_usd": float("inf")})


def test_cost_tracker_rejects_nan_total():
    """CostTracker.from_dict rejects NaN total_usd (I7)."""
    from assay.errors import StateError

    with pytest.raises(StateError, match="Invalid total_usd"):
        CostTracker.from_dict({"total_usd": float("nan")})


def test_cost_tracker_accepts_zero():
    """CostTracker.from_dict accepts zero total_usd."""
    tracker = CostTracker.from_dict({"total_usd": 0.0})
    assert tracker.total_usd == 0.0


# --- Security: C3 record_and_check ---


def test_record_and_check_raises_on_budget():
    """record_and_check combines record and check atomically (C3)."""
    from assay.errors import BudgetExceededError
    from assay.providers.base import GenerateResult

    tracker = CostTracker(budget_limit=0.001)
    result = GenerateResult(
        content="ok",
        input_tokens=100_000,
        output_tokens=100_000,
        model="claude-sonnet-4-6",
        provider="anthropic",
    )
    with pytest.raises(BudgetExceededError):
        tracker.record_and_check(result)


# --- Correctness: I4 PhaseStatus enum ---


def test_phase_status_values():
    """PhaseStatus enum has all expected values."""
    assert PhaseStatus.NOT_STARTED == "not_started"
    assert PhaseStatus.RUNNING == "running"
    assert PhaseStatus.PAUSED_USER == "paused_user"
    assert PhaseStatus.PAUSED_BUDGET == "paused_budget"
    assert PhaseStatus.PAUSED_ERROR == "paused_error"
    assert PhaseStatus.COMPLETED == "completed"


def test_phase_status_string_comparison():
    """PhaseStatus compares equal to plain strings (StrEnum)."""
    assert PhaseStatus.COMPLETED == "completed"


# --- Correctness: I14 atomic write crash ---


def test_atomic_write_preserves_on_crash(tmp_path):
    """If os.rename/replace fails, original file is preserved (I14)."""
    target = tmp_path / "data.txt"
    target.write_text("original", encoding="utf-8")

    with patch("assay.output.writer.Path.replace", side_effect=OSError("disk full")):
        with pytest.raises(OSError):
            atomic_write_text(target, "new content")

    assert target.read_text(encoding="utf-8") == "original"


def test_atomic_write_creates_file(tmp_path):
    """atomic_write_text creates a new file."""
    target = tmp_path / "new.txt"
    atomic_write_text(target, "hello")
    assert target.read_text(encoding="utf-8") == "hello"


# --- Test gaps: I13 extract preconditions ---


def test_extract_no_state_file(tmp_path):
    """run_extract raises StateError with no state file (I13)."""
    from assay.errors import StateError
    from assay.engine.extractor import run_extract
    from assay.models import ExperimentConfig, ProducerGroup, ReviewConfig, ScoreField, ScoreFormat

    config = ExperimentConfig(
        default_provider="anthropic",
        default_model="claude-sonnet-4-6",
        producer_groups=(ProducerGroup(name="g", user_prompt="p", sample_size=1),),
        review_configs=(ReviewConfig(name="r", user_prompt="p", reviewers_per_artefact=1),),
        score_format=ScoreFormat(fields=(ScoreField(name="quality"),)),
    )

    with pytest.raises(StateError, match="No state file"):
        run_extract(config, tmp_path)


def test_extract_incomplete_review(tmp_path):
    """run_extract raises StateError if review not completed (I13)."""
    from assay.errors import StateError
    from assay.engine.extractor import run_extract
    from assay.models import ExperimentConfig, ProducerGroup, ReviewConfig, ScoreField, ScoreFormat

    config = ExperimentConfig(
        default_provider="anthropic",
        default_model="claude-sonnet-4-6",
        producer_groups=(ProducerGroup(name="g", user_prompt="p", sample_size=1),),
        review_configs=(ReviewConfig(name="r", user_prompt="p", reviewers_per_artefact=1),),
        score_format=ScoreFormat(fields=(ScoreField(name="quality"),)),
    )

    state = ExperimentState(experiment_id="test")
    state.generate.status = PhaseStatus.COMPLETED
    state.review.status = PhaseStatus.RUNNING
    save_state(state, tmp_path / "state.json")

    with pytest.raises(StateError, match="Review phase not complete"):
        run_extract(config, tmp_path)


# --- Test gaps: M9 refusal markers ---


@pytest.mark.parametrize(
    "marker",
    [
        "i cannot",
        "i'm unable to",
        "i apologize",
        "i can't",
        "i'm not able to",
    ],
)
def test_refusal_marker_detected(marker):
    """Each refusal marker is detected by is_content_error (M9)."""
    from assay.engine.retry import is_content_error
    from assay.providers.base import GenerateResult

    result = GenerateResult(
        content=f"{marker} do this task",
        input_tokens=10,
        output_tokens=10,
        model="m",
        provider="p",
    )
    assert is_content_error(result) is True


# --- Test gaps: S5 pricing from source ---


def test_pricing_contains_known_models():
    """PRICING dict loaded from YAML has expected models (S5)."""
    assert "anthropic" in PRICING
    assert "claude-sonnet-4-6" in PRICING["anthropic"]
    assert "openai" in PRICING
    assert "gpt-4o" in PRICING["openai"]
    assert "google" in PRICING
    assert "gemini-2.5-pro" in PRICING["google"]


def test_pricing_values_positive():
    """All pricing values are positive floats (S5)."""
    for provider, models in PRICING.items():
        for model, prices in models.items():
            assert prices["input"] > 0, f"{provider}/{model} input"
            assert prices["output"] > 0, f"{provider}/{model} output"


# --- Test gaps: S6 token count in format_complete ---


def test_format_complete_contains_tokens():
    """format_complete output includes token representations (S6)."""
    from assay.engine.progress import format_complete

    result = format_complete(
        phase="generate",
        total_items=10,
        total_cost_usd=1.50,
        total_input_tokens=50_000,
        total_output_tokens=150_000,
    )
    assert "50K" in result  # input tokens
    assert "150K" in result  # output tokens
    assert "tokens" in result.lower()


# --- Provider factory ---


def test_factory_unknown_provider():
    """create_providers raises KeyError for unknown provider."""
    from assay.providers.factory import create_providers

    with pytest.raises(KeyError, match="Unknown provider"):
        create_providers({"nonexistent"})


# --- .last-experiment pointer (I6) ---


def test_find_experiment_dir_uses_pointer(tmp_path):
    """_find_experiment_dir reads .last-experiment pointer (I6)."""
    from assay.cli import _find_experiment_dir

    # Create a config file
    config_path = tmp_path / "config.yaml"
    config_path.write_text("dummy", encoding="utf-8")

    # Create experiments dir and experiment dir within it
    experiments_dir = tmp_path / "experiments"
    experiments_dir.mkdir()
    exp_dir = experiments_dir / "test-20260403-120000"
    exp_dir.mkdir()
    (exp_dir / "state.json").write_text('{"experiment_id": "test"}', encoding="utf-8")

    # Write pointer inside experiments dir
    (experiments_dir / ".last-experiment").write_text("test-20260403-120000", encoding="utf-8")

    result = _find_experiment_dir(config_path)
    assert result == exp_dir
