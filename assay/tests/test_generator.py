import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from assay.models import ExperimentConfig, ProducerGroup, ScoreField, ScoreFormat, ReviewConfig
from assay.providers.base import GenerateResult


# --- Output writer tests ---


def test_create_experiment_directory(tmp_path):
    from assay.output.writer import create_experiment_dir

    config_path = tmp_path / "experiment.yaml"
    config_path.write_text("placeholder: true")

    exp_dir = create_experiment_dir(tmp_path, "test-experiment", config_path)

    assert exp_dir.exists()
    assert exp_dir.name.startswith("test-experiment-")
    assert (exp_dir / "artefacts").is_dir()
    assert (exp_dir / "config.yaml").exists()


def test_write_artefact_file(tmp_path):
    from assay.output.writer import write_artefact

    artefacts_dir = tmp_path / "artefacts"
    artefacts_dir.mkdir()

    write_artefact(artefacts_dir, "control-01", "This is the generated content.")

    artefact_file = artefacts_dir / "control-01.txt"
    assert artefact_file.exists()
    assert artefact_file.read_text() == "This is the generated content."


# --- Generator tests ---


def _make_config(
    groups: list[dict] | None = None,
    concurrency: dict[str, int] | None = None,
) -> ExperimentConfig:
    if groups is None:
        groups = [
            {"name": "control", "user_prompt": "Write an essay", "sample_size": 2},
            {"name": "treatment", "user_prompt": "Write a creative essay", "sample_size": 2},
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


def _make_config_file(tmp_path: Path) -> Path:
    """Create a minimal config YAML file for testing."""
    config_path = tmp_path / "experiment.yaml"
    config_path.write_text("name: test-experiment\n")
    return config_path


def _make_mock_provider(content: str = "Generated text") -> AsyncMock:
    provider = AsyncMock()
    provider.generate = AsyncMock(
        return_value=GenerateResult(
            content=content,
            input_tokens=100,
            output_tokens=50,
            model="claude-sonnet-4-20250514",
            provider="anthropic",
        )
    )
    return provider


@pytest.mark.asyncio
async def test_generator_produces_correct_artefact_count(tmp_path):
    from assay.engine.generator import run_generate

    config = _make_config()
    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    result = await run_generate(config, tmp_path, providers, _make_config_file(tmp_path))

    assert result.artefacts_created == 4  # 2 groups × 2 samples
    assert provider.generate.call_count == 4


@pytest.mark.asyncio
async def test_generator_writes_artefact_files(tmp_path):
    from assay.engine.generator import run_generate

    config = _make_config(groups=[{"name": "control", "user_prompt": "Write", "sample_size": 3}])
    provider = _make_mock_provider("Test content")
    providers = {"anthropic": provider}

    result = await run_generate(config, tmp_path, providers, _make_config_file(tmp_path))

    artefacts_dir = result.experiment_dir / "artefacts"
    artefact_files = sorted(artefacts_dir.glob("*.txt"))
    assert len(artefact_files) == 3
    assert artefact_files[0].read_text() == "Test content"


@pytest.mark.asyncio
async def test_generator_uses_group_provider_override(tmp_path):
    from assay.engine.generator import run_generate

    config = _make_config(
        groups=[
            {
                "name": "g1",
                "user_prompt": "Write",
                "sample_size": 1,
                "provider": "openai",
                "model": "gpt-4o",
            },
        ]
    )
    anthropic_provider = _make_mock_provider()
    openai_provider = _make_mock_provider()
    providers = {"anthropic": anthropic_provider, "openai": openai_provider}

    await run_generate(config, tmp_path, providers, _make_config_file(tmp_path))

    assert anthropic_provider.generate.call_count == 0
    assert openai_provider.generate.call_count == 1
    call_kwargs = openai_provider.generate.call_args[1]
    assert call_kwargs["model"] == "gpt-4o"


@pytest.mark.asyncio
async def test_generator_passes_system_prompt(tmp_path):
    from assay.engine.generator import run_generate

    config = _make_config(
        groups=[
            {
                "name": "g1",
                "user_prompt": "Write",
                "sample_size": 1,
                "system_prompt": "You are a helpful writer.",
            },
        ]
    )
    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    await run_generate(config, tmp_path, providers, _make_config_file(tmp_path))

    call_kwargs = provider.generate.call_args[1]
    assert call_kwargs["system_prompt"] == "You are a helpful writer."


@pytest.mark.asyncio
async def test_generator_respects_concurrency_limit(tmp_path):
    from assay.engine.generator import run_generate

    max_concurrent = []
    concurrent_count = 0
    lock = asyncio.Lock()

    async def tracking_generate(**kwargs):
        nonlocal concurrent_count
        async with lock:
            concurrent_count += 1
            max_concurrent.append(concurrent_count)
        await asyncio.sleep(0.01)  # simulate work
        async with lock:
            concurrent_count -= 1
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

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 5}],
        concurrency={"anthropic": 2},
    )

    await run_generate(config, tmp_path, providers, _make_config_file(tmp_path))

    assert max(max_concurrent) <= 2


@pytest.mark.asyncio
async def test_generator_artefact_naming(tmp_path):
    from assay.engine.generator import run_generate

    config = _make_config(
        groups=[
            {"name": "control", "user_prompt": "Write", "sample_size": 2},
            {"name": "treatment", "user_prompt": "Write more", "sample_size": 1},
        ]
    )
    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    result = await run_generate(config, tmp_path, providers, _make_config_file(tmp_path))

    artefacts_dir = result.experiment_dir / "artefacts"
    names = sorted(f.stem for f in artefacts_dir.glob("*.txt"))
    assert "control-01" in names
    assert "control-02" in names
    assert "treatment-01" in names


@pytest.mark.asyncio
async def test_generator_copies_config(tmp_path):
    from assay.engine.generator import run_generate

    config = _make_config()
    provider = _make_mock_provider()
    providers = {"anthropic": provider}

    result = await run_generate(config, tmp_path, providers, _make_config_file(tmp_path))

    assert (result.experiment_dir / "config.yaml").exists()
