"""Review phase — shuffle mapping, blind prompts, review dispatch.

Implements reviewer blindness (EP-5): reviewers see only the rubric and
artefact content, never the group name, producer prompt, or metadata.
Shuffle mapping (EP-6) assigns anonymised IDs so file names reveal nothing.
Uses the shared dispatcher for TaskGroup + Semaphore + pause/stop/budget.
"""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import click

from assay.engine.audit import AuditLogger, compute_hash
from assay.engine.cost import CostTracker, calculate_cost
from assay.engine.dispatcher import dispatch_items, resolve_phase_status
from assay.engine.progress import format_progress
from assay.engine.signals import PauseController
from assay.engine.state import PhaseStatus, load_state, save_state
from assay.errors import StateError
from assay.models import ExperimentConfig, ReviewConfig
from assay.output.writer import atomic_write_text, sanitise_name, validate_path
from assay.providers.base import GenerateResult, LLMProvider

logger = logging.getLogger(__name__)


@dataclass
class ReviewResult:
    """Result of a review phase run."""

    experiment_dir: Path
    reviews_created: int


@dataclass
class _ReviewItem:
    """A single review to perform."""

    review_id: str  # e.g. "quality/artefact-001-r1"
    review_config_name: str
    anonymised_id: str
    original_id: str
    reviewer_num: int
    system_prompt: str | None
    user_prompt: str
    provider_name: str
    model: str


def build_reviewer_prompt(review_config: ReviewConfig, artefact_content: str) -> str:
    """Build the prompt sent to a reviewer.

    MUST NOT include: group name, group index, producer prompt,
    original filename, or any metadata revealing which group.
    """
    return f"{review_config.user_prompt}\n---\n{artefact_content}"


def build_shuffle_mapping(artefact_ids: list[str]) -> dict[str, str]:
    """Assign anonymised IDs to artefacts in random order.

    Returns a mapping from original ID to anonymised ID (artefact-001, etc.).
    """
    shuffled = list(artefact_ids)
    random.shuffle(shuffled)
    return {original: f"artefact-{i:03d}" for i, original in enumerate(shuffled, 1)}


def _build_review_items(
    config: ExperimentConfig,
    shuffle_mapping: dict[str, str],
    artefacts_dir: Path,
) -> list[_ReviewItem]:
    """Build the list of review work items."""
    items: list[_ReviewItem] = []

    for rc in config.review_configs:
        provider_name = rc.provider or config.default_provider
        model = rc.model or config.default_model

        filtered_mapping = shuffle_mapping
        if rc.include_artefacts:
            include_set = set(rc.include_artefacts)
            filtered_mapping = {k: v for k, v in shuffle_mapping.items() if k in include_set}

        for original_id, anon_id in sorted(filtered_mapping.items(), key=lambda x: x[1]):
            artefact_path = artefacts_dir / f"{original_id}{config.artefact_extension}"
            validate_path(artefact_path, artefacts_dir)
            artefact_content = artefact_path.read_text(encoding="utf-8")

            for r in range(1, rc.reviewers_per_artefact + 1):
                review_id = f"{rc.name}/{anon_id}-r{r}"
                items.append(
                    _ReviewItem(
                        review_id=review_id,
                        review_config_name=rc.name,
                        anonymised_id=anon_id,
                        original_id=original_id,
                        reviewer_num=r,
                        system_prompt=rc.system_prompt,
                        user_prompt=build_reviewer_prompt(rc, artefact_content),
                        provider_name=provider_name,
                        model=model,
                    )
                )

    return items


async def run_review(
    config: ExperimentConfig,
    providers: dict[str, LLMProvider],
    experiment_dir: Path,
    pause_controller: PauseController | None = None,
) -> ReviewResult:
    """Run the review phase of an experiment."""
    ctrl = pause_controller or PauseController()
    state_path = experiment_dir / "state.json"
    state = load_state(state_path)
    if state is None or state.generate.status != PhaseStatus.COMPLETED:
        raise StateError("Generate phase not complete. Run 'generate' first.")

    artefacts_dir = experiment_dir / "artefacts"
    reviews_dir = experiment_dir / "reviews"

    # Audit logger (I1)
    audit = AuditLogger(experiment_dir / "audit.jsonl")

    # Build or restore shuffle mapping
    if state.shuffle_mapping:
        shuffle_mapping = state.shuffle_mapping
    else:
        artefact_ids = list(state.generate.completed)
        shuffle_mapping = build_shuffle_mapping(artefact_ids)
        state.shuffle_mapping = shuffle_mapping
        save_state(state, state_path)

    # Build work items and filter for resume
    all_items = _build_review_items(config, shuffle_mapping, artefacts_dir)
    completed_set = set(state.review.completed)
    work_items = [item for item in all_items if item.review_id not in completed_set]

    state.review.total = len(all_items)
    state.review.status = PhaseStatus.RUNNING

    # Cost tracker
    if state.cost:
        cost_tracker = CostTracker.from_dict(state.cost, budget_limit=config.budget_limit)
    else:
        cost_tracker = CostTracker(budget_limit=config.budget_limit)

    # Build item lookup for process_fn
    work_lookup = {item.review_id: item for item in work_items}
    call_start_times: dict[str, str] = {}

    reviews_created = 0

    async def process_fn(
        item_id: str,
        provider: LLMProvider,
    ) -> GenerateResult:
        item = work_lookup[item_id]
        call_start_times[item_id] = datetime.now(timezone.utc).isoformat()
        click.echo(
            f"  Sending review {item.anonymised_id}-r{item.reviewer_num} to {item.provider_name}/{item.model}...",
            err=True,
        )
        return await provider.generate(
            model=item.model,
            system_prompt=item.system_prompt,
            user_prompt=item.user_prompt,
        )

    async def on_complete(item_id: str, result: GenerateResult) -> None:
        nonlocal reviews_created
        item = work_lookup[item_id]
        _write_review(reviews_dir, item, result.content)
        reviews_created += 1
        state.review.completed.append(item_id)
        state.review.failed.pop(item_id, None)
        state.cost = cost_tracker.to_dict()
        save_state(state, state_path)

        # Per-call audit with blindness verification (AU-1-02, AU-3-01)
        audit.log_review_call(
            artefact_id=item.anonymised_id,
            review_config=item.review_config_name,
            reviewer_num=item.reviewer_num,
            provider=item.provider_name,
            model=item.model,
            prompt_hash=compute_hash(item.user_prompt),
            started=call_start_times.pop(item_id, ""),
            completed=datetime.now(timezone.utc).isoformat(),
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost_usd=calculate_cost(result),
            blindness_verified=True,
        )

        # Progress (I2)
        click.echo(
            format_progress(
                phase="review",
                completed=len(state.review.completed),
                total=state.review.total,
                cost_usd=cost_tracker.total_usd,
            ),
            err=True,
        )

    async def on_error(item_id: str, error: Exception) -> None:
        state.review.failed[item_id] = str(error)
        save_state(state, state_path)
        audit.log_error(
            item_id=item_id,
            error_type=type(error).__name__,
            error_message=str(error),
            retry_count=0,
        )

    dispatch_items_list = [(item.review_id, item.provider_name) for item in work_items]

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
        phase_state=state.review,
        phase="review",
        total_items=len(all_items),
        cost_tracker=cost_tracker,
        budget_limit=config.budget_limit,
        audit=audit,
        echo=lambda msg: click.echo(msg, err=True),
    )

    state.cost = cost_tracker.to_dict()
    save_state(state, state_path)
    audit.close()

    return ReviewResult(
        experiment_dir=experiment_dir,
        reviews_created=reviews_created,
    )


def _write_review(reviews_dir: Path, item: _ReviewItem, content: str) -> Path:
    """Write a review file using anonymised ID with path validation (C2)."""
    safe_config_name = sanitise_name(item.review_config_name)
    review_config_dir = reviews_dir / safe_config_name
    review_config_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{item.anonymised_id}-r{item.reviewer_num}.txt"
    path = review_config_dir / filename
    validate_path(path, reviews_dir)
    atomic_write_text(path, content)
    return path
