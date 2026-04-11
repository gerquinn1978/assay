"""Generate phase — produce artefacts from producer groups.

Each producer group generates sample_size artefacts using its configured
provider and model. The generate phase uses the shared dispatcher for
TaskGroup + Semaphore + pause/stop/budget + content retry handling.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import click

from assay.engine.audit import AuditLogger, compute_hash
from assay.engine.cost import CostTracker, calculate_cost, provisional_cost
from assay.engine.dispatcher import collect_stream, dispatch_items, resolve_phase_status
from assay.engine.progress import format_progress
from assay.errors import BudgetExceededError
from assay.engine.signals import PauseController
from assay.engine.state import ExperimentState, PhaseStatus, load_state, save_state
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
    artefacts_dir: Path,
) -> list[_WorkItem]:
    """Filter out completed items and prioritise failed items for retry.

    Also recovers items whose artefact file was written but state was not
    persisted (e.g. disk-full during save_state after write_artefact).
    """
    completed = set(state.generate.completed)
    failed = set(state.generate.failed.keys())

    # Recovery: if an artefact file exists but the item is not in completed,
    # the prior run wrote the file but crashed before persisting state.
    # Add it to completed to avoid re-requesting from the LLM.
    for item in items:
        if item.artefact_id not in completed:
            artefact_path = artefacts_dir / f"{item.artefact_id}.txt"
            if artefact_path.exists():
                state.generate.completed.append(item.artefact_id)
                completed.add(item.artefact_id)
                state.generate.failed.pop(item.artefact_id, None)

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

    # Write .last-experiment pointer (I6)
    pointer_path = exp_dir.parent / ".last-experiment"
    pointer_path.write_text(exp_dir.name, encoding="utf-8")

    artefacts_dir = exp_dir / "artefacts"
    all_work_items = _build_work_items(config)

    state.generate.total = len(all_work_items)
    state.generate.status = PhaseStatus.RUNNING
    # Persist artefact→group mapping so extractor doesn't need to parse IDs
    if not state.artefact_groups:
        state.artefact_groups = {item.artefact_id: item.group_name for item in all_work_items}
    work_items = _filter_work_items(all_work_items, state, artefacts_dir)

    # Initialise cost tracker (restore from state on resume)
    if state.cost:
        cost_tracker = CostTracker.from_dict(state.cost, budget_limit=config.budget_limit)
    else:
        cost_tracker = CostTracker(budget_limit=config.budget_limit)

    # Audit logger (I1)
    audit = AuditLogger(exp_dir / "audit.jsonl")
    audit.log_experiment_start(config_path.read_text(encoding="utf-8"))

    # Build item-id-to-work-item lookup for process_fn
    work_lookup = {item.artefact_id: item for item in work_items}
    call_start_times: dict[str, str] = {}

    artefacts_created = 0

    async def process_fn(
        item_id: str,
        provider: LLMProvider,
    ) -> GenerateResult:
        item = work_lookup[item_id]
        call_start_times[item_id] = datetime.now(timezone.utc).isoformat()
        click.echo(f"  Sending {item_id} to {item.provider_name}/{item.model}...", err=True)
        if config.streaming:
            stream = provider.generate_stream(
                model=item.model,
                system_prompt=item.system_prompt,
                user_prompt=item.user_prompt,
            )

            def _budget_check(inp: int, out: int) -> bool:
                if cost_tracker.budget_limit is None:
                    return False
                cost = provisional_cost(item.provider_name, item.model, inp, out)
                return cost_tracker.total_usd + cost >= cost_tracker.budget_limit

            result, budget_hit = await collect_stream(
                stream,
                model=item.model,
                provider=item.provider_name,
                on_chunk=lambda chunk: click.echo(chunk.content, nl=False, err=True),
                budget_check=_budget_check if config.budget_limit is not None else None,
            )
            click.echo("", err=True)  # newline after stream
            if budget_hit:
                raise BudgetExceededError(
                    f"Budget exceeded during stream: ${cost_tracker.total_usd:.2f}",
                    spent=cost_tracker.total_usd,
                    limit=config.budget_limit,
                )
            return result
        return await provider.generate(
            model=item.model,
            system_prompt=item.system_prompt,
            user_prompt=item.user_prompt,
        )

    async def on_complete(item_id: str, result: GenerateResult) -> None:
        nonlocal artefacts_created
        write_artefact(artefacts_dir, item_id, result.content, extension=config.artefact_extension)
        artefacts_created += 1
        state.generate.completed.append(item_id)
        state.generate.failed.pop(item_id, None)
        state.cost = cost_tracker.to_dict()
        save_state(state, state_path)

        # Per-call audit (AU-1-01)
        item = work_lookup[item_id]
        prompt_text = (item.system_prompt or "") + item.user_prompt
        audit.log_generate_call(
            item_id=item_id,
            group=item.group_name,
            provider=item.provider_name,
            model=item.model,
            prompt_hash=compute_hash(prompt_text),
            started=call_start_times.pop(item_id, ""),
            completed=datetime.now(timezone.utc).isoformat(),
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost_usd=calculate_cost(result),
        )

        # Progress (I2)
        click.echo(
            format_progress(
                phase="generate",
                completed=len(state.generate.completed),
                total=state.generate.total,
                cost_usd=cost_tracker.total_usd,
            ),
            err=True,
        )

    async def on_error(item_id: str, error: Exception) -> None:
        state.generate.failed[item_id] = str(error)
        save_state(state, state_path)
        audit.log_error(
            item_id=item_id,
            error_type=type(error).__name__,
            error_message=str(error),
            retry_count=0,
        )

    dispatch_items_list = [(item.artefact_id, item.provider_name) for item in work_items]

    info = await dispatch_items(
        items=dispatch_items_list,
        providers=providers,
        concurrency=config.concurrency,
        process_fn=process_fn,
        on_complete=on_complete,
        cost_tracker=cost_tracker,
        max_retries=config.max_retries,
        max_backoff=config.max_backoff,
        pause_controller=ctrl,
        on_error=on_error,
    )

    # Determine final status
    resolve_phase_status(
        info=info,
        phase_state=state.generate,
        phase="generate",
        total_items=len(all_work_items),
        cost_tracker=cost_tracker,
        budget_limit=config.budget_limit,
        audit=audit,
        echo=lambda msg: click.echo(msg, err=True),
    )

    state.cost = cost_tracker.to_dict()
    save_state(state, state_path)
    audit.close()

    return GeneratePhaseResult(
        experiment_dir=exp_dir,
        artefacts_created=artefacts_created,
    )
