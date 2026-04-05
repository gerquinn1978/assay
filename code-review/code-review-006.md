# Code Review — Round 6

**Date:** April 2026
**Scope:** All uncommitted changes from HEAD (29 files, +849/-303)
**Panels:** Architecture, Python/Async, Testing, Security (calibrated + blind — dual review)

## Summary

| Panel | Critical | Important | Minor | Suggestion | Total |
|-------|----------|-----------|-------|------------|-------|
| Architecture | 0 | 1 | 3 | 1 | 5 |
| Python/Async | 0 | 1 | 3 | 0 | 4 |
| Testing | 0 | 1 | 4 | 0 | 5 |
| Security | 0 | 2 | 2 | 1 | 5 |
| **Total** | **0** | **5** | **12** | **2** | **19** |

**0 Critical. 5 Important — down from 8 in R5.** R5 fixes verified as resolved. New findings are refinement-level, concentrated on a regression from the R5 fix work (int truncation) and remaining test gaps.

## R5 Resolution Verification

| R5 Finding | Status |
|------------|--------|
| I-1: No API timeout | **Resolved** — configurable via `config.timeout`, threaded through factory |
| I-2: Unbounded backoff | **Partially resolved** — cap added but `int(max_backoff)` introduces truncation bug (see I-1 below) |
| I-3: except* misses CancelledError | **Resolved** — nested try/except pattern |
| I-4: CostTracker ValueError → StateError | **Resolved** |
| I-5: on_complete exceptions | **Resolved** — but introduced counter-consistency issue (see I-2 below) |
| I-6: Nested closures | **Resolved** — inlined as lambdas |
| I-7: generate_stream untested | **Partially resolved** — happy path covered, error propagation not (see I-4 below) |
| I-8: Multi-provider dispatch test | **Resolved** — but routing not verified (see M-8) |

## Dual Review Reconciliation

| Source | Count |
|--------|-------|
| Calibrated only | 4 |
| Blind only | 6 |
| Confirmed by both | 7 |
| Rediscovered (prior rounds) | 2 |
| Noise | 0 |

Blind panels caught 6 novel findings, down from 14 in R5. The dominant blind-only themes are type annotation precision (Python) and test coverage gaps (Testing). The calibrated panels caught two regressions introduced by R5 fixes (int truncation, counter consistency).

---

## Important Findings

### I-1: `int(max_backoff)` truncation eliminates backoff when < 1.0
**Expert:** Nygard / McConnell | **Confirmed by 4 panels**
**File:** `engine/retry.py:51`
**Issue:** `delay = min(2**attempt, int(max_backoff))` — `int(0.5)` → 0, making all retries fire immediately with zero delay. Config validates `max_backoff > 0` so sub-second values are allowed.
**Fix:** Keep delay as float: `delay = min(float(2**attempt), max_backoff)`. The `for _ in range(delay)` loop needs `int(delay)`: `for _ in range(int(delay))`.

### I-2: `info.completed` incremented before `on_complete` can fail
**Expert:** Nygard | **Calibrated security**
**File:** `engine/dispatcher.py:127`
**Issue:** `info.completed += 1` runs before `on_complete`. If `on_complete` raises `OSError`, both `completed` and `failed` are incremented for the same item. Phase completion check (`len(completed) == total`) could fire incorrectly.
**Fix:** Move `info.completed += 1` inside the try block, after `on_complete` succeeds.

### I-3: Reviewer artefact read without path validation
**Expert:** OWASP / Anderson | **Calibrated security**
**File:** `engine/reviewer.py:88`
**Issue:** `_build_review_items` reads `artefacts_dir / f"{original_id}.txt"` where `original_id` comes from `state.json`. No `validate_path` check — a poisoned state file could read outside the artefacts directory.
**Fix:** Add `validate_path(artefact_path, artefacts_dir)` before `read_text`, matching the write-side pattern.

### I-4: generate_stream error propagation untested
**Expert:** Metz / Beck | **Calibrated testing**
**File:** `tests/test_providers.py`
**Issue:** Streaming happy path covered but no tests for error handling (auth, rate-limit, server error) during streaming. The retry machinery depends on `ProviderError` being raised from within the stream generator.
**Fix:** Add error propagation tests for Anthropic and Google streaming paths.

### I-5: `_budget_check` in generator duplicates pricing formula
**Expert:** Fowler | **Calibrated architecture**
**File:** `engine/generator.py:147-154`
**Issue:** The inline `_budget_check` closure re-implements `(inp * price["input"] + out * price["output"]) / 1_000_000` — the same formula owned by `calculate_cost` in `cost.py`. If pricing formula changes, two places to update.
**Fix:** Add `provisional_cost(provider, model, input_tokens, output_tokens)` to `cost.py`. Generator calls that instead of inlining the formula.

---

## Minor Findings

### M-1: `config.streaming` silently ignored in review phase
**Expert:** Brooks | **Calibrated architecture**
**File:** `reviewer.py`
**Fix:** Document that streaming applies to generate only, or add validation.

### M-2: Audit dead methods `log_generate_call` / `log_review_call` (R2-R6 recurring)
**Expert:** Fowler | **Calibrated architecture**
**File:** `audit.py:55-118`
**Fix:** Remove dead methods or wire them into on_complete.

### M-3: VALID_PROVIDERS import from factory into config (R2-R6 recurring)
**Expert:** Fowler / Brooks | **Calibrated architecture**
**File:** `config.py:15`
**Fix:** Move to `providers/__init__.py` or a constants module.

### M-4: Backoff test asserts implementation detail, not contract (R5-R6 recurring)
**Expert:** Beck / Beizer | **Confirmed by both**
**File:** `test_retry.py:107-133`
**Fix:** Assert cumulative delay values, not per-sleep-call counts.

### M-5: `kwargs: dict` unparameterised in anthropic.py
**Expert:** Ramalho | **Confirmed by both**
**File:** `providers/anthropic.py:19,53`
**Fix:** Change to `dict[str, Any]` or eliminate the kwargs dict entirely.

### M-6: Multi-provider dispatch test doesn't verify routing
**Expert:** Metz | **Confirmed by both**
**File:** `test_dispatcher.py:295`
**Fix:** Capture the provider argument per item and assert correct routing.

### M-7: Streaming chunk count asserted with `>= 2` not exact
**Expert:** Beck | **Calibrated testing**
**File:** `test_providers.py:424`
**Fix:** Assert exact expected chunk count.

### M-8: Google timeout `int()` conversion — use `round()`
**Expert:** McConnell | **Confirmed by both**
**File:** `providers/google.py:16`
**Fix:** `timeout=round(timeout * 1000)`.

### M-9: `AuditLogger` not used as context manager at call sites
**Expert:** Anderson | **Calibrated security**
**File:** `generator.py:127, reviewer.py:126`
**Fix:** Wrap in try/finally or use `with` statement.

### M-10: Experiment dir glob sorted lexicographically, not by mtime
**Expert:** OWASP | **Blind security**
**File:** `cli.py:36`
**Fix:** Sort by `d.stat().st_mtime` descending.

### M-11: from_dict validation coverage thin in tests
**Expert:** Beizer | **Blind testing**
**File:** `test_state.py`
**Fix:** Add tests for all validation branches.

### M-12: Pause-during-backoff test fires immediately (R5-R6 recurring)
**Expert:** Kaner / Beizer | **Confirmed by both**
**File:** `test_retry.py:136`
**Fix:** Use stateful callable that returns False for first N sleeps.

---

## Suggestions

### S-1: `ExperimentConfig` conflates identity with operational tuning
**Expert:** Brooks | **Blind architecture**
**File:** `models.py`

### S-2: `ProcessFn` typed as `Callable` — Protocol would be more precise
**Expert:** Ramalho | **Calibrated Python**
**File:** `dispatcher.py:34`
