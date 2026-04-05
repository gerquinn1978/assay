# Code Review 007 — Assay CLI

**Round:** 7 (dual review)
**Scope:** Commit `0663e0f` — R6 fix work (31 files, +917/-477 lines)
**Date:** 2026-04-04
**Type:** Code (dual review — calibrated + blind panels)

---

## Go-Live Criteria

- **Ship:** 0 critical, ≤3 important, no dimension below 6.
- **Ship with caveats:** 0 critical, 4–6 important, no dimension below 5.
- **Do not ship:** any critical, or >6 important, or any dimension below 5.

**Initial verdict: Do not ship** — 1 critical finding (streaming `await` on async generator).

**Post-fix verdict: Ship** — 0 critical, 0 important remaining. All critical and important findings fixed. 13 minor findings remain (accepted).

---

## Summary

| Panel | Calibrated | Blind-only | Confirmed | Total |
|-------|-----------|------------|-----------|-------|
| Architecture & Design | 4 | 3 | 1 | 7 |
| Python & Async | 2 | 2 | 1 | 4 |
| Testing | 3 | 6 | 0 | 9 |
| Security & Error Handling | 4 | 2 | 2 | 6 |
| **Total** | **13** | **13** | **4** | **26** |

| Severity | Found | Fixed | Remaining |
|----------|-------|-------|-----------|
| Critical | 1 | 1 | 0 |
| Important | 5 | 5 | 0 |
| Minor | 14 | 1 | 13 |
| Suggestion | 0 | 0 | 0 |
| **Total** | **20** | **7** | **13** |

*6 findings discarded by quality gate (noise/rediscovered/theoretical).*

### Additional Refactoring

Post-fix, the duplicated status resolution block (blind architecture panel finding, related to I3) was extracted into `resolve_phase_status()` in `dispatcher.py`. This reduced complexity of both `run_generate` (C16→below C) and `run_review` (C16→below C), and satisfies build check BC-002 (no duplicated computation across phases). 5 new tests added for the shared function.

**Final test count:** 205 passing.

---

## Prior Recurring Findings — Status

| Finding | Rounds | R7 Status |
|---------|--------|-----------|
| Provider set in two places | R2–R6 | **Resolved.** `VALID_PROVIDERS = frozenset(_REGISTRY.keys())` at factory.py:55. |
| Token summation duplicated | R2–R6 | **Resolved.** Unified via `CostTracker` properties at cost.py:120–132. |
| AuditLogger lifecycle | R2–R6 | **Partially resolved.** `__enter__`/`__exit__` added but callers don't use context manager. |
| No API timeout | R5–R6 | **Resolved.** All providers accept `timeout` parameter. |
| CostTracker ValueError → StateError | R5–R6 | **Resolved.** `from_dict` raises `StateError`. |
| on_complete I/O exceptions escape | R5–R6 | **Resolved.** Wrapped in `except OSError`. |
| .env key echo | R5–R6 | **Resolved.** Logs key names only. |

---

## Cross-Cutting Themes

### 1. Streaming path is untested and contains a crash bug
The blind Python/Async panel found a critical bug: `generator.py:141` calls `await provider.generate_stream(...)`, but all three concrete implementations are async generators — calling one returns an `AsyncGenerator`, not an awaitable. This raises `TypeError` at runtime. The streaming path also has no integration test, no jitter on backoff, and a concurrency race on budget checks. The entire `streaming: true` code path needs a focused fix-and-test pass.

**Post-fix:** The `await` crash bug (C1) is fixed. Streaming budget race (M8) and jitter (M3) remain as accepted minors.

### 2. OpenAI provider lags behind Anthropic/Google in defensive handling
Three independent findings converge: (a) all `APIStatusError` treated as retryable, (b) `response.usage` and `response.choices` accessed without null guards, (c) no streaming tests. The Anthropic provider is the quality bar; OpenAI needs to match it.

**Post-fix:** Retryability (I1) and null guards (I2) are fixed. OpenAI now matches Anthropic's status-code-aware retryability pattern. Streaming tests (T3) remain as accepted minor.

### 3. Quality gate working as intended
The dual review found 13 blind-only findings — several substantial (the streaming critical, the extractor group-name bug, the write-then-state-save gap). The calibrated panels, anchored by prior round data, confirmed resolved findings correctly but missed novel issues in newly-added code paths. This validates the dual review mechanism at round 7.

---

## Critical Findings

### ~~[CRITICAL] C1: generator.py:141 — `await` on async generator raises TypeError~~

**Status: FIXED**

**Expert:** Luciano Ramalho (*Fluent Python*)
**File:** `assay/engine/generator.py:141`
**Source:** Blind Python/Async panel

**Issue:** `stream = await provider.generate_stream(...)` awaits an async generator function call. Async generator functions return `AsyncGenerator` objects, not awaitables. Python raises `TypeError: object async_generator can't be used in 'await' expression` at runtime.

**Fix applied:** Removed `await` — `stream = provider.generate_stream(model=item.model, ...)`.

---

## Important Findings

### ~~[IMPORTANT] I1: openai.py:33,68 — All APIStatusError treated as unconditionally retryable~~

**Status: FIXED**

**Expert:** Michael Nygard (*Release It!*)
**File:** `assay/providers/openai.py:33`, `:68`
**Source:** Confirmed by both calibrated Security panel and blind Python/Async panel

**Issue:** `except openai.APIStatusError` sets `retryable=True` for all HTTP status codes. HTTP 400 (bad request), 401 (auth), 404 (unknown model) will be retried up to `max_retries` times with exponential backoff.

**Fix applied:** Both `generate` and `generate_stream` now check `retryable = e.status_code in (429, 500, 502, 503)`, matching the Anthropic provider pattern.

---

### ~~[IMPORTANT] I2: openai.py:39–41 — Unguarded access on response.choices and response.usage~~

**Status: FIXED**

**Expert:** Steve McConnell (*Code Complete*)
**File:** `assay/providers/openai.py:39`
**Source:** Confirmed by both calibrated and blind Security panels

**Issue:** `response.choices[0].message.content` accessed without checking `choices` is non-empty. `response.usage` accessed without null guard.

**Fix applied:** Guarded both: `content = response.choices[0].message.content or "" if response.choices else ""` and `input_tokens = response.usage.prompt_tokens if response.usage else 0`.

---

### ~~[IMPORTANT] I3: reviewer.py:227 — Pause branch emits no output~~

**Status: FIXED (and superseded by refactoring)**

**Expert:** Frederick Brooks (*The Mythical Man-Month*)
**File:** `assay/engine/reviewer.py:227–228`
**Source:** Calibrated Architecture panel

**Issue:** When review phase is paused, `run_review` sets status but emits no message. `run_generate` calls `format_pause(...)` for the same event.

**Fix applied:** Initially added `format_pause` call to reviewer's pause branch. Subsequently, the entire status resolution block was extracted into `resolve_phase_status()` in `dispatcher.py`, which handles all branches (budget, pause, stop, complete, error) identically for both phases. The duplication that caused this divergence can no longer recur.

---

### ~~[IMPORTANT] I4: extractor.py:103 — Group name parsed by string split; breaks on hyphenated names~~

**Status: FIXED**

**Expert:** Frederick Brooks (*The Mythical Man-Month*)
**File:** `assay/engine/extractor.py:103`
**Source:** Blind Architecture panel

**Issue:** `_write_group_mapping_csv` derives group name via `original_id.rsplit("-", 1)[0]`. If a group name contains a hyphen, the split produces the wrong group name.

**Fix applied:** Added `artefact_groups: dict[str, str]` field to `ExperimentState`. Populated during `run_generate` with explicit `{artefact_id: group_name}` mapping. Extractor reads group names from state directly. Falls back to `rsplit` for backward compatibility with old state files that lack the field.

---

### ~~[IMPORTANT] I5: dispatcher.py:127 — Write-then-state-save gap causes silent overwrite on resume~~

**Status: FIXED**

**Expert:** Robert C. Martin (*Clean Code*)
**File:** `assay/engine/dispatcher.py:127`
**Source:** Blind Security panel

**Issue:** If `on_complete` writes the artefact file but then `save_state` fails, the item is not recorded as completed. On resume, the item is re-requested from the LLM and overwritten silently.

**Fix applied:** `_filter_work_items` now checks for existing artefact files on resume. Items whose file exists on disk but are not in the completed list are recovered into `state.generate.completed`, preventing duplicate LLM requests and preserving experiment reproducibility.

---

## Minor Findings

### [MINOR] M1: generator.py:127, reviewer.py:127 — AuditLogger context manager not used

**Expert:** Frederick Brooks (*The Mythical Man-Month*)
**File:** `assay/engine/generator.py:127`, `assay/engine/reviewer.py:127`

**Issue:** `AuditLogger` implements `__enter__`/`__exit__` but callers use bare instantiation + explicit `close()`. File descriptor leaks on exception.
**Consumer impact:** Windows user resuming after crash finds `audit.jsonl` locked.

**Fix:** Use `with AuditLogger(...) as audit:` in both callers.

---

### [MINOR] M2: retry.py:60 — int(delay) truncation silently skips backoff when max_backoff < 1.0

**Expert:** Michael Nygard (*Release It!*)
**File:** `assay/engine/retry.py:60`

**Issue:** `range(int(delay))` with `max_backoff < 1.0` produces zero iterations — no sleep, no pause check.
**Consumer impact:** User setting `max_backoff: 0.5` gets zero delay between retries.

**Fix:** Validate `max_backoff >= 1.0` in config, or use fractional sleep.

---

### [MINOR] M3: retry.py:60 — No jitter in exponential backoff

**Expert:** Luciano Ramalho (*Fluent Python*)
**File:** `assay/engine/retry.py:60`

**Issue:** Concurrent tasks all sleep identical durations and wake in sync, re-triggering rate limits.
**Consumer impact:** Experiments with high concurrency against rate-limited providers see cascading retry failures.

**Fix:** Add jitter: `await asyncio.sleep(random.uniform(0.5, 1.5))` per second.

---

### [MINOR] M4: cli.py:36 — Fallback glob "*-*-*" is implicit duplicate knowledge from writer.py:25

**Expert:** Andrew Hunt & David Thomas (*The Pragmatic Programmer*)
**File:** `assay/cli.py:36`

**Issue:** Directory naming format encoded implicitly in two places with no linking constant.
**Consumer impact:** Developer changing timestamp format in writer.py would not be prompted to update cli.py.

**Fix:** Export a constant from `writer.py` and import in `cli.py`.

---

### [MINOR] M5: reviewer.py:89 — All artefact content loaded eagerly before dispatch

**Expert:** George Fairbanks (*Just Enough Software Architecture*)
**File:** `assay/engine/reviewer.py:89`

**Issue:** `_build_review_items` reads all artefact files into memory before dispatch. Config permits 10,000 artefacts.
**Consumer impact:** Large experiments see high RSS at startup; OOM on constrained machines.

**Fix:** Store `artefact_path` in `_ReviewItem`; read lazily inside `process_fn`.

---

### [MINOR] M6: cli.py:92 — generate command missing StateError handler

**Expert:** Steve McConnell (*Code Complete*)
**File:** `assay/cli.py:92`

**Issue:** `review` command has `except StateError` handler; `generate` does not. Corrupt state.json produces raw traceback.
**Consumer impact:** User resuming generate with corrupt state sees Python traceback instead of clean error.

**Fix:** Add `except (StateError, OSError)` to generate command matching review.

---

### ~~[MINOR] M7: Post-dispatch status resolution duplicated across generator.py and reviewer.py~~

**Status: FIXED**

**Expert:** Andrew Hunt & David Thomas (*The Pragmatic Programmer*), Martin Fowler (*Refactoring*)
**File:** `assay/engine/generator.py:238–283`, `assay/engine/reviewer.py:214–259`
**Source:** Blind Architecture panel (confirmed by calibrated panel via I3)

**Issue:** Identical 5-branch if/elif/else status determination block duplicated between `run_generate` and `run_review`. A change to one (e.g. adding `format_pause`) must be applied in both — and was missed, causing I3.

**Fix applied:** Extracted `resolve_phase_status()` into `dispatcher.py`. Both callers now use the shared function. 5 new tests cover all branches. `run_generate` and `run_review` complexity both dropped below radon grade C threshold.

---

### [MINOR] M8: generator.py:147 — Streaming budget check races against record_and_check

**Expert:** Steve McConnell (*Code Complete*)
**File:** `assay/engine/generator.py:147–151`

**Issue:** `_budget_check` reads `cost_tracker.total_usd` without synchronisation while concurrent tasks run `record_and_check`.
**Consumer impact:** User with streaming + tight budget may overspend by up to one full request before BudgetExceededError fires.

**Fix:** Document streaming budget checks as advisory, or move check inside `record_and_check`.

---

### [MINOR] M9: anthropic.py:65 — Mid-stream token counts lost on connection failure

**Expert:** Michael Nygard (*Release It!*)
**File:** `assay/providers/anthropic.py:65`

**Issue:** If connection drops mid-stream, partial token counts are discarded. Budget tracker under-counts cost for failed streaming calls.
**Consumer impact:** Budget cap breached by up to one request's worth of tokens.

**Fix:** Record partial cost on exception, or document streaming mode under-counts on failure.

---

### [MINOR] M10: generator.py:128 — Config file read not size-bounded

**Expert:** Steve McConnell (*Code Complete*)
**File:** `assay/engine/generator.py:128`

**Issue:** `config_path.read_text()` for audit log hash has no size limit.
**Consumer impact:** Multi-GB file at config path causes OOM.

**Fix:** Check `config_path.stat().st_size` and raise `ConfigError` if > 1 MB.

---

### Testing Findings

### [MINOR] T1: test_retry.py:128 — Backoff test asserts internal call count, not delay values

**Expert:** Boris Beizer (*Software Testing Techniques*)
**File:** `assay/tests/test_retry.py:128`

**Issue:** Test asserts `mock_sleep.call_count == 7` (internal loop iterations) rather than delay sequence `[1, 2, 4]`.
**Consumer impact:** Correct refactor would fail test; broken implementation could pass.

**Fix:** Assert sleep durations: `[call.args[0] for call in mock_sleep.call_args_list]`.

---

### [MINOR] T2: test_audit.py — AuditLogger never closed in tests

**Expert:** Sandi Metz (*Practical Object-Oriented Design*)
**File:** `assay/tests/test_audit.py`

**Issue:** Every test constructs AuditLogger without using context manager or calling close().
**Consumer impact:** `ResourceWarning` under `-W error::ResourceWarning` or PyPy.

**Fix:** Use `with AuditLogger(...) as logger:` or add fixture with teardown.

---

### [MINOR] T3: test_providers.py — OpenAI generate_stream has no tests

**Expert:** Boris Beizer (*Software Testing Techniques*)
**File:** `assay/tests/test_providers.py`

**Issue:** Anthropic and Google streaming tested; OpenAI streaming entirely untested.
**Consumer impact:** Regression in OpenAI streaming adapter goes undetected.

**Fix:** Add `test_openai_generate_stream_success` and error tests.

---

### [MINOR] T4: test_retry.py — classify_error "unparseable" branch untested

**Expert:** Kent Beck (*Test-Driven Development*)
**File:** `assay/tests/test_retry.py`

**Issue:** `classify_error` has three return paths; only "empty" and "refusal" are tested.
**Consumer impact:** Change to else-branch misclassifies failures silently.

**Fix:** Add `test_classify_error_unparseable` with non-empty, non-refusal content.

---

## Dual Review Findings

### Blind-Only Findings (merged into report above)

| # | Panel | Finding | Severity | Post-Fix Status |
|---|-------|---------|----------|-----------------|
| 1 | Python/Async | `await` on async generator (C1) | Critical | **Fixed** |
| 2 | Architecture | Extractor group name string split (I4) | Important | **Fixed** |
| 3 | Architecture | Write-then-state-save gap (I5) | Important | **Fixed** |
| 4 | Python/Async | No jitter in backoff (M3) | Minor | Open |
| 5 | Architecture | Streaming budget check race (M8) | Minor | Open |
| 6 | Architecture | Status resolution duplication (M7) | Minor | **Fixed** |
| 7 | Security | Config file size unbounded (M10) | Minor | Open |
| 8 | Security | Mid-stream token count loss (M9) | Minor | Open |
| 9 | Testing | 6 additional test findings (T1–T4 + others) | Minor | Open |

### Confirmed by Both Panels

| # | Finding | Calibrated | Blind | Post-Fix Status |
|---|---------|-----------|-------|-----------------|
| 1 | OpenAI APIStatusError retryable | Security S2 | Python F2 | **Fixed** |
| 2 | OpenAI response.usage null guard | Security S1 | Security F2 | **Fixed** |
| 3 | int(delay) truncation | Security S4 | Security F3 | Open |
| 4 | Post-dispatch status duplication | Arch I2 (pause output) | Arch F2 (full block) | **Fixed** |

---

## Summary Table

| # | Severity | File | Issue | Expert | Source | Status |
|---|----------|------|-------|--------|--------|--------|
| C1 | Critical | generator.py:141 | `await` on async generator | Ramalho | Blind | **Fixed** |
| I1 | Important | openai.py:33 | APIStatusError unconditionally retryable | Nygard | Confirmed | **Fixed** |
| I2 | Important | openai.py:39 | response.choices/usage unguarded | McConnell | Confirmed | **Fixed** |
| I3 | Important | reviewer.py:227 | Pause branch emits no output | Brooks | Calibrated | **Fixed** |
| I4 | Important | extractor.py:103 | Group name via string split | Brooks | Blind | **Fixed** |
| I5 | Important | dispatcher.py:127 | Write-then-state gap | Martin | Blind | **Fixed** |
| M1 | Minor | generator.py:127 | AuditLogger context manager unused | Brooks | Calibrated | Open |
| M2 | Minor | retry.py:60 | int(delay) truncation | Nygard | Confirmed | Open |
| M3 | Minor | retry.py:60 | No jitter in backoff | Ramalho | Blind | Open |
| M4 | Minor | cli.py:36 | Glob implicit knowledge | Hunt & Thomas | Calibrated | Open |
| M5 | Minor | reviewer.py:89 | Eager artefact loading | Fairbanks | Calibrated | Open |
| M6 | Minor | cli.py:92 | generate missing StateError handler | McConnell | Calibrated | Open |
| M7 | Minor | generator.py + reviewer.py | Status resolution duplicated | Hunt & Thomas, Fowler | Blind | **Fixed** |
| M8 | Minor | generator.py:147 | Streaming budget check race | McConnell | Blind | Open |
| M9 | Minor | anthropic.py:65 | Mid-stream token counts lost | Nygard | Blind | Open |
| M10 | Minor | generator.py:128 | Config file read unbounded | McConnell | Blind | Open |
| T1 | Minor | test_retry.py:128 | Backoff test asserts internals | Beizer | Blind | Open |
| T2 | Minor | test_audit.py | AuditLogger never closed | Metz | Blind | Open |
| T3 | Minor | test_providers.py | OpenAI streaming untested | Beizer | Blind | Open |
| T4 | Minor | test_retry.py | classify_error untested | Beck | Blind | Open |

## Verification

All fixes verified via:
- **pytest:** 205 tests passing (exit code 0)
- **ruff check:** 0 lint issues
- **ruff format:** all files formatted
- **bandit:** 0 security findings on changed files
- **radon:** `run_generate` and `run_review` below grade C after `resolve_phase_status` extraction
- **Build checks:** BC-001 pass, BC-002 pass, BC-003 known violation (M1)
- **Integration seams:** `artefact_groups` round-trip, backward compat, caller signatures all verified
