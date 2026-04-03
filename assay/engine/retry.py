"""Retry logic for API and content errors.

API errors (ProviderError) are retried with exponential backoff.
Content errors (empty, refusal, unparseable) get exactly one retry.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from assay.errors import ContentError, ProviderError
from assay.providers.base import GenerateResult

logger = logging.getLogger(__name__)

# Refusal markers — checked at start of content (case-insensitive)
_REFUSAL_MARKERS = (
    "i cannot",
    "i'm unable to",
    "i apologize",
    "i can't",
    "i'm not able to",
)


async def with_retry(
    fn: Callable[[], Awaitable[GenerateResult]],
    max_retries: int,
    item_id: str,
) -> GenerateResult:
    """Retry fn on retryable ProviderError with exponential backoff.

    Raises the ProviderError if not retryable or all retries exhausted.
    """
    for attempt in range(max_retries + 1):
        try:
            return await fn()
        except ProviderError as e:
            if not e.retryable or attempt == max_retries:
                raise
            delay = 2**attempt  # 1, 2, 4, 8, ...
            logger.warning(
                "%s: attempt %d failed (%s), retrying in %ds",
                item_id,
                attempt + 1,
                e,
                delay,
            )
            await asyncio.sleep(delay)
    # Unreachable — the loop either returns or raises
    raise RuntimeError("unreachable")  # pragma: no cover


def is_content_error(result: GenerateResult) -> bool:
    """Check if a GenerateResult contains a content error."""
    if not result.content:
        return True
    content_lower = result.content.lower().strip()
    return any(content_lower.startswith(marker) for marker in _REFUSAL_MARKERS)


def classify_error(result: GenerateResult) -> str:
    """Classify a content error as 'empty', 'refusal', or 'unparseable'."""
    if not result.content:
        return "empty"
    content_lower = result.content.lower().strip()
    if any(content_lower.startswith(marker) for marker in _REFUSAL_MARKERS):
        return "refusal"
    return "unparseable"


async def with_content_retry(
    fn: Callable[[], Awaitable[GenerateResult]],
    item_id: str,
) -> GenerateResult:
    """Call fn, check for content error, retry once if needed.

    Raises ContentError if both attempts produce content errors.
    """
    result = await fn()
    if not is_content_error(result):
        return result

    error_type = classify_error(result)
    logger.warning("%s: content error (%s), retrying once", item_id, error_type)

    result = await fn()
    if is_content_error(result):
        raise ContentError(
            f"{item_id}: content error after retry ({classify_error(result)})",
            artefact_id=item_id,
            failure_type=classify_error(result),
        )
    return result
