"""Tests for cost tracking and budget enforcement (P2-C04).

Test cases: TC-CM-1-01, -02, -03, TC-CM-2-01, -02, TC-CM-3-01, TC-CM-4-01
"""

from unittest.mock import AsyncMock

import pytest

from assay.engine.state import load_state
from assay.errors import BudgetExceededError
from assay.models import (
    ExperimentConfig,
    ProducerGroup,
    ReviewConfig,
    ScoreField,
    ScoreFormat,
)
from assay.providers.base import GenerateResult


# --- Unit tests for calculate_cost ---


def test_calculate_cost_known_model():
    """TC-CM-1-02: Cost calculation uses correct pricing for known models."""
    from assay.engine.cost import calculate_cost

    result = GenerateResult(
        content="text",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        model="claude-sonnet-4-6",
        provider="anthropic",
    )
    cost = calculate_cost(result)
    # input: 1M * 3.0/1M = 3.0, output: 1M * 15.0/1M = 15.0
    assert cost == 18.0


def test_calculate_cost_unknown_model():
    """Unknown model returns 0 cost (no crash)."""
    from assay.engine.cost import calculate_cost

    result = GenerateResult(
        content="text",
        input_tokens=1000,
        output_tokens=500,
        model="unknown-model",
        provider="unknown-provider",
    )
    cost = calculate_cost(result)
    assert cost == 0.0


def test_calculate_cost_openai():
    """Cost calculation for OpenAI model."""
    from assay.engine.cost import calculate_cost

    result = GenerateResult(
        content="text",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        model="gpt-4o",
        provider="openai",
    )
    cost = calculate_cost(result)
    # input: 1M * 2.5/1M = 2.5, output: 1M * 10.0/1M = 10.0
    assert cost == 12.5


def test_calculate_cost_small_tokens():
    """Cost for typical small call."""
    from assay.engine.cost import calculate_cost

    result = GenerateResult(
        content="text",
        input_tokens=100,
        output_tokens=50,
        model="claude-sonnet-4-6",
        provider="anthropic",
    )
    cost = calculate_cost(result)
    # input: 100 * 3.0/1M = 0.0003, output: 50 * 15.0/1M = 0.00075
    assert abs(cost - 0.00105) < 1e-10


# --- CostTracker tests ---


def test_cost_tracker_accumulates():
    """TC-CM-1-02: Cost accumulates across multiple calls."""
    from assay.engine.cost import CostTracker, calculate_cost

    tracker = CostTracker()

    r1 = GenerateResult(
        content="text",
        input_tokens=100,
        output_tokens=50,
        model="claude-sonnet-4-6",
        provider="anthropic",
    )
    r2 = GenerateResult(
        content="text",
        input_tokens=200,
        output_tokens=100,
        model="gpt-4o",
        provider="openai",
    )

    tracker.record(r1)
    tracker.record(r2)

    expected = calculate_cost(r1) + calculate_cost(r2)
    assert abs(tracker.total_usd - expected) < 1e-10


def test_cost_tracker_budget_exceeded():
    """TC-CM-1-01: Budget exceeded raises BudgetExceededError."""
    from assay.engine.cost import CostTracker

    tracker = CostTracker(budget_limit=0.001)

    result = GenerateResult(
        content="text",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        model="claude-sonnet-4-6",
        provider="anthropic",
    )

    tracker.record(result)
    with pytest.raises(BudgetExceededError) as exc_info:
        tracker.check_budget()

    assert exc_info.value.spent == 18.0
    assert exc_info.value.limit == 0.001


def test_cost_tracker_no_budget_no_error():
    """TC-CM-4-01: No budget_limit means no check."""
    from assay.engine.cost import CostTracker

    tracker = CostTracker(budget_limit=None)

    result = GenerateResult(
        content="text",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        model="claude-sonnet-4-6",
        provider="anthropic",
    )

    tracker.record(result)
    tracker.check_budget()  # should not raise


def test_cost_tracker_under_budget_no_error():
    """Under budget does not raise."""
    from assay.engine.cost import CostTracker

    tracker = CostTracker(budget_limit=100.0)

    result = GenerateResult(
        content="text",
        input_tokens=100,
        output_tokens=50,
        model="claude-sonnet-4-6",
        provider="anthropic",
    )

    tracker.record(result)
    tracker.check_budget()  # should not raise


def test_cost_tracker_to_dict():
    """Cost tracker serializes to state dict."""
    from assay.engine.cost import CostTracker

    tracker = CostTracker()

    r1 = GenerateResult(
        content="text",
        input_tokens=100,
        output_tokens=50,
        model="claude-sonnet-4-6",
        provider="anthropic",
    )
    tracker.record(r1)

    d = tracker.to_dict()
    assert "total_usd" in d
    assert "providers" in d
    assert "anthropic" in d["providers"]
    assert d["providers"]["anthropic"]["input_tokens"] == 100
    assert d["providers"]["anthropic"]["output_tokens"] == 50


def test_cost_tracker_from_dict():
    """TC-CM-2-01: Cost persists across resume via from_dict."""
    from assay.engine.cost import CostTracker

    tracker = CostTracker(budget_limit=1.0)
    r1 = GenerateResult(
        content="text",
        input_tokens=100,
        output_tokens=50,
        model="claude-sonnet-4-6",
        provider="anthropic",
    )
    tracker.record(r1)

    d = tracker.to_dict()
    restored = CostTracker.from_dict(d, budget_limit=1.0)

    assert abs(restored.total_usd - tracker.total_usd) < 1e-10
    assert restored.to_dict() == d


def test_cost_tracker_resumed_budget_check():
    """TC-CM-2-02: Resume uses persisted cost for budget check."""
    from assay.engine.cost import CostTracker

    # Simulate a prior run that spent $0.50
    prior = {
        "total_usd": 0.50,
        "providers": {"anthropic": {"input_tokens": 100000, "output_tokens": 50000, "usd": 0.50}},
    }
    tracker = CostTracker.from_dict(prior, budget_limit=0.60)

    # Add more cost to push over budget
    result = GenerateResult(
        content="text",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        model="claude-sonnet-4-6",
        provider="anthropic",
    )
    tracker.record(result)

    with pytest.raises(BudgetExceededError):
        tracker.check_budget()


def test_cost_tracker_summary():
    """TC-CM-3-01: Phase-end summary includes total tokens and cost per provider."""
    from assay.engine.cost import CostTracker

    tracker = CostTracker()

    tracker.record(
        GenerateResult(
            content="text",
            input_tokens=100,
            output_tokens=50,
            model="claude-sonnet-4-6",
            provider="anthropic",
        )
    )
    tracker.record(
        GenerateResult(
            content="text",
            input_tokens=200,
            output_tokens=100,
            model="gpt-4o",
            provider="openai",
        )
    )

    summary = tracker.to_dict()
    assert summary["providers"]["anthropic"]["input_tokens"] == 100
    assert summary["providers"]["anthropic"]["output_tokens"] == 50
    assert summary["providers"]["openai"]["input_tokens"] == 200
    assert summary["providers"]["openai"]["output_tokens"] == 100
    assert summary["total_usd"] > 0


# --- Generator integration test ---


def _make_config(
    groups: list[dict] | None = None,
    budget_limit: float | None = None,
) -> ExperimentConfig:
    if groups is None:
        groups = [
            {"name": "control", "user_prompt": "Write", "sample_size": 3},
        ]
    return ExperimentConfig(
        default_provider="anthropic",
        default_model="claude-sonnet-4-20250514",
        producer_groups=[
            ProducerGroup(
                name=g["name"],
                user_prompt=g["user_prompt"],
                sample_size=g["sample_size"],
                system_prompt=g.get("system_prompt"),
                provider=g.get("provider"),
                model=g.get("model"),
            )
            for g in groups
        ],
        review_configs=[ReviewConfig(name="r1", user_prompt="rate", reviewers_per_artefact=1)],
        score_format=ScoreFormat(fields=[ScoreField(name="q")]),
        budget_limit=budget_limit,
    )


def _make_config_file(tmp_path):
    config_path = tmp_path / "experiment.yaml"
    config_path.write_text("name: test-experiment\n")
    return config_path


def _make_mock_provider(content: str = "Generated text"):
    provider = AsyncMock()

    async def fake_generate(**kwargs):
        return GenerateResult(
            content=content,
            input_tokens=100,
            output_tokens=50,
            model="claude-sonnet-4-6",
            provider="anthropic",
        )

    provider.generate = fake_generate
    return provider


@pytest.mark.asyncio
async def test_generator_tracks_cost(tmp_path):
    """Generator accumulates cost after each call."""
    from assay.engine.generator import run_generate

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 3}],
    )
    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    result = await run_generate(
        config,
        tmp_path,
        providers,
        _make_config_file(tmp_path),
    )

    state = load_state(result.experiment_dir / "state.json")
    assert state.cost != {}
    assert state.cost["total_usd"] > 0
    assert "anthropic" in state.cost["providers"]


@pytest.mark.asyncio
async def test_generator_budget_pauses(tmp_path):
    """TC-CM-1-01: Generator pauses when budget exceeded."""
    from assay.engine.generator import run_generate

    # Budget so low it will be exceeded after first call
    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 5}],
        budget_limit=0.0001,
    )

    provider = AsyncMock()

    async def fake_generate(**kwargs):
        return GenerateResult(
            content="text",
            input_tokens=1_000_000,
            output_tokens=1_000_000,
            model="claude-sonnet-4-6",
            provider="anthropic",
        )

    provider.generate = fake_generate
    providers = {"anthropic": provider}

    result = await run_generate(
        config,
        tmp_path,
        providers,
        _make_config_file(tmp_path),
    )

    state = load_state(result.experiment_dir / "state.json")
    assert state.generate.status == "paused_budget"
    assert result.artefacts_created < 5


@pytest.mark.asyncio
async def test_generator_no_budget_completes(tmp_path):
    """TC-CM-4-01: No budget_limit runs to completion."""
    from assay.engine.generator import run_generate

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 3}],
        budget_limit=None,
    )
    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    result = await run_generate(
        config,
        tmp_path,
        providers,
        _make_config_file(tmp_path),
    )

    assert result.artefacts_created == 3
    state = load_state(result.experiment_dir / "state.json")
    assert state.generate.status == "completed"
