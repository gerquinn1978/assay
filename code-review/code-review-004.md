# Code Review: Assay — Round 4 (Post-P5-C04, Dual Review)

*Review round 4 — 2026-04-03*

---

## Review Summary

| Metric | Value |
|--------|-------|
| Scope | P5-C03 + P5-C04 uncommitted changes (14 files, +204/-66) + full codebase blind |
| Panels dispatched | 8 (4 calibrated + 4 blind) |
| R3 important findings targeted | 8 |
| R3 fixes verified | 7 confirmed fixed, 1 disputed (Protocol direction) |
| New findings | 19 total (after dedup + reconciliation) |
| Critical | 0 |
| Important | 2 |
| Minor | 10 |
| Suggestion | 7 |

## Go-Live Criteria

**Verdict: Ship with caveats.** 0 critical. 2 important findings — Protocol typing ambiguity and MappingProxyType hash breakage. Neither causes runtime failures in current usage patterns. The codebase has improved significantly across 4 rounds: R1 had 7 criticals, R4 has 0.

---

## R3 Fix Verification

All 8 R3 important findings were targeted by P5-C04:

| R3 Finding | Status | Notes |
|------------|--------|-------|
| R3-1: Cost snapshot ordering | **Fixed** | record_and_check before on_complete |
| R3-2: Protocol def vs async def | **Disputed** | Reverted to async def — one panel says correct, another says wrong |
| R3-3: CancelledError suppression | **Fixed** | Sets info.stopped = True |
| R3-4: rc.name path injection | **Fixed** | sanitise_name + validate_path anchored to reviews_dir |
| R3-5: Pointer path traversal | **Fixed** | Rejects names with path separators |
| R3-6: Config numeric validation | **Fixed** | Type/bounds checks added |
| R3-7: Anthropic retryable by status | **Fixed** | 429/5xx retryable, 4xx not |
| R3-8: State element type validation | **Fixed** | Strings validated, StateError on failure |

---

## Dual Review Reconciliation

| Classification | Count |
|----------------|-------|
| New (blind only) | 8 |
| Confirmed (both) | 7 |
| Carried (from prior blind rounds) | 2 |
| Noise | 2 |

Key blind-only catches: process_fn ignores provider argument (false interface contract), click.echo in engine layer (dependency inversion), PauseController bool/Event state inconsistency, shuffle_mapping values unvalidated in from_dict.

---

## Important Findings

### 1. [IMPORTANT] models.py:48 — MappingProxyType breaks hash() on frozen dataclass

**Expert:** Ramalho (*Fluent Python*)
**File:** `assay/models.py:48`

**Issue:** `hash(MappingProxyType({"anthropic": 5}))` raises `TypeError: unhashable type: 'dict'`. `ExperimentConfig` with non-empty `concurrency` cannot be hashed. `frozen=True` generates `__hash__` that calls `hash()` on all fields.

**Fix:** Add `hash=False` to the field: `field(default_factory=..., hash=False)`. Or convert to `tuple[tuple[str, int], ...]`.

### 2. [IMPORTANT] base.py:32 — Protocol generate_stream typing ambiguity (disputed between panels)

**Expert:** Ramalho (*Fluent Python*), Clements (*Documenting Software Architectures*)
**File:** `assay/providers/base.py:32`

**Issue:** Calibrated panel says `async def generate_stream -> AsyncIterator` is correct (matches that callers use `async for`). Blind panel says plain `def` is correct (because concrete implementations are async generators, and calling an async generator function returns the iterator synchronously). Both are technically valid perspectives. The practical impact: mypy may flag one or the other depending on strict mode settings. Runtime works either way.

**Fix:** Accept `async def` (current) as the pragmatic choice — it signals to callers that `async for` is the correct consumption pattern. Add a comment documenting the typing rationale. If mypy complains, suppress with a targeted `# type: ignore[override]` on implementations.

---

## Minor Findings

### 3. [MINOR] dispatcher.py:44 — concurrency typed dict, should be Mapping

**File:** `assay/engine/dispatcher.py:44`
**Issue:** `MappingProxyType` passed where `dict[str, int]` declared. mypy rejects.
**Fix:** `concurrency: Mapping[str, int]` from `collections.abc`.

### 4. [MINOR] config.py:6 — stdlib import after first-party (recurring R3)

### 5. [MINOR] config.py:16 + factory.py:32 — provider set in two places (recurring R2→R3→R4)

### 6. [MINOR] generator.py:215 + reviewer.py:229 — token summation duplicated (recurring R2→R3→R4)

### 7. [MINOR] audit.py:26 — AuditLogger no context manager (recurring R2→R3→R4)

### 8. [MINOR] dispatcher.py:108-114 — budget-exceeded item silently dropped (no on_error, no failed count)

**Issue:** When record_and_check raises BudgetExceededError, the item is neither counted as completed nor failed. on_error not called. Item silently vanishes from the state.

### 9. [MINOR] dispatcher.py:87-94 — retry composition allows 2×(max_retries+1) calls (docstring mismatch)

### 10. [MINOR] reviewer.py:269 — sanitise_name imported inside function body (should be top-level)

### 11. [MINOR] test_hardening.py:47,56,62 — test names missing underscore (recurring R3→R4)

### 12. [MINOR] test_dispatcher.py:75,111 — DispatchInfo flags unasserted (recurring R2→R3→R4)

---

## Suggestions

### 13. [SUGGESTION] Google stream iteration errors not wrapped as ProviderError (blind, carried from R3)

### 14. [SUGGESTION] Anthropic non-text content block AttributeError in generate() (blind, carried from R3)

### 15. [SUGGESTION] bool passes int isinstance checks in config and cost validation

### 16. [SUGGESTION] shuffle_mapping values not validated in ExperimentState.from_dict (blind)

### 17. [SUGGESTION] budget_limit accepts float('inf') from YAML (blind)

### 18. [SUGGESTION] ProcessFn/providers typed as object — should use LLMProvider (blind, confirmed by calibrated)

### 19. [SUGGESTION] PauseController bool/Event state can desync on late event creation (blind)

---

## Summary Table

| # | Severity | File | Issue | Source |
|---|----------|------|-------|--------|
| 1 | Important | models.py:48 | MappingProxyType breaks hash() | Calibrated+Blind |
| 2 | Important | base.py:32 | Protocol typing ambiguity | Disputed |
| 3 | Minor | dispatcher.py:44 | dict not Mapping | Calibrated+Blind |
| 4 | Minor | config.py:6 | Import order | Calibrated |
| 5 | Minor | config.py+factory.py | Provider set dual | Recurring |
| 6 | Minor | generator+reviewer | Token sum duplicated | Recurring |
| 7 | Minor | audit.py | No context manager | Recurring |
| 8 | Minor | dispatcher.py:108 | Budget item dropped | Calibrated |
| 9 | Minor | dispatcher.py:87 | Retry 2x calls | Calibrated |
| 10 | Minor | reviewer.py:269 | Local import | Calibrated |
| 11 | Minor | test_hardening.py | Test names | Recurring |
| 12 | Minor | test_dispatcher.py | Flags unasserted | Recurring |
| 13-19 | Suggestion | Various | 7 suggestions | Mixed |

## Round Comparison

| Dimension | R1 | R2 | R3 | R4 | Trend |
|-----------|----|----|----|----|-------|
| Architecture | 12 (3C) | 8 (0C) | 6 (0C,1I) | 5 (0C,0I) | Steady improvement |
| Python/Async | 15 (4C) | 8 (1C) | 7 (0C,3I) | 4 (0C,2I) | Improved; Protocol residual |
| Testing | 14 (0C) | 6 (0C,1I) | 6 (0C,0I) | 4 (0C,0I) | Stable; recurring minors |
| Security | 12 (3C) | 12 (2C) | 13 (0C,4I) | 6 (0C,0I) | R3 importants all fixed |
| **Total** | **38** (7C) | **27** (2C) | **32** (0C,8I) | **19** (0C,2I) | Clear convergence |
