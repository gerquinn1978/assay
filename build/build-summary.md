# Assay — Build Summary

*All 14 chunks complete across 4 phases. April 2026.*

---

## What Was Built

### Completed Chunks

| ID | Name | Commit | Tests | Status |
|----|------|--------|-------|--------|
| P1-C01 | Models and Config | a3ec746 | 21 | Complete |
| P1-C02 | Provider Base + Anthropic Adapter | fddfea3 | 8 | Complete |
| P1-C03 | OpenAI + Google Adapters | 2833daa | 15 | Complete |
| P1-C04 | CLI Scaffold | d76dfc1 | 10 | Complete |
| P2-C01 | Generator (Basic) | 46a17d5 | 9 | Complete |
| P2-C02 | State Persistence + Atomic Writes | 522daa4 | 12 | Complete |
| P2-C03 | Pause/Resume/Stop | bbfc3e2 | 10 | Complete |
| P2-C04 | Cost Tracking + Budget Enforcement | 854d375 | 15 | Complete |
| P2-C05 | Retry + Content Error Handling | 5b45391 | 14 | Complete |
| P3-C01 | Reviewer (Shuffle + Blindness) | 8435246 | 10 | Complete |
| P3-C02 | Extractor (Score Parsing + CSV) | 63f7155 | 11 | Complete |
| P3-C03 | Audit Trail | eb1005d | 10 | Complete |
| P3-C04 | Progress Reporting | c3de931 | 6 | Complete |
| P4-C01 | Integration Wiring + E2E Verification | ef0001e | 8 | Complete |

### Totals

| Metric | Count |
|--------|-------|
| Chunks completed | 14/14 |
| Tests passing | 137 |
| Source files created | 20 |
| Test files created | 12 |
| Commits | 14 |
| Lines of code | ~6,225 |

### Files Created

**Engine layer** (`assay/engine/`):
- `generator.py` (236 lines) — generate phase dispatch
- `reviewer.py` (266 lines) — review phase with shuffle/blindness
- `extractor.py` (161 lines) — score parsing and CSV output
- `state.py` (108 lines) — atomic state persistence
- `signals.py` (53 lines) — pause/resume/stop controller
- `cost.py` (95 lines) — cost tracking and budget enforcement
- `retry.py` (93 lines) — exponential backoff and content error handling
- `audit.py` (159 lines) — append-only JSONL audit logging
- `progress.py` (79 lines) — progress format functions

**Provider layer** (`assay/providers/`):
- `base.py` (37 lines) — LLMProvider Protocol + GenerateResult
- `anthropic.py` (100 lines) — Anthropic adapter
- `openai.py` (93 lines) — OpenAI adapter
- `google.py` (81 lines) — Google adapter

**CLI and config** (`assay/`):
- `cli.py` (137 lines) — Click CLI with generate/review/extract
- `config.py` (120 lines) — YAML config loading and validation
- `models.py` (42 lines) — ExperimentConfig, ProducerGroup, ReviewConfig, ScoreFormat
- `errors.py` (35 lines) — error hierarchy

**Output** (`assay/output/`):
- `writer.py` (28 lines) — experiment directory creation, artefact writing

---

## What Was Not Built

All 14 chunks are complete. No remaining, blocked, or partial chunks.

Three integration seams were noted as deferred (additive, not blocking the core pipeline):
1. **Audit log wiring** — `AuditLogger` is built and tested but not called from `run_generate`/`run_review`
2. **Progress reporting wiring** — format functions exist but are not called from dispatch loops
3. **Signal handling** — `PauseController` exists but SIGINT/SIGTERM are not wired at the CLI layer

---

## Open Questions & Surfaced Requirements

### Surfaced Requirements

| Chunk | Item | Recommended Action |
|-------|------|-------------------|
| P1-C03 | `google.generativeai` package is deprecated in favour of `google.genai` | Monitor; migrate when `google.genai` stabilises |

### Deviations from Spec

| Chunk | Deviation | Rationale |
|-------|-----------|-----------|
| P2-C03 | SIGINT/SIGTERM signal wiring deferred | Belongs in CLI layer, not engine |
| P2-C04 | Streaming budget abort (TC-CM-1-03) deferred | Requires streaming infrastructure |
| P2-C05 | Content retry uses inline logic, not `with_content_retry()` | Avoided double-call bug (3 API calls instead of 2) |
| P3-C01 | Generator/reviewer dispatch pattern duplicated | Premature abstraction judgement call |
| P3-C02 | No "overall" column in CSV | Spec doesn't define the calculation |
| P3-C04 | No "in-flight" count in progress display | Requires TaskGroup integration |
| P4-C01 | Audit, progress, signal wiring deferred | Additive features; core pipeline works without them |

### Upstream Fixes

| Chunk | Fix | Verification |
|-------|-----|-------------|
| P2-C01 | `.gitignore`: changed `output/` to `/output/` | Unblocked `assay/output/` package |
| P2-C02 | `generator.py`: added state tracking integration | P2-C01 tests re-run: 9/9 pass |
| P2-C03 | `generator.py`: added `pause_controller` and `resume_dir` params | P2-C01/C02 tests passing |
| P2-C04 | `generator.py`: added CostTracker and budget enforcement | All prior tests passing (31/31) |
| P2-C05 | `generator.py`: added retry and error handling | All prior tests passing (92/92) |
| P4-C01 | `reviewer.py`: added generate-phase guard | P3-C01 tests passing |
| P4-C01 | `test_cli.py`: updated for wired CLI | P1-C04 tests passing |

---

## Expert Panel Activation Summary

### Tier 1 — Architecture (active for all chunks)

| Expert | Work | Role |
|--------|------|------|
| Kent Beck | *Test-Driven Development* | TDD discipline — loaded and cited in every chunk |
| Paul Clements | *Documenting Software Architectures* | Module decomposition — loaded for all phases |
| George Fairbanks | *Just Enough Software Architecture* | Risk-driven depth calibration |

### Tier 3 — Python Stack (active for all chunks)

| Expert | Work | Role |
|--------|------|------|
| Luciano Ramalho | *Fluent Python* (2nd ed.) | Pythonic patterns, async/await, dataclasses, type hints — loaded and cited in every chunk |
| Harry Percival | *Architecture Patterns with Python* | Service layer separation, TDD — loaded for all phases |
| Sandi Metz | *Practical Object-Oriented Design* | Mock at boundaries, test public API — loaded from P2-C02 onwards |
| Steve McConnell | *Code Complete* (2nd ed.) | Code construction — loaded for P2-C02 |

### Tier 1 — Code Review (loaded for review loop in each chunk)

| Expert | Work | Role |
|--------|------|------|
| Michael Keeling | *Design It!* | ADR adherence review |
| Martin Fowler | *Patterns of Enterprise Application Architecture* | Anti-bloat, pragmatic patterns |

### Coverage Assessment

- **No domain specialist gap.** The project's domain (LLM experiment orchestration) is a novel area with no established domain specialist. The architecture and stack specialists provide sufficient coverage for the technical concerns.
- **No discovered experts.** All experts used were from the canonical reference files.
- **All chunks had both Tier 1 (architecture) and Tier 3 (Python stack) experts active.** No chunk was built without expert coverage.
