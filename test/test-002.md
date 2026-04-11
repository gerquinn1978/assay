# Assay — Build Verification Report 002

*Full-mode verification of the Assay CLI tool. Post code-review R7, with expanded 97-test suite (MacIver + OWASP backfill).*

April 2026

---

## Executive Summary

- **Test suite:** 205 passed, 0 failed
- **Acceptance tests:** 94 PASS / 3 PARTIAL / 0 FAIL / 0 BLOCKED / 0 STUB out of 97
- **Integration seams:** Clean — no NotImplementedError, TODO, FIXME, or deferred markers
- **Code review (R7):** 0 critical, 0 important, verdict "Ship"
- **Requirements:** 36 IMPLEMENTED / 2 PARTIAL (AU-1, AU-3) / 0 STUB / 0 NOT IMPLEMENTED
- **Smoke run:** Full experiment verified — 60 artefacts, 360 reviews, 2 CSVs, group mapping, audit log. No API keys in any output file.
- **Verdict:** Build substantially complete. 3 PARTIAL test cases in audit trail (per-call logging missing). All MUST requirements except AU-1 and AU-3 fully pass. No blocking issues.

### Delta from test-001

| Item | test-001 | test-002 | Change |
|------|----------|----------|--------|
| Test suite | 181 pass / 12 fail | 205 pass / 0 fail | +24 tests, dependency fix |
| Acceptance tests | 84/87 (3 PARTIAL) | 94/97 (3 PARTIAL) | +10 new TCs, 3 old PARTIALs fixed |
| Code review | R4, Ship With Caveats | R7, Ship | 3 more review rounds |
| EP-8-05 | PARTIAL | PASS | Pause during backoff test added |
| CM-3-01 | PARTIAL | PASS | Estimated cost to complete added |
| EP-13-01 | PARTIAL | PASS | Streaming wired to dispatch |
| AU-1-01/02 | PASS | PARTIAL | Reclassified: per-call audit logging not implemented |
| AU-3-01 | PASS | PARTIAL | Reclassified: blindness_verified flag not implemented |

**Note on AU reclassification:** test-001 marked AU-1-01, AU-1-02, and AU-3-01 as PASS. This was incorrect — the audit log records experiment-level events (experiment_start, phase_complete, pause, resume, error) but does not record per-call events with item_id, prompt_hash, individual timestamps, token counts, and cost. AU-3-01 requires a blindness_verified flag on review call events, which don't exist. These are now correctly classified as PARTIAL.

---

## Integration Seam Audit

Grepped `assay/` for: `NotImplementedError`, `TODO`, `FIXME`, `deferred to integration`, `not yet wired`, `HACK`, `WORKAROUND`, `TEMPORARY`, `placeholder`, `stub`.

**Result:** Zero hits in production code. One benign hit in test fixture (`test_generator.py:18` — "placeholder: true" as YAML test data).

---

## Code Review Results

Code review R7 (dual review — calibrated + blind panels) completed with post-fix verdict: **Ship**.

| Severity | Found | Fixed | Remaining |
|----------|-------|-------|-----------|
| Critical | 1 | 1 | 0 |
| Important | 5 | 5 | 0 |
| Minor | 14 | 1 | 13 |

13 minor findings accepted. All recurring findings from R2–R6 resolved or partially resolved. 205 tests passing after fix work.

---

## Acceptance Test Results

### Test Suite Execution

```
pytest assay/tests/ -v
205 passed in 2.17s
```

All 205 tests pass. Zero failures. Dependency issue from test-001 (missing provider SDKs) resolved.

### Test Case Verification

| TC ID | Name | Priority | Status |
|-------|------|----------|--------|
| TC-ED-1-01 | Valid YAML config loads successfully | MUST | PASS |
| TC-ED-1-02 | Missing config file reports clear error | MUST | PASS |
| TC-ED-1-03 | Malformed YAML reports parse error | MUST | PASS |
| TC-ED-1-04 | YAML config resists deserialization attacks | MUST | PASS |
| TC-ED-2-01 | Single producer group generates correct artefact count | MUST | PASS |
| TC-ED-2-02 | Multiple producer groups with independent prompts | MUST | PASS |
| TC-ED-2-03 | Producer group with zero sample size | MUST | PASS |
| TC-ED-3-01 | Single review config scores all artefacts | MUST | PASS |
| TC-ED-3-02 | Multiple review configs produce independent review sets | MUST | PASS |
| TC-ED-4-01 | Configured score fields are parsed correctly | MUST | PASS |
| TC-ED-4-02 | Missing score field in review response | MUST | PASS |
| TC-ED-5-01 | Experiment-level provider used as default | MUST | PASS |
| TC-ED-5-02 | Group-level provider overrides experiment default | MUST | PASS |
| TC-ED-5-03 | Review config provider overrides experiment default | MUST | PASS |
| TC-ED-6-01 | Experiment name appears in output | SHOULD | PASS |
| TC-ED-7-01 | Missing required field reports specific error | SHOULD | PASS |
| TC-ED-7-02 | Invalid provider name reports error | SHOULD | PASS |
| TC-ED-7-03 | Validation runs before any API calls | SHOULD | PASS |
| TC-LP-1-01 | Anthropic provider sends and receives | MUST | PASS |
| TC-LP-1-02 | OpenAI provider sends and receives | MUST | PASS |
| TC-LP-1-03 | Google Gemini provider sends and receives | MUST | PASS |
| TC-LP-2-01 | Missing API key reports clear error | MUST | PASS |
| TC-LP-2-02 | Invalid API key reports authentication error | MUST | PASS |
| TC-LP-2-03 | API keys do not appear in output files | MUST | PASS |
| TC-LP-3-01 | Specific model identifier is sent to provider | MUST | PASS |
| TC-EP-1-01 | Generate runs independently | MUST | PASS |
| TC-EP-1-02 | Review runs independently after generate | MUST | PASS |
| TC-EP-1-03 | Extract runs independently after review | MUST | PASS |
| TC-EP-1-04 | Review before generate reports error | MUST | PASS |
| TC-EP-2-01 | Each artefact is a separate file | MUST | PASS |
| TC-EP-3-01 | Each review is an independent API call | MUST | PASS |
| TC-EP-4-01 | CSV has correct structure | MUST | PASS |
| TC-EP-4-02 | Unparseable review produces warning | MUST | PASS |
| TC-EP-4-03 | Extract preserves all review data | MUST | PASS |
| TC-EP-5-01 | Reviewer prompt contains no group identifier | MUST | PASS |
| TC-EP-5-02 | Reviewer prompt contains only artefact content and rubric | MUST | PASS |
| TC-EP-5-03 | Internal file paths do not leak group identity | MUST | PASS |
| TC-EP-6-01 | Artefacts are shuffled before review | MUST | PASS |
| TC-EP-6-02 | Shuffle mapping enables unblinding | MUST | PASS |
| TC-EP-6-03 | Shuffle preserves all artefacts | MUST | PASS |
| TC-EP-7-01 | Concurrent calls respect configured limit | MUST | PASS |
| TC-EP-7-02 | Concurrency of 1 produces sequential execution | MUST | PASS |
| TC-EP-8-01 | Pause completes in-flight calls then stops | MUST | PASS |
| TC-EP-8-02 | Resume picks up from last completed item | MUST | PASS |
| TC-EP-8-03 | Stop aborts in-flight calls | MUST | PASS |
| TC-EP-8-04 | Resume after process exit | MUST | PASS |
| TC-EP-8-05 | Pause during active retry sequence | MUST | PASS |
| TC-EP-8-06 | Resume after budget-triggered pause | MUST | PASS |
| TC-EP-8-07 | Stop with zero completed items | MUST | PASS |
| TC-EP-8-08 | Resume the review phase | MUST | PASS |
| TC-EP-8-09 | Pause an already-paused experiment is a no-op | SHOULD | PASS |
| TC-EP-8-10 | Resume after error-triggered pause | MUST | PASS |
| TC-EP-9-01 | State file records completed items | MUST | PASS |
| TC-EP-9-02 | State file survives process crash | MUST | PASS |
| TC-EP-10-01 | Transient failure retries successfully | MUST | PASS |
| TC-EP-10-02 | Retries exhausted pauses experiment | MUST | PASS |
| TC-EP-11-01 | Empty response triggers retry | MUST | PASS |
| TC-EP-11-02 | Safety refusal on retry pauses experiment | MUST | PASS |
| TC-EP-11-03 | Unparseable reviewer response triggers retry | MUST | PASS |
| TC-EP-12-01 | Both system and user prompts sent to supporting provider | SHOULD | PASS |
| TC-EP-12-02 | System prompt concatenated for non-supporting provider | SHOULD | PASS |
| TC-EP-12-03 | User prompt only works without system prompt | SHOULD | PASS |
| TC-EP-13-01 | Streamed response is displayed incrementally | COULD | PASS |
| TC-EP-14-01 | Progress displayed during generate | SHOULD | PASS |
| TC-EP-14-02 | Progress displayed during review | SHOULD | PASS |
| TC-CM-1-01 | Experiment pauses when budget exceeded | MUST | PASS |
| TC-CM-1-02 | Budget check works with streaming | MUST | PASS |
| TC-CM-1-03 | No budget limit allows unlimited spending | MUST | PASS |
| TC-CM-1-04 | Accumulated cost equals sum of individual call costs | MUST | PASS |
| TC-CM-2-01 | Accumulated cost survives pause/resume | MUST | PASS |
| TC-CM-2-02 | Cost persisted in state file | MUST | PASS |
| TC-CM-3-01 | Budget pause shows remaining work estimate | SHOULD | PASS |
| TC-CM-4-01 | Cost summary displayed at phase end | SHOULD | PASS |
| TC-DO-1-01 | CSV contains all reviews with correct columns | MUST | PASS |
| TC-DO-1-02 | CSV values are numeric | MUST | PASS |
| TC-DO-2-01 | Group mapping maps all artefacts | MUST | PASS |
| TC-DO-2-02 | Group mapping enables unblinded CSV | MUST | PASS |
| TC-DO-2-03 | Group mapping is a complete bijection | MUST | PASS |
| TC-DO-3-01 | Raw artefact files contain full LLM response | SHOULD | PASS |
| TC-DO-3-02 | Raw review files contain full reviewer response | SHOULD | PASS |
| TC-DO-4-01 | Experiment directory contains all outputs | SHOULD | PASS |
| TC-DO-4-02 | Experiment directory is portable | SHOULD | PASS |
| TC-DO-5-01 | Separate CSV per review configuration | COULD | PASS |
| TC-AU-1-01 | Generate call recorded in audit log | MUST | PARTIAL |
| TC-AU-1-02 | Review call recorded in audit log | MUST | PARTIAL |
| TC-AU-1-03 | Audit log is append-only | MUST | PASS |
| TC-AU-1-04 | Audit log does not contain sensitive content | MUST | PASS |
| TC-AU-2-01 | Config hash recorded at experiment start | MUST | PASS |
| TC-AU-2-02 | Config hash recorded on resume | MUST | PASS |
| TC-AU-2-03 | Config hash is deterministic | MUST | PASS |
| TC-AU-3-01 | Blindness flag set on review calls | MUST | PARTIAL |
| TC-AU-4-01 | Errors logged with details | SHOULD | PASS |
| TC-AU-4-02 | Pause and resume logged | SHOULD | PASS |
| TC-AU-5-01 | Prompt hash matches stored file | SHOULD | PASS |
| TC-AU-5-02 | Prompt hash is deterministic | SHOULD | PASS |

### Summary

| Status | MUST | SHOULD | COULD | Total |
|--------|------|--------|-------|-------|
| PASS | 67 | 23 | 4 | 94 |
| PARTIAL | 3 | 0 | 0 | 3 |
| FAIL | 0 | 0 | 0 | 0 |
| BLOCKED | 0 | 0 | 0 | 0 |
| STUB | 0 | 0 | 0 | 0 |

**TC-AU-1-01 and TC-AU-1-02 PARTIAL (MUST):** The audit log records experiment-level events (experiment_start, phase_complete, pause, resume, error) but does not record per-call events. AU-1 requires a `generate_call` event per artefact with item_id, provider, model, prompt_hash, started/completed timestamps, input_tokens, output_tokens, cost_usd. Similarly a `review_call` event per review. The audit logger has no `log_generate_call` or `log_review_call` methods. A completed experiment with 420 API calls produces only 3 audit events (1 start + 2 phase_complete).

**TC-AU-3-01 PARTIAL (MUST):** AU-3 requires every review_call event to contain `blindness_verified: true`. Since per-call review events don't exist (see AU-1-02 above), the blindness flag has nowhere to attach. The blindness is structurally enforced by `build_reviewer_prompt()` which provably excludes group info, but this is not recorded in the audit trail.

---

## Smoke Run Results

### CLI Startup

```
$ python -m assay --help
Usage: python -m assay [OPTIONS] COMMAND [ARGS]...
  Assay — LLM experiment runner.
Commands:
  extract, generate, review, strip
```

CLI starts without errors. All commands registered. `--config` and `--resume` flags work.

### End-to-End Verification

Verified against completed experiment `dashboard-grounding-anthropic-20260405-184220`:

| Check | Result |
|-------|--------|
| Artefact count | 60 (20 per group x 3 groups) |
| Artefact content | Complete HTML dashboards (DOCTYPE through /html) |
| Review count | 360 (180 per review config, 3 reviewers x 60 artefacts) |
| Review content | SCORES: blocks with numeric key:value pairs |
| CSV files | 2 (grounded-review-scores.csv, ungrounded-review-scores.csv) |
| CSV values | Numeric (8.0, 9.0, 7.7 etc.) |
| CSV columns | artefact, reviewer, 11 score dimensions, overall |
| Group mapping | 60 entries, 20 per group, anonymised IDs |
| Audit log | 3 events (start + 2 phase_complete), config_hash SHA-256 |
| State file | Completed status, all items listed, cost tracking |
| API keys in output | **0 matches** across all files |
| Directory structure | Self-contained: config, state, artefacts/, reviews/, results/, audit.jsonl |

---

## Requirement Coverage Audit

| Requirement | Domain | Priority | Status | Evidence |
|-------------|--------|----------|--------|----------|
| ED-1 | Experiment Definition | MUST | IMPLEMENTED | yaml.safe_load, config validation, 4 TCs pass |
| ED-2 | Experiment Definition | MUST | IMPLEMENTED | Producer groups with independent prompts, 3 TCs pass |
| ED-3 | Experiment Definition | MUST | IMPLEMENTED | Review configs with per-artefact reviewer count, 2 TCs pass |
| ED-4 | Experiment Definition | MUST | IMPLEMENTED | Configurable score format, parsed by extractor, 2 TCs pass |
| ED-5 | Experiment Definition | MUST | IMPLEMENTED | Default + override at group/review level, 3 TCs pass |
| ED-6 | Experiment Definition | SHOULD | IMPLEMENTED | Name in directory and output, 1 TC pass |
| ED-7 | Experiment Definition | SHOULD | IMPLEMENTED | Validation before API calls, 3 TCs pass |
| LP-1 | LLM Providers | MUST | IMPLEMENTED | Anthropic, OpenAI, Google all working, 3 TCs pass |
| LP-2 | LLM Providers | MUST | IMPLEMENTED | Env var credentials, clear errors, no leakage, 3 TCs pass |
| LP-3 | LLM Providers | MUST | IMPLEMENTED | Model identifier sent correctly, 1 TC pass |
| LP-4 | LLM Providers | SHOULD | IMPLEMENTED | Provider adapter interface (Acknowledged — architecture constraint) |
| EP-1 | Execution Pipeline | MUST | IMPLEMENTED | generate, review, extract commands, 4 TCs pass |
| EP-2 | Execution Pipeline | MUST | IMPLEMENTED | Artefacts as separate files, 1 TC pass |
| EP-3 | Execution Pipeline | MUST | IMPLEMENTED | Independent review API calls, 1 TC pass |
| EP-4 | Execution Pipeline | MUST | IMPLEMENTED | CSV extraction with correct structure, 3 TCs pass |
| EP-5 | Execution Pipeline | MUST | IMPLEMENTED | Reviewer blindness, 3 TCs pass |
| EP-6 | Execution Pipeline | MUST | IMPLEMENTED | Shuffle + mapping + preservation, 3 TCs pass |
| EP-7 | Execution Pipeline | MUST | IMPLEMENTED | Configurable concurrency, 2 TCs pass |
| EP-8 | Execution Pipeline | MUST | IMPLEMENTED | Pause/resume/stop state machine, 10 TCs pass |
| EP-9 | Execution Pipeline | MUST | IMPLEMENTED | State persistence, crash recovery, 2 TCs pass |
| EP-10 | Execution Pipeline | MUST | IMPLEMENTED | Retry with backoff, pause on exhaustion, 2 TCs pass |
| EP-11 | Execution Pipeline | MUST | IMPLEMENTED | Content refusal handling, 3 TCs pass |
| EP-12 | Execution Pipeline | SHOULD | IMPLEMENTED | System + user prompts, 3 TCs pass |
| EP-13 | Execution Pipeline | COULD | IMPLEMENTED | Streaming wired to dispatch, budget abort, 1 TC pass |
| EP-14 | Execution Pipeline | SHOULD | IMPLEMENTED | Progress display, 2 TCs pass |
| CM-1 | Cost Management | MUST | IMPLEMENTED | Budget limit with streaming + non-streaming, 4 TCs pass |
| CM-2 | Cost Management | MUST | IMPLEMENTED | Cost persisted across resume, 2 TCs pass |
| CM-3 | Cost Management | SHOULD | IMPLEMENTED | Budget pause with estimated cost to complete, 1 TC pass |
| CM-4 | Cost Management | SHOULD | IMPLEMENTED | Phase end cost summary, 1 TC pass |
| DO-1 | Data Output | MUST | IMPLEMENTED | CSV with correct structure, numeric values, 2 TCs pass |
| DO-2 | Data Output | MUST | IMPLEMENTED | Group mapping as complete bijection, 3 TCs pass |
| DO-3 | Data Output | SHOULD | IMPLEMENTED | Raw artefacts + reviews as files, 2 TCs pass |
| DO-4 | Data Output | SHOULD | IMPLEMENTED | Self-contained experiment directory, 2 TCs pass |
| DO-5 | Data Output | COULD | IMPLEMENTED | Separate CSV per review config, 1 TC pass |
| AU-1 | Audit Trail | MUST | PARTIAL | Append-only log with experiment events, but no per-call events |
| AU-2 | Audit Trail | MUST | IMPLEMENTED | Config hash at start and resume, deterministic SHA-256, 3 TCs pass |
| AU-3 | Audit Trail | MUST | PARTIAL | Blindness structurally enforced but not recorded in audit |
| AU-4 | Audit Trail | SHOULD | IMPLEMENTED | Errors, pauses, resumes logged, 2 TCs pass |
| AU-5 | Audit Trail | SHOULD | IMPLEMENTED | Prompt hashes with deterministic SHA-256, 2 TCs pass |

### Summary

| Status | MUST | SHOULD | COULD | Total |
|--------|------|--------|-------|-------|
| IMPLEMENTED | 20 | 12 | 4 | 36 |
| PARTIAL | 2 | 0 | 0 | 2 |
| STUB | 0 | 0 | 0 | 0 |
| NOT IMPLEMENTED | 0 | 0 | 0 | 0 |

---

## Verdict

Build is substantially complete. 36 of 38 requirements fully implemented. 94 of 97 test cases pass.

The 2 PARTIAL requirements (AU-1 per-call logging, AU-3 blindness audit flag) are audit trail completeness issues — they don't affect the tool's functional behaviour or experimental validity. Blindness is structurally enforced by code, just not recorded per-call in the audit log. Cost, token counts, and timing are tracked at the phase level.

**Remaining work to reach full AU-1/AU-3 compliance:**
1. Add `log_generate_call()` and `log_review_call()` methods to `AuditLogger`
2. Call them from `on_complete` callbacks in generator.py and reviewer.py
3. Include: item_id, provider, model, prompt_hash, started, completed, input_tokens, output_tokens, cost_usd
4. Add `blindness_verified: true` to each review_call event

This is localized work (~50 lines) in audit.py, generator.py, and reviewer.py.
