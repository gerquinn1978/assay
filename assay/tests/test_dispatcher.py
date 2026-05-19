"""Tests for the shared dispatcher module.

Tests dispatch_items() with pause, stop, budget enforcement,
content retry, and error handling.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from unittest.mock import AsyncMock

import pytest

from assay.engine.cost import CostTracker
from assay.engine.signals import PauseController
from assay.providers.base import GenerateResult


@dataclass
class FakeState:
    """Minimal state for dispatcher tests."""

    completed: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    total: int = 0
    status: str = "not_started"


def _make_result(
    content: str = "ok", input_tokens: int = 10, output_tokens: int = 20
) -> GenerateResult:
    return GenerateResult(
        content=content,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        model="test-model",
        provider="test",
    )


# --- dispatch_items tests ---


@pytest.mark.asyncio
async def test_dispatch_processes_all_items():
    """dispatch_items processes every item and calls on_complete."""
    from assay.engine.dispatcher import dispatch_items

    results = []

    async def process_fn(item_id: str, provider):
        return _make_result(content=f"result-{item_id}")

    async def on_complete(item_id: str, result: GenerateResult):
        results.append(item_id)

    items = [("item-01", "test"), ("item-02", "test")]
    providers = {"test": AsyncMock()}
    cost_tracker = CostTracker()

    await dispatch_items(
        items=items,
        providers=providers,
        concurrency={"test": 5},
        process_fn=process_fn,
        on_complete=on_complete,
        cost_tracker=cost_tracker,
        max_retries=3,
    )

    assert sorted(results) == ["item-01", "item-02"]


@pytest.mark.asyncio
async def test_dispatch_stops_on_pause():
    """dispatch_items respects pause controller."""
    from assay.engine.dispatcher import dispatch_items

    results = []
    ctrl = PauseController()

    async def process_fn(item_id: str, provider):
        if item_id == "item-02":
            ctrl.pause()
        return _make_result()

    async def on_complete(item_id: str, result: GenerateResult):
        results.append(item_id)

    # Use sequential dispatch to ensure ordering
    items = [("item-01", "test"), ("item-02", "test"), ("item-03", "test")]
    providers = {"test": AsyncMock()}
    cost_tracker = CostTracker()

    info = await dispatch_items(
        items=items,
        providers=providers,
        concurrency={"test": 1},  # Sequential
        process_fn=process_fn,
        on_complete=on_complete,
        cost_tracker=cost_tracker,
        max_retries=3,
        pause_controller=ctrl,
    )

    # item-03 should not be processed
    assert "item-03" not in results
    assert info.paused is True
    assert info.stopped is False


@pytest.mark.asyncio
async def test_dispatch_stops_on_stop():
    """dispatch_items respects stop signal."""
    from assay.engine.dispatcher import dispatch_items

    results = []
    ctrl = PauseController()
    ctrl.stop()

    async def process_fn(item_id: str, provider):
        return _make_result()

    async def on_complete(item_id: str, result: GenerateResult):
        results.append(item_id)

    items = [("item-01", "test")]
    providers = {"test": AsyncMock()}
    cost_tracker = CostTracker()

    info = await dispatch_items(
        items=items,
        providers=providers,
        concurrency={"test": 5},
        process_fn=process_fn,
        on_complete=on_complete,
        cost_tracker=cost_tracker,
        max_retries=3,
        pause_controller=ctrl,
    )

    assert results == []
    assert info.stopped is True
    assert info.paused is False


@pytest.mark.asyncio
async def test_dispatch_budget_enforcement():
    """dispatch_items stops processing when budget is exceeded."""
    from assay.engine.dispatcher import dispatch_items

    results = []
    # Budget of $0.001 — will be exceeded after first item
    cost_tracker = CostTracker(budget_limit=0.001)

    async def process_fn(item_id: str, provider):
        # Use a known provider/model so cost calculation works
        return GenerateResult(
            content="ok",
            input_tokens=100_000,
            output_tokens=100_000,
            model="claude-sonnet-4-6",
            provider="anthropic",
        )

    async def on_complete(item_id: str, result: GenerateResult):
        results.append(item_id)

    items = [("item-01", "test"), ("item-02", "test"), ("item-03", "test")]
    providers = {"test": AsyncMock()}

    info = await dispatch_items(
        items=items,
        providers=providers,
        concurrency={"test": 1},  # Sequential for determinism
        process_fn=process_fn,
        on_complete=on_complete,
        cost_tracker=cost_tracker,
        max_retries=3,
    )

    assert info.budget_exceeded is True
    # Sequential (concurrency=1) — exactly 1 completes before budget fires
    assert len(results) == 1


@pytest.mark.asyncio
async def test_dispatch_content_retry():
    """dispatch_items retries on content errors using with_content_retry."""
    from assay.engine.dispatcher import dispatch_items

    call_count = 0

    async def process_fn(item_id: str, provider):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # First call returns refusal
            return _make_result(content="I cannot do that")
        # Second call succeeds
        return _make_result(content="actual result")

    results = []

    async def on_complete(item_id: str, result: GenerateResult):
        results.append(result.content)

    items = [("item-01", "test")]
    providers = {"test": AsyncMock()}
    cost_tracker = CostTracker()

    await dispatch_items(
        items=items,
        providers=providers,
        concurrency={"test": 5},
        process_fn=process_fn,
        on_complete=on_complete,
        cost_tracker=cost_tracker,
        max_retries=3,
    )

    assert results == ["actual result"]
    assert call_count == 2


@pytest.mark.asyncio
async def test_dispatch_provider_error_recorded():
    """dispatch_items records provider errors via on_error callback."""
    from assay.engine.dispatcher import dispatch_items
    from assay.errors import ProviderError

    errors = []

    async def process_fn(item_id: str, provider):
        raise ProviderError("API down", provider="test", retryable=False)

    async def on_complete(item_id: str, result: GenerateResult):
        pass

    async def on_error(item_id: str, error: Exception):
        errors.append((item_id, str(error)))

    items = [("item-01", "test")]
    providers = {"test": AsyncMock()}
    cost_tracker = CostTracker()

    await dispatch_items(
        items=items,
        providers=providers,
        concurrency={"test": 5},
        process_fn=process_fn,
        on_complete=on_complete,
        cost_tracker=cost_tracker,
        max_retries=3,
        on_error=on_error,
    )

    assert len(errors) == 1
    assert errors[0][0] == "item-01"


@pytest.mark.asyncio
async def test_dispatch_unexpected_error_is_recorded_not_fatal():
    """An unexpected (non-ProviderError) exception in one item is recorded via
    on_error and does not abort the run — the other items still complete.

    Without this safety net a single uncaught exception escapes the TaskGroup
    and crashes the whole phase (e.g. a transport TimeoutError leaking from a
    provider). One bad item must not destroy a long batch run.
    """
    from assay.engine.dispatcher import dispatch_items

    completed: list[str] = []
    errors: list[tuple[str, str]] = []

    async def process_fn(item_id: str, provider):
        if item_id == "item-02":
            raise TimeoutError("transport blew up")
        return _make_result()

    async def on_complete(item_id: str, result: GenerateResult):
        completed.append(item_id)

    async def on_error(item_id: str, error: Exception):
        errors.append((item_id, type(error).__name__))

    items = [("item-01", "test"), ("item-02", "test"), ("item-03", "test")]
    providers = {"test": AsyncMock()}
    cost_tracker = CostTracker()

    info = await dispatch_items(
        items=items,
        providers=providers,
        concurrency={"test": 5},
        process_fn=process_fn,
        on_complete=on_complete,
        cost_tracker=cost_tracker,
        max_retries=3,
        on_error=on_error,
    )

    assert sorted(completed) == ["item-01", "item-03"]
    assert errors == [("item-02", "TimeoutError")]
    assert info.completed == 2
    assert info.failed == 1


@pytest.mark.asyncio
async def test_dispatch_returns_info():
    """dispatch_items returns DispatchInfo with counts."""
    from assay.engine.dispatcher import dispatch_items

    async def process_fn(item_id: str, provider):
        return _make_result()

    async def on_complete(item_id: str, result: GenerateResult):
        pass

    items = [("item-01", "test"), ("item-02", "test")]
    providers = {"test": AsyncMock()}
    cost_tracker = CostTracker()

    info = await dispatch_items(
        items=items,
        providers=providers,
        concurrency={"test": 5},
        process_fn=process_fn,
        on_complete=on_complete,
        cost_tracker=cost_tracker,
        max_retries=3,
    )

    assert info.completed == 2
    assert info.failed == 0
    assert info.budget_exceeded is False
    assert info.paused is False
    assert info.stopped is False


@pytest.mark.asyncio
async def test_dispatch_multi_provider():
    """dispatch_items routes items to correct providers."""
    from assay.engine.dispatcher import dispatch_items

    routed: dict[str, object] = {}

    async def process_fn(item_id: str, provider):
        routed[item_id] = provider
        return _make_result()

    async def on_complete(item_id: str, result: GenerateResult):
        pass

    provider_a = AsyncMock()
    provider_b = AsyncMock()
    items = [("a1", "alpha"), ("b1", "beta"), ("a2", "alpha")]
    providers = {"alpha": provider_a, "beta": provider_b}
    cost_tracker = CostTracker()

    info = await dispatch_items(
        items=items,
        providers=providers,
        concurrency={"alpha": 5, "beta": 5},
        process_fn=process_fn,
        on_complete=on_complete,
        cost_tracker=cost_tracker,
        max_retries=3,
    )

    assert info.completed == 3
    assert routed["a1"] is provider_a
    assert routed["b1"] is provider_b
    assert routed["a2"] is provider_a


# --- resolve_phase_status tests ---


def test_resolve_budget_exceeded():
    """resolve_phase_status sets PAUSED_BUDGET when budget exceeded."""
    from assay.engine.dispatcher import DispatchInfo, resolve_phase_status
    from assay.engine.state import PhaseState, PhaseStatus

    phase_state = PhaseState(status=PhaseStatus.RUNNING, completed=["a", "b"], total=5)
    info = DispatchInfo(completed=2, budget_exceeded=True)
    cost_tracker = CostTracker()
    messages: list[str] = []

    resolve_phase_status(
        info=info,
        phase_state=phase_state,
        phase="generate",
        total_items=5,
        cost_tracker=cost_tracker,
        budget_limit=1.0,
        audit=None,
        echo=lambda msg: messages.append(msg),
    )

    assert phase_state.status == PhaseStatus.PAUSED_BUDGET
    assert any("Budget" in m for m in messages)


def test_resolve_paused():
    """resolve_phase_status sets PAUSED_USER when paused."""
    from assay.engine.dispatcher import DispatchInfo, resolve_phase_status
    from assay.engine.state import PhaseState, PhaseStatus

    phase_state = PhaseState(status=PhaseStatus.RUNNING, completed=["a"], total=3)
    info = DispatchInfo(completed=1, paused=True)
    cost_tracker = CostTracker()
    messages: list[str] = []

    resolve_phase_status(
        info=info,
        phase_state=phase_state,
        phase="review",
        total_items=3,
        cost_tracker=cost_tracker,
        budget_limit=None,
        audit=None,
        echo=lambda msg: messages.append(msg),
    )

    assert phase_state.status == PhaseStatus.PAUSED_USER
    assert any("Paused" in m for m in messages)


def test_resolve_completed():
    """resolve_phase_status sets COMPLETED and logs to audit."""
    from unittest.mock import MagicMock

    from assay.engine.dispatcher import DispatchInfo, resolve_phase_status
    from assay.engine.state import PhaseState, PhaseStatus

    phase_state = PhaseState(status=PhaseStatus.RUNNING, completed=["a", "b", "c"], total=3)
    info = DispatchInfo(completed=3)
    cost_tracker = CostTracker()
    audit = MagicMock()
    messages: list[str] = []

    resolve_phase_status(
        info=info,
        phase_state=phase_state,
        phase="generate",
        total_items=3,
        cost_tracker=cost_tracker,
        budget_limit=None,
        audit=audit,
        echo=lambda msg: messages.append(msg),
    )

    assert phase_state.status == PhaseStatus.COMPLETED
    audit.log_phase_complete.assert_called_once()
    assert any("Complete" in m or "complete" in m.lower() for m in messages)


def test_resolve_failed():
    """resolve_phase_status sets PAUSED_ERROR when items failed."""
    from assay.engine.dispatcher import DispatchInfo, resolve_phase_status
    from assay.engine.state import PhaseState, PhaseStatus

    phase_state = PhaseState(
        status=PhaseStatus.RUNNING,
        completed=["a"],
        failed={"b": "error"},
        total=3,
    )
    info = DispatchInfo(completed=1, failed=1)
    cost_tracker = CostTracker()

    resolve_phase_status(
        info=info,
        phase_state=phase_state,
        phase="generate",
        total_items=3,
        cost_tracker=cost_tracker,
        budget_limit=None,
        audit=None,
        echo=lambda msg: None,
    )

    assert phase_state.status == PhaseStatus.PAUSED_ERROR


def test_resolve_stopped():
    """resolve_phase_status sets PAUSED_USER when stopped."""
    from assay.engine.dispatcher import DispatchInfo, resolve_phase_status
    from assay.engine.state import PhaseState, PhaseStatus

    phase_state = PhaseState(status=PhaseStatus.RUNNING, completed=[], total=3)
    info = DispatchInfo(stopped=True)
    cost_tracker = CostTracker()
    messages: list[str] = []

    resolve_phase_status(
        info=info,
        phase_state=phase_state,
        phase="review",
        total_items=3,
        cost_tracker=cost_tracker,
        budget_limit=None,
        audit=None,
        echo=lambda msg: messages.append(msg),
    )

    assert phase_state.status == PhaseStatus.PAUSED_USER
    assert any("Paused" in m for m in messages)
