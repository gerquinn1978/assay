"""Shared dispatch logic for generate and review phases.

Extracts the common TaskGroup + Semaphore + pause/stop/budget/retry
pattern that was duplicated between generator.py and reviewer.py.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass

from assay.engine.cost import CostTracker, calculate_cost
from assay.engine.retry import with_content_retry
from assay.engine.signals import PauseController
from assay.errors import BudgetExceededError, ContentError, ProviderError
from assay.providers.base import GenerateResult, StreamChunk

logger = logging.getLogger(__name__)


@dataclass
class DispatchInfo:
    """Result summary from dispatch_items."""

    completed: int = 0
    failed: int = 0
    budget_exceeded: bool = False
    paused: bool = False
    stopped: bool = False


ProcessFn = Callable[
    [str, object, asyncio.Semaphore],
    Awaitable[GenerateResult],
]


async def dispatch_items(
    *,
    items: list[tuple[str, str]],
    providers: dict[str, object],
    concurrency: dict[str, int],
    process_fn: ProcessFn,
    on_complete: Callable[[str, GenerateResult], Awaitable[None]],
    cost_tracker: CostTracker,
    max_retries: int,
    pause_controller: PauseController | None = None,
    on_error: Callable[[str, Exception], Awaitable[None]] | None = None,
) -> DispatchInfo:
    """Dispatch work items with shared TaskGroup + Semaphore pattern.

    Args:
        items: List of (item_id, provider_name) tuples.
        providers: Map of provider name to provider instance.
        concurrency: Map of provider name to concurrency limit.
        process_fn: Async function(item_id, provider, semaphore) -> GenerateResult.
            Called for each item. The function should handle the actual API call.
        on_complete: Called after each successful item with (item_id, result).
        cost_tracker: Tracks cost and enforces budget.
        max_retries: Max API retries (for content retry).
        pause_controller: Optional pause/stop controller.
        on_error: Optional error callback(item_id, error).

    Returns:
        DispatchInfo with completion counts and status flags.
    """
    ctrl = pause_controller or PauseController()
    info = DispatchInfo()

    # Build per-provider semaphores
    semaphores: dict[str, asyncio.Semaphore] = {}
    for provider_name in providers:
        limit = concurrency.get(provider_name, 10)
        semaphores[provider_name] = asyncio.Semaphore(limit)

    async def _process_one(item_id: str, provider_name: str) -> None:
        if ctrl.is_paused or ctrl.is_stopped or info.budget_exceeded:
            return

        provider = providers[provider_name]
        semaphore = semaphores[provider_name]

        async with semaphore:
            if ctrl.is_paused or ctrl.is_stopped or info.budget_exceeded:
                return

            try:
                # Call process_fn with content retry
                async def call_fn() -> GenerateResult:
                    return await process_fn(item_id, provider, semaphore)

                result = await with_content_retry(call_fn, item_id=item_id)

            except (ProviderError, ContentError) as e:
                info.failed += 1
                if on_error:
                    await on_error(item_id, e)
                logger.warning("%s: failed — %s", item_id, e)
                return

            # Record cost and check budget
            cost_tracker.record(result)

            try:
                cost_tracker.check_budget()
            except BudgetExceededError:
                info.budget_exceeded = True
                # Still record the successful item
                info.completed += 1
                await on_complete(item_id, result)
                return

            info.completed += 1
            await on_complete(item_id, result)

    # Pre-stop check
    if ctrl.is_stopped:
        info.stopped = True
        return info

    try:
        async with asyncio.TaskGroup() as tg:
            for item_id, provider_name in items:
                if ctrl.is_paused or ctrl.is_stopped or info.budget_exceeded:
                    break
                tg.create_task(_process_one(item_id, provider_name))
    except* asyncio.CancelledError:
        pass

    if info.budget_exceeded:
        pass  # Already flagged
    elif ctrl.is_paused:
        info.paused = True
    elif ctrl.is_stopped:
        info.stopped = True

    return info


async def collect_stream(
    stream: AsyncIterator[StreamChunk],
    *,
    model: str,
    provider: str,
) -> GenerateResult:
    """Accumulate streaming chunks into a single GenerateResult."""
    content_parts: list[str] = []
    input_tokens = 0
    output_tokens = 0

    async for chunk in stream:
        content_parts.append(chunk.content)
        if chunk.input_tokens:
            input_tokens = chunk.input_tokens
        if chunk.output_tokens:
            output_tokens = chunk.output_tokens

    return GenerateResult(
        content="".join(content_parts),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        model=model,
        provider=provider,
    )


async def collect_stream_with_budget(
    *,
    stream: AsyncIterator[StreamChunk],
    model: str,
    provider: str,
    cost_tracker: CostTracker,
) -> tuple[GenerateResult, bool]:
    """Accumulate streaming chunks, aborting if budget exceeded.

    Returns (result, budget_exceeded). The result contains whatever
    content was accumulated before the budget check triggered.
    """
    content_parts: list[str] = []
    input_tokens = 0
    output_tokens = 0
    budget_hit = False

    async for chunk in stream:
        content_parts.append(chunk.content)
        if chunk.input_tokens:
            input_tokens = chunk.input_tokens
        if chunk.output_tokens:
            output_tokens = chunk.output_tokens

        # Check budget after each chunk using a provisional result
        provisional = GenerateResult(
            content="",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            model=model,
            provider=provider,
        )
        provisional_cost = calculate_cost(provisional)
        if (
            cost_tracker.budget_limit is not None
            and cost_tracker.total_usd + provisional_cost >= cost_tracker.budget_limit
        ):
            budget_hit = True
            break

    result = GenerateResult(
        content="".join(content_parts),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        model=model,
        provider=provider,
    )
    return result, budget_hit
