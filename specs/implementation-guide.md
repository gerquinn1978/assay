# Assay — Implementation Guide

*Build phases, chunk decomposition, dependency ordering, and parallel work identification for `/gvm-build`.*

April 2026

---

## Expert Panel

| Expert | Work | Role in This Document |
|--------|------|-----------------------|
| Paul Clements | *Documenting Software Architectures* (2nd ed.) | View decomposition |
| Andrew Hunt & David Thomas | *The Pragmatic Programmer* | Tracer bullets — build end-to-end thin slices first |
| Kent Beck | *Test-Driven Development* | Test co-location — tests alongside implementation |
| George Fairbanks | *Just Enough Software Architecture* | Risk-driven ordering — build the risky parts first |

---

## Build Philosophy

**Tracer bullet first** (Hunt & Thomas): Phase 1 builds a thin end-to-end slice — config loading → provider call → file output — proving the architecture works before filling in complexity.

**Risk first** (Fairbanks): Phase 2 tackles the state machine and pause/resume logic — the highest-risk component — before building the review and extract phases that depend on it.

**Tests co-located** (Beck): Every chunk includes its tests. No separate "write tests" phase.

---

## Dependency Network

### Dependency Matrix

| Chunk | Depends On | Enables | Parallel With |
|-------|-----------|---------|---------------|
| P1-C01: Models & config | — | All chunks | — |
| P1-C02: Provider base + Anthropic | P1-C01 | P1-C03, P2-C01 | — |
| P1-C03: OpenAI + Google adapters | P1-C02 | P2-C01 | — |
| P1-C04: CLI scaffold | P1-C01 | P2-C01 | P1-C03 |
| P2-C01: Generator (basic) | P1-C02, P1-C04 | P2-C02, P3-C01 | — |
| P2-C02: State persistence + atomic writes | P2-C01 | P2-C03 | — |
| P2-C03: Pause/resume/stop | P2-C02 | P2-C04 | — |
| P2-C04: Cost tracking + budget | P2-C02 | P3-C01 | — |
| P2-C05: Retry + content error handling | P2-C01 | P3-C01 | P2-C04 |
| P3-C01: Reviewer (shuffle + blindness) | P2-C01, P2-C02 | P3-C02 | — |
| P3-C02: Extractor (score parsing + CSV) | P3-C01 | P3-C03 | — |
| P3-C03: Audit trail | P2-C01, P3-C01 | P4-C01 | — |
| P3-C04: Progress reporting | P2-C01, P2-C04 | P4-C01 | P3-C03 |
| P4-C01: Integration + verification | All above | P5-C01 | — |
| P5-C01: Streaming + dispatch refactor | P4-C01 | P5-C02 | — |
| P5-C02: Integration wiring + hardening | P5-C01 | P5-C03 | — |
| P5-C03: Wire remaining gaps + state validation | P5-C02 | P5-C04 | — |
| P5-C04: Round 3 important fixes | P5-C03 | — | — |

### Dependency Diagram

```
Phase 1: Foundation
  P1-C01 ─── P1-C02 ─── P1-C03
      │          │
      └── P1-C04 ┘
              │
Phase 2: Engine Core
         P2-C01
         ┌──┤──┐
     P2-C02  P2-C05
      ┌──┤
  P2-C03  P2-C04
      │      │
Phase 3: Review + Output
      └──P3-C01──P3-C02
            │
         P3-C03  P3-C04
            │      │
Phase 4: Integration
         P4-C01
            │
Phase 5: Streaming + Hardening
         P5-C01
            │
         P5-C02
            │
         P5-C03
            │
         P5-C04
```

### Critical Path

P1-C01 → P1-C02 → P2-C01 → P2-C02 → P2-C03 → P3-C01 → P3-C02 → P4-C01 → P5-C01 → P5-C02 → P5-C03 → P5-C04

This is 12 chunks on the critical path. Phases 1–4 are complete (14/14 chunks). Phase 5 has 4 chunks: C01–C02 for streaming and initial hardening, C03–C04 for code review fix rounds 2 and 3.

---

## Phase 1: Foundation

**Deliverable:** Config loading, one working provider adapter, CLI scaffold. After this phase, `assay generate` can parse a YAML config and make one Anthropic API call.

### P1-C01: Models and Config

**Spec reference:** Cross-cutting: Config Schema, Models
**Requirements:** ED-1, ED-2, ED-3, ED-4, ED-5, ED-6, ED-7
**Tests:** TC-ED-1-01, -02, -03, TC-ED-2-03, TC-ED-7-01, -02, -03

**Work:**
- Create project structure: `assay/` package with `__init__.py`, `__main__.py`
- Implement `models.py`: all dataclasses (ExperimentConfig, ProducerGroup, ReviewConfig, ScoreFormat, ScoreField)
- Implement `config.py`: YAML loading with `yaml.safe_load()`, validation (all rules from cross-cutting spec), error collection
- Tests: valid config loads, missing file, malformed YAML, validation errors (missing fields, invalid provider, zero sample_size)

**Context to load:** This guide + cross-cutting spec (Config Schema section)

---

### P1-C02: Provider Base + Anthropic Adapter

**Spec reference:** Cross-cutting: Provider Adapter Details, ADR-005
**Requirements:** LP-1 (Anthropic), LP-2, LP-3, LP-4
**Tests:** TC-LP-1-01, TC-LP-2-01, -02, TC-LP-3-01

**Work:**
- Implement `providers/base.py`: `LLMProvider` Protocol, `GenerateResult` dataclass, `StreamChunk` dataclass
- Implement `providers/anthropic.py`: Anthropic adapter using `anthropic` SDK async client
  - `generate()`: sends system_prompt + user_prompt, returns GenerateResult with token counts
  - `generate_stream()`: async generator yielding StreamChunks
  - Error mapping: SDK exceptions → ProviderError (with retryable flag)
- Implement error types in a shared `errors.py`
- Tests: mock the Anthropic SDK, test successful call, missing API key, authentication error, token count extraction

**Context to load:** This guide + cross-cutting spec (Provider Adapter Details)

---

### P1-C03: OpenAI + Google Adapters

**Spec reference:** Cross-cutting: Provider Adapter Details
**Requirements:** LP-1 (OpenAI, Google)
**Tests:** TC-LP-1-02, TC-LP-1-03

**Work:**
- Implement `providers/openai.py`: OpenAI adapter
  - System prompt as messages[0] role: "system"
  - Token counts from response.usage.prompt_tokens / completion_tokens
- Implement `providers/google.py`: Google Gemini adapter
  - System instruction parameter
  - Token counts from usage_metadata
- Tests: mock each SDK, test successful calls, token count mapping

**Parallel with:** P1-C04 (no dependency between them)
**Context to load:** This guide + cross-cutting spec (Provider Adapter Details)

---

### P1-C04: CLI Scaffold

**Spec reference:** Cross-cutting: ADR-002, Project Structure
**Requirements:** EP-1
**Tests:** TC-EP-1-01 (partial — just that the command exists and parses args)

**Work:**
- Implement `cli.py`: Click group with `generate`, `review`, `extract` subcommands
- Each command: loads config, validates, calls the engine (placeholder for now)
- `--resume` flag on generate and review
- `__main__.py`: `from assay.cli import cli; cli()`
- Tests: commands parse arguments correctly, --resume flag is accepted

**Parallel with:** P1-C03
**Context to load:** This guide + cross-cutting spec (CLI section)

---

## Phase 2: Engine Core

**Deliverable:** Working generate phase with state persistence, pause/resume/stop, cost tracking, and retry logic. After this phase, `assay generate` runs a full experiment with all resilience features.

### P2-C01: Generator (Basic)

**Spec reference:** Execution Engine: Generate Phase, ADR-008
**Requirements:** EP-2, EP-7
**Tests:** TC-EP-2-01, TC-ED-2-01, -02, TC-EP-7-01, -02

**Work:**
- Implement `engine/generator.py`: async function that dispatches producer prompts
  - Build work items list from config (group × sample_size)
  - Use asyncio.Semaphore for concurrency control
  - Call provider adapter for each item
  - Save artefact to file via output writer
- Implement `output/writer.py`: create experiment directory, write artefact files
- Wire CLI `generate` command to the generator
- Tests: mock provider, verify correct number of artefacts, verify concurrency limit (test with semaphore counts)

**Context to load:** This guide + execution engine spec (Generate Phase) + cross-cutting spec (ADR-008)

---

### P2-C02: State Persistence + Atomic Writes

**Spec reference:** Execution Engine: State Management, ADR-004, ADR-006
**Requirements:** EP-9
**Tests:** TC-EP-9-01, -02

**Work:**
- Implement `engine/state.py`: ExperimentState dataclass, load/save with atomic writes
  - `save_state()`: write to temp, rename
  - `load_state()`: read JSON, handle missing/corrupt file
  - State updated after each completed item
- Integrate state into generator: update completed list after each artefact
- Tests: state file records completed items, state survives simulated crash (kill between writes), corrupted state file reports error

**Context to load:** This guide + execution engine spec (State Management)

---

### P2-C03: Pause/Resume/Stop

**Spec reference:** Execution Engine: ADR-007, State Transitions
**Requirements:** EP-8
**Tests:** TC-EP-8-01 through -10

**Work:**
- Implement signal handling: SIGINT → pause flag (asyncio.Event), double-SIGINT → cancel tasks
- Integrate pause check into generator dispatch loop (check before each new task)
- Implement `--resume` logic: load state, filter completed items, prioritise failed items
- Tests: pause completes in-flight calls, resume skips completed items, stop cancels, resume after crash, pause during retry, resume after budget pause, double-pause is no-op

**This is the highest-risk chunk.** Thorough testing is essential.

**Context to load:** This guide + execution engine spec (State Management, ADR-007)

---

### P2-C04: Cost Tracking + Budget Enforcement

**Spec reference:** Execution Engine: Cost Tracking
**Requirements:** CM-1, CM-2, CM-3, CM-4
**Tests:** TC-CM-1-01, -02, -03, TC-CM-2-01, -02, TC-CM-3-01, TC-CM-4-01

**Work:**
- Implement `engine/cost.py`: cost calculation from token counts, pricing table, accumulation
- Integrate cost into state: update after each call, persist with state
- Budget check: after each call (non-streaming) or per-chunk (streaming)
- Budget pause: raise BudgetExceededError, report cost/remaining/estimate
- Phase-end summary: total tokens, cost per provider
- Tests: budget exceeded pauses, no budget means no check, cost persists across resume, streaming budget abort

**Parallel with:** P2-C05
**Context to load:** This guide + execution engine spec (Cost Tracking)

---

### P2-C05: Retry + Content Error Handling

**Spec reference:** Execution Engine: Retry Logic
**Requirements:** EP-10, EP-11
**Tests:** TC-EP-10-01, -02, TC-EP-11-01, -02, -03

**Work:**
- Implement retry wrapper: exponential backoff, configurable max_retries
- Content error detection: empty response, safety refusal, unparseable output
- Content retry: single retry without backoff
- Integration with state: failed items recorded in state
- Tests: transient failure retries successfully, retries exhausted pauses, empty response retries, safety refusal on retry pauses

**Parallel with:** P2-C04
**Context to load:** This guide + execution engine spec (Retry Logic)

---

## Phase 3: Review, Extract, Audit

**Deliverable:** Complete pipeline — generate, review, extract all work. Audit trail records everything. After this phase, the tool can run a full experiment end-to-end.

### P3-C01: Reviewer (Shuffle + Blindness)

**Spec reference:** Execution Engine: Review Phase
**Requirements:** EP-3, EP-5, EP-6, EP-12
**Tests:** TC-EP-3-01, TC-EP-5-01, -02, TC-EP-6-01, -02, TC-EP-12-01, -02, -03, TC-EP-8-08

**Work:**
- Implement `engine/reviewer.py`: async function that dispatches review prompts
  - Build shuffle mapping (random assignment of anonymised IDs), persist to state
  - Build reviewer prompt: rubric + artefact content only (NO group info)
  - System prompt handling per EP-12
  - Reuse generator's concurrency, state, cost, retry, and pause/resume logic
- Wire CLI `review` command
- Tests: correct review count, shuffle mapping created, reviewer prompt contains no group identifiers, reviewer prompt contains only rubric + content, system prompt sent correctly per provider, resume preserves shuffle mapping

**Context to load:** This guide + execution engine spec (Review Phase)

---

### P3-C02: Extractor (Score Parsing + CSV)

**Spec reference:** Execution Engine: Extract Phase
**Requirements:** EP-4, DO-1, DO-2, DO-5
**Tests:** TC-EP-4-01, -02, TC-DO-1-01, -02, TC-DO-2-01, -02, TC-DO-5-01

**Work:**
- Implement `engine/extractor.py`: parse review files, extract scores, write CSV
  - Score parsing: regex per configured field
  - Handle missing fields (empty cell + warning)
  - Handle unparseable files (all empty + warning)
- Write group mapping CSV from shuffle mapping
- If multiple review configs: separate CSV per config
- Wire CLI `extract` command
- Tests: CSV structure correct, values numeric, missing fields handled, group mapping complete

**Context to load:** This guide + execution engine spec (Extract Phase) + cross-cutting spec (Score Format)

---

### P3-C03: Audit Trail

**Spec reference:** Execution Engine: Audit Trail, ADR-009
**Requirements:** AU-1, AU-2, AU-3, AU-4, AU-5
**Tests:** TC-AU-1-01, -02, -03, TC-AU-2-01, -02, TC-AU-3-01, TC-AU-4-01, -02, TC-AU-5-01

**Work:**
- Implement audit logging: append JSONL events to `audit.jsonl`
- Integrate into generator: log generate_call events with timing, tokens, cost, prompt hash
- Integrate into reviewer: log review_call events with blindness_verified flag
- Log experiment_start (config hash), pause, resume, phase_complete events
- Config hash: SHA-256 of the YAML file content
- Tests: events recorded, append-only survives pause/resume, config hash at start and resume, blindness flag on review calls

**Parallel with:** P3-C04
**Context to load:** This guide + execution engine spec (Audit Trail, ADR-009)

---

### P3-C04: Progress Reporting

**Spec reference:** Execution Engine: Progress Reporting
**Requirements:** EP-14
**Tests:** TC-EP-14-01, -02

**Work:**
- Implement progress display: after each completed item, print `[phase] N/M items | $X.XX spent`
- Integrate into generator and reviewer dispatch loops
- Display on pause/budget/complete events
- Tests: progress format correct during generate, progress format correct during review

**Parallel with:** P3-C03
**Context to load:** This guide + execution engine spec (Progress Reporting)

---

## Phase 4: Integration + Verification

**Deliverable:** The product works end-to-end. All seams are wired. Verification confirms it.

### P4-C01: Integration Wiring + End-to-End Verification

**Spec reference:** All specs
**Requirements:** All
**Tests:** TC-EP-1-01, -02, -03, -04 (phase independence), TC-ED-3-02 (multiple review configs), TC-ED-5-02 (mixed providers), TC-DO-4-01, -02 (self-contained directory)

**Work:**
- Verify all integration seams are closed:
  - CLI commands correctly invoke engine functions
  - State is shared across generate → review (artefact list, shuffle mapping)
  - Cost accumulates across phases
  - Audit log spans entire experiment lifecycle
- End-to-end test: define a small experiment (2 groups × 2 samples, 1 review config × 2 reviewers), run all 3 phases, verify: artefact files, review files, CSV, group mapping, audit log, state file
- Verify self-contained output directory (TC-DO-4-01)
- Verify `--resume` works across phases
- Verify error messages for wrong phase order (review before generate)

**Context to load:** This guide + both specs (for reference)

---

## Phase 5: Streaming + Hardening

**Deliverable:** Streaming support end-to-end, shared dispatch logic extracted, all code review findings resolved. After this phase, the tool uses streaming for all API calls, displays real-time progress, writes audit logs, and has no known security or correctness issues.

**Origin:** Code review round 1 (`code-review/code-review-001.md`) identified 38 findings across 4 expert panels. This phase resolves all of them.

### P5-C01: Streaming + Dispatch Refactor

**Spec reference:** Execution Engine: Generate Phase (streaming), Cross-cutting: Provider Adapter Details (generate_stream), Code Review C4, C6, I8, I10, I12, M1, M6, M7, M10
**Requirements:** EP-2, EP-7, EP-13, CM-1 (streaming budget)
**Tests:** Existing tests must continue passing + new tests for streaming dispatch, streaming budget abort (TC-CM-1-03)

**Work:**
- **Extract shared dispatcher** (code review S3, C4, I10): Create `engine/dispatcher.py` with a generic `dispatch_items()` coroutine that handles TaskGroup + Semaphore construction, pause/stop/budget checks, and per-item error handling. Both `run_generate` and `run_review` call the dispatcher with their phase-specific `process_fn`. This eliminates the duplicated dispatch loop, semaphore construction, and content-retry logic.
- **Wire streaming into dispatcher**: The dispatcher calls `provider.generate_stream()` by default, accumulating chunks into a complete response. Non-streaming fallback via `provider.generate()` retained for providers that don't support streaming.
- **Fix Anthropic streaming** (C6): Replace incorrect `await ... create(stream=True)` with `async with self._client.messages.stream(...) as s:` per SDK docs.
- **Fix OpenAI and Google streaming**: Verify `generate_stream()` works correctly for all three providers.
- **Streaming budget enforcement** (TC-CM-1-03): During streaming, accumulate token count per chunk. After each chunk, check cost against budget. If exceeded, abort the stream and pause.
- **Guard empty content blocks** (I8): Add guard in Anthropic provider (`content_blocks[0].text if content_blocks else ""`). Same for OpenAI (`choices[0].message.content or ""`).
- **Type `fn` parameter in retry** (M1): Annotate `with_retry` and `with_content_retry` as `Callable[[], Awaitable[GenerateResult]]`.
- **Make Protocol runtime_checkable** (M6): Add `@runtime_checkable` to `LLMProvider`.
- **Fix import ordering** (M7): Move `import logging` to stdlib block in generator.
- **Narrow Google provider type** (M10): Change `model: Any | None` to `genai.GenerativeModel | None`.
- **Test coverage for reviewer pause/stop** (I12): With the shared dispatcher, one test suite covers pause/stop for both phases. Add tests for reviewer-specific pause/stop/budget behaviour.

**Context to load:** This guide + execution engine spec (streaming sections) + cross-cutting spec (provider adapter details) + code-review-001.md (findings C4, C6, I8, I10, I12, M1, M6, M7, M10)

---

### P5-C02: Integration Wiring + Hardening

**Spec reference:** Execution Engine: Audit Trail (ADR-009), Progress Reporting (EP-14), Code Review C1-C3, C5, C7, I1-I7, I9, I11, I13-I15, M2-M5, M8-M9, S1-S2, S4-S6
**Requirements:** AU-1, AU-2, AU-3, AU-4, AU-5, EP-14, CM-1
**Tests:** Existing tests must continue passing + new tests for audit integration, progress integration, security guards

**Work — Security (critical):**
- **Path traversal: experiment name** (C1): Sanitise `experiment_name` with `re.sub(r"[^\w\-]", "_", name)` in `writer.py`. Add validation in `_validate_config`.
- **Path traversal: state file injection** (C2): Assert `artefact_path.resolve().parent == artefacts_dir.resolve()` after constructing path in `reviewer.py` and `writer.py`.
- **Budget race condition** (C3): Merge `CostTracker.record()` and `check_budget()` into a single `record_and_check(result)` method. No `await` between them makes it atomic in asyncio.
- **Budget bypass via state** (I7): Validate `total_usd >= 0` and `math.isfinite(total_usd)` in `CostTracker.from_dict`.

**Work — Integration wiring:**
- **Wire audit logger** (I1): Instantiate `AuditLogger(exp_dir / "audit.jsonl")` in the shared dispatcher. Call `log_experiment_start` at phase start, `log_generate_call`/`log_review_call` after each successful API response, `log_error` on failures, `log_pause`/`log_resume` on state changes, `log_phase_complete` at phase end.
- **Wire progress reporter** (I2): Call `format_progress` after each item completion and emit via `click.echo`. Call `format_pause`/`format_budget`/`format_complete` at appropriate phase events.
- **Provider factory** (C5): Extract `_create_providers()` from `cli.py` to `assay/providers/factory.py` with a registration dict.
- **asyncio.Event guard** (C7): Add `get_running_loop()` check in `PauseController.__init__`, or defer Event creation to first use.

**Work — Correctness:**
- **Phase status enum** (I4): Define `PhaseStatus` string enum in `state.py` with all valid statuses. Replace bare string literals in generator, reviewer, and dispatcher.
- **Atomic file writes** (I3): Add `atomic_write_text(path, content)` helper to `writer.py` using temp-rename pattern. Use it for artefacts and reviews.
- **StateError for phase guards** (I15): Replace `RuntimeError` with `StateError` in `reviewer.py` and `extractor.py`. Catch `StateError` in `cli.py`.
- **Platform encoding** (I9): Add `encoding="utf-8"` to all `read_text()`/`write_text()` calls.
- **Windows rename compat** (M4): Replace `os.rename(tmp_path, str(path))` with `Path(tmp_path).replace(path)` in `state.py`.
- **Reviewer number validation** (I11): Use `re.fullmatch(r"(artefact-\d{3})-r(\d+)", stem)` in extractor.
- **Resume directory** (I6): Write `.last-experiment` pointer file from `run_generate`. Read it in `_find_experiment_dir`.

**Work — Polish:**
- **Hardcoded pricing** (I5): Move `PRICING` dict to `assay/data/pricing.yaml`, loaded by `cost.py` at startup.
- **Frozen config dataclasses** (S1): Add `frozen=True` to model dataclasses. Convert mutable fields.
- **open() consistency** (M5): Replace `open(csv_path)` with `csv_path.open()` in extractor.
- **results/ dir timing** (M8): Remove from `create_experiment_dir`; let `run_extract` create it.
- **CLI type annotations** (M2): Add types to `_create_providers` (absorbed into factory).
- **to_dict return types** (M3): Annotate as `dict[str, Any]`.
- **Audit logger buffering** (S2): Keep file handle open, `flush()` after each write.
- **fd leak guard** (S4): Wrap `os.fdopen` in try/except that closes `fd` on failure.

**Work — Test gaps:**
- **Extract precondition tests** (I13): Test `run_extract` with no state file and with incomplete review phase.
- **Atomic write crash test** (I14): Patch `os.rename` to raise, verify original state preserved.
- **Refusal marker test coverage** (M9): Parametrised test over all `_REFUSAL_MARKERS`.
- **Price constants in tests** (S5): Import pricing from source module instead of hardcoding.
- **Token count assertion** (S6): Assert `format_complete` output contains token representation.

**Context to load:** This guide + code-review-001.md (all findings) + cross-cutting spec (ADR-004, ADR-009) + execution engine spec (Audit Trail, Progress Reporting)

---

### P5-C03: Wire Remaining Gaps + State Validation

**Spec reference:** Code Review round 2 (`code-review/code-review-002.md`) — 2 critical + 9 important findings
**Requirements:** C3 (budget atomicity), ADR-005 (provider Protocol), ADR-006 (state machine)
**Tests:** Existing tests updated + 3 new reviewer I12 tests (pause, budget, precondition)

**Work — Critical fixes:**
- **Budget race (R2 finding 1):** Replace separate `record()` + `check_budget()` with `record_and_check()` in dispatcher. Wires the method that P5-C02 created but didn't call.
- **Cost ordering (R2 finding 2):** Reorder cost recording relative to `on_complete` in dispatcher.

**Work — Important fixes:**
- **max_retries wiring (R2 finding 3):** Wire `max_retries` parameter through dispatcher to `with_retry` for exponential backoff. The parameter was accepted but silently discarded.
- **PhaseStatus enforcement (R2 finding 4):** Change `PhaseState.status` type from `str` to `PhaseStatus`. Validate in `from_dict` against the enum; raise `StateError` on invalid values.
- **Protocol fix (R2 finding 5):** Change Protocol `generate_stream` from `async def` to `def` to match async generator semantics.
- **Path containment (R2 finding 6):** Rename `_validate_path` to `validate_path` (public). Replace exact-parent check with `is_relative_to` containment.
- **Per-provider validation (R2 finding 7):** Validate token counts (non-negative int) and cost (non-negative finite float) per provider in `CostTracker.from_dict`.
- **Immutable concurrency (R2 finding 8):** Wrap `concurrency` dict in `MappingProxyType` on `ExperimentConfig`.
- **Module boundary (R2 finding 9):** Update reviewer import from private `_validate_path` to public `validate_path`.
- **Error handling (R2 finding 10):** Add `BudgetExceededError` to dispatcher's except clause.
- **I12 tests (R2 finding 11):** Add 3 reviewer tests: pre-stopped controller, budget pause, generate-not-complete precondition.
- **Encoding fix (R2 finding 12):** Add `encoding="utf-8"` to `config.py:read_text()`.

**Also:** Remove `semaphore` from `ProcessFn` signature and all callers. Remove unused `asyncio` imports.

**Context to load:** This guide + code-review-002.md (findings 1–12)

---

### P5-C04: Round 3 Important Fixes

**Spec reference:** Code Review round 3 (`code-review/code-review-003.md`) — 8 important findings (0 critical)
**Requirements:** ADR-005 (Protocol), security (input validation), error handling
**Tests:** Existing tests continue passing

**Work:**
- **Cost snapshot ordering (R3 finding 1):** Move `record_and_check` before `on_complete` so state snapshot includes current item's cost.
- **Protocol revert (R3 finding 2):** Revert Protocol `generate_stream` to `async def` (P5-C03 fix went wrong direction — `def` doesn't match `async def` implementations).
- **CancelledError handling (R3 finding 3):** Set `info.stopped = True` on `except* CancelledError` instead of silently passing.
- **rc.name path injection (R3 finding 4):** Apply `sanitise_name()` to review config name before `mkdir`. Anchor `validate_path` to `reviews_dir` (safe root) instead of the subdirectory.
- **Pointer path traversal (R3 finding 5):** Reject `.last-experiment` pointer content containing path separators.
- **Config numeric validation (R3 finding 6, blind-review catch):** Add type and bounds validation for `budget_limit` (positive number), `max_retries` (non-negative int), `concurrency` values (int >= 1).
- **Anthropic retry policy (R3 finding 7, blind-review catch):** Set `retryable` based on HTTP status code — only 429 and 5xx are retryable; 4xx errors are not.
- **State element validation (R3 finding 8, blind-review catch):** Validate `completed` list elements are strings, `failed` dict keys/values are strings, `total` is non-negative int.

**Context to load:** This guide + code-review-003.md (findings 1–8)

---

## Parallel Work Identification

These chunks can run as parallel subagents (they share no mutable state):

| Pair | Why Safe |
|------|----------|
| P1-C03 + P1-C04 | OpenAI/Google adapters and CLI scaffold are independent |
| P2-C04 + P2-C05 | Cost tracking and retry logic operate on different concerns |
| P3-C03 + P3-C04 | Audit trail and progress reporting are independent observers |

---

## Claude-Specific Chunking

**Context loading per chunk:** Each chunk lists which specs to load. The pattern is:
1. This implementation guide (always)
2. Cross-cutting spec (for conventions, types, project structure)
3. The relevant section of the execution engine spec (for the chunk's domain)

**Chunk size:** Each chunk should be implementable within a single Claude session. If a chunk grows beyond ~500 lines of implementation code, split it. The current decomposition keeps all chunks under this threshold.

**Test co-location:** Every chunk includes its tests. The tests file is created or extended in the same chunk as the implementation. Never defer tests to a later chunk.

---

## Changelog

| Date | Change | Chunks Affected |
|------|--------|----------------|
| 2026-04-03 | Added Phase 5 (P5-C01, P5-C02) to address code review round 1 findings (38 issues) and add streaming support. Updated dependency matrix, diagram, and critical path. | P5-C01, P5-C02 |
| 2026-04-03 | Added P5-C03 (code review round 2: 2 critical + 9 important fixes) and P5-C04 (code review round 3: 8 important fixes including 3 blind-review catches). Updated dependency matrix, diagram, and critical path. | P5-C03, P5-C04 |
