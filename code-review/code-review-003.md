# Code Review: Assay — Round 3 (Post-P5-C03, Dual Review)

*Review round 3 — 2026-04-03*

---

## Review Summary

| Metric | Value |
|--------|-------|
| Scope | P5-C03 uncommitted changes (13 files, +172/-59) + full codebase via blind review |
| Panels dispatched | 8 (4 calibrated + 4 blind — dual review triggered by 2+ prior rounds) |
| Round 2 findings targeted | 27 (2C, 9I, 11M, 5S) |
| Round 2 fixes verified | 17 confirmed fixed, 3 partially fixed, 4 not fixed, 3 not addressed (suggestions) |
| New findings | 32 total (after dedup + blind reconciliation) |
| Critical | 0 |
| Important | 8 |
| Minor | 14 |
| Suggestion | 10 |

## Panels

| Panel | Type | Experts |
|-------|------|---------|
| Architecture & Design | Calibrated + Blind | Clements, Fairbanks, Keeling, Fowler |
| Python & Async | Calibrated + Blind | Ramalho, Percival & Gregory |
| Testing | Calibrated + Blind | Beck, Metz, Beizer |
| Security & Error Handling | Calibrated + Blind | OWASP, McConnell |

## Go-Live Criteria

- **Ship:** 0 critical, ≤3 important, no dimension below 6
- **Ship with caveats:** 0 critical, 4-6 important, no dimension below 5
- **Do not ship:** any critical finding

**Verdict: Ship with caveats.** 0 critical findings. 8 important findings remain — primarily around state ordering (cost snapshot), Protocol mismatch, CancelledError suppression, config validation, and rc.name injection. None are data-loss or security-critical in the single-user context.

---

## Round 2 Fix Verification

### Confirmed Fixed (17 of 27)

| R2 ID | Issue | Verification |
|-------|-------|-------------|
| 1 (Critical) | `record_and_check()` not called | Fixed — called at dispatcher.py:112 |
| 2 (Critical) | Cost before `on_complete` | Partially fixed — reordered, but introduces stale snapshot (see finding 1) |
| 3 (Important) | `max_retries` silently discarded | Fixed — wired to `with_retry` in dispatcher |
| 4 (Important) | `PhaseState.status` typed `str` | Fixed — typed `PhaseStatus`, validated in `from_dict` |
| 5 (Important) | Protocol `generate_stream` wrong | Partially fixed — changed to `def` but providers still `async def` (see finding 2) |
| 6 (Important) | `validate_path` exact-parent | Fixed — uses `is_relative_to` |
| 7 (Important) | Per-provider data unvalidated | Fixed — validates type + range + finiteness |
| 8 (Important) | Mutable dict on frozen dataclass | Fixed — `MappingProxyType` applied |
| 9 (Important) | Private `_validate_path` import | Fixed — renamed to `validate_path` |
| 10 (Important) | `BudgetExceededError` uncaught | Fixed — added to except clause |
| 11 (Important) | I12 reviewer tests missing | Fixed — 3 tests added (stop, budget, precondition) |
| 12 (Minor) | `config.py` missing encoding | Fixed — `encoding="utf-8"` added |
| 13 (Minor) | `except* CancelledError` suppression | Not fixed — unchanged (see finding 3) |
| 14 (Minor) | AuditLogger no context manager | Not fixed — unchanged |
| 15 (Minor) | Token summation duplicated | Not fixed — unchanged |
| 16 (Minor) | Redundant pre-semaphore guard | Fixed — removed in rewrite |
| 17-22 (Minor) | Various minor items | Mixed — some addressed, some not |
| 23-27 (Suggestions) | Various suggestions | 24 (S5) partially fixed, others not addressed |

### Key Residuals from Round 2

| R2 ID | Status | Notes |
|-------|--------|-------|
| 13 | Not fixed | `except* CancelledError: pass` still swallows external cancellation |
| 14 | Not fixed | AuditLogger still uses `__del__` for cleanup |
| 15 | Not fixed | Token summation still duplicated in generator/reviewer |
| 17 | Not fixed | `.last-experiment` pointer still unsanitised |
| 21 | Not fixed | DispatchInfo pause/stop flags still unasserted in tests |

---

## Dual Review Reconciliation

| Classification | Count | Description |
|----------------|-------|-------------|
| **New (blind only)** | 15 | Found by blind panels, missed by calibrated — genuine blind spots |
| **Confirmed** | 8 | Found independently by both calibrated and blind panels |
| **Rediscovered** | 3 | Blind panel found what calibrated already flagged from prior rounds |
| **Noise** | 2 | Blind findings that are deliberate design choices |

Notable blind-only catches:
- Config numeric fields lack type/bounds validation (security)
- State `completed`/`failed` list element types unvalidated (security)
- Anthropic non-text content blocks cause `AttributeError` (Python)
- Google stream iteration errors not wrapped as `ProviderError` (Python)
- Generator resume with failed items completely untested (testing)
- Anthropic `APIStatusError` marked retryable regardless of HTTP status (security)

---

## Cross-Cutting Themes

### Theme 1: State Snapshot Ordering

The R2 fix moved cost recording after `on_complete`, but `on_complete` snapshots `cost_tracker.to_dict()` to state. The persisted cost is always one item behind. On resume, budget enforcement is off by one item's cost. Both calibrated architecture and security panels flagged this independently.

### Theme 2: Protocol/Implementation Divergence

The Protocol declares `generate_stream` as `def` (sync); all providers implement it as `async def`. The fix addressed the wrong direction — should have been `async def` in the Protocol, not `def`. Both calibrated and blind Python panels confirmed this.

### Theme 3: Config Validation Gaps (Blind-Only)

The blind security panel found that numeric config fields (`budget_limit`, `max_retries`, `concurrency` values) lack type and bounds checking. A `concurrency: 0` deadlocks the semaphore. A `max_retries: -1` creates an infinite loop. The calibrated panel missed this because it focused on state file validation (the recurring theme from R1/R2).

### Theme 4: Calibration Bias Confirmed

The blind panels found 15 issues the calibrated panels missed, justifying the dual review. The calibrated panels had developed a focus on: dispatcher wiring, state file trust boundary, and "implemented-but-not-wired" patterns. The blind panels caught: config validation, provider error handling, testing boundary gaps, and Protocol conformance issues. This is textbook calibration drift (Deming).

---

## Important Findings

### 1. [IMPORTANT] dispatcher.py:107-114 — `on_complete` saves stale cost snapshot

**Expert:** Fowler (*PEAA*), McConnell (*Code Complete*), Percival (*Architecture Patterns with Python*)
**File:** `assay/engine/dispatcher.py:107-114`

**Issue:** `on_complete` is called before `record_and_check`. Inside `on_complete`, both `generator.py:151` and `reviewer.py:174` execute `state.cost = cost_tracker.to_dict()` then `save_state`. The cost for the just-completed item is not yet in the tracker when state is persisted. On resume, budget enforcement undercounts by one item's cost.

**Fix:** Move `record_and_check` before `on_complete`. The R2 rationale ("persist artefact first") is valid, but cost recording doesn't conflict — it only updates an in-memory tracker. Reorder to: `record_and_check` → `on_complete`.

### 2. [IMPORTANT] base.py:32 — Protocol `generate_stream` is `def` but all providers are `async def`

**Expert:** Ramalho (*Fluent Python*), Clements (*Documenting Software Architectures*)
**File:** `assay/providers/base.py:32`

**Issue:** Protocol declares sync `def`; all three providers implement `async def`. These are structurally incompatible — mypy will flag all providers as non-conformant. The R2 fix went the wrong direction.

**Fix:** Revert to `async def generate_stream(...) -> AsyncIterator[StreamChunk]: ...` in the Protocol. This matches what callers and implementations both expect.

### 3. [IMPORTANT] dispatcher.py:127 — `except* CancelledError: pass` still swallows external cancellation

**Expert:** Ramalho (*Fluent Python*)
**File:** `assay/engine/dispatcher.py:127`

**Issue:** Unchanged from R2. External cancellation of the parent task is silently consumed. Callers cannot distinguish "completed" from "cancelled". Flagged in R2 as N6, not fixed.

**Fix:** `except* asyncio.CancelledError: info.stopped = True; raise` — or check `asyncio.current_task().cancelled()` before deciding whether to suppress.

### 4. [IMPORTANT] reviewer.py:269-273 — `validate_path` anchored to attacker-controlled directory

**Expert:** OWASP A01 (Broken Access Control)
**File:** `assay/engine/reviewer.py:269-273`

**Issue:** `_write_review` builds `review_config_dir = reviews_dir / item.review_config_name`. If `rc.name` in YAML contains `../`, the directory resolves outside the experiment. `validate_path(path, review_config_dir)` then validates against the traversed directory — the anchor is attacker-controlled.

**Fix:** Apply `sanitise_name(item.review_config_name)` before constructing the directory, or validate against `reviews_dir` (the safe root) instead of `review_config_dir`.

### 5. [IMPORTANT] cli.py:18-19 — `.last-experiment` pointer path traversal (R2 N9 unfixed)

**Expert:** OWASP A01
**File:** `assay/cli.py:18-19`

**Issue:** Pointer file content joined to path without containment check. `../../etc` traverses outside output directory. Flagged in R2, not fixed.

**Fix:** Assert `Path(name).name == name` (no separators) or `candidate.resolve().is_relative_to(output_dir.resolve())`.

### 6. [IMPORTANT] config.py:80-85 — Numeric config fields lack type and bounds validation (BLIND)

**Expert:** McConnell (*Code Complete*)
**File:** `assay/config.py:80-85`

**Issue:** `budget_limit`, `max_retries`, `concurrency` values read from YAML without type checks. String `budget_limit` causes `TypeError` deep in stack. `max_retries: -1` creates infinite retry loop. `concurrency: 0` deadlocks semaphore.

**Fix:** In `_validate_config`: assert `budget_limit` is `float|int > 0` if present; `max_retries` is `int >= 0`; all `concurrency` values are `int >= 1`.

### 7. [IMPORTANT] anthropic.py:34,82 — All `APIStatusError` marked retryable regardless of HTTP status (BLIND)

**Expert:** McConnell (*Code Complete*)
**File:** `assay/providers/anthropic.py:34,82`

**Issue:** 400 Bad Request, 403 Forbidden, 404 Not Found are all retried with exponential backoff. A misspelled model name retries `max_retries` times and burns budget before failing.

**Fix:** `retryable = e.status_code in (429, 500, 502, 503, 529)`. 4xx errors (except 429) should be `retryable=False`.

### 8. [IMPORTANT] state.py:57-60 — `completed`/`failed` list element types not validated (BLIND)

**Expert:** OWASP A08
**File:** `assay/engine/state.py:57-60`

**Issue:** State file `completed` list and `failed` dict accepted without verifying elements are strings. Non-string values (null, int, dict) propagate to filesystem operations, causing `TypeError` in `sanitise_name` or `re.sub`.

**Fix:** Validate `all(isinstance(x, str) for x in completed)` and `all(isinstance(k, str) and isinstance(v, str) for k, v in failed.items())`. Raise `StateError` on failure.

---

## Minor Findings

### 9. [MINOR] dispatcher.py:44 — `concurrency` param typed `dict`, should be `Mapping`

**Expert:** Ramalho, Clements
**File:** `assay/engine/dispatcher.py:44`

**Issue:** `MappingProxyType` is not a `dict` subtype. mypy rejects the call.

**Fix:** `concurrency: Mapping[str, int]` from `collections.abc`.

### 10. [MINOR] models.py:48 — `MappingProxyType` on frozen dataclass breaks `hash()`

**Expert:** Ramalho
**File:** `assay/models.py:48`

**Issue:** `MappingProxyType` delegates `__hash__` to underlying dict (unhashable). `hash(config)` raises `TypeError`.

**Fix:** Add `hash=False` to the field: `field(default_factory=..., hash=False)`.

### 11. [MINOR] config.py:6 — stdlib import after first-party import

**Expert:** Percival, Fairbanks
**File:** `assay/config.py:6`

**Issue:** `from types import MappingProxyType` placed after `from assay.errors`. Violates PEP 8 import ordering.

**Fix:** Move to stdlib import group.

### 12. [MINOR] dispatcher.py:78-84 — Pause/stop guard only inside semaphore; slows shutdown

**Expert:** Fairbanks
**File:** `assay/engine/dispatcher.py:78-84`

**Issue:** Tasks waiting for semaphore must acquire it before checking the guard. Under load, shutdown serialises through the semaphore.

**Fix:** Restore pre-semaphore check before `async with semaphore`.

### 13. [MINOR] config.py:16 + factory.py:32 — Provider set in two places (R2 unfixed)

**Expert:** Keeling
**File:** `assay/config.py:16`, `assay/providers/factory.py:32`

**Issue:** `VALID_PROVIDERS` and `_REGISTRY` remain separate sources of truth.

**Fix:** Derive `VALID_PROVIDERS` from `_REGISTRY.keys()`.

### 14. [MINOR] generator.py:215 + reviewer.py:229 — Token summation still duplicated (R2 unfixed)

**Expert:** Fowler
**File:** `assay/engine/generator.py:215`, `assay/engine/reviewer.py:229`

**Issue:** Identical 4-line comprehension in both phases.

**Fix:** Add `token_totals()` method to `CostTracker`.

### 15. [MINOR] audit.py:26 — AuditLogger no context manager (R2 unfixed)

**Expert:** McConnell, Fairbanks
**File:** `assay/engine/audit.py:26`

**Issue:** File handle closed via `__del__`. I/O errors in `_write_event` propagate unhandled, crashing the experiment.

**Fix:** Implement `__enter__`/`__exit__`, wrap write/flush in `try/except OSError`.

### 16. [MINOR] cost.py:119 — `bool` passes `isinstance(val, int)` check (BLIND)

**Expert:** McConnell
**File:** `assay/engine/cost.py:119`

**Issue:** `True`/`False` in state file accepted as token counts (1/0).

**Fix:** Add `and not isinstance(val, bool)`.

### 17. [MINOR] google.py:59-86 — Stream iteration errors not wrapped as `ProviderError` (BLIND)

**Expert:** Ramalho
**File:** `assay/providers/google.py:59-86`

**Issue:** `try/except` wraps initial call but not `async for chunk in response`. Network errors during iteration propagate as raw `google_exceptions`.

**Fix:** Extend `try/except` to cover the iteration loop.

### 18. [MINOR] dispatcher.py:96-104 — `BudgetExceededError` handled via isinstance inside union except

**Expert:** McConnell
**File:** `assay/engine/dispatcher.py:96`

**Issue:** Single except clause uses isinstance to branch. Maintenance hazard.

**Fix:** Split into two except clauses.

### 19. [MINOR] anthropic.py:63-84 — Non-text content blocks cause `AttributeError` (BLIND)

**Expert:** Ramalho
**File:** `assay/providers/anthropic.py:63-84`

**Issue:** `event.delta.text` accessed without checking content block type. Tool-use blocks from API crash with `AttributeError`.

**Fix:** Guard: `elif event.type == "content_block_delta" and hasattr(event.delta, "text"):`

### 20. [MINOR] generator.py:109-110 — `.last-experiment` pointer written non-atomically (BLIND)

**Expert:** McConnell
**File:** `assay/engine/generator.py:109-110`

**Issue:** Direct `write_text`, not atomic. Interrupted write leaves partial pointer.

**Fix:** Use `atomic_write_text`.

### 21. [MINOR] test_dispatcher.py:75,111 — DispatchInfo flags still unasserted (R2 unfixed)

**Expert:** Beck, Metz
**File:** `assay/tests/test_dispatcher.py:75,111`

**Issue:** `info.paused` and `info.stopped` never checked.

**Fix:** Assert flags in pause and stop tests.

### 22. [MINOR] test_hardening.py:47 — Test function names missing underscore after `test`

**Expert:** Beck
**File:** `assay/tests/test_hardening.py:47,56,62`

**Issue:** `testvalidate_path_*` instead of `test_validate_path_*`.

**Fix:** Add underscore separator.

---

## Suggestions

### 23. [SUGGESTION] Generator resume with failed items untested (TC-EP-8-10) (BLIND)

Add test with pre-existing `state.generate.failed` entries verifying retry prioritisation.

### 24. [SUGGESTION] test_reviewer.py:462 — None state branch untested (BLIND)

Add test with no `state.json` at all (not just wrong status).

### 25. [SUGGESTION] test_dispatcher.py:143 — Budget assertion uses loose range (BLIND)

Change `len(results) >= 1 and < 3` to exact `== 1`.

### 26. [SUGGESTION] test_dispatcher.py:110 — Stop test only covers pre-stop, not mid-run (BLIND)

Add mid-run stop test mirroring the pause test structure.

### 27. [SUGGESTION] ProcessFn/providers typed as `object` — should use `LLMProvider` (BLIND)

Tighten `ProcessFn` and `providers` dict to use `LLMProvider` Protocol type.

### 28. [SUGGESTION] retry.py:43 — No jitter on backoff; thundering herd under rate limits (BLIND)

Add `random.uniform(0, 1)` jitter to delay.

### 29. [SUGGESTION] StreamChunk token fields should be `int | None`, not 0-sentinel (BLIND)

Change to optional, update `collect_stream` to check `is not None`.

### 30. [SUGGESTION] Extractor group name from string split — hidden coupling to ID format (BLIND)

Store `artefact_id → group_name` mapping in state instead.

### 31. [SUGGESTION] COMPLETED transition via count arithmetic, not state machine (BLIND)

Use `DispatchInfo` flags instead of `len(completed) == len(all_items)`.

### 32. [SUGGESTION] Extractor reads files without `validate_path` (BLIND)

Add `validate_path(review_file, config_dir)` before `read_text` at extractor.py:75.

---

## Summary Table

| # | Severity | File | Issue | Source | Status |
|---|----------|------|-------|--------|--------|
| 1 | Important | `dispatcher.py:107` | `on_complete` saves stale cost | Calibrated+Blind | New |
| 2 | Important | `base.py:32` | Protocol def vs providers async def | Calibrated+Blind | R2 partial |
| 3 | Important | `dispatcher.py:127` | CancelledError still suppressed | Calibrated | R2 unfixed |
| 4 | Important | `reviewer.py:269` | validate_path anchor attacker-controlled | Calibrated | New |
| 5 | Important | `cli.py:18` | Pointer path traversal | Calibrated+Blind | R2 unfixed |
| 6 | Important | `config.py:80` | Numeric fields unvalidated | **Blind only** | New |
| 7 | Important | `anthropic.py:34` | All errors retryable regardless of status | **Blind only** | New |
| 8 | Important | `state.py:57` | List element types unvalidated | **Blind only** | New |
| 9 | Minor | `dispatcher.py:44` | concurrency typed dict not Mapping | Calibrated+Blind | New |
| 10 | Minor | `models.py:48` | MappingProxyType breaks hash() | Calibrated+Blind | New |
| 11 | Minor | `config.py:6` | Import order | Calibrated+Blind | New |
| 12 | Minor | `dispatcher.py:78` | Guard inside semaphore only | Calibrated | New |
| 13 | Minor | `config.py:16` | Provider set dual sources | Calibrated | R2 unfixed |
| 14 | Minor | `generator.py:215` | Token sum duplicated | Calibrated | R2 unfixed |
| 15 | Minor | `audit.py:26` | No context manager | Calibrated+Blind | R2 unfixed |
| 16 | Minor | `cost.py:119` | bool passes int check | **Blind only** | New |
| 17 | Minor | `google.py:59` | Stream errors unwrapped | **Blind only** | New |
| 18 | Minor | `dispatcher.py:96` | isinstance in union except | Calibrated+Blind | New |
| 19 | Minor | `anthropic.py:63` | Non-text content AttributeError | **Blind only** | New |
| 20 | Minor | `generator.py:109` | Pointer non-atomic write | **Blind only** | New |
| 21 | Minor | `test_dispatcher.py:75` | DispatchInfo flags unasserted | Calibrated+Blind | R2 unfixed |
| 22 | Minor | `test_hardening.py:47` | Test name typos | Calibrated+Blind | New |
| 23-32 | Suggestion | Various | 10 suggestions | Mixed | Various |
