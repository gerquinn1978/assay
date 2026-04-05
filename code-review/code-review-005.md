# Code Review — Round 5

**Date:** April 2026
**Scope:** All uncommitted changes from HEAD (28 files, +576/-185)
**Panels:** Architecture, Python/Async, Testing, Security (calibrated + blind — dual review)

## Summary

| Panel | Critical | Important | Minor | Suggestion | Total |
|-------|----------|-----------|-------|------------|-------|
| Architecture | 0 | 0 | 5 | 1 | 6 |
| Python/Async | 0 | 3 | 5 | 0 | 8 |
| Testing | 0 | 2 | 6 | 0 | 8 |
| Security | 0 | 3 | 3 | 2 | 8 |
| **Total** | **0** | **8** | **19** | **3** | **30** |

**0 Critical findings.** 8 Important findings — all actionable but none blocking. The codebase remains structurally sound; findings are refinement, not redesign.

## Dual Review Reconciliation

| Source | Count |
|--------|-------|
| Calibrated only | 3 |
| Blind only | 14 |
| Confirmed by both | 10 |
| Rediscovered (prior rounds) | 3 |
| Noise | 0 |

Blind panels caught 14 novel findings, up from 8 in R4. The increase reflects the broader scope of this review (28 files vs build-phase scoping). The dominant blind-only themes are: missing timeouts (security), mutable value objects (Python), and untested streaming paths (testing).

## Cross-Cutting Themes

1. **Stream handling duplication** — `collect_stream` and `collect_stream_with_budget` share an identical accumulation loop. The streaming path also carries stale token counts per chunk and lacks test coverage for `generate_stream` on any provider.
2. **Incomplete audit trail** — `log_generate_call` and `log_review_call` exist on `AuditLogger` but are never called. The audit records start, errors, and completion but not per-item metadata.
3. **Recurring architecture minors** — provider set duplication, token summation duplication, and `_get_needed_providers` in CLI persist from R2. These are accepted debt but now at 4 consecutive rounds.

---

## Important Findings

### I-1: No API call timeout on any provider
**Expert:** Nygard (*Release It!*) | **Blind-only**
**Files:** `providers/anthropic.py:28`, `providers/google.py:28`
**Issue:** Neither provider sets a timeout. A hung API server blocks a semaphore slot indefinitely.
**Fix:** Set `timeout=120.0` on `AsyncAnthropic()` constructor. For Google, wrap with `asyncio.wait_for(..., timeout=120)`. Catch `asyncio.TimeoutError` and convert to retryable `ProviderError`.

### I-2: Unbounded exponential backoff
**Expert:** Nygard (*Release It!*) | **Confirmed by both**
**Files:** `engine/retry.py:50`
**Issue:** `delay = 2**attempt` with no cap. `max_retries=20` produces a 6-day final backoff.
**Fix:** Add `MAX_BACKOFF_SECONDS = 60` and `delay = min(2**attempt, MAX_BACKOFF_SECONDS)`. Add upper bound to `max_retries` validation in config (e.g. `<= 10`).

### I-3: `except*` misses plain `CancelledError` from external cancellation
**Expert:** Ramalho (*Fluent Python*) | **Blind-only**
**Files:** `engine/dispatcher.py:138`
**Issue:** `except* asyncio.CancelledError` catches group-wrapped cancellation but not a direct external cancellation of the enclosing coroutine. A SIGINT-triggered cancellation bypasses this handler.
**Fix:** Add `except asyncio.CancelledError: info.stopped = True; raise` after the `except*` block.

### I-4: `CostTracker.from_dict` raises `ValueError` not `StateError`
**Expert:** OWASP ASVS | **Calibrated-only**
**Files:** `engine/cost.py:137`
**Issue:** Corrupt cost data in `state.json` surfaces as unhandled `ValueError` traceback. CLI only catches `ConfigError`/`StateError`.
**Fix:** Change `raise ValueError(...)` to `raise StateError(...)` in `CostTracker.from_dict`.

### I-5: `on_complete` I/O exceptions escape as unhandled `ExceptionGroup`
**Expert:** Nygard (*Release It!*) | **Calibrated-only**
**Files:** `engine/dispatcher.py:124`
**Issue:** If `on_complete` raises `OSError` (disk full), it propagates uncaught from `_process_one`, wraps in `ExceptionGroup`, cancels all tasks.
**Fix:** Wrap `on_complete` in try/except covering `OSError`, log error, increment `info.failed`, call `on_error`.

### I-6: Three nested closures per task in dispatcher
**Expert:** Ramalho (*Fluent Python*) | **Confirmed by both**
**Files:** `engine/dispatcher.py:89-101`
**Issue:** `call_fn`, `_is_paused`, `call_with_api_retry` — three closures created per work item. Adds allocation cost and obscures intent.
**Fix:** Inline as lambdas or use `functools.partial`.

### I-7: `generate_stream` untested for all providers
**Expert:** Metz (*Practical OOD*) | **Blind-only**
**Files:** `tests/test_providers.py`
**Issue:** No tests for `generate_stream` on Anthropic, OpenAI, or Google. The streaming path has distinct error branches.
**Fix:** Add at minimum one happy-path and one error test per provider for the streaming method.

### I-8: No multi-provider dispatch test
**Expert:** Beizer (*Software Testing Techniques*) | **Blind-only**
**Files:** `tests/test_dispatcher.py`
**Issue:** Every dispatch test uses a single provider `"test"`. Missing provider key would raise `KeyError` not caught by the error handler.
**Fix:** Add test with `items=[("a","anthropic"),("b","openai")]` and two providers. Add test for missing provider key.

---

## Minor Findings

### M-1: Provider set duplication (R2-R5 recurring)
**Expert:** Fowler (*Refactoring*)
**Files:** `config.py:15`, `providers/factory.py:49`
**Fix:** Move `VALID_PROVIDERS` to a thin constants module.

### M-2: Token summation duplication (R2-R5 recurring)
**Expert:** Fowler (*Refactoring*)
**Files:** `generator.py:248`, `reviewer.py:229`
**Fix:** Add `total_tokens` property to `CostTracker`.

### M-3: `collect_stream` / `collect_stream_with_budget` duplicate accumulation loop
**Expert:** Brooks / Fowler
**Files:** `dispatcher.py:151,181`
**Fix:** Consolidate into one function with optional budget callback.

### M-4: `_get_needed_providers` domain logic in CLI
**Expert:** Keeling (*Design It!*) / Fowler
**Files:** `cli.py:36`
**Fix:** Move to `ExperimentConfig.required_providers()`.

### M-5: `log_generate_call` / `log_review_call` never invoked
**Expert:** Fowler (*Refactoring*)
**Files:** `generator.py:126`, `reviewer.py:126`
**Fix:** Either call them from `on_complete` or remove dead methods.

### M-6: `classify_error` called twice on same result
**Expert:** Martin (*Clean Code*)
**Files:** `retry.py:103-107`
**Fix:** Store result: `failure = classify_error(result)`.

### M-7: `StreamChunk` and `GenerateResult` are mutable (inconsistent with `models.py`)
**Expert:** Ramalho (*Fluent Python*)
**Files:** `providers/base.py:6`
**Fix:** Change both to `@dataclass(frozen=True)`.

### M-8: Module-level `_warned_models` is process-global state
**Expert:** McConnell (*Code Complete*)
**Files:** `engine/cost.py:31`
**Fix:** Move into `CostTracker` as instance attribute.

### M-9: Content chunks carry stale `output_tokens=0`
**Expert:** McConnell (*Code Complete*)
**Files:** `providers/anthropic.py:70`
**Fix:** Yield content chunks with `output_tokens=0`, carry authoritative counts only on the `done=True` chunk.

### M-10: Deferred import of `BudgetExceededError` in generator
**Expert:** McConnell / Ramalho
**Files:** `generator.py:155`
**Fix:** Move to top-level imports.

### M-11: `resume()` silently resets stop state; name misleading
**Expert:** McConnell (*Code Complete*)
**Files:** `signals.py:59-64`
**Fix:** Update docstring: "Clear pause and stop state."

### M-12: `.last-experiment` pointer lacks resolve-based path check
**Expert:** OWASP
**Files:** `cli.py:22-25`
**Fix:** Add `candidate.resolve().is_relative_to(experiments_dir.resolve())` check.

### M-13: Backoff test asserts loop count, not delay contract
**Expert:** Beizer / Beck
**Files:** `test_retry.py:128`
**Fix:** Assert cumulative sleep equals 7s rather than individual call count.

### M-14: Pause-during-backoff test fires immediately, not mid-backoff
**Expert:** Kaner / Beck
**Files:** `test_retry.py:136`
**Fix:** Use stateful callable that returns `False` for first N sleeps.

### M-15: Output token "last chunk wins" semantics untested
**Expert:** Beizer
**Files:** `test_streaming.py:40`
**Fix:** Add test with two chunks carrying distinct non-zero `output_tokens`.

### M-16: `PhaseState.total` missing bool guard (inconsistent)
**Expert:** OWASP
**Files:** `state.py:63`
**Fix:** Add `isinstance(total, bool)` check matching rest of codebase.

### M-17: Budget enforcement completion count bound too loose
**Expert:** Beizer
**Files:** `test_dispatcher.py:148`
**Fix:** Change `assert len(results) >= 1` to `assert len(results) == 1` with `concurrency=1`.

### M-18: Normal dispatch completion doesn't assert `paused=False`
**Expert:** Beck
**Files:** `test_dispatcher.py:288`
**Fix:** Add `assert info.paused is False` and `assert info.stopped is False`.

### M-19: `.env` key names echoed to stdout
**Expert:** Anderson (*Security Engineering*)
**Files:** `cli.py:60`
**Fix:** Move to `logger.debug(...)`.

---

## Suggestions

### S-1: `ExperimentState` hardcodes two phases as named fields
**Expert:** Brooks
**Files:** `state.py:74`
**Fix:** Consider `phases: dict[str, PhaseState]` if a third phase needs state.

### S-2: `sample_size` / `reviewers_per_artefact` lack upper bounds
**Expert:** Nygard
**Files:** `config.py:103,113`
**Fix:** Add reasonable ceiling (e.g. 10,000).

### S-3: `__del__` as resource backstop is unreliable
**Expert:** Ramalho
**Files:** `audit.py:39`
**Fix:** Remove `__del__`. Rely on explicit `close()` / context manager only.
