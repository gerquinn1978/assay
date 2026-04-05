# Code Review: Assay — Full Build (P1-C01 through P4-C01)

*Review round 1 — 2026-04-03*

---

## Review Summary

| Metric | Value |
|--------|-------|
| Files reviewed | 32 (15 source, 14 test, 3 provider) |
| Lines of code | 6,225 |
| Panels dispatched | 4 (Architecture, Python/Async, Testing, Security) |
| Findings | 38 total |
| Critical | 7 |
| Important | 15 |
| Minor | 10 |
| Suggestion | 6 |

## Panels

| Panel | Experts | Focus |
|-------|---------|-------|
| Architecture & Design | Clements, Fairbanks, Keeling, Fowler | Module boundaries, ADR adherence, decomposition |
| Python & Async | Ramalho, Percival | Pythonic patterns, async correctness, type safety |
| Testing | Beck, Metz | Coverage gaps, test isolation, mock strategy |
| Security & Error Handling | OWASP, Data Integrity | Path traversal, race conditions, error paths |

---

## Cross-Cutting Themes

### Theme 1: Unwired Integration Seams
The audit logger (ADR-009) and progress reporter (EP-14) are fully implemented and tested in isolation but never called from the engine. These ADR requirements are unmet at runtime.

### Theme 2: Generator/Reviewer Duplication
The dispatch loop (semaphore construction, content retry, budget check, state update) is duplicated verbatim between `generator.py` and `reviewer.py`. The `with_content_retry` helper in `retry.py` exists but is unused. Three panels independently flagged this.

### Theme 3: Shared Mutable State Under Concurrency
Both engines mutate `artefacts_created`, `state.generate.completed`, and `cost_tracker` across concurrent tasks without a lock. While CPython's GIL prevents data corruption on simple assignments, the interleaving at `await` points means budget enforcement and state updates are not atomic — budget can be exceeded by up to `(concurrency - 1)` calls.

### Theme 4: Path Safety
Experiment names and artefact IDs from the state file are interpolated into filesystem paths without sanitisation, enabling path traversal if the config or state file is manipulated.

---

## Critical Findings

### C1. Path traversal via unsanitised experiment name
**Expert:** OWASP A03 — Injection
**File:** `assay/output/writer.py:17`
**Issue:** `experiment_name` from YAML config is interpolated directly into a `Path` with no sanitisation. `../../etc` produces directories outside the intended output base.
**Fix:** Sanitise with `re.sub(r"[^\w\-]", "_", experiment_name)` and add validation in `_validate_config`.

### C2. Path traversal via state file injection
**Expert:** OWASP A03 — Path Traversal
**File:** `assay/engine/reviewer.py:83`
**Issue:** `original_id` from `state.shuffle_mapping` (JSON on disk) is used in `artefacts_dir / f"{original_id}.txt"` with no path validation. A modified state file with `../` sequences reads arbitrary files.
**Fix:** Assert `artefact_path.resolve().parent == artefacts_dir.resolve()` after construction.

### C3. Budget enforcement race condition under concurrency
**Expert:** OWASP A04 + Ramalho (*Fluent Python*)
**Files:** `assay/engine/generator.py:134`, `assay/engine/reviewer.py:202`
**Issue:** `cost_tracker.record()` and `check_budget()` are separate calls. Concurrent tasks interleave at `await` points, allowing multiple tasks to pass the budget check simultaneously. Spend can exceed budget by `(concurrency - 1)` full API calls.
**Fix:** Merge into `CostTracker.record_and_check(result)` that performs both atomically (no `await` between them).

### C4. Content-retry logic duplicated; `with_content_retry` exists but is unused
**Expert:** Fowler (*PEAA*), Ramalho (*Fluent Python*)
**Files:** `generator.py:163-177`, `reviewer.py:180-193`
**Issue:** Identical content-error check, single retry, and `ContentError` raise are copy-pasted in both engines. `retry.py` already has `with_content_retry()` that does exactly this. The copies have begun to diverge.
**Fix:** Replace inline blocks with `await with_content_retry(call_provider, item_id=...)`.

### C5. Provider factory embedded in CLI layer
**Expert:** Clements (*Documenting Software Architectures*)
**File:** `assay/cli.py:20-45`
**Spec:** ADR-005
**Issue:** `_create_providers()` contains hardcoded `if/elif` over provider names. The CLI layer should not know which concrete provider classes exist.
**Fix:** Extract to `assay/providers/factory.py` with a registration dict.

### C6. `generate_stream` in Anthropic provider incorrectly awaits streaming context manager
**Expert:** Ramalho (*Fluent Python*)
**File:** `assay/providers/anthropic.py:62`
**Issue:** `await self._client.messages.create(stream=True, ...)` then `async with stream as s` is incorrect — the SDK returns a context manager, not an awaitable. Will raise `TypeError` at runtime.
**Fix:** Use `async with self._client.messages.stream(...) as s:` per SDK docs.

### C7. `asyncio.Event` created outside running event loop
**Expert:** Ramalho (*Fluent Python*)
**File:** `assay/engine/signals.py:22`
**Issue:** `PauseController.__init__` creates `asyncio.Event()` which may bind to the wrong event loop if instantiated before `asyncio.run()`.
**Fix:** Defer event creation to first use inside a running loop, or add a `get_running_loop()` guard.

---

## Important Findings

### I1. Audit logger built but never called — ADR-009 unmet
**Expert:** Fairbanks (*Just Enough Software Architecture*)
**File:** `assay/engine/audit.py`
**Fix:** Instantiate `AuditLogger` in `run_generate`/`run_review` and call event methods at appropriate points.

### I2. Progress reporter built but never called — EP-14 unmet
**Expert:** Fairbanks (*Just Enough Software Architecture*)
**File:** `assay/engine/progress.py`
**Fix:** Import and call `format_progress` after each `save_state` in both engines.

### I3. Review/artefact writes are not atomic (ADR-004 violation)
**Expert:** Keeling (*Design It!*)
**Files:** `reviewer.py:264`, `writer.py:29`
**Fix:** Add `atomic_write_text()` helper using the same temp-rename pattern as `save_state`.

### I4. Phase status strings are bare literals — no enum, no transition guard
**Expert:** Keeling (*Design It!*)
**Files:** `state.py`, `generator.py`, `reviewer.py`
**Spec:** ADR-006
**Fix:** Define a `PhaseStatus` enum in `state.py`. Replace all string literals with enum members.

### I5. Pricing table hardcoded in source code
**Expert:** Fairbanks (*Just Enough Software Architecture*)
**File:** `assay/engine/cost.py:13-24`
**Fix:** Move to a YAML data file loaded at startup.

### I6. Resume directory selection is ambiguous
**Expert:** Clements, OWASP A04
**File:** `assay/cli.py:10-17`
**Fix:** Write a `.last-experiment` pointer file from `generate`, or add `--experiment-dir` option.

### I7. Restored cost state accepts arbitrary values — budget bypass on resume
**Expert:** OWASP A08
**File:** `assay/engine/cost.py:89`
**Fix:** Validate `total_usd >= 0` and `math.isfinite(total_usd)` in `from_dict`.

### I8. Unguarded index on empty content block in Anthropic provider
**Expert:** Error Handling
**File:** `assay/providers/anthropic.py:39`
**Fix:** Guard: `text = content_blocks[0].text if content_blocks else ""`.

### I9. State file reads use platform-default encoding
**Expert:** Data Integrity
**Files:** `state.py:105`, `writer.py`, `reviewer.py`
**Fix:** Specify `encoding="utf-8"` on all `read_text()`/`write_text()` calls.

### I10. Semaphore construction duplicated identically
**Expert:** Clements (*Documenting Software Architectures*)
**Files:** `generator.py:125-129`, `reviewer.py:145-149`
**Fix:** Extract `build_semaphores()` to a shared location.

### I11. Reviewer number parsed from filename without validation
**Expert:** Data Integrity
**File:** `assay/engine/extractor.py:71`
**Fix:** Use `re.fullmatch(r"(artefact-\d{3})-r(\d+)", stem)` and skip non-matching files.

### I12. `run_review` pause/stop/budget paths have zero test coverage
**Expert:** Beck (*TDD*)
**File:** `assay/tests/test_reviewer.py`
**Fix:** Add tests mirroring `test_pause_resume.py` but targeting `run_review`.

### I13. `run_extract` precondition guards are untested
**Expert:** Beck (*TDD*)
**File:** `assay/tests/test_extractor.py`
**Fix:** Add tests for missing state file and incomplete review phase.

### I14. Atomic write test does not verify crash safety
**Expert:** Beck (*TDD*)
**File:** `assay/tests/test_state.py:117`
**Fix:** Patch `os.rename` to raise, call `save_state`, assert original data preserved.

### I15. Phase-transition failures raise `RuntimeError` instead of `StateError`
**Expert:** Clements
**Files:** `reviewer.py:114`, `extractor.py:125`
**Fix:** Use `StateError` and catch it specifically in `cli.py`.

---

## Minor Findings

### M1. `fn` parameter untyped in `with_retry` and `with_content_retry`
**File:** `assay/engine/retry.py:27,73`
**Fix:** Annotate as `Callable[[], Awaitable[GenerateResult]]`.

### M2. `_create_providers` missing type annotations
**File:** `assay/cli.py:20`
**Fix:** Add `config: ExperimentConfig` and return `dict[str, LLMProvider]`.

### M3. `to_dict`/`from_dict` use bare `dict` return type
**Files:** `cost.py:78`, `state.py:26`
**Fix:** Annotate as `dict[str, Any]`.

### M4. `os.rename` broken on Windows
**File:** `assay/engine/state.py:87`
**Fix:** Replace with `Path(tmp_path).replace(path)`.

### M5. `open()` used inconsistently in extractor
**File:** `assay/engine/extractor.py:87,111`
**Fix:** Use `csv_path.open("w", newline="")` for consistency.

### M6. `LLMProvider` Protocol not `@runtime_checkable`
**File:** `assay/providers/base.py:23`
**Fix:** Add `@runtime_checkable` decorator.

### M7. `import logging` out of PEP 8 order
**File:** `assay/engine/generator.py:5`
**Fix:** Move to stdlib import block.

### M8. `results/` directory created too early
**File:** `assay/output/writer.py:20`
**Fix:** Remove from `create_experiment_dir`; let `run_extract` create it.

### M9. `is_content_error` only tests 3 of 5 refusal markers
**File:** `assay/tests/test_retry.py:165`
**Fix:** Add parametrised test over all `_REFUSAL_MARKERS`.

### M10. Google provider `model: Any | None` too broad
**File:** `assay/providers/google.py:12`
**Fix:** Use `genai.GenerativeModel | None` with `TYPE_CHECKING` guard.

---

## Suggestions

### S1. Config dataclasses should be `frozen=True`
**File:** `assay/models.py`

### S2. Audit logger should keep file handle open
**File:** `assay/engine/audit.py:28`

### S3. Generator/reviewer orchestration should be extracted to a shared dispatcher
**Files:** `generator.py`, `reviewer.py`

### S4. File descriptor leak if `os.fdopen` raises
**File:** `assay/engine/state.py:83`

### S5. Price constants in test assertions should import from source
**File:** `assay/tests/test_cost.py:25`

### S6. `format_complete` token counts never asserted in tests
**File:** `assay/tests/test_progress.py`

---

## Summary Table

| # | Severity | File | Issue | Expert | Status |
|---|----------|------|-------|--------|--------|
| C1 | Critical | `writer.py:17` | Path traversal via experiment name | OWASP | Open |
| C2 | Critical | `reviewer.py:83` | Path traversal via state file | OWASP | Open |
| C3 | Critical | `generator.py:134` | Budget enforcement race condition | OWASP/Ramalho | Open |
| C4 | Critical | `generator.py:163` | Content-retry duplicated; unused helper exists | Fowler/Ramalho | Open |
| C5 | Critical | `cli.py:20` | Provider factory in CLI layer | Clements | Open |
| C6 | Critical | `anthropic.py:62` | `generate_stream` incorrectly awaits context manager | Ramalho | Open |
| C7 | Critical | `signals.py:22` | `asyncio.Event` created outside event loop | Ramalho | Open |
| I1 | Important | `audit.py` | Audit logger never called | Fairbanks | Open |
| I2 | Important | `progress.py` | Progress reporter never called | Fairbanks | Open |
| I3 | Important | `reviewer.py:264` | Non-atomic file writes | Keeling | Open |
| I4 | Important | `state.py` | Phase status bare strings | Keeling | Open |
| I5 | Important | `cost.py:13` | Hardcoded pricing table | Fairbanks | Open |
| I6 | Important | `cli.py:10` | Ambiguous resume directory | Clements | Open |
| I7 | Important | `cost.py:89` | Budget bypass via state manipulation | OWASP | Open |
| I8 | Important | `anthropic.py:39` | Unguarded empty content block | Error Handling | Open |
| I9 | Important | `state.py:105` | Platform-dependent encoding | Data Integrity | Open |
| I10 | Important | `generator.py:125` | Semaphore construction duplicated | Clements | Open |
| I11 | Important | `extractor.py:71` | Reviewer number unvalidated | Data Integrity | Open |
| I12 | Important | `test_reviewer.py` | No pause/stop tests for reviewer | Beck | Open |
| I13 | Important | `test_extractor.py` | Extract precondition guards untested | Beck | Open |
| I14 | Important | `test_state.py:117` | Atomic write crash safety untested | Beck | Open |
| I15 | Important | `reviewer.py:114` | Wrong exception type for phase guard | Clements | Open |
| M1–M10 | Minor | Various | Type annotations, consistency, test gaps | Various | Open |
| S1–S6 | Suggestion | Various | Frozen dataclasses, audit buffering, dispatcher extraction | Various | Open |
