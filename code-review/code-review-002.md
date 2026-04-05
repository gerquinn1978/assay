# Code Review: Assay — Round 2 (Post-P5 Fix Verification)

*Review round 2 — 2026-04-03*

---

## Review Summary

| Metric | Value |
|--------|-------|
| Scope | Full codebase at HEAD (post-P5), focus on 24 changed files |
| Lines changed | +1,529 / -361 |
| Panels dispatched | 4 (Architecture, Python/Async, Testing, Security) |
| Round 1 findings | 38 (all targeted by P5) |
| Round 1 fixes verified | 31 confirmed fixed, 4 partially fixed, 3 not fixed |
| New findings | 27 total |
| Critical | 2 |
| Important | 9 |
| Minor | 11 |
| Suggestion | 5 |

## Panels

| Panel | Experts | Focus |
|-------|---------|-------|
| Architecture & Design | Clements, Fairbanks, Keeling, Fowler | Dispatcher extraction, factory pattern, module boundaries |
| Python & Async | Ramalho, Percival & Gregory | Async correctness, type safety, frozen dataclasses, streaming |
| Testing | Beck, Metz, Beizer | New test quality, coverage gaps, mock strategy |
| Security & Error Handling | OWASP, McConnell | Path traversal fixes, budget enforcement, state validation |

---

## Go-Live Criteria

Per review-reference.md thresholds:
- **Ship:** 0 critical, ≤3 important, no dimension below 6
- **Ship with caveats:** 0 critical, 4-6 important, no dimension below 5
- **Do not ship:** any critical finding

**Verdict: Do not ship.** 2 critical findings (both in budget enforcement — C3 fix incomplete).

---

## Round 1 Fix Verification

### Confirmed Fixed (31 of 38)

| ID | Issue | Status |
|----|-------|--------|
| C1 | Path traversal via experiment name | Fixed — `sanitise_name()` in writer.py |
| C4 | Content-retry duplicated; unused helper | Fixed — dispatcher calls `with_content_retry` |
| C5 | Provider factory in CLI layer | Fixed — `providers/factory.py` with registration dict |
| C6 | `generate_stream` incorrectly awaits | Fixed — uses `async with client.messages.stream()` |
| C7 | `asyncio.Event` outside event loop | Fixed — deferred creation in `_get_event()` |
| I1 | Audit logger never called | Fixed — wired in generator and reviewer |
| I2 | Progress reporter never called | Fixed — `format_progress` in `on_complete` callbacks |
| I3 | Non-atomic file writes | Fixed — `atomic_write_text()` in writer.py |
| I4 | Phase status bare strings | Fixed — `PhaseStatus` StrEnum (but see finding 4) |
| I5 | Hardcoded pricing table | Fixed — `data/pricing.yaml` |
| I6 | Ambiguous resume directory | Fixed — `.last-experiment` pointer |
| I7 | Budget bypass via negative cost | Fixed — validates non-negative, finite float |
| I8 | Unguarded empty content block | Fixed — conditional with empty-string fallback |
| I10 | Semaphore construction duplicated | Fixed — now in dispatcher only |
| I11 | Reviewer number unvalidated | Fixed — regex validation |
| I15 | Wrong exception type for phase guard | Fixed — uses `StateError` |
| M1 | `fn` parameter untyped | Fixed — `Callable[[], Awaitable[GenerateResult]]` |
| M2 | `_create_providers` type annotations | Fixed — absorbed into factory |
| M3 | `to_dict` bare dict return | Fixed — `dict[str, Any]` |
| M4 | `os.rename` broken on Windows | Fixed — `Path.replace()` |
| M5 | Inconsistent `open()` in extractor | Fixed — `csv_path.open()` |
| M6 | Protocol not `@runtime_checkable` | Fixed |
| M7 | Import order | Fixed |
| M8 | `results/` created too early | Fixed — on-demand in extract |
| M10 | Google provider model type too broad | Fixed — `str` |
| S1 | Config dataclasses frozen=True | Fixed — lists→tuples (but see finding 6) |
| S2 | Audit logger buffered handle | Fixed — `flush()` calls |
| S3 | Dispatcher extraction | Fixed — `engine/dispatcher.py` |
| S4 | fd leak guard | Fixed — documented in state.py |
| S5 | Price constants in tests | Partially fixed (new tests only) |
| S6 | Token count assertions | Partially fixed (hardening only) |

### Partially Fixed (4)

| ID | Issue | Gap |
|----|-------|-----|
| C2 | Path traversal via state file | `_validate_path` uses exact-parent, not containment (finding 6) |
| C3 | Budget enforcement race | `record_and_check()` exists but not called (finding 1) |
| I9 | Platform-default encoding | `config.py:22` still missing `encoding="utf-8"` (finding 12) |
| I14 | Atomic write crash test | Patches `Path.replace` at class level — fragile target |

### Not Fixed (3)

| ID | Issue | Gap |
|----|-------|-----|
| I12 | run_review pause/stop/budget untested | test_hardening.py covers dispatcher, not reviewer integration |
| M9 | `is_content_error` refusal markers | Not addressed |
| S5/S6 | Price/token assertions in existing tests | New tests use correct pattern; existing test_cost.py and test_progress.py unchanged |

---

## Cross-Cutting Themes

### Theme 1: Implemented But Not Wired

P5 created the right mechanisms but didn't fully connect them. `record_and_check()` exists in `cost.py` but the dispatcher calls `record()` and `check_budget()` separately — the exact race condition it was designed to prevent. `max_retries` is accepted as a parameter but silently discarded. `PhaseStatus` is a StrEnum but the field is typed `str`. Three panels independently flagged this pattern.

### Theme 2: State File Remains a Trust Boundary

Round 1 identified path traversal via state file content. P5 added input sanitisation for experiment names, but the state file itself still has gaps: `PhaseState.status` accepted verbatim (not validated against the enum), per-provider token/cost data copied without type checks, `shuffle_mapping` values used in glob patterns without sanitisation, `.last-experiment` pointer content joined to paths without validation.

### Theme 3: Test Coverage Shifted, Not Closed

P5 added 27 new tests in three files — good. But the tests target the new dispatcher and hardening code, not the integration paths that round 1 flagged. I12 (reviewer pause/stop/budget) remains untested. The dispatcher tests don't assert their own `DispatchInfo` return value flags (`paused`, `stopped`). Boundary cases in streaming (zero-token chunks) are untested.

---

## Critical Findings

### 1. [CRITICAL] dispatcher.py:104 — `record_and_check()` exists but dispatcher calls `record()` + `check_budget()` separately

**Expert:** McConnell (*Code Complete*), OWASP A04
**File:** `assay/engine/dispatcher.py:104-107`
**Spec:** ADR-006 (state management), C3 round 1

**Issue:** `record_and_check()` was introduced in `cost.py` to fix the C3 race condition — making budget check atomic with cost recording. The dispatcher calls `record()` at line 104 and `check_budget()` at line 107 as separate statements, recreating the race it was designed to prevent. Concurrent tasks interleave at `await` points between them, allowing multiple tasks to pass the budget check simultaneously.

**Fix:** Replace lines 104-113 with a single `try/except` around `cost_tracker.record_and_check(result)`.

### 2. [CRITICAL] dispatcher.py:104-116 — Cost recorded before `on_complete`; overstatement on crash

**Expert:** OWASP A08 (Software and Data Integrity)
**File:** `assay/engine/dispatcher.py:104-116`

**Issue:** Cost is recorded unconditionally at line 104 regardless of whether `on_complete` (which persists the artefact and state) succeeds. If `on_complete` raises or the process crashes between `record()` and `save_state()`, the cost is accumulated in memory but the artefact was not written. On resume, `from_dict` restores the overstated cost, making the budget appear exceeded when it was not.

**Fix:** Move `cost_tracker.record_and_check(result)` to after `await on_complete(item_id, result)` succeeds. This keeps cost and artefact persistence in the same logical write.

---

## Important Findings

### 3. [IMPORTANT] dispatcher.py:50 — `max_retries` accepted but never forwarded to retry logic

**Expert:** Fairbanks (*Just Enough Software Architecture*), Percival (*Architecture Patterns with Python*)
**File:** `assay/engine/dispatcher.py:50,92-94`
**Spec:** ADR-001

**Issue:** `dispatch_items` accepts `max_retries: int` in its signature, but the value is never passed to `with_content_retry` (hardcoded to one retry) or `with_retry` (never called). Callers in `generator.py:186` and `reviewer.py:209` pass `config.max_retries` believing it controls retry behaviour. Provider-level exponential backoff is silently absent.

**Fix:** Wire `max_retries` to `with_retry` by wrapping `process_fn` calls in both content retry and API retry, or remove the parameter.

### 4. [IMPORTANT] state.py:36 — `PhaseState.status` typed `str`, not `PhaseStatus`; enum not enforced on load

**Expert:** Clements (*Documenting Software Architectures*), Ramalho (*Fluent Python*), OWASP A08
**File:** `assay/engine/state.py:36,50`
**Spec:** ADR-006

**Issue:** `PhaseStatus` StrEnum exists but `PhaseState.status` is annotated as `str`. `from_dict` accepts the value verbatim from JSON. Invalid values silently block phase progression instead of failing fast. Three panels independently flagged this.

**Fix:** Change annotation to `status: PhaseStatus = PhaseStatus.NOT_STARTED`. In `from_dict`: `status=PhaseStatus(d.get("status", PhaseStatus.NOT_STARTED))` wrapped in try/except raising `StateError`.

### 5. [IMPORTANT] base.py:32-37 — Protocol `generate_stream` return type structurally incorrect

**Expert:** Ramalho (*Fluent Python*)
**File:** `assay/providers/base.py:32-37`

**Issue:** Protocol declares `async def generate_stream(...) -> AsyncIterator[StreamChunk]: ...` — this is a coroutine returning an iterator, not an async generator. Concrete implementations work because Python async generators are callable with `async for`, but mypy will flag the discrepancy.

**Fix:** Change to `def generate_stream` (not `async def`) returning `AsyncIterator[StreamChunk]`.

### 6. [IMPORTANT] writer.py:35 — `_validate_path` is exact-parent check, not containment

**Expert:** OWASP A01 (Broken Access Control)
**File:** `assay/output/writer.py:35`

**Issue:** Checks `file_path.resolve().parent != parent_dir.resolve()` — exact parent match, not containment. A nested path like `artefacts_dir / "subdir" / "foo.txt"` passes without detection. The function name and docstring promise containment.

**Fix:** Use `resolved.is_relative_to(parent_dir.resolve())` (Python 3.9+) instead of parent equality.

### 7. [IMPORTANT] cost.py:110 — Per-provider token/cost data not validated from state file

**Expert:** McConnell (*Code Complete*)
**File:** `assay/engine/cost.py:110`

**Issue:** `from_dict` validates `total_usd` but copies per-provider dicts verbatim. Negative token counts, NaN, infinite values, or non-numeric types in a hand-edited state file poison progress output and audit reporting.

**Fix:** Validate `input_tokens`, `output_tokens` as non-negative integers and `usd` as non-negative finite float per provider.

### 8. [IMPORTANT] models.py:47 — `concurrency` dict on frozen dataclass is mutable

**Expert:** Clements (*Documenting Software Architectures*), Ramalho (*Fluent Python*)
**File:** `assay/models.py:47`

**Issue:** `ExperimentConfig` is `frozen=True`, but `concurrency: dict[str, int]` is mutable. Any code can call `config.concurrency["anthropic"] = 99` without triggering the frozen guard.

**Fix:** Use `types.MappingProxyType` at construction time, or convert to `tuple[tuple[str, int], ...]`.

### 9. [IMPORTANT] reviewer.py:27 — Private `_validate_path` imported across module boundary

**Expert:** Fowler (*PEAA*)
**File:** `assay/engine/reviewer.py:27`

**Issue:** Engine layer imports `_validate_path` (leading underscore = private) from output layer. Coupling to an implementation detail.

**Fix:** Promote to `validate_path` (public), or expose a `write_review` function in `writer.py` that encapsulates validation + atomic write.

### 10. [IMPORTANT] dispatcher.py:96 — `BudgetExceededError` not caught in process_fn exception handler

**Expert:** OWASP A04
**File:** `assay/engine/dispatcher.py:96`

**Issue:** Only `ProviderError` and `ContentError` are caught. If `process_fn` raises `BudgetExceededError`, it propagates through TaskGroup as an `ExceptionGroup`, crashing rather than gracefully stopping.

**Fix:** Add `BudgetExceededError` to the except clause with the same handling as the explicit budget check path.

### 11. [IMPORTANT] test_hardening.py — I12 run_review pause/stop/budget still untested

**Expert:** Beck (*TDD*), Beizer (*Software Testing Techniques*)
**File:** `assay/tests/test_hardening.py`

**Issue:** Round 1 I12 remains unaddressed. `test_hardening.py` has 27 tests covering the dispatcher and hardening code, but no test calls `run_review` with a pause controller, stop signal, or budget trigger.

**Fix:** Add three tests: pre-stopped `PauseController` to `run_review`, pause mid-run, budget triggering `PAUSED_BUDGET`. Assert `state.review.status` for each.

---

## Minor Findings

### 12. [MINOR] config.py:22 — `read_text()` missing `encoding="utf-8"` (I9 incomplete)

**Expert:** Percival (*TDD with Python*), McConnell (*Code Complete*)
**File:** `assay/config.py:22`

**Issue:** Only remaining file without explicit encoding. On non-UTF-8 systems, YAML config with non-ASCII characters is silently misread.

**Fix:** `path.read_text(encoding="utf-8")`

### 13. [MINOR] dispatcher.py:129 — `except* CancelledError: pass` swallows external cancellation

**Expert:** Ramalho (*Fluent Python*)
**File:** `assay/engine/dispatcher.py:129`

**Issue:** If the `dispatch_items` coroutine is itself cancelled from outside, the `CancelledError` from TaskGroup is silently consumed. Returns `DispatchInfo` as if completed normally.

**Fix:** Re-raise after setting `info.stopped = True`, or only catch cancellations from explicitly-cancelled tasks.

### 14. [MINOR] audit.py:26 — AuditLogger file handle closed only via `__del__`

**Expert:** Fairbanks (*Just Enough Software Architecture*), McConnell (*Code Complete*)
**File:** `assay/engine/audit.py:26`

**Issue:** No context manager protocol. Callers never call `close()`. Handle relies on GC for cleanup. Unflushed data on exception path.

**Fix:** Implement `__enter__`/`__exit__` and use as context manager in callers.

### 15. [MINOR] generator.py:219, reviewer.py:231 — Token summation from `to_dict()` duplicated

**Expert:** Fowler (*PEAA*)
**File:** `assay/engine/generator.py:219`, `assay/engine/reviewer.py:231`

**Issue:** Identical 4-line comprehensions to sum tokens from `cost_tracker.to_dict()`. Same duplication pattern that motivated the dispatcher.

**Fix:** Add `total_input_tokens`/`total_output_tokens` properties to `CostTracker`.

### 16. [MINOR] dispatcher.py:79 — Triple guard points; pre-semaphore check redundant

**Expert:** Fowler (*PEAA*)
**File:** `assay/engine/dispatcher.py:79`

**Issue:** Pre-semaphore check is redundant with the loop-level guard. Only the post-acquire check adds value.

**Fix:** Remove the redundant outer check at line 79.

### 17. [MINOR] cli.py:19 — `.last-experiment` pointer content not sanitised

**Expert:** OWASP A01
**File:** `assay/cli.py:19`

**Issue:** Raw content from pointer file joined to path. Hand-crafted pointer with `../../` sequences resolves outside output directory.

**Fix:** Apply `sanitise_name()` to pointer content, or validate containment.

### 18. [MINOR] dispatcher.py:126 — Tasks continue past budget exceeded; overspend up to `concurrency * cost`

**Expert:** OWASP A04
**File:** `assay/engine/dispatcher.py:126`

**Issue:** After `budget_exceeded` is set, tasks already past the inner check complete. This is the residual of C3: the race is at the coroutine level, not the loop level.

**Fix:** Cancel remaining tasks after `BudgetExceededError`, or document the overspend bound.

### 19. [MINOR] anthropic.py:86 — Terminal `StreamChunk(done=True)` outside exception handler

**Expert:** McConnell (*Code Complete*)
**File:** `assay/providers/anthropic.py:86`

**Issue:** If `async with` block raises a non-SDK exception, `done=True` chunk is never emitted. Callers get incomplete stream with zero token counts.

**Fix:** Emit terminal chunk in `finally` block, or document that callers must not trust counts on exception.

### 20. [MINOR] extractor.py:65 — Glob pattern from unsanitised `anon_id`

**Expert:** OWASP A01
**File:** `assay/engine/extractor.py:65`

**Issue:** `anon_id` from `state.shuffle_mapping` used in `glob()` pattern. Pathlib glob treats `[`, `]`, `*`, `?` as wildcards. Manipulated state file causes unintended file matching.

**Fix:** Validate `shuffle_mapping` values match `r"^artefact-\d{3}$"` during state load.

### 21. [MINOR] test_dispatcher.py:75,111 — Pause/stop tests don't assert DispatchInfo flags

**Expert:** Beck (*TDD*)
**File:** `assay/tests/test_dispatcher.py:75,111`

**Issue:** `test_dispatch_stops_on_pause` and `test_dispatch_stops_on_stop` never assert `info.paused` or `info.stopped`. The `DispatchInfo` state is untested.

**Fix:** Capture return value and assert the relevant boolean flags.

### 22. [MINOR] dispatcher.py:24-30 — `DispatchInfo` concurrent mutations lack atomicity documentation

**Expert:** Ramalho (*Fluent Python*)
**File:** `assay/engine/dispatcher.py:24-30`

**Issue:** Mutable dataclass written from concurrent tasks. Currently safe (no `await` between mutations), but fragile without documentation.

**Fix:** Add `# NOTE: mutations safe — no await between read and write` at each mutation site.

---

## Suggestions

### 23. [SUGGESTION] config.py:14 + factory.py:32 — Provider set defined in two places

**Expert:** Keeling (*Design It!*)
**File:** `assay/config.py:14`, `assay/providers/factory.py:32`

**Issue:** `VALID_PROVIDERS` and `_REGISTRY` can drift. ADR-005 says adding a provider should be minimal.

**Fix:** Derive `VALID_PROVIDERS` from the factory registry.

### 24. [SUGGESTION] test_cost.py — S5 price literals not removed from existing tests

**Expert:** Metz (*Practical Object-Oriented Design*)
**File:** `assay/tests/test_cost.py:37,68,84`

**Issue:** New tests import `PRICING` correctly. Existing tests still use hardcoded numeric assertions.

**Fix:** Derive expected costs from `PRICING` or `calculate_cost`.

### 25. [SUGGESTION] test_streaming.py — Zero-token chunk boundary untested

**Expert:** Beizer (*Software Testing Techniques*)
**File:** `assay/tests/test_streaming.py`

**Issue:** `collect_stream` skips zero-token chunks. That boundary is untested.

**Fix:** Add test with mixed stream: early chunks with `output_tokens=0`, final chunk with actual count.

### 26. [SUGGESTION] test_progress.py:75 — S6 token count assertions still incomplete

**Expert:** Beck (*TDD*)
**File:** `assay/tests/test_progress.py:75`

**Issue:** `test_format_complete` asserts cost but not token counts in output.

**Fix:** Assert token count strings appear in `format_complete` result.

### 27. [SUGGESTION] test_dispatcher.py — Empty items list boundary untested

**Expert:** Beizer (*Software Testing Techniques*)
**File:** `assay/tests/test_dispatcher.py`

**Issue:** No test with `items=[]`.

**Fix:** Add test asserting `info.completed == 0, info.failed == 0`.

---

## Summary Table

| # | Severity | File | Issue | Expert | Status |
|---|----------|------|-------|--------|--------|
| 1 | Critical | `dispatcher.py:104` | `record_and_check()` not called; C3 race recreated | McConnell/OWASP | New |
| 2 | Critical | `dispatcher.py:104` | Cost recorded before `on_complete`; overstated on crash | OWASP | New |
| 3 | Important | `dispatcher.py:50` | `max_retries` silently discarded | Fairbanks/Percival | New |
| 4 | Important | `state.py:36` | `status: str` not `PhaseStatus`; enum unenforced on load | Clements/Ramalho/OWASP | New (3 panels) |
| 5 | Important | `base.py:32` | `generate_stream` Protocol return type incorrect | Ramalho | New |
| 6 | Important | `writer.py:35` | `_validate_path` exact-parent, not containment | OWASP | New |
| 7 | Important | `cost.py:110` | Per-provider data not validated from state file | McConnell | New |
| 8 | Important | `models.py:47` | Mutable dict on frozen dataclass | Clements/Ramalho | New (2 panels) |
| 9 | Important | `reviewer.py:27` | Private `_validate_path` imported across boundary | Fowler | New |
| 10 | Important | `dispatcher.py:96` | `BudgetExceededError` uncaught in process_fn handler | OWASP | New |
| 11 | Important | `test_hardening.py` | I12 run_review pause/stop/budget still untested | Beck/Beizer | Unfixed |
| 12 | Minor | `config.py:22` | Missing `encoding="utf-8"` (I9 incomplete) | Percival/McConnell | Residual (2 panels) |
| 13 | Minor | `dispatcher.py:129` | `except* CancelledError` swallows external cancellation | Ramalho | New |
| 14 | Minor | `audit.py:26` | No context manager; handle closed via `__del__` | Fairbanks/McConnell | New (2 panels) |
| 15 | Minor | `generator.py:219` | Token summation duplicated | Fowler | New |
| 16 | Minor | `dispatcher.py:79` | Redundant pre-semaphore guard | Fowler | New |
| 17 | Minor | `cli.py:19` | `.last-experiment` pointer unsanitised | OWASP | New |
| 18 | Minor | `dispatcher.py:126` | Budget overspend up to concurrency * cost | OWASP | Residual |
| 19 | Minor | `anthropic.py:86` | Terminal StreamChunk outside exception handler | McConnell | New |
| 20 | Minor | `extractor.py:65` | Glob from unsanitised anon_id | OWASP | New |
| 21 | Minor | `test_dispatcher.py:75` | Pause/stop flags not asserted | Beck | New |
| 22 | Minor | `dispatcher.py:24` | DispatchInfo mutations undocumented | Ramalho | New |
| 23 | Suggestion | `config.py:14` | Provider set in two places | Keeling | New |
| 24 | Suggestion | `test_cost.py:37` | S5 price literals in existing tests | Metz | Unfixed |
| 25 | Suggestion | `test_streaming.py` | Zero-token boundary untested | Beizer | New |
| 26 | Suggestion | `test_progress.py:75` | S6 token assertions incomplete | Beck | Unfixed |
| 27 | Suggestion | `test_dispatcher.py` | Empty items boundary | Beizer | New |
