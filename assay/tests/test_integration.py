"""End-to-end integration tests (P4-C01).

Test cases: TC-EP-1-01, -02, -03, -04, TC-DO-4-01
Tests the full generate → review → extract pipeline with mock providers.
"""

import csv
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
import yaml

from assay.config import load_config
from assay.engine.extractor import run_extract
from assay.engine.generator import run_generate
from assay.engine.reviewer import run_review
from assay.engine.state import load_state
from assay.providers.base import GenerateResult


def _write_config(tmp_path: Path) -> Path:
    """Write a minimal valid config YAML and return its path."""
    config_data = {
        "name": "integration-test",
        "default_provider": "anthropic",
        "default_model": "claude-sonnet-4-6",
        "producer_groups": [
            {"name": "control", "user_prompt": "Write a short essay.", "sample_size": 2},
            {"name": "treatment", "user_prompt": "Write a better essay.", "sample_size": 2},
        ],
        "review_configs": [
            {
                "name": "quality",
                "user_prompt": "Rate quality 1-5",
                "reviewers_per_artefact": 2,
            },
        ],
        "score_format": {
            "fields": [{"name": "quality"}],
        },
    }
    config_path = tmp_path / "experiment.yaml"
    config_path.write_text(yaml.dump(config_data))
    return config_path


def _make_mock_provider(generate_content: str = "This is a generated essay."):
    """Create a mock provider that returns canned responses."""
    provider = AsyncMock()
    call_count = 0

    async def fake_generate(**kwargs):
        nonlocal call_count
        call_count += 1
        # For review calls, return a scored response
        if "Rate quality" in kwargs.get("user_prompt", ""):
            content = f"Good work.\nSCORES:\nquality: {(call_count % 5) + 1}"
        else:
            content = f"{generate_content} (#{call_count})"
        return GenerateResult(
            content=content,
            input_tokens=100,
            output_tokens=200,
            model="claude-sonnet-4-6",
            provider="anthropic",
        )

    provider.generate = fake_generate
    return provider


# --- Full pipeline test ---


@pytest.mark.asyncio
async def test_full_pipeline_generate_review_extract(tmp_path):
    """End-to-end: generate → review → extract produces all outputs."""
    config_path = _write_config(tmp_path)
    config = load_config(config_path)
    provider = _make_mock_provider()
    providers = {"anthropic": provider}
    output_base = tmp_path / "output"
    output_base.mkdir()

    # Phase 1: Generate
    gen_result = await run_generate(config, output_base, providers, config_path)
    exp_dir = gen_result.experiment_dir
    assert gen_result.artefacts_created == 4  # 2 groups x 2 samples

    # Phase 2: Review
    rev_result = await run_review(config, providers, exp_dir)
    assert rev_result.reviews_created == 8  # 4 artefacts x 2 reviewers

    # Phase 3: Extract
    ext_result = run_extract(config, exp_dir)
    assert len(ext_result.scores_files) == 1
    assert ext_result.group_mapping_file.exists()

    # Verify CSV
    with open(ext_result.scores_files[0]) as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 8  # 4 artefacts x 2 reviewers
    for row in rows:
        assert row["quality"] != ""  # All should have scores

    # Verify group mapping
    with open(ext_result.group_mapping_file) as f:
        mapping_rows = list(csv.DictReader(f))
    assert len(mapping_rows) == 4
    groups = {r["group"] for r in mapping_rows}
    assert groups == {"control", "treatment"}


# --- Phase independence tests ---


@pytest.mark.asyncio
async def test_generate_runs_independently(tmp_path):
    """TC-EP-1-01: Generate creates artefacts, no reviews or CSV."""
    config_path = _write_config(tmp_path)
    config = load_config(config_path)
    provider = _make_mock_provider()
    providers = {"anthropic": provider}
    output_base = tmp_path / "output"
    output_base.mkdir()

    gen_result = await run_generate(config, output_base, providers, config_path)
    exp_dir = gen_result.experiment_dir

    # Artefacts exist
    artefact_files = list((exp_dir / "artefacts").glob("*.txt"))
    assert len(artefact_files) == 4

    # No reviews
    review_files = list((exp_dir / "reviews").rglob("*.txt"))
    assert len(review_files) == 0

    # No CSV
    csv_files = list((exp_dir / "results").glob("*.csv"))
    assert len(csv_files) == 0


@pytest.mark.asyncio
async def test_review_runs_independently_after_generate(tmp_path):
    """TC-EP-1-02: Review creates reviews, no new artefacts."""
    config_path = _write_config(tmp_path)
    config = load_config(config_path)
    provider = _make_mock_provider()
    providers = {"anthropic": provider}
    output_base = tmp_path / "output"
    output_base.mkdir()

    # Generate first
    gen_result = await run_generate(config, output_base, providers, config_path)
    exp_dir = gen_result.experiment_dir
    artefact_count_before = len(list((exp_dir / "artefacts").glob("*.txt")))

    # Review
    rev_result = await run_review(config, providers, exp_dir)
    assert rev_result.reviews_created == 8

    # No new artefacts
    artefact_count_after = len(list((exp_dir / "artefacts").glob("*.txt")))
    assert artefact_count_after == artefact_count_before

    # Reviews exist
    review_files = list((exp_dir / "reviews").rglob("*.txt"))
    assert len(review_files) == 8


@pytest.mark.asyncio
async def test_extract_runs_independently_after_review(tmp_path):
    """TC-EP-1-03: Extract creates CSV, no new artefacts or reviews."""
    config_path = _write_config(tmp_path)
    config = load_config(config_path)
    provider = _make_mock_provider()
    providers = {"anthropic": provider}
    output_base = tmp_path / "output"
    output_base.mkdir()

    # Generate + Review
    gen_result = await run_generate(config, output_base, providers, config_path)
    exp_dir = gen_result.experiment_dir
    await run_review(config, providers, exp_dir)

    review_count_before = len(list((exp_dir / "reviews").rglob("*.txt")))
    artefact_count_before = len(list((exp_dir / "artefacts").glob("*.txt")))

    # Extract
    ext_result = run_extract(config, exp_dir)
    assert ext_result.scores_files[0].exists()

    # No new artefacts or reviews
    assert len(list((exp_dir / "artefacts").glob("*.txt"))) == artefact_count_before
    assert len(list((exp_dir / "reviews").rglob("*.txt"))) == review_count_before


@pytest.mark.asyncio
async def test_review_before_generate_fails(tmp_path):
    """TC-EP-1-04: Review without completed generate raises error."""
    config_path = _write_config(tmp_path)
    config = load_config(config_path)
    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    # Create empty experiment dir without running generate
    exp_dir = tmp_path / "empty-exp"
    exp_dir.mkdir()
    (exp_dir / "artefacts").mkdir()
    (exp_dir / "reviews").mkdir()
    (exp_dir / "results").mkdir()

    # Review should fail — no state file, no completed generate
    with pytest.raises(Exception):
        await run_review(config, providers, exp_dir)


# --- Self-contained directory test ---


@pytest.mark.asyncio
async def test_output_directory_self_contained(tmp_path):
    """TC-DO-4-01: Output directory contains all expected files."""
    config_path = _write_config(tmp_path)
    config = load_config(config_path)
    provider = _make_mock_provider()
    providers = {"anthropic": provider}
    output_base = tmp_path / "output"
    output_base.mkdir()

    # Run full pipeline
    gen_result = await run_generate(config, output_base, providers, config_path)
    exp_dir = gen_result.experiment_dir
    await run_review(config, providers, exp_dir)
    run_extract(config, exp_dir)

    # Check all expected files
    assert (exp_dir / "config.yaml").exists()
    assert (exp_dir / "state.json").exists()
    assert (exp_dir / "artefacts").is_dir()
    assert (exp_dir / "reviews").is_dir()
    assert (exp_dir / "results").is_dir()

    # Artefacts
    assert len(list((exp_dir / "artefacts").glob("*.txt"))) == 4

    # Reviews
    assert len(list((exp_dir / "reviews" / "quality").glob("*.txt"))) == 8

    # Results
    assert (exp_dir / "results" / "scores.csv").exists()
    assert (exp_dir / "results" / "group-mapping.csv").exists()

    # State is complete
    state = load_state(exp_dir / "state.json")
    assert state.generate.status == "completed"
    assert state.review.status == "completed"


# --- State sharing tests ---


@pytest.mark.asyncio
async def test_state_shared_across_phases(tmp_path):
    """State persists shuffle mapping from review to extract."""
    config_path = _write_config(tmp_path)
    config = load_config(config_path)
    provider = _make_mock_provider()
    providers = {"anthropic": provider}
    output_base = tmp_path / "output"
    output_base.mkdir()

    gen_result = await run_generate(config, output_base, providers, config_path)
    exp_dir = gen_result.experiment_dir
    await run_review(config, providers, exp_dir)

    # Check state has shuffle mapping
    state = load_state(exp_dir / "state.json")
    assert len(state.shuffle_mapping) == 4

    # Extract uses the shuffle mapping
    ext_result = run_extract(config, exp_dir)
    with open(ext_result.group_mapping_file) as f:
        rows = list(csv.DictReader(f))

    # Group mapping should use the same anonymised IDs
    anon_ids = {r["anonymised_id"] for r in rows}
    state_anon_ids = set(state.shuffle_mapping.values())
    assert anon_ids == state_anon_ids


@pytest.mark.asyncio
async def test_cost_accumulates_across_phases(tmp_path):
    """Cost tracking persists from generate through review."""
    config_path = _write_config(tmp_path)
    config = load_config(config_path)
    provider = _make_mock_provider()
    providers = {"anthropic": provider}
    output_base = tmp_path / "output"
    output_base.mkdir()

    gen_result = await run_generate(config, output_base, providers, config_path)
    exp_dir = gen_result.experiment_dir

    state_after_gen = load_state(exp_dir / "state.json")
    gen_cost = state_after_gen.cost.get("total_usd", 0)
    assert gen_cost > 0

    await run_review(config, providers, exp_dir)
    state_after_rev = load_state(exp_dir / "state.json")
    rev_cost = state_after_rev.cost.get("total_usd", 0)
    assert rev_cost > gen_cost  # Cost should increase
