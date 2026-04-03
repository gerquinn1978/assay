"""Review phase — shuffle mapping, blind prompts, review dispatch.

Implements reviewer blindness (EP-5): reviewers see only the rubric and
artefact content, never the group name, producer prompt, or metadata.
Shuffle mapping (EP-6) assigns anonymised IDs so file names reveal nothing.
"""

from __future__ import annotations

import asyncio
import logging
import random
from dataclasses import dataclass
from pathlib import Path

from assay.engine.cost import CostTracker
from assay.engine.retry import classify_error, is_content_error, with_retry
from assay.engine.signals import PauseController
from assay.engine.state import load_state, save_state
from assay.errors import BudgetExceededError, ContentError, ProviderError
from assay.models import ExperimentConfig, ReviewConfig
from assay.providers.base import LLMProvider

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

        for original_id, anon_id in sorted(shuffle_mapping.items(), key=lambda x: x[1]):
            artefact_path = artefacts_dir / f"{original_id}.txt"
            artefact_content = artefact_path.read_text()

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
    if state is None or state.generate.status != "completed":
        raise RuntimeError("Generate phase not complete. Run 'generate' first.")

    artefacts_dir = experiment_dir / "artefacts"
    reviews_dir = experiment_dir / "reviews"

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
    state.review.status = "running"

    # Cost tracker
    if state.cost:
        cost_tracker = CostTracker.from_dict(state.cost, budget_limit=config.budget_limit)
    else:
        cost_tracker = CostTracker(budget_limit=config.budget_limit)
    budget_exceeded = False

    # Semaphores
    semaphores: dict[str, asyncio.Semaphore] = {}
    for provider_name in providers:
        limit = config.concurrency.get(provider_name, 10)
        semaphores[provider_name] = asyncio.Semaphore(limit)

    reviews_created = 0

    async def process_review(item: _ReviewItem) -> None:
        nonlocal reviews_created, budget_exceeded

        if ctrl.is_paused or ctrl.is_stopped or budget_exceeded:
            return

        provider = providers[item.provider_name]
        semaphore = semaphores[item.provider_name]

        async with semaphore:
            if ctrl.is_paused or ctrl.is_stopped or budget_exceeded:
                return

            try:

                async def call_provider():
                    return await provider.generate(
                        model=item.model,
                        system_prompt=item.system_prompt,
                        user_prompt=item.user_prompt,
                    )

                result = await with_retry(
                    call_provider,
                    max_retries=config.max_retries,
                    item_id=item.review_id,
                )

                if is_content_error(result):
                    error_type = classify_error(result)
                    logger.warning(
                        "%s: content error (%s), retrying once",
                        item.review_id,
                        error_type,
                    )
                    result = await call_provider()
                    if is_content_error(result):
                        raise ContentError(
                            f"{item.review_id}: content error after retry",
                            artefact_id=item.review_id,
                            failure_type=classify_error(result),
                        )

            except (ProviderError, ContentError) as e:
                state.review.failed[item.review_id] = str(e)
                save_state(state, state_path)
                logger.warning("%s: failed — %s", item.review_id, e)
                return

            # Record cost
            cost_tracker.record(result)
            state.cost = cost_tracker.to_dict()

            try:
                cost_tracker.check_budget()
            except BudgetExceededError:
                budget_exceeded = True
                _write_review(reviews_dir, item, result.content)
                reviews_created += 1
                state.review.completed.append(item.review_id)
                state.review.failed.pop(item.review_id, None)
                state.review.status = "paused_budget"
                save_state(state, state_path)
                return

            _write_review(reviews_dir, item, result.content)
            reviews_created += 1
            state.review.completed.append(item.review_id)
            state.review.failed.pop(item.review_id, None)
            save_state(state, state_path)

    # Dispatch
    if ctrl.is_stopped:
        state.review.status = "paused_user"
        save_state(state, state_path)
        return ReviewResult(experiment_dir=experiment_dir, reviews_created=0)

    try:
        async with asyncio.TaskGroup() as tg:
            for item in work_items:
                if ctrl.is_paused or ctrl.is_stopped or budget_exceeded:
                    break
                tg.create_task(process_review(item))
    except* asyncio.CancelledError:
        pass

    if budget_exceeded:
        state.review.status = "paused_budget"
    elif ctrl.is_paused or ctrl.is_stopped:
        state.review.status = "paused_user"
    elif len(state.review.completed) == len(all_items):
        state.review.status = "completed"
    elif state.review.failed:
        state.review.status = "paused_error"
    else:
        state.review.status = "paused_user"

    state.cost = cost_tracker.to_dict()
    save_state(state, state_path)

    return ReviewResult(
        experiment_dir=experiment_dir,
        reviews_created=reviews_created,
    )


def _write_review(reviews_dir: Path, item: _ReviewItem, content: str) -> Path:
    """Write a review file using anonymised ID."""
    review_config_dir = reviews_dir / item.review_config_name
    review_config_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{item.anonymised_id}-r{item.reviewer_num}.txt"
    path = review_config_dir / filename
    path.write_text(content)
    return path
