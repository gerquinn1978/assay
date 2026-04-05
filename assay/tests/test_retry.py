"""Tests for retry and content error handling (P2-C05).

Test cases: TC-EP-10-01, -02, TC-EP-11-01, -02, -03
"""

from unittest.mock import AsyncMock, patch

import pytest

from assay.engine.state import load_state
from assay.errors import ContentError, ProviderError
from assay.models import (
    ExperimentConfig,
    ProducerGroup,
    ReviewConfig,
    ScoreField,
    ScoreFormat,
)
from assay.providers.base import GenerateResult


# --- with_retry tests ---


@pytest.mark.asyncio
async def test_with_retry_succeeds_first_attempt():
    """No error — returns immediately without retry."""
    from assay.engine.retry import with_retry

    expected = GenerateResult(
        content="text",
        input_tokens=10,
        output_tokens=5,
        model="test",
        provider="anthropic",
    )

    async def fn():
        return expected

    result = await with_retry(fn, max_retries=3, item_id="test-01")
    assert result == expected


@pytest.mark.asyncio
async def test_with_retry_succeeds_after_transient_failure():
    """TC-EP-10-01: Retryable error on 1st attempt, succeeds on 2nd."""
    from assay.engine.retry import with_retry

    call_count = 0
    expected = GenerateResult(
        content="text",
        input_tokens=10,
        output_tokens=5,
        model="test",
        provider="anthropic",
    )

    async def fn():
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise ProviderError("rate limit", provider="anthropic", retryable=True)
        return expected

    with patch("assay.engine.retry.asyncio.sleep", new_callable=AsyncMock):
        result = await with_retry(fn, max_retries=3, item_id="test-01")

    assert result == expected
    assert call_count == 2


@pytest.mark.asyncio
async def test_with_retry_exhausted_raises():
    """TC-EP-10-02: All retry attempts fail — re-raises ProviderError."""
    from assay.engine.retry import with_retry

    async def fn():
        raise ProviderError("server error", provider="anthropic", retryable=True)

    with patch("assay.engine.retry.asyncio.sleep", new_callable=AsyncMock):
        with pytest.raises(ProviderError, match="server error"):
            await with_retry(fn, max_retries=2, item_id="test-01")


@pytest.mark.asyncio
async def test_with_retry_non_retryable_raises_immediately():
    """Non-retryable error raises without retry."""
    from assay.engine.retry import with_retry

    call_count = 0

    async def fn():
        nonlocal call_count
        call_count += 1
        raise ProviderError("auth failed", provider="anthropic", retryable=False)

    with pytest.raises(ProviderError, match="auth failed"):
        await with_retry(fn, max_retries=3, item_id="test-01")

    assert call_count == 1  # No retry attempted


@pytest.mark.asyncio
async def test_with_retry_exponential_backoff():
    """Verify sleep delays are 1, 2, 4 seconds (2^attempt)."""
    from assay.engine.retry import with_retry

    call_count = 0

    async def fn():
        nonlocal call_count
        call_count += 1
        if call_count <= 3:
            raise ProviderError("error", provider="anthropic", retryable=True)
        return GenerateResult(
            content="text",
            input_tokens=10,
            output_tokens=5,
            model="test",
            provider="anthropic",
        )

    with patch("assay.engine.retry.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await with_retry(fn, max_retries=3, item_id="test-01")

    # Delays: 2^0=1s (1 call), 2^1=2s (2 calls), 2^2=4s (4 calls) = 7 total
    assert mock_sleep.call_count == 7
    # Each call sleeps 1 second
    for call in mock_sleep.call_args_list:
        assert call.args[0] == 1


@pytest.mark.asyncio
async def test_retry_aborts_on_pause_during_backoff():
    """TC-EP-8-05: Pause during backoff cancels pending retry."""
    from assay.engine.retry import with_retry

    call_count = 0

    async def fn():
        nonlocal call_count
        call_count += 1
        raise ProviderError("rate limit", provider="test", retryable=True)

    def pause_after_first():
        # Simulate pause being triggered during the first backoff
        return call_count >= 1

    with patch("assay.engine.retry.asyncio.sleep", new_callable=AsyncMock):
        with pytest.raises(ProviderError, match="rate limit"):
            await with_retry(
                fn,
                max_retries=5,
                item_id="test-pause",
                pause_check=pause_after_first,
            )

    # First attempt fails, then pause detected during backoff — no further attempts
    assert call_count == 1


# --- Content error detection tests ---


def test_is_content_error_empty():
    """Empty content detected as content error."""
    from assay.engine.retry import is_content_error

    result = GenerateResult(
        content="",
        input_tokens=10,
        output_tokens=0,
        model="test",
        provider="anthropic",
    )
    assert is_content_error(result) is True


def test_is_content_error_none_content():
    """None content detected as content error."""
    from assay.engine.retry import is_content_error

    result = GenerateResult(
        content=None,
        input_tokens=10,
        output_tokens=0,
        model="test",
        provider="anthropic",
    )
    assert is_content_error(result) is True


def test_is_content_error_refusal():
    """Refusal markers detected as content error."""
    from assay.engine.retry import is_content_error

    for marker in ["I cannot", "I'm unable to", "I apologize"]:
        result = GenerateResult(
            content=f"{marker} help with that request.",
            input_tokens=10,
            output_tokens=20,
            model="test",
            provider="anthropic",
        )
        assert is_content_error(result) is True, f"Failed for marker: {marker}"


def test_is_content_error_normal():
    """Normal content is not a content error."""
    from assay.engine.retry import is_content_error

    result = GenerateResult(
        content="Here is a well-written essay about climate change.",
        input_tokens=10,
        output_tokens=50,
        model="test",
        provider="anthropic",
    )
    assert is_content_error(result) is False


def test_classify_error_empty():
    """Empty content classified as 'empty'."""
    from assay.engine.retry import classify_error

    result = GenerateResult(
        content="",
        input_tokens=10,
        output_tokens=0,
        model="test",
        provider="anthropic",
    )
    assert classify_error(result) == "empty"


def test_classify_error_refusal():
    """Refusal classified as 'refusal'."""
    from assay.engine.retry import classify_error

    result = GenerateResult(
        content="I cannot assist with that.",
        input_tokens=10,
        output_tokens=20,
        model="test",
        provider="anthropic",
    )
    assert classify_error(result) == "refusal"


# --- Content retry tests ---


@pytest.mark.asyncio
async def test_content_retry_succeeds_on_second():
    """TC-EP-11-01: Content error then normal content — succeeds."""
    from assay.engine.retry import with_content_retry

    call_count = 0

    async def fn():
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return GenerateResult(
                content="",
                input_tokens=10,
                output_tokens=0,
                model="test",
                provider="anthropic",
            )
        return GenerateResult(
            content="Good content",
            input_tokens=10,
            output_tokens=50,
            model="test",
            provider="anthropic",
        )

    result = await with_content_retry(fn, item_id="test-01")
    assert result.content == "Good content"
    assert call_count == 2


@pytest.mark.asyncio
async def test_content_retry_fails_raises():
    """TC-EP-11-02: Content error twice — raises ContentError."""
    from assay.engine.retry import with_content_retry

    async def fn():
        return GenerateResult(
            content="I cannot help with that.",
            input_tokens=10,
            output_tokens=20,
            model="test",
            provider="anthropic",
        )

    with pytest.raises(ContentError) as exc_info:
        await with_content_retry(fn, item_id="test-01")

    assert exc_info.value.artefact_id == "test-01"
    assert exc_info.value.failure_type == "refusal"


# --- Generator integration test ---


def _make_config(
    groups: list[dict] | None = None,
    max_retries: int = 3,
) -> ExperimentConfig:
    if groups is None:
        groups = [
            {"name": "control", "user_prompt": "Write", "sample_size": 3},
        ]
    return ExperimentConfig(
        default_provider="anthropic",
        default_model="claude-sonnet-4-6",
        producer_groups=[
            ProducerGroup(
                name=g["name"],
                user_prompt=g["user_prompt"],
                sample_size=g["sample_size"],
                system_prompt=g.get("system_prompt"),
                provider=g.get("provider"),
                model=g.get("model"),
            )
            for g in groups
        ],
        review_configs=[ReviewConfig(name="r1", user_prompt="rate", reviewers_per_artefact=1)],
        score_format=ScoreFormat(fields=[ScoreField(name="q")]),
        max_retries=max_retries,
    )


def _make_config_file(tmp_path):
    config_path = tmp_path / "experiment.yaml"
    config_path.write_text("name: test-experiment\n")
    return config_path


@pytest.mark.asyncio
async def test_generator_records_failures_and_continues(tmp_path):
    """Generator catches errors per-item, records in state, continues to next."""
    from assay.engine.generator import run_generate

    call_count = 0

    async def failing_then_ok(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count <= 2:
            # First two calls: non-retryable error
            raise ProviderError("auth", provider="anthropic", retryable=False)
        return GenerateResult(
            content="ok",
            input_tokens=10,
            output_tokens=5,
            model="claude-sonnet-4-6",
            provider="anthropic",
        )

    provider = AsyncMock()
    provider.generate = failing_then_ok
    providers = {"anthropic": provider}

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 4}],
        max_retries=0,  # No retries — fail immediately
    )

    result = await run_generate(
        config,
        tmp_path,
        providers,
        _make_config_file(tmp_path),
    )

    state = load_state(result.experiment_dir / "state.json")
    # First 2 items failed, remaining 2 succeeded
    assert len(state.generate.failed) == 2
    assert len(state.generate.completed) == 2
    assert result.artefacts_created == 2
    # Status should reflect errors
    assert state.generate.status == "paused_error"
