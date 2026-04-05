import json

import pytest

from assay.engine.state import (
    ExperimentState,
    PhaseState,
    PhaseStatus,
    load_state,
    save_state,
)
from assay.errors import StateError


# --- PhaseState tests ---


def test_phase_state_defaults():
    phase = PhaseState()
    assert phase.status == "not_started"
    assert phase.completed == []
    assert phase.failed == {}
    assert phase.total == 0


def test_phase_state_to_dict():
    phase = PhaseState(
        status="running",
        completed=["g1-01", "g1-02"],
        failed={"g1-03": "safety_refusal"},
        total=10,
    )
    d = phase.to_dict()
    assert d == {
        "status": "running",
        "completed": ["g1-01", "g1-02"],
        "failed": {"g1-03": "safety_refusal"},
        "total": 10,
    }


def test_phase_state_from_dict():
    d = {
        "status": "paused_user",
        "completed": ["g1-01"],
        "failed": {},
        "total": 5,
    }
    phase = PhaseState.from_dict(d)
    assert phase.status == PhaseStatus.PAUSED_USER
    assert phase.completed == ["g1-01"]
    assert phase.total == 5


# --- ExperimentState tests ---


def test_experiment_state_defaults():
    state = ExperimentState(experiment_id="test-001")
    assert state.experiment_id == "test-001"
    assert state.generate.status == "not_started"
    assert state.review.status == "not_started"
    assert state.cost == {}
    assert state.shuffle_mapping == {}


def test_experiment_state_roundtrip():
    state = ExperimentState(
        experiment_id="exp-001",
        generate=PhaseState(
            status="running",
            completed=["g1-01", "g1-02"],
            failed={"g1-03": "timeout"},
            total=10,
        ),
        review=PhaseState(status="not_started", total=30),
        cost={"total_usd": 1.50, "input_tokens": 5000, "output_tokens": 3000},
        shuffle_mapping={"artefact-001": "g1-01"},
    )
    d = state.to_dict()
    restored = ExperimentState.from_dict(d)
    assert restored.experiment_id == "exp-001"
    assert restored.generate.status == "running"
    assert restored.generate.completed == ["g1-01", "g1-02"]
    assert restored.generate.failed == {"g1-03": "timeout"}
    assert restored.review.status == "not_started"
    assert restored.cost["total_usd"] == 1.50
    assert restored.shuffle_mapping["artefact-001"] == "g1-01"


# --- save_state / load_state tests ---


def test_save_and_load_state(tmp_path):
    state_path = tmp_path / "state.json"
    state = ExperimentState(
        experiment_id="test-save",
        generate=PhaseState(status="running", completed=["g1-01"], total=5),
    )
    save_state(state, state_path)

    assert state_path.exists()
    loaded = load_state(state_path)
    assert loaded.experiment_id == "test-save"
    assert loaded.generate.completed == ["g1-01"]


def test_save_state_is_valid_json(tmp_path):
    state_path = tmp_path / "state.json"
    state = ExperimentState(experiment_id="json-test")
    save_state(state, state_path)

    # Should be parseable JSON
    data = json.loads(state_path.read_text())
    assert data["experiment_id"] == "json-test"


def test_save_state_atomic_no_temp_file_left(tmp_path):
    """After a successful save, no .tmp files should remain."""
    state_path = tmp_path / "state.json"
    state = ExperimentState(experiment_id="atomic-test")
    save_state(state, state_path)

    tmp_files = list(tmp_path.glob("*.tmp"))
    assert tmp_files == []


def test_load_state_missing_file(tmp_path):
    state_path = tmp_path / "nonexistent.json"
    result = load_state(state_path)
    assert result is None


def test_load_state_corrupted_file(tmp_path):
    state_path = tmp_path / "state.json"
    state_path.write_text("this is not json {{{")

    with pytest.raises(StateError, match="(?i)corrupt"):
        load_state(state_path)


def test_load_state_missing_required_field(tmp_path):
    """State file with missing experiment_id should raise StateError."""
    state_path = tmp_path / "state.json"
    state_path.write_text(json.dumps({"generate": {}, "review": {}}))

    with pytest.raises(StateError):
        load_state(state_path)


# --- Generator integration test ---


@pytest.mark.asyncio
async def test_generator_updates_state_after_each_item(tmp_path):
    from unittest.mock import AsyncMock

    from assay.engine.generator import run_generate
    from assay.models import (
        ExperimentConfig,
        ProducerGroup,
        ReviewConfig,
        ScoreField,
        ScoreFormat,
    )
    from assay.providers.base import GenerateResult as ProviderGenerateResult

    config = ExperimentConfig(
        default_provider="anthropic",
        default_model="claude-sonnet-4-20250514",
        producer_groups=[
            ProducerGroup(name="control", user_prompt="Write", sample_size=3),
        ],
        review_configs=[ReviewConfig(name="r1", user_prompt="rate", reviewers_per_artefact=1)],
        score_format=ScoreFormat(fields=[ScoreField(name="q")]),
    )

    provider = AsyncMock()
    provider.generate = AsyncMock(
        return_value=ProviderGenerateResult(
            content="Generated text",
            input_tokens=100,
            output_tokens=50,
            model="claude-sonnet-4-20250514",
            provider="anthropic",
        )
    )
    providers = {"anthropic": provider}

    config_path = tmp_path / "experiment.yaml"
    config_path.write_text("name: test\n")

    result = await run_generate(config, tmp_path, providers, config_path)

    # State file should exist in the experiment directory
    state_path = result.experiment_dir / "state.json"
    assert state_path.exists()

    loaded = load_state(state_path)
    assert loaded is not None
    assert set(loaded.generate.completed) == {"control-01", "control-02", "control-03"}
    assert loaded.generate.status == "completed"
    assert loaded.generate.total == 3
