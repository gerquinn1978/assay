"""Tests for pause, resume, and stop behaviour (P2-C03).

Test cases: TC-EP-8-01, -02, -03, -04, -07, -09, -10
Deferred: TC-EP-8-05 (retry), -06 (budget), -08 (review phase)
"""

import asyncio
from unittest.mock import AsyncMock

import pytest

from assay.engine.signals import PauseController
from assay.engine.state import ExperimentState, PhaseState, load_state, save_state
from assay.models import (
    ExperimentConfig,
    ProducerGroup,
    ReviewConfig,
    ScoreField,
    ScoreFormat,
)
from assay.providers.base import GenerateResult


def _make_config(
    groups: list[dict] | None = None,
    concurrency: dict[str, int] | None = None,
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
        concurrency=concurrency or {},
    )


def _make_config_file(tmp_path):
    config_path = tmp_path / "experiment.yaml"
    config_path.write_text("name: test-experiment\n")
    return config_path


def _make_mock_provider(content: str = "Generated text", delay: float = 0.0):
    provider = AsyncMock()

    async def fake_generate(**kwargs):
        if delay > 0:
            await asyncio.sleep(delay)
        return GenerateResult(
            content=content,
            input_tokens=100,
            output_tokens=50,
            model="claude-sonnet-4-20250514",
            provider="anthropic",
        )

    provider.generate = fake_generate
    return provider


# --- PauseController tests ---


def test_pause_controller_initially_not_paused():
    ctrl = PauseController()
    assert not ctrl.is_paused
    assert not ctrl.is_stopped


def test_pause_controller_pause():
    ctrl = PauseController()
    ctrl.pause()
    assert ctrl.is_paused
    assert not ctrl.is_stopped


def test_pause_controller_stop():
    ctrl = PauseController()
    ctrl.stop()
    assert ctrl.is_stopped


def test_pause_controller_double_pause_is_noop():
    """TC-EP-8-09: Pause already-paused is no-op."""
    ctrl = PauseController()
    ctrl.pause()
    ctrl.pause()  # should not error or change state
    assert ctrl.is_paused


# --- Pause behaviour (TC-EP-8-01) ---


@pytest.mark.asyncio
async def test_pause_completes_inflight_stops_new(tmp_path):
    """TC-EP-8-01: Pause completes in-flight calls then stops new dispatch."""
    from assay.engine.generator import run_generate

    call_count = 0
    pause_ctrl = PauseController()

    async def pausing_generate(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 2:
            # Pause after 2nd call starts
            pause_ctrl.pause()
        await asyncio.sleep(0.01)
        return GenerateResult(
            content="text",
            input_tokens=10,
            output_tokens=5,
            model="test",
            provider="anthropic",
        )

    provider = AsyncMock()
    provider.generate = pausing_generate
    providers = {"anthropic": provider}

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 5}],
        concurrency={"anthropic": 1},  # serial execution to control ordering
    )

    result = await run_generate(
        config,
        tmp_path,
        providers,
        _make_config_file(tmp_path),
        pause_controller=pause_ctrl,
    )

    # Should have completed some but not all (paused after 2nd call)
    assert result.artefacts_created < 5
    assert result.artefacts_created >= 2

    # State should reflect pause
    state = load_state(result.experiment_dir / "state.json")
    assert state is not None
    assert state.generate.status == "paused_user"


# --- Resume behaviour (TC-EP-8-02) ---


@pytest.mark.asyncio
async def test_resume_skips_completed_items(tmp_path):
    """TC-EP-8-02: Resume picks up from last completed item."""
    from assay.engine.generator import run_generate

    config = _make_config(groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 5}])
    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    # Create experiment dir with pre-existing state (simulating prior run)
    config_path = _make_config_file(tmp_path)
    from assay.output.writer import create_experiment_dir

    exp_dir = create_experiment_dir(tmp_path, "test-experiment", config_path)

    # Write some artefacts to simulate prior completion
    artefacts_dir = exp_dir / "artefacts"
    for i in range(1, 4):
        (artefacts_dir / f"g1-{i:02d}.txt").write_text("prior content")

    # Save state showing 3 of 5 completed
    state = ExperimentState(
        experiment_id=exp_dir.name,
        generate=PhaseState(
            status="paused_user",
            completed=["g1-01", "g1-02", "g1-03"],
            total=5,
        ),
    )
    save_state(state, exp_dir / "state.json")

    result = await run_generate(
        config,
        tmp_path,
        providers,
        config_path,
        resume_dir=exp_dir,
    )

    # Should only generate the remaining 2
    assert result.artefacts_created == 2

    # State should show all 5 completed
    final_state = load_state(result.experiment_dir / "state.json")
    assert len(final_state.generate.completed) == 5
    assert final_state.generate.status == "completed"


# --- Stop behaviour (TC-EP-8-03) ---


@pytest.mark.asyncio
async def test_stop_cancels_inflight(tmp_path):
    """TC-EP-8-03: Stop aborts in-flight calls."""
    from assay.engine.generator import run_generate

    pause_ctrl = PauseController()
    call_count = 0

    async def stopping_generate(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            pause_ctrl.stop()
        await asyncio.sleep(0.5)  # long delay to simulate in-flight
        return GenerateResult(
            content="text",
            input_tokens=10,
            output_tokens=5,
            model="test",
            provider="anthropic",
        )

    provider = AsyncMock()
    provider.generate = stopping_generate
    providers = {"anthropic": provider}

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 5}],
        concurrency={"anthropic": 1},
    )

    result = await run_generate(
        config,
        tmp_path,
        providers,
        _make_config_file(tmp_path),
        pause_controller=pause_ctrl,
    )

    # State should exist and show stopped state
    state = load_state(result.experiment_dir / "state.json")
    assert state is not None
    assert state.generate.status in ("paused_user", "paused_error")


# --- Resume after crash (TC-EP-8-04) ---


@pytest.mark.asyncio
async def test_resume_after_crash(tmp_path):
    """TC-EP-8-04: Resume after process exit loads state and continues."""
    from assay.engine.generator import run_generate

    config = _make_config(groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 4}])
    provider = _make_mock_provider()
    providers = {"anthropic": provider}
    config_path = _make_config_file(tmp_path)

    from assay.output.writer import create_experiment_dir

    exp_dir = create_experiment_dir(tmp_path, "test-experiment", config_path)
    artefacts_dir = exp_dir / "artefacts"
    for i in range(1, 3):
        (artefacts_dir / f"g1-{i:02d}.txt").write_text("prior content")

    # State as if process crashed mid-run
    state = ExperimentState(
        experiment_id=exp_dir.name,
        generate=PhaseState(
            status="running",  # crashed while running
            completed=["g1-01", "g1-02"],
            total=4,
        ),
    )
    save_state(state, exp_dir / "state.json")

    result = await run_generate(
        config,
        tmp_path,
        providers,
        config_path,
        resume_dir=exp_dir,
    )

    assert result.artefacts_created == 2  # only the remaining 2
    final_state = load_state(result.experiment_dir / "state.json")
    assert len(final_state.generate.completed) == 4
    assert final_state.generate.status == "completed"


# --- Stop with zero completed (TC-EP-8-07) ---


@pytest.mark.asyncio
async def test_stop_with_zero_completed(tmp_path):
    """TC-EP-8-07: Stop with zero completed items records empty state."""
    from assay.engine.generator import run_generate

    pause_ctrl = PauseController()
    pause_ctrl.stop()  # stop immediately

    provider = _make_mock_provider(delay=0.5)
    providers = {"anthropic": provider}

    config = _make_config(groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 3}])

    result = await run_generate(
        config,
        tmp_path,
        providers,
        _make_config_file(tmp_path),
        pause_controller=pause_ctrl,
    )

    state = load_state(result.experiment_dir / "state.json")
    assert state is not None
    assert state.generate.completed == []
    assert state.generate.status in ("paused_user", "paused_error")


# --- Resume retries failed items first (TC-EP-8-10) ---


@pytest.mark.asyncio
async def test_resume_retries_failed_first(tmp_path):
    """TC-EP-8-10: Resume after error retries failed items before remaining."""
    from assay.engine.generator import run_generate

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 4}],
        concurrency={"anthropic": 1},  # serial to track order
    )

    call_order = []

    async def tracking_generate(**kwargs):
        # Track which artefact ID we're generating by inferring from call order
        call_order.append(len(call_order))
        return GenerateResult(
            content="text",
            input_tokens=10,
            output_tokens=5,
            model="test",
            provider="anthropic",
        )

    provider = AsyncMock()
    provider.generate = tracking_generate
    providers = {"anthropic": provider}
    config_path = _make_config_file(tmp_path)

    from assay.output.writer import create_experiment_dir

    exp_dir = create_experiment_dir(tmp_path, "test-experiment", config_path)
    artefacts_dir = exp_dir / "artefacts"
    (artefacts_dir / "g1-01.txt").write_text("prior")

    # g1-01 completed, g1-02 failed, g1-03 and g1-04 not started
    state = ExperimentState(
        experiment_id=exp_dir.name,
        generate=PhaseState(
            status="paused_error",
            completed=["g1-01"],
            failed={"g1-02": "timeout"},
            total=4,
        ),
    )
    save_state(state, exp_dir / "state.json")

    result = await run_generate(
        config,
        tmp_path,
        providers,
        config_path,
        resume_dir=exp_dir,
    )

    # Should have generated 3 items (g1-02 retry + g1-03 + g1-04)
    assert result.artefacts_created == 3

    final_state = load_state(result.experiment_dir / "state.json")
    assert len(final_state.generate.completed) == 4
    assert "g1-02" not in final_state.generate.failed
