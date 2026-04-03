"""Generate phase — produce artefacts from producer groups.

Each producer group generates sample_size artefacts using its configured
provider and model. The generate phase uses the shared dispatcher for
TaskGroup + Semaphore + pause/stop/budget + content retry handling.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path

from assay.engine.cost import CostTracker
from assay.engine.dispatcher import dispatch_items
from assay.engine.signals import PauseController
from assay.engine.state import ExperimentState, load_state, save_state
from assay.models import ExperimentConfig
from assay.output.writer import create_experiment_dir, write_artefact
from assay.providers.base import GenerateResult, LLMProvider

logger = logging.getLogger(__name__)


@dataclass
class GeneratePhaseResult:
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


def _filter_work_items(
    items: list[_WorkItem],
    state: ExperimentState,
) -> list[_WorkItem]:
    """Filter out completed items and prioritise failed items for retry."""
    completed = set(state.generate.completed)
    failed = set(state.generate.failed.keys())

    remaining = [item for item in items if item.artefact_id not in completed]

    # Failed items go first (TC-EP-8-10)
    failed_items = [item for item in remaining if item.artefact_id in failed]
    new_items = [item for item in remaining if item.artefact_id not in failed]
    return failed_items + new_items


async def run_generate(
    config: ExperimentConfig,
    output_base: Path,
    providers: dict[str, LLMProvider],
    config_path: Path,
    pause_controller: PauseController | None = None,
    resume_dir: Path | None = None,
) -> GeneratePhaseResult:
    """Run the generate phase of an experiment."""
    ctrl = pause_controller or PauseController()

    # Resume or fresh start
    if resume_dir is not None:
        exp_dir = resume_dir
        state_path = exp_dir / "state.json"
        state = load_state(state_path)
        if state is None:
            state = ExperimentState(experiment_id=exp_dir.name)
    else:
        exp_dir = create_experiment_dir(output_base, config.name or "experiment", config_path)
        state_path = exp_dir / "state.json"
        state = ExperimentState(experiment_id=exp_dir.name)

    artefacts_dir = exp_dir / "artefacts"
    all_work_items = _build_work_items(config)

    state.generate.total = len(all_work_items)
    state.generate.status = "running"
    work_items = _filter_work_items(all_work_items, state)

    # Initialise cost tracker (restore from state on resume)
    if state.cost:
        cost_tracker = CostTracker.from_dict(state.cost, budget_limit=config.budget_limit)
    else:
        cost_tracker = CostTracker(budget_limit=config.budget_limit)

    # Build item-id-to-work-item lookup for process_fn
    work_lookup = {item.artefact_id: item for item in work_items}

    artefacts_created = 0

    async def process_fn(
        item_id: str,
        provider: object,
        semaphore: asyncio.Semaphore,
    ) -> GenerateResult:
        item = work_lookup[item_id]
        return await provider.generate(  # type: ignore[union-attr]
            model=item.model,
            system_prompt=item.system_prompt,
            user_prompt=item.user_prompt,
        )

    async def on_complete(item_id: str, result: GenerateResult) -> None:
        nonlocal artefacts_created
        write_artefact(artefacts_dir, item_id, result.content)
        artefacts_created += 1
        state.generate.completed.append(item_id)
        state.generate.failed.pop(item_id, None)
        state.cost = cost_tracker.to_dict()
        save_state(state, state_path)

    async def on_error(item_id: str, error: Exception) -> None:
        state.generate.failed[item_id] = str(error)
        save_state(state, state_path)

    dispatch_items_list = [(item.artefact_id, item.provider_name) for item in work_items]

    info = await dispatch_items(
        items=dispatch_items_list,
        providers=providers,
        concurrency=config.concurrency,
        process_fn=process_fn,
        on_complete=on_complete,
        cost_tracker=cost_tracker,
        max_retries=config.max_retries,
        pause_controller=ctrl,
        on_error=on_error,
    )

    # Determine final status
    if info.budget_exceeded:
        state.generate.status = "paused_budget"
    elif info.paused or info.stopped:
        state.generate.status = "paused_user"
    elif len(state.generate.completed) == len(all_work_items):
        state.generate.status = "completed"
    elif state.generate.failed:
        state.generate.status = "paused_error"
    else:
        state.generate.status = "paused_user"

    state.cost = cost_tracker.to_dict()
    save_state(state, state_path)

    return GeneratePhaseResult(
        experiment_dir=exp_dir,
        artefacts_created=artefacts_created,
    )
