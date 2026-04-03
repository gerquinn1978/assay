import asyncio
from dataclasses import dataclass
from pathlib import Path

import logging

from assay.engine.cost import CostTracker
from assay.engine.retry import classify_error, is_content_error, with_retry
from assay.engine.signals import PauseController
from assay.engine.state import ExperimentState, load_state, save_state
from assay.errors import BudgetExceededError, ContentError, ProviderError
from assay.models import ExperimentConfig
from assay.output.writer import create_experiment_dir, write_artefact
from assay.providers.base import LLMProvider

logger = logging.getLogger(__name__)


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
) -> GenerateResult:
    """Run the generate phase of an experiment.

    Args:
        config: The validated experiment configuration.
        output_base: Base directory for experiment output.
        providers: Map of provider name to provider instance.
        config_path: Path to the original config YAML file (copied into output dir).
        pause_controller: Optional controller for pause/stop signals.
        resume_dir: If resuming, the existing experiment directory.

    Returns:
        GenerateResult with experiment directory and artefact count.
    """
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

    # Set total and filter for resume
    state.generate.total = len(all_work_items)
    state.generate.status = "running"
    work_items = _filter_work_items(all_work_items, state)

    # Initialise cost tracker (restore from state on resume)
    if state.cost:
        cost_tracker = CostTracker.from_dict(state.cost, budget_limit=config.budget_limit)
    else:
        cost_tracker = CostTracker(budget_limit=config.budget_limit)
    budget_exceeded = False

    # Build per-provider semaphores
    semaphores: dict[str, asyncio.Semaphore] = {}
    for provider_name in providers:
        limit = config.concurrency.get(provider_name, 10)
        semaphores[provider_name] = asyncio.Semaphore(limit)

    artefacts_created = 0

    async def process_item(item: _WorkItem) -> None:
        nonlocal artefacts_created, budget_exceeded

        # Check pause/stop/budget before acquiring semaphore (ADR-007)
        if ctrl.is_paused or ctrl.is_stopped or budget_exceeded:
            return

        provider = providers[item.provider_name]
        semaphore = semaphores[item.provider_name]

        async with semaphore:
            # Re-check after acquiring semaphore (may have waited)
            if ctrl.is_paused or ctrl.is_stopped or budget_exceeded:
                return

            try:
                # API retry with exponential backoff
                async def call_provider():
                    return await provider.generate(
                        model=item.model,
                        system_prompt=item.system_prompt,
                        user_prompt=item.user_prompt,
                    )

                result = await with_retry(
                    call_provider,
                    max_retries=config.max_retries,
                    item_id=item.artefact_id,
                )

                # Content error: single retry, no backoff (EP-11)
                if is_content_error(result):
                    error_type = classify_error(result)
                    logger.warning(
                        "%s: content error (%s), retrying once",
                        item.artefact_id,
                        error_type,
                    )
                    result = await call_provider()
                    if is_content_error(result):
                        raise ContentError(
                            f"{item.artefact_id}: content error after retry",
                            artefact_id=item.artefact_id,
                            failure_type=classify_error(result),
                        )

            except (ProviderError, ContentError) as e:
                # Record failure and continue to next item
                state.generate.failed[item.artefact_id] = str(e)
                save_state(state, state_path)
                logger.warning("%s: failed — %s", item.artefact_id, e)
                return

            # Record cost and check budget
            cost_tracker.record(result)
            state.cost = cost_tracker.to_dict()

            try:
                cost_tracker.check_budget()
            except BudgetExceededError:
                budget_exceeded = True
                # Still save the artefact that was generated
                write_artefact(artefacts_dir, item.artefact_id, result.content)
                artefacts_created += 1
                state.generate.completed.append(item.artefact_id)
                state.generate.failed.pop(item.artefact_id, None)
                state.generate.status = "paused_budget"
                save_state(state, state_path)
                return

            write_artefact(artefacts_dir, item.artefact_id, result.content)
            artefacts_created += 1
            state.generate.completed.append(item.artefact_id)
            # Clear from failed if it was a retry
            state.generate.failed.pop(item.artefact_id, None)
            save_state(state, state_path)

    # Dispatch work items, checking pause/stop before each
    if ctrl.is_stopped:
        # Already stopped before we start — save state and return
        state.generate.status = "paused_user"
        save_state(state, state_path)
        return GenerateResult(experiment_dir=exp_dir, artefacts_created=0)

    try:
        async with asyncio.TaskGroup() as tg:
            for item in work_items:
                if ctrl.is_paused or ctrl.is_stopped or budget_exceeded:
                    break
                tg.create_task(process_item(item))
    except* asyncio.CancelledError:
        pass  # Tasks cancelled on stop — expected

    if budget_exceeded:
        state.generate.status = "paused_budget"
    elif ctrl.is_paused or ctrl.is_stopped:
        state.generate.status = "paused_user"
    elif len(state.generate.completed) == len(all_work_items):
        state.generate.status = "completed"
    elif state.generate.failed:
        state.generate.status = "paused_error"
    else:
        state.generate.status = "paused_user"

    # Persist final cost state
    state.cost = cost_tracker.to_dict()

    save_state(state, state_path)

    return GenerateResult(
        experiment_dir=exp_dir,
        artefacts_created=artefacts_created,
    )
