"""Review phase — shuffle mapping, blind prompts, review dispatch.

Implements reviewer blindness (EP-5): reviewers see only the rubric and
artefact content, never the group name, producer prompt, or metadata.
Shuffle mapping (EP-6) assigns anonymised IDs so file names reveal nothing.
Uses the shared dispatcher for TaskGroup + Semaphore + pause/stop/budget.
"""

from __future__ import annotations

import asyncio
import logging
import random
from dataclasses import dataclass
from pathlib import Path

from assay.engine.cost import CostTracker
from assay.engine.dispatcher import dispatch_items
from assay.engine.signals import PauseController
from assay.engine.state import load_state, save_state
from assay.models import ExperimentConfig, ReviewConfig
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

    # Build item lookup for process_fn
    work_lookup = {item.review_id: item for item in work_items}

    reviews_created = 0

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
        nonlocal reviews_created
        item = work_lookup[item_id]
        _write_review(reviews_dir, item, result.content)
        reviews_created += 1
        state.review.completed.append(item_id)
        state.review.failed.pop(item_id, None)
        state.cost = cost_tracker.to_dict()
        save_state(state, state_path)

    async def on_error(item_id: str, error: Exception) -> None:
        state.review.failed[item_id] = str(error)
        save_state(state, state_path)

    dispatch_items_list = [(item.review_id, item.provider_name) for item in work_items]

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
        state.review.status = "paused_budget"
    elif info.paused or info.stopped:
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
