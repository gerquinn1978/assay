"""Tests for review phase — shuffle, blindness, dispatch (P3-C01).

Test cases: TC-EP-3-01, TC-EP-5-01, -02, TC-EP-6-01, -02,
            TC-EP-12-01, -02, -03, TC-EP-8-08
"""

from unittest.mock import AsyncMock

import pytest

from assay.engine.state import ExperimentState, PhaseState, PhaseStatus, load_state, save_state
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
    review_configs: list[dict] | None = None,
) -> ExperimentConfig:
    if groups is None:
        groups = [
            {"name": "control", "user_prompt": "Write something", "sample_size": 2},
            {"name": "treatment", "user_prompt": "Write better", "sample_size": 2},
        ]
    if review_configs is None:
        review_configs = [
            {"name": "quality", "user_prompt": "Rate the quality 1-5", "reviewers_per_artefact": 1},
        ]
    return ExperimentConfig(
        default_provider="anthropic",
        default_model="claude-sonnet-4-6",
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
        review_configs=[
            ReviewConfig(
                name=rc["name"],
                user_prompt=rc["user_prompt"],
                reviewers_per_artefact=rc["reviewers_per_artefact"],
                system_prompt=rc.get("system_prompt"),
                provider=rc.get("provider"),
                model=rc.get("model"),
            )
            for rc in review_configs
        ],
        score_format=ScoreFormat(fields=[ScoreField(name="quality")]),
    )


def _setup_experiment(tmp_path, config, artefact_contents: dict[str, str] | None = None):
    """Create experiment dir with completed generate phase and artefacts."""
    exp_dir = tmp_path / "test-exp-20260403-120000"
    exp_dir.mkdir()
    artefacts_dir = exp_dir / "artefacts"
    artefacts_dir.mkdir()
    (exp_dir / "reviews").mkdir()
    (exp_dir / "results").mkdir()
    config_path = exp_dir / "config.yaml"
    config_path.write_text("name: test\n")

    # Build artefact IDs from config
    all_ids = []
    for group in config.producer_groups:
        for i in range(1, group.sample_size + 1):
            aid = f"{group.name}-{i:02d}"
            all_ids.append(aid)
            content = (artefact_contents or {}).get(aid, f"Content from {aid}")
            (artefacts_dir / f"{aid}.txt").write_text(content)

    # State: generate completed
    state = ExperimentState(
        experiment_id=exp_dir.name,
        generate=PhaseState(
            status=PhaseStatus.COMPLETED,
            completed=all_ids,
            total=len(all_ids),
        ),
    )
    save_state(state, exp_dir / "state.json")
    return exp_dir


def _make_mock_provider():
    provider = AsyncMock()

    async def fake_generate(**kwargs):
        return GenerateResult(
            content="quality: 4\nSCORES:\nquality: 4",
            input_tokens=50,
            output_tokens=30,
            model="claude-sonnet-4-6",
            provider="anthropic",
        )

    provider.generate = fake_generate
    return provider


# --- build_reviewer_prompt tests ---


def test_reviewer_prompt_contains_no_group_info():
    """TC-EP-5-01: Reviewer prompt must not contain group identifiers."""
    from assay.engine.reviewer import build_reviewer_prompt

    rc = ReviewConfig(
        name="quality",
        user_prompt="Rate quality 1-5",
        reviewers_per_artefact=1,
    )
    content = "This is a generated essay about cats."

    prompt = build_reviewer_prompt(rc, content)

    # Must not contain group names
    assert "control" not in prompt.lower()
    assert "treatment" not in prompt.lower()
    # Must contain the rubric and content
    assert "Rate quality 1-5" in prompt
    assert "This is a generated essay about cats." in prompt


def test_reviewer_prompt_contains_only_rubric_and_content():
    """TC-EP-5-02: Reviewer prompt is rubric + separator + content only."""
    from assay.engine.reviewer import build_reviewer_prompt

    rc = ReviewConfig(
        name="quality",
        user_prompt="Rate 1-5",
        reviewers_per_artefact=1,
    )
    prompt = build_reviewer_prompt(rc, "Essay content here.")

    assert prompt == "Rate 1-5\n---\nEssay content here."


# --- Shuffle mapping tests ---


def test_shuffle_mapping_assigns_anonymised_ids():
    """TC-EP-6-01: Shuffle mapping creates artefact-001..N IDs."""
    from assay.engine.reviewer import build_shuffle_mapping

    artefact_ids = ["control-01", "control-02", "treatment-01", "treatment-02"]
    mapping = build_shuffle_mapping(artefact_ids)

    # Should have same count
    assert len(mapping) == 4
    # Values should be anonymised IDs
    anon_ids = sorted(mapping.values())
    assert anon_ids == ["artefact-001", "artefact-002", "artefact-003", "artefact-004"]
    # Keys should be the original IDs
    assert set(mapping.keys()) == set(artefact_ids)


def test_shuffle_mapping_is_randomised():
    """Shuffle mapping should not always be in original order."""
    from assay.engine.reviewer import build_shuffle_mapping

    ids = [f"g-{i:02d}" for i in range(1, 21)]  # 20 items

    # Run multiple times — at least one should differ from sorted order
    orderings = set()
    for _ in range(10):
        mapping = build_shuffle_mapping(ids)
        order = tuple(mapping[id] for id in ids)
        orderings.add(order)

    # With 20 items, probability of same ordering 10 times is ~1/20!^9 ≈ 0
    assert len(orderings) > 1


# --- Integration tests ---


@pytest.mark.asyncio
async def test_review_produces_correct_count(tmp_path):
    """TC-EP-3-01: Review count = configs × artefacts × reviewers_per_artefact."""
    from assay.engine.reviewer import run_review

    config = _make_config(
        groups=[
            {"name": "g1", "user_prompt": "Write", "sample_size": 2},
            {"name": "g2", "user_prompt": "Write", "sample_size": 2},
        ],
        review_configs=[
            {"name": "quality", "user_prompt": "Rate 1-5", "reviewers_per_artefact": 2},
        ],
    )

    exp_dir = _setup_experiment(tmp_path, config)
    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    result = await run_review(config, providers, exp_dir)

    # 4 artefacts × 2 reviewers × 1 review config = 8 reviews
    assert result.reviews_created == 8

    state = load_state(exp_dir / "state.json")
    assert state.review.status == "completed"
    assert len(state.review.completed) == 8


@pytest.mark.asyncio
async def test_review_system_prompt_sent(tmp_path):
    """TC-EP-12-01: System prompt from ReviewConfig sent to provider."""
    from assay.engine.reviewer import run_review

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 1}],
        review_configs=[
            {
                "name": "quality",
                "user_prompt": "Rate 1-5",
                "reviewers_per_artefact": 1,
                "system_prompt": "You are a strict reviewer.",
            },
        ],
    )

    exp_dir = _setup_experiment(tmp_path, config)

    calls = []

    async def tracking_generate(**kwargs):
        calls.append(kwargs)
        return GenerateResult(
            content="quality: 4",
            input_tokens=50,
            output_tokens=30,
            model="claude-sonnet-4-6",
            provider="anthropic",
        )

    provider = AsyncMock()
    provider.generate = tracking_generate
    providers = {"anthropic": provider}

    await run_review(config, providers, exp_dir)

    assert len(calls) == 1
    assert calls[0]["system_prompt"] == "You are a strict reviewer."


@pytest.mark.asyncio
async def test_review_no_system_prompt_omitted(tmp_path):
    """TC-EP-12-02: No system_prompt means None sent (not empty string)."""
    from assay.engine.reviewer import run_review

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 1}],
        review_configs=[
            {"name": "quality", "user_prompt": "Rate 1-5", "reviewers_per_artefact": 1},
        ],
    )

    exp_dir = _setup_experiment(tmp_path, config)

    calls = []

    async def tracking_generate(**kwargs):
        calls.append(kwargs)
        return GenerateResult(
            content="quality: 4",
            input_tokens=50,
            output_tokens=30,
            model="claude-sonnet-4-6",
            provider="anthropic",
        )

    provider = AsyncMock()
    provider.generate = tracking_generate
    providers = {"anthropic": provider}

    await run_review(config, providers, exp_dir)

    assert calls[0]["system_prompt"] is None


@pytest.mark.asyncio
async def test_shuffle_mapping_persists(tmp_path):
    """TC-EP-6-02: Shuffle mapping persisted in state and stable on resume."""
    from assay.engine.reviewer import run_review

    config = _make_config(
        groups=[
            {"name": "g1", "user_prompt": "Write", "sample_size": 2},
        ],
        review_configs=[
            {"name": "quality", "user_prompt": "Rate 1-5", "reviewers_per_artefact": 1},
        ],
    )

    exp_dir = _setup_experiment(tmp_path, config)
    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    await run_review(config, providers, exp_dir)

    state = load_state(exp_dir / "state.json")
    assert state.shuffle_mapping != {}
    assert len(state.shuffle_mapping) == 2

    # Anonymised IDs should be in the mapping values
    anon_ids = sorted(state.shuffle_mapping.values())
    assert anon_ids == ["artefact-001", "artefact-002"]


@pytest.mark.asyncio
async def test_review_resume_preserves_shuffle(tmp_path):
    """TC-EP-8-08: Resume review phase uses existing shuffle mapping."""
    from assay.engine.reviewer import run_review

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 3}],
        review_configs=[
            {"name": "quality", "user_prompt": "Rate 1-5", "reviewers_per_artefact": 1},
        ],
    )

    exp_dir = _setup_experiment(tmp_path, config)

    # Pre-set shuffle mapping and partial review state
    state = load_state(exp_dir / "state.json")
    state.shuffle_mapping = {
        "g1-01": "artefact-001",
        "g1-02": "artefact-002",
        "g1-03": "artefact-003",
    }
    state.review = PhaseState(
        status="paused_user",
        completed=["quality/artefact-001-r1"],
        total=3,
    )
    save_state(state, exp_dir / "state.json")

    # Write the existing review file
    review_dir = exp_dir / "reviews" / "quality"
    review_dir.mkdir(parents=True, exist_ok=True)
    (review_dir / "artefact-001-r1.txt").write_text("quality: 3")

    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    result = await run_review(config, providers, exp_dir)

    # Should only create 2 new reviews (3 total - 1 completed)
    assert result.reviews_created == 2

    final_state = load_state(exp_dir / "state.json")
    assert len(final_state.review.completed) == 3
    assert final_state.review.status == "completed"
    # Shuffle mapping unchanged
    assert final_state.shuffle_mapping == state.shuffle_mapping


@pytest.mark.asyncio
async def test_review_files_use_anonymised_ids(tmp_path):
    """Review files are saved with anonymised IDs, not original group IDs."""
    from assay.engine.reviewer import run_review

    config = _make_config(
        groups=[{"name": "control", "user_prompt": "Write", "sample_size": 1}],
        review_configs=[
            {"name": "quality", "user_prompt": "Rate 1-5", "reviewers_per_artefact": 1},
        ],
    )

    exp_dir = _setup_experiment(tmp_path, config)
    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    await run_review(config, providers, exp_dir)

    review_dir = exp_dir / "reviews" / "quality"
    review_files = list(review_dir.glob("*.txt"))
    assert len(review_files) == 1

    # Filename should use anonymised ID, not "control-01"
    filename = review_files[0].name
    assert filename.startswith("artefact-")
    assert "control" not in filename


# --- I12: run_review pause/stop/budget tests ---


@pytest.mark.asyncio
async def test_review_stops_on_pre_stopped_controller(tmp_path):
    """run_review with a pre-stopped controller creates no reviews."""
    from assay.engine.reviewer import run_review
    from assay.engine.signals import PauseController

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 2}],
        review_configs=[
            {"name": "quality", "user_prompt": "Rate", "reviewers_per_artefact": 1},
        ],
    )
    exp_dir = _setup_experiment(tmp_path, config)
    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    ctrl = PauseController()
    ctrl.stop()

    result = await run_review(config, providers, exp_dir, pause_controller=ctrl)
    assert result.reviews_created == 0

    final_state = load_state(exp_dir / "state.json")
    assert final_state.review.status == PhaseStatus.PAUSED_USER


@pytest.mark.asyncio
async def test_review_pauses_on_budget(tmp_path):
    """run_review pauses when budget is exceeded."""
    from assay.engine.reviewer import run_review
    from types import MappingProxyType

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 2}],
        review_configs=[
            {"name": "quality", "user_prompt": "Rate", "reviewers_per_artefact": 1},
        ],
    )
    # Set a very low budget so it triggers after 1 or 2 reviews
    config = ExperimentConfig(
        default_provider=config.default_provider,
        default_model=config.default_model,
        producer_groups=config.producer_groups,
        review_configs=config.review_configs,
        score_format=config.score_format,
        budget_limit=0.000001,  # Effectively zero
        concurrency=MappingProxyType({"anthropic": 1}),  # Sequential for determinism
    )

    exp_dir = _setup_experiment(tmp_path, config)
    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    result = await run_review(config, providers, exp_dir)

    final_state = load_state(exp_dir / "state.json")
    assert final_state.review.status == PhaseStatus.PAUSED_BUDGET


@pytest.mark.asyncio
async def test_review_precondition_generate_not_complete(tmp_path):
    """run_review raises StateError if generate phase is not complete."""
    from assay.engine.reviewer import run_review
    from assay.errors import StateError

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 1}],
    )
    exp_dir = tmp_path / "test-exp"
    exp_dir.mkdir()
    (exp_dir / "artefacts").mkdir()
    (exp_dir / "reviews").mkdir()

    # State with generate still running
    state = ExperimentState(
        experiment_id=exp_dir.name,
        generate=PhaseState(status=PhaseStatus.RUNNING, total=1),
    )
    save_state(state, exp_dir / "state.json")

    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    with pytest.raises(StateError, match="Generate phase not complete"):
        await run_review(config, providers, exp_dir)
