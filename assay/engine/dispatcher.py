"""Shared dispatch logic for generate and review phases.

Extracts the common TaskGroup + Semaphore + pause/stop/budget/retry
pattern that was duplicated between generator.py and reviewer.py.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass

from assay.engine.cost import CostTracker
from assay.engine.progress import format_budget, format_complete, format_pause
from assay.engine.retry import with_content_retry, with_retry
from assay.engine.signals import PauseController
from assay.engine.state import PhaseState, PhaseStatus
from assay.errors import BudgetExceededError, ContentError, ProviderError
from assay.providers.base import GenerateResult, LLMProvider, StreamChunk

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
    [str, LLMProvider],
    Awaitable[GenerateResult],
]


async def dispatch_items(
    *,
    items: list[tuple[str, str]],
    providers: dict[str, LLMProvider],
    concurrency: Mapping[str, int],
    process_fn: ProcessFn,
    on_complete: Callable[[str, GenerateResult], Awaitable[None]],
    cost_tracker: CostTracker,
    max_retries: int,
    max_backoff: float = 60.0,
    pause_controller: PauseController | None = None,
    on_error: Callable[[str, Exception], Awaitable[None]] | None = None,
) -> DispatchInfo:
    """Dispatch work items with shared TaskGroup + Semaphore pattern.

    Args:
        items: List of (item_id, provider_name) tuples.
        providers: Map of provider name to provider instance.
        concurrency: Map of provider name to concurrency limit.
        process_fn: Async function(item_id, provider) -> GenerateResult.
            Called for each item. The function should handle the actual API call.
        on_complete: Called after each successful item with (item_id, result).
        cost_tracker: Tracks cost and enforces budget.
        max_retries: Max API retries per content-retry attempt. Total worst-case
            API calls per item is 2 * (max_retries + 1) — content retry wraps API retry.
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
        # Early shed before acquiring semaphore
        if ctrl.is_paused or ctrl.is_stopped or info.budget_exceeded:
            return

        provider = providers[provider_name]
        semaphore = semaphores[provider_name]

        async with semaphore:
            if ctrl.is_paused or ctrl.is_stopped or info.budget_exceeded:
                return

            try:
                result = await with_content_retry(
                    lambda: with_retry(
                        lambda: process_fn(item_id, provider),
                        max_retries=max_retries,
                        max_backoff=max_backoff,
                        item_id=item_id,
                        pause_check=lambda: ctrl.is_paused or ctrl.is_stopped,
                    ),
                    item_id=item_id,
                )

            except (ProviderError, ContentError, BudgetExceededError) as e:
                if isinstance(e, BudgetExceededError):
                    info.budget_exceeded = True
                else:
                    info.failed += 1
                if on_error:
                    await on_error(item_id, e)
                logger.warning("%s: failed — %s", item_id, e)
                return
            except Exception as e:  # noqa: BLE001
                # Safety net: an unexpected exception (e.g. a transport error a
                # provider failed to wrap) must be recorded as a single failed
                # item, not allowed to escape the TaskGroup and abort the whole
                # run. asyncio.CancelledError is a BaseException, not Exception,
                # so cooperative cancellation still propagates correctly.
                info.failed += 1
                if on_error:
                    await on_error(item_id, e)
                logger.error("%s: unexpected error — %s", item_id, e)
                return

            # Record cost atomically, then persist artefact and state
            try:
                cost_tracker.record_and_check(result)
            except BudgetExceededError:
                info.budget_exceeded = True
                # Still persist the item that triggered the budget
                info.completed += 1
                try:
                    await on_complete(item_id, result)
                except OSError as e:
                    logger.error("%s: write failed after budget — %s", item_id, e)
                return

            try:
                await on_complete(item_id, result)
                info.completed += 1
            except OSError as e:
                info.failed += 1
                if on_error:
                    await on_error(item_id, e)
                logger.error("%s: write failed — %s", item_id, e)

    # Pre-stop check
    if ctrl.is_stopped:
        info.stopped = True
        return info

    try:
        try:
            async with asyncio.TaskGroup() as tg:
                for item_id, provider_name in items:
                    if ctrl.is_paused or ctrl.is_stopped or info.budget_exceeded:
                        break
                    tg.create_task(_process_one(item_id, provider_name))
        except* asyncio.CancelledError:
            info.stopped = True
    except asyncio.CancelledError:
        info.stopped = True
        raise  # Re-raise so asyncio cancellation protocol is respected

    if not info.budget_exceeded:
        if ctrl.is_paused:
            info.paused = True
        elif ctrl.is_stopped:
            info.stopped = True

    return info


async def collect_stream(
    stream: AsyncIterator[StreamChunk],
    *,
    model: str,
    provider: str,
    on_chunk: Callable[[StreamChunk], None] | None = None,
    budget_check: Callable[[int, int], bool] | None = None,
) -> tuple[GenerateResult, bool]:
    """Accumulate streaming chunks into a single GenerateResult.

    Args:
        budget_check: Optional callback(input_tokens, output_tokens) -> bool.
            If it returns True, accumulation stops and budget_exceeded is True.

    Returns (result, budget_exceeded).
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
        if on_chunk is not None:
            on_chunk(chunk)
        if budget_check is not None and budget_check(input_tokens, output_tokens):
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


def resolve_phase_status(
    *,
    info: DispatchInfo,
    phase_state: PhaseState,
    phase: str,
    total_items: int,
    cost_tracker: CostTracker,
    budget_limit: float | None,
    audit: object | None,
    echo: Callable[[str], None],
) -> None:
    """Determine and set the final phase status after dispatch completes.

    Shared between run_generate and run_review to avoid duplicating the
    status resolution logic (BC-002).
    """
    if info.budget_exceeded:
        phase_state.status = PhaseStatus.PAUSED_BUDGET
        echo(
            format_budget(
                phase=phase,
                completed=len(phase_state.completed),
                total=phase_state.total,
                cost_usd=cost_tracker.total_usd,
                budget_limit=budget_limit or 0,
            )
        )
    elif info.paused or info.stopped:
        phase_state.status = PhaseStatus.PAUSED_USER
        echo(
            format_pause(
                phase=phase,
                completed=len(phase_state.completed),
                total=phase_state.total,
                cost_usd=cost_tracker.total_usd,
            )
        )
    elif len(phase_state.completed) == total_items:
        phase_state.status = PhaseStatus.COMPLETED
        echo(
            format_complete(
                phase=phase,
                total_items=total_items,
                total_cost_usd=cost_tracker.total_usd,
                total_input_tokens=cost_tracker.total_input_tokens,
                total_output_tokens=cost_tracker.total_output_tokens,
            )
        )
        if audit is not None:
            audit.log_phase_complete(  # type: ignore[union-attr]
                phase=phase,
                total_items=total_items,
                total_cost_usd=cost_tracker.total_usd,
                total_tokens=cost_tracker.total_tokens,
            )
    elif phase_state.failed:
        phase_state.status = PhaseStatus.PAUSED_ERROR
    else:
        phase_state.status = PhaseStatus.PAUSED_USER
