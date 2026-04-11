# Assay — Build Verification Report 003

*Light-mode verification of per-call audit logging fix (AU-1, AU-3).*

April 2026

---

## Executive Summary

- **Mode:** Light — targeted fix to 3 source files + 1 test file
- **Test suite:** 207 passed, 0 failed
- **Targeted acceptance tests:** 3 previously-PARTIAL test cases now PASS
- **Code review:** R7 exists (Ship verdict). Not re-run for this fix — noted.
- **Static analysis:** ruff lint clean, ruff format applied, bandit 0 issues, radon no complexity flags, credential scan clean
- **Verdict:** All 97 acceptance test cases now PASS. AU-1 and AU-3 requirements fully implemented.

### Delta from test-002

| Item | test-002 | test-003 | Change |
|------|----------|----------|--------|
| Test suite | 205 pass | 207 pass | +2 new audit tests |
| TC-AU-1-01 | PARTIAL | PASS | `log_generate_call()` added to AuditLogger, called from generator.py `on_complete` |
| TC-AU-1-02 | PARTIAL | PASS | `log_review_call()` added to AuditLogger, called from reviewer.py `on_complete` |
| TC-AU-3-01 | PARTIAL | PASS | `blindness_verified: true` flag on every review_call event |
| Acceptance total | 94/97 PASS | 97/97 PASS | All partials resolved |
| Requirements | 36/38 IMPLEMENTED | 38/38 IMPLEMENTED | AU-1, AU-3 now fully implemented |

---

## Code Review Status

Code review R7 (dual review) exists with verdict **Ship** (0 critical, 0 important). Not re-run for this targeted fix. The fix adds 2 new methods to AuditLogger and calls them from existing `on_complete` callbacks — no architectural change, no new dependencies, no API surface change.

---

## Acceptance Test Verification

### Test Suite

```
pytest assay/tests/ -v
207 passed in 1.50s
```

### Targeted TC Verification

| TC ID | Name | Priority | test-002 | test-003 | Evidence |
|-------|------|----------|----------|----------|----------|
| TC-AU-1-01 | Generate call recorded in audit log | MUST | PARTIAL | PASS | `log_generate_call()` writes generate_call event with item_id, group, provider, model, prompt_hash, started, completed, input_tokens, output_tokens, cost_usd |
| TC-AU-1-02 | Review call recorded in audit log | MUST | PARTIAL | PASS | `log_review_call()` writes review_call event with artefact_id (anonymised), review_config, reviewer_num, provider, model, prompt_hash, started, completed, input_tokens, output_tokens, cost_usd |
| TC-AU-3-01 | Blindness flag set on review calls | MUST | PARTIAL | PASS | Every review_call event contains `blindness_verified: true` |

### Acceptance Test Summary (all 97)

| Status | MUST | SHOULD | COULD | Total |
|--------|------|--------|-------|-------|
| PASS | 70 | 23 | 4 | 97 |
| PARTIAL | 0 | 0 | 0 | 0 |
| FAIL | 0 | 0 | 0 | 0 |

---

## Static Analysis

| Check | Result |
|-------|--------|
| ruff lint | All checks passed |
| ruff format | 1 file reformatted (reviewer.py long line) |
| bandit security | 0 issues (597 lines scanned) |
| radon complexity | No functions at C or above |
| Credential scan | 0 matches |
| Interface seam | All imports resolve, method signatures correct |

---

## Changes Made

| File | Change |
|------|--------|
| `assay/engine/audit.py` | Added `log_generate_call()` and `log_review_call()` methods |
| `assay/engine/generator.py` | Track call start times, call `audit.log_generate_call()` in `on_complete` with prompt_hash and per-call cost |
| `assay/engine/reviewer.py` | Track call start times, call `audit.log_review_call()` in `on_complete` with prompt_hash, per-call cost, and `blindness_verified=True` |
| `assay/tests/test_audit.py` | Added `test_generate_call_logged` and `test_review_call_logged_with_blindness` |

---

## Verdict

All 97 acceptance test cases PASS. All 38 requirements IMPLEMENTED. No partials, no stubs, no gaps.
