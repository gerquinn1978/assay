# Code Review Calibration — Assay

## Score History

| Round | Date | Type | Architecture | Python/Async | Testing | Security | Overall |
|-------|------|------|-------------|-------------|---------|----------|---------|
| 1 | 2026-04-03 | code | 5/12 | 6/15 | 8/14 | 5/12 | 38 findings |
| 2 | 2026-04-03 | code | 4/8 | 4/8 | 2/6 | 6/12 | 27 findings (2C, 9I, 11M, 5S) |
| 3 | 2026-04-03 | code (dual) | 1/6 | 3/7 | 0/6 | 4/13 | 32 findings (0C, 8I, 14M, 10S) |
| 4 | 2026-04-03 | code (dual) | 0/5 | 2/4 | 0/4 | 0/6 | 19 findings (0C, 2I, 10M, 7S) |
| 5 | 2026-04-04 | code (dual) | 0/6 | 3/8 | 2/8 | 3/8 | 30 findings (0C, 8I, 19M, 3S) |
| 6 | 2026-04-04 | code (dual) | 1/5 | 1/4 | 1/5 | 2/5 | 19 findings (0C, 5I, 12M, 2S) |
| 7 | 2026-04-04 | code (dual) | 3/7 | 1/4 | 4/4 | 4/6 | 20 findings (1C, 5I, 14M, 0S) |

## Dual Review Metadata

### Round 3
| Source | Findings |
|--------|----------|
| Calibrated only | 4 |
| Blind only | 15 |
| Confirmed by both | 8 |
| Rediscovered | 3 |
| Noise | 2 |

### Round 4
| Source | Findings |
|--------|----------|
| Calibrated only | 3 |
| Blind only | 8 |
| Confirmed by both | 7 |
| Carried from prior blind | 2 |
| Noise | 2 |

R4 blind panels caught fewer novel issues than R3 (8 vs 15), indicating the calibrated panels are improving. Blind catches are shifting from security/correctness to design quality (process_fn contract, click.echo layering, PauseController state).

### Round 5
| Source | Findings |
|--------|----------|
| Calibrated only | 3 |
| Blind only | 14 |
| Confirmed by both | 10 |
| Rediscovered (prior rounds) | 3 |
| Noise | 0 |

R5 blind panels caught more novel issues than R4 (14 vs 8), attributable to the broader scope (28 files, full diff vs single build phase). Dominant blind-only themes: missing timeouts (Nygard), mutable value objects (Ramalho), untested streaming paths (Metz/Beizer), except* CancelledError gap (Ramalho).

### Round 6
| Source | Findings |
|--------|----------|
| Calibrated only | 4 |
| Blind only | 6 |
| Confirmed by both | 7 |
| Rediscovered (prior rounds) | 2 |
| Noise | 0 |

R6 blind panels caught fewer novel findings (6 vs 14 in R5). Calibrated panels caught 2 regressions introduced by R5 fix work (int truncation, counter consistency). Finding volume down 37% from R5 (19 vs 30). No criticals for 4 consecutive rounds.

### Round 7
| Source | Findings |
|--------|----------|
| Calibrated only | 4 |
| Blind only | 13 |
| Confirmed by both | 4 |
| Rediscovered | 1 |
| Noise | 5 |

R7 blind panels caught significantly more novel findings than R6 (13 vs 6). The critical bug (C1: `await` on async generator) was found ONLY by the blind Python/Async panel — the strongest validation of dual review to date. Blind catches concentrated on newly-added code paths (streaming, extractor) that calibrated panels systematically overlooked due to anchoring on prior-round patterns.

## Dimension Benchmarks

### Architecture & Design
- **Baseline (R1):** 12 findings (3C, 5I, 3M, 1S)
- **Current (R7):** 7 findings (0C, 3I, 4M, 0S)
- **Trend:** Finding count up vs R6 (7 vs 5) due to blind panel catching 3 new findings in extractor and dispatcher. Provider set duplication RESOLVED. Token summation RESOLVED. AuditLogger lifecycle still partially open (context manager added but not used by callers). New: extractor group-name string split (I4), write-then-state gap (I5), streaming budget race (M8).
- **Key weakness:** Extractor's implicit coupling to artefact ID naming format (I4). Post-dispatch status block duplicated.
- **Key strength:** Provider set now single source. Token summation unified. Dispatcher pattern clean.

### Python & Async
- **Baseline (R1):** 15 findings (4C, 5I, 4M, 2S)
- **Current (R7):** 4 findings (1C, 1I, 2M, 0S)
- **Trend:** except* gap RESOLVED. Mutable value objects RESOLVED (frozen=True). New critical: `await` on async generator in streaming path (C1). New: OpenAI APIStatusError unconditionally retryable (I1), no jitter in backoff (M3).
- **Key weakness:** Streaming code path is entirely untested and contains a crash bug. OpenAI provider defensive handling lags.
- **Key strength:** except* handling now correct. GenerateResult/StreamChunk frozen. Type annotations consistent.

### Testing
- **Baseline (R1):** 14 findings (0C, 4I, 6M, 4S)
- **Current (R7):** 4 findings (0C, 0I, 4M, 0S)
- **Trend:** Multi-provider dispatch test ADDED. DispatchInfo flags VERIFIED. OpenAI streaming still uncovered (T3). New blind-panel findings: backoff test asserts internals (T1), AuditLogger never closed in tests (T2), classify_error "unparseable" untested (T4).
- **Key weakness:** OpenAI streaming path remains untested. Test quality issues (T1 testing internals rather than behaviour).
- **Key strength:** Multi-provider dispatch now covered. Security boundaries solid. DispatchInfo complete.

### Security & Error Handling
- **Baseline (R1):** 12 findings (3C, 6I, 3M, 0S)
- **Current (R7):** 6 findings (0C, 2I, 4M, 0S)
- **Trend:** API timeout RESOLVED. StateError RESOLVED. on_complete I/O RESOLVED. .env logging RESOLVED. New: OpenAI response.usage/choices null guard (I2), write-then-state gap (I5), int(delay) truncation (M2), mid-stream token loss (M9), config file size unbounded (M10), generate missing StateError handler (M6).
- **Key weakness:** OpenAI provider defensive handling lags Anthropic/Google. Streaming mode has multiple resilience gaps.
- **Key strength:** All R5–R6 security findings confirmed fixed. Anthropic retryable by status code solid. PhaseStatus validation, config numeric validation, pointer security all strong.

## Anchor Examples

### Architecture — Weak
- `extractor.py:103` — group name parsed by string split on artefact ID; breaks on hyphenated group names (R7 new, I4)
- `dispatcher.py:127` — write-then-state-save gap; artefact written but not recorded as completed on disk-full, causing silent overwrite on resume (R7 new, I5)

### Architecture — Strong
- `providers/factory.py:55` — `VALID_PROVIDERS = frozenset(_REGISTRY.keys())` — single source of truth for provider set (R7, resolved recurring from R2)
- `cost.py:120-132` — `total_input_tokens`, `total_output_tokens`, `total_tokens` properties — unified token summation (R7, resolved recurring from R2)

### Security — Weak
- `openai.py:39` — `response.choices[0]` and `response.usage` accessed without null guard; IndexError/AttributeError on content filter or cached responses (R7 new, I2)
- `openai.py:33` — all `APIStatusError` treated as retryable; HTTP 400/401/404 retried needlessly (R7 new, I1)

### Security — Strong
- `state.py:50-68` — PhaseStatus enum validation + completed/failed element type validation + total bounds check
- `config.py:122-145` — numeric field type/bounds validation (budget_limit, max_retries, timeout, max_backoff, concurrency)
- `anthropic.py:33-35` — retryable based on HTTP status code (429/5xx only)
- All providers: timeout parameter wired through factory → SDK client constructor

## Recurring Findings

- ~~**Provider set in two places**~~ — R2→R3→R4→R5→R6 (Minor). **Resolved R7:** `VALID_PROVIDERS = frozenset(_REGISTRY.keys())` at factory.py:55; config.py imports from factory. Promoted to build check BC-001.
- ~~**Token summation duplicated**~~ — R2→R3→R4→R5→R6 (Minor). **Resolved R7:** unified via CostTracker properties at cost.py:120-132. Promoted to build check BC-002.
- **AuditLogger lifecycle** — R2→R3→R4→R5→R6→R7 (Minor). `__enter__`/`__exit__` added R6, but callers still use bare instantiation + explicit `close()`. 6 consecutive rounds. Promoted to build check BC-003.
- ~~**DispatchInfo flags unasserted**~~ — R2→R3→R4 (Minor). **Resolved R5:** assertions added to test_dispatcher.py.
- ~~**Test names missing underscore**~~ — R3→R4 (Minor). **Resolved R5:** validate_path renamed from _validate_path.
- **OpenAI defensive handling lags** — R7 (new). OpenAI provider missing status-code-aware retryability and null guards. First round flagged; monitoring for recurrence.

## Resolved Findings

### Round 1 → Fixed
- C1 (path traversal experiment name), C3 (budget race), C4 (content-retry duplication)
- C5 (factory in CLI), C6 (generate_stream misuse), C7 (asyncio.Event outside loop)
- I1-I15 (various integration, correctness, and type safety issues)

### Round 2 → Fixed in R3
- Finding 3 (max_retries), Finding 4 (PhaseStatus str), Finding 6 (validate_path exact-parent)
- Finding 7 (per-provider validation), Finding 8 (mutable dict), Finding 9 (private import)
- Finding 10 (BudgetExceededError uncaught), Finding 11 (I12 tests), Finding 12 (encoding)

### Round 3 → Fixed in R4
- R3-1 (cost snapshot ordering), R3-3 (CancelledError suppression)
- R3-4 (rc.name injection), R3-5 (pointer traversal), R3-6 (config validation)
- R3-7 (Anthropic retryable), R3-8 (state element types)

### Round 4 → Fixed in R5
- DispatchInfo pause/stop flags now asserted in test_dispatcher.py
- Test naming (testvalidate_path_*) fixed — function renamed to validate_path
- Google provider error handling: typed exceptions (ClientError, ServerError, APIError, httpx.HTTPError)
- Provider test fixtures updated for current SDK interfaces (Anthropic mock type, Google genai.Client)
- AuditLogger explicit close() added in generator and reviewer
- Pricing warning for unknown models added to calculate_cost

### Round 5–6 → Fixed in R7
- API timeout: all three providers now accept timeout parameter, wired through factory
- CostTracker.from_dict: raises StateError (not ValueError)
- on_complete I/O exceptions: wrapped in except OSError in dispatcher
- .env key echo: logs key names only, not values
- Provider set duplication: VALID_PROVIDERS derived from _REGISTRY.keys()
- Token summation duplication: unified via CostTracker properties
- except* CancelledError gap: bare except asyncio.CancelledError added with re-raise
- Mutable value objects: GenerateResult and StreamChunk now frozen=True
- Multi-provider dispatch test: added test_dispatch_multi_provider

### Round 7 → Fixed in R7
- C1: `await` on async generator in streaming path — removed `await`
- I1: OpenAI APIStatusError unconditionally retryable — added status-code-aware retryability
- I2: OpenAI response.choices/usage unguarded — added null guards
- I3: Review pause branch silent — added format_pause, then superseded by resolve_phase_status extraction
- I4: Extractor group name via string split — added artefact_groups field to ExperimentState
- I5: Write-then-state-save gap — _filter_work_items checks file existence on resume
- M7: Status resolution duplicated — extracted resolve_phase_status() into dispatcher.py, 5 new tests
