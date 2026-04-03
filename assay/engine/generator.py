import asyncio
from dataclasses import dataclass
from pathlib import Path

from assay.engine.state import ExperimentState, PhaseState, save_state
from assay.models import ExperimentConfig
from assay.output.writer import create_experiment_dir, write_artefact
from assay.providers.base import LLMProvider


@dataclass
class GenerateResult:
    """Result of a generate phase run."""

    experiment_dir: Path
    artefacts_created: int


@dataclass
class _WorkItem:
    """A single artefact to generate."""

    artefact_id: str
    group_name: str
    system_prompt: str | None
    user_prompt: str
    provider_name: str
    model: str


def _build_work_items(config: ExperimentConfig) -> list[_WorkItem]:
    """Build the list of work items from the experiment config."""
    items: list[_WorkItem] = []
    for group in config.producer_groups:
        provider_name = group.provider or config.default_provider
        model = group.model or config.default_model
        for i in range(1, group.sample_size + 1):
            items.append(
                _WorkItem(
                    artefact_id=f"{group.name}-{i:02d}",
                    group_name=group.name,
                    system_prompt=group.system_prompt,
                    user_prompt=group.user_prompt,
                    provider_name=provider_name,
                    model=model,
                )
            )
    return items


async def run_generate(
    config: ExperimentConfig,
    output_base: Path,
    providers: dict[str, LLMProvider],
    config_path: Path,
) -> GenerateResult:
    """Run the generate phase of an experiment.

    Args:
        config: The validated experiment configuration.
        output_base: Base directory for experiment output.
        providers: Map of provider name to provider instance.
        config_path: Path to the original config YAML file (copied into output dir).

    Returns:
        GenerateResult with experiment directory and artefact count.
    """
    exp_dir = create_experiment_dir(output_base, config.name or "experiment", config_path)
    artefacts_dir = exp_dir / "artefacts"
    state_path = exp_dir / "state.json"

    work_items = _build_work_items(config)

    # Initialise experiment state (ADR-006)
    state = ExperimentState(
        experiment_id=exp_dir.name,
        generate=PhaseState(
            status="running",
            total=len(work_items),
        ),
    )

    # Build per-provider semaphores (Ramalho: asyncio.Semaphore for concurrency control)
    semaphores: dict[str, asyncio.Semaphore] = {}
    for provider_name in providers:
        limit = config.concurrency.get(provider_name, 10)  # default 10
        semaphores[provider_name] = asyncio.Semaphore(limit)

    artefacts_created = 0

    async def process_item(item: _WorkItem) -> None:
        nonlocal artefacts_created
        provider = providers[item.provider_name]
        semaphore = semaphores[item.provider_name]

        async with semaphore:
            result = await provider.generate(
                model=item.model,
                system_prompt=item.system_prompt,
                user_prompt=item.user_prompt,
            )
            write_artefact(artefacts_dir, item.artefact_id, result.content)
            artefacts_created += 1
            state.generate.completed.append(item.artefact_id)
            save_state(state, state_path)

    # Dispatch all work items concurrently (bounded by semaphores)
    async with asyncio.TaskGroup() as tg:
        for item in work_items:
            tg.create_task(process_item(item))

    state.generate.status = "completed"
    save_state(state, state_path)

    return GenerateResult(
        experiment_dir=exp_dir,
        artefacts_created=artefacts_created,
    )
