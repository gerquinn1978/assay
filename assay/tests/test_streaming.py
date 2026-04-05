"""Tests for streaming dispatch and streaming budget enforcement.

Tests that dispatch_items can work with streaming process functions,
and that budget enforcement works mid-stream (TC-CM-1-03).
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from assay.engine.cost import PRICING, CostTracker
from assay.providers.base import StreamChunk


async def _fake_stream_chunks(
    n_chunks: int = 3,
    tokens_per_chunk: int = 100,
) -> AsyncIterator[StreamChunk]:
    """Yield fake stream chunks for testing."""
    for i in range(n_chunks):
        done = i == n_chunks - 1
        yield StreamChunk(
            content=f"chunk-{i} ",
            input_tokens=50 if i == 0 else 0,
            output_tokens=tokens_per_chunk * (i + 1),
            done=done,
        )


@pytest.mark.asyncio
async def test_streaming_accumulates_content():
    """Streaming process function accumulates content from chunks."""
    from assay.engine.dispatcher import collect_stream

    chunks = _fake_stream_chunks(n_chunks=3, tokens_per_chunk=100)
    result, budget_hit = await collect_stream(chunks, model="test-model", provider="test")

    assert result.content == "chunk-0 chunk-1 chunk-2 "
    assert result.output_tokens == 300  # Last chunk's cumulative count
    assert result.input_tokens == 50
    assert budget_hit is False


@pytest.mark.asyncio
async def test_streaming_budget_abort():
    """Streaming aborts mid-stream when budget exceeded (TC-CM-1-03)."""
    from assay.engine.dispatcher import collect_stream

    cost_tracker = CostTracker(budget_limit=0.0001)

    async def big_stream() -> AsyncIterator[StreamChunk]:
        for i in range(10):
            yield StreamChunk(
                content=f"word-{i} ",
                input_tokens=100_000 if i == 0 else 0,
                output_tokens=100_000 * (i + 1),
                done=i == 9,
            )

    def budget_check(inp: int, out: int) -> bool:
        pricing = PRICING.get("anthropic", {}).get("claude-sonnet-4-6")
        if pricing is None:
            return False
        cost = (inp * pricing["input"] + out * pricing["output"]) / 1_000_000
        return cost_tracker.total_usd + cost >= cost_tracker.budget_limit

    result, budget_hit = await collect_stream(
        big_stream(),
        model="claude-sonnet-4-6",
        provider="anthropic",
        budget_check=budget_check,
    )

    # Should have partial content (budget hit before all chunks)
    assert budget_hit is True
    assert result.content != ""
    assert len(result.content) < len("word-0 " * 10)


@pytest.mark.asyncio
async def test_streaming_no_budget_completes_fully():
    """Without a budget limit, streaming completes normally."""
    from assay.engine.dispatcher import collect_stream

    chunks = _fake_stream_chunks(n_chunks=5, tokens_per_chunk=50)
    result, budget_hit = await collect_stream(chunks, model="m", provider="p")

    assert "chunk-4" in result.content
    assert result.output_tokens == 250
    assert budget_hit is False


@pytest.mark.asyncio
async def test_streaming_on_chunk_callback():
    """on_chunk callback is called for each chunk during streaming."""
    from assay.engine.dispatcher import collect_stream

    received: list[str] = []

    def on_chunk(chunk):
        received.append(chunk.content)

    chunks = _fake_stream_chunks(n_chunks=3, tokens_per_chunk=100)
    result, _ = await collect_stream(chunks, model="m", provider="p", on_chunk=on_chunk)

    assert len(received) == 3
    assert received[0] == "chunk-0 "
    assert result.content == "chunk-0 chunk-1 chunk-2 "


@pytest.mark.asyncio
async def test_streaming_empty_stream():
    """Empty stream produces empty content."""
    from assay.engine.dispatcher import collect_stream

    async def empty() -> AsyncIterator[StreamChunk]:
        yield StreamChunk(content="", input_tokens=0, output_tokens=0, done=True)

    result, budget_hit = await collect_stream(empty(), model="m", provider="p")
    assert result.content == ""
    assert result.output_tokens == 0
    assert budget_hit is False


@pytest.mark.asyncio
async def test_streaming_output_tokens_last_chunk_wins():
    """Output tokens reflect the last non-zero value, not a sum (M-15)."""
    from assay.engine.dispatcher import collect_stream

    async def two_token_chunks() -> AsyncIterator[StreamChunk]:
        yield StreamChunk(content="a", input_tokens=10, output_tokens=5, done=False)
        yield StreamChunk(content="b", input_tokens=0, output_tokens=20, done=True)

    result, _ = await collect_stream(two_token_chunks(), model="m", provider="p")
    # Last non-zero output_tokens value wins (20), not sum (25)
    assert result.output_tokens == 20
    assert result.input_tokens == 10
