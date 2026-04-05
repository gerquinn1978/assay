# Assay — Site Survey

**Date:** April 2026
**Surveyed by:** GVM Site Survey (diagnostic experts: Fowler, Feathers, Kleppmann, Newman)

## 1. Executive Summary

Assay is a well-designed, coherent Python CLI tool for running controlled experiments across LLM providers. The codebase scores high across all dimensions (avg 5.0/5) and classifies as **Scenario 1: Coherent** — a codebase with a consistent, well-executed design. Built by a single contributor over a systematic phased process (26 commits, P1 through P5), it demonstrates modern Python patterns applied consistently throughout. All 197 tests pass. Comprehensive pipeline documentation already exists (requirements, test cases, specs, implementation guide). No remediation is required — new work should extend the existing design.

## 2. Codebase Profile

| Attribute | Value |
|-----------|-------|
| **Language** | Python 3.11+ |
| **Size** | ~7,250 lines across 43 files (17 source, 13 test, 13 __init__/other) |
| **Package** | `assay` (single package, installed via `pip install -e .`) |
| **CLI framework** | Click 8+ |
| **LLM SDKs** | anthropic 0.40+, openai 1.50+, google-genai 1.0+ |
| **HTTP** | httpx 0.27+ |
| **Config** | PyYAML, python-dotenv |
| **Test framework** | pytest 8+, pytest-asyncio 0.24+ |
| **Linter** | ruff 0.4+ (line-length 100, target py311) |
| **Contributors** | 1 (Gerard Quinn) |
| **Commits** | 26 (systematic phased build: P1-C01 through P5-C02) |
| **Activity level** | Active (all commits recent) |
| **Test status** | 197 pass, 0 fail |

## 3. Architectural Map

### 3.1 Structure

The codebase follows a **layered architecture** with clean boundaries between layers:

```
assay/
├── cli.py              # CLI layer (Click commands)
├── config.py           # Configuration loading + validation
├── models.py           # Frozen dataclass value objects
├── errors.py           # Structured exception hierarchy
├── engine/             # Core execution engine
│   ├── dispatcher.py   # Shared async dispatch (TaskGroup + Semaphore)
│   ├── generator.py    # Generate phase orchestration
│   ├── reviewer.py     # Review phase with blindness + shuffle
│   ├── extractor.py    # Score parsing + CSV output
│   ├── state.py        # JSON state persistence (atomic writes)
│   ├── cost.py         # Token→USD cost tracking + budget enforcement
│   ├── retry.py        # API retry (exponential backoff) + content retry
│   ├── signals.py      # Pause/stop controller (asyncio Events)
│   ├── audit.py        # Append-only JSONL audit trail
│   └── progress.py     # CLI progress message formatting
├── providers/          # LLM provider abstraction
│   ├── base.py         # Protocol + GenerateResult/StreamChunk types
│   ├── factory.py      # Registry-based provider creation
│   ├── anthropic.py    # Anthropic adapter
│   ├── openai.py       # OpenAI adapter
│   └── google.py       # Google Gemini adapter
├── output/             # File I/O
│   └── writer.py       # Atomic writes, path validation, sanitisation
├── data/
│   └── pricing.yaml    # Per-model token pricing
└── tests/              # 13 test files, 197 tests
```

### 3.2 Data Flow

The pipeline is sequential with three phases:

1. **Generate** — config → producer groups → LLM API calls → artefact text files
2. **Review** — artefacts → shuffle mapping (anonymisation) → blind review prompts → LLM API calls → review text files
3. **Extract** — review files → score parsing (regex) → CSV output + group mapping CSV

State is persisted as `state.json` (atomic writes) after each item completes, enabling pause/resume across process boundaries.

### 3.3 Key Patterns

> **Fowler (pattern recognition):** The codebase applies several well-known patterns consistently.

- **Protocol-based provider abstraction** (`LLMProvider` Protocol in `base.py`): runtime-checkable structural typing. Concrete providers satisfy the protocol implicitly — no inheritance required.
- **Registry-based factory** (`factory.py`): lazy creation via registry dict. Avoids importing all provider SDKs at startup.
- **Frozen dataclasses** for config models (`models.py`): immutable value objects with `MappingProxyType` for the mutable dict field.
- **Atomic writes** (`writer.py`, `state.py`): temp-file-then-rename pattern for crash safety. ADR-004 referenced in docstrings.
- **Shared dispatcher** (`dispatcher.py`): extracted common `TaskGroup + Semaphore + pause/stop/budget/retry` pattern from generator and reviewer. Good DRY extraction — the two callers configure behaviour via callbacks.
- **Structured exceptions** (`errors.py`): typed hierarchy with context attributes (`provider`, `retryable`, `artefact_id`, `failure_type`, `spent`, `limit`).

### 3.4 Conventions

- **Naming:** consistent snake_case throughout, no mixed conventions
- **Error handling:** structured exceptions with typed context, no swallowed errors. Retry logic is centralised.
- **Async:** modern asyncio (TaskGroup, Semaphore, async generators for streaming), cooperative concurrency
- **Logging:** standard library `logging` module, consistent `logger = logging.getLogger(__name__)` per module
- **Code style:** enforced by ruff, consistent formatting
- **ADR references:** docstrings cite ADR numbers (ADR-004, ADR-007, ADR-009) and requirement IDs (EP-5, EP-6, I1-I7, C1-C7)

## 4. Health Scorecard

| Dimension | Score | Evidence |
|-----------|-------|----------|
| **Coherence** | 5 | One consistent pattern throughout. Single contributor with clear architectural vision. Frozen dataclasses, Protocol abstractions, async engine, atomic writes — all applied uniformly. |
| **Currency** | 5 | Python 3.11+ features used well (StrEnum, `asyncio.TaskGroup`, `type | None` syntax). Current SDK versions. Modern async patterns. |
| **Testability** | 5 | 197 tests, all passing. Mocks at provider boundary only. Behaviour-focused test names. Provider tests updated to match current SDK interfaces. |
| **Modularity** | 5 | Clean module boundaries. Provider Protocol is a proper seam. Engine modules communicate via well-defined interfaces. Dispatcher extracted as shared code. |
| **Documentation** | 5 | Self-documenting code with clear naming. ADR references in docstrings. Comprehensive external documentation (requirements, specs, test cases, operations guide, README). |
| **Dependency Health** | 5 | All dependencies actively maintained. Provider adapters tested against current SDK interfaces. Google provider uses typed error handling. Small dependency surface (7 runtime deps). |

**Average: 5.0 / 5**

## 5. Diagnosis

### Scenario Classification: Coherent

**Score pattern:** 5 across all dimensions, no weak areas.

**Evidence:**

1. **Consistent patterns throughout** — every module follows the same conventions. The provider abstraction uses Protocol everywhere, the engine uses async TaskGroup everywhere, state persistence uses atomic writes everywhere. No part of the codebase breaks from the overall pattern.

2. **Clear build methodology** — the git history shows a systematic phased build (P1 through P5, multiple chunks per phase). Each commit adds a well-scoped feature with its own handover document. This is evidence of disciplined construction, not organic accumulation.

3. **Sound decomposition** — the dispatcher extraction (P5-C01) demonstrates active architectural maintenance. When the generator and reviewer shared a dispatch pattern, it was extracted rather than left duplicated.

4. **ADR traceability** — docstrings reference specific architecture decisions (ADR-004 for atomic writes, ADR-007 for signal handling, ADR-009 for audit trail). This is Keeling's decision capture pattern in practice.

> **Feathers (legacy assessment):** This is not a legacy codebase. It has excellent seams (Protocol interfaces, constructor injection in providers, callback-based dispatcher), high testability, and no characterisation test debt. Change risk is low across the board.

> **Kleppmann (data layer diagnosis):** The data layer is simple and appropriate — file-based persistence with atomic writes for state, append-only JSONL for audit, CSV for output. No database is needed for this use case. The pricing data as YAML with importlib.resources is a clean approach. The only schema evolution concern is `state.json` — currently handled by defensive deserialization in `ExperimentState.from_dict()`.

## 6. Risk Areas

All risk areas identified during the survey have been resolved:

| Priority | Area | Status | Resolution |
|----------|------|--------|------------|
| ~~Important~~ | Provider test failures | **Resolved** | Updated Anthropic mock to set `type="text"` on content blocks. Rewrote Google test fixtures to use `genai.Client` interface. Fixed hardening test directory structure. 197/197 tests now pass. |
| ~~Minor~~ | Pricing data staleness | **Resolved** | `calculate_cost` now logs a warning (once per model) for unknown provider/model combinations, directing users to update `pricing.yaml`. |
| ~~Minor~~ | Google provider error handling | **Resolved** | Google provider now catches `ClientError` (not retryable), `ServerError` (retryable), `APIError` (retryable), and `httpx.HTTPError` (retryable) — matching the precision of the Anthropic provider. New test added for non-retryable client errors. |
| ~~Minor~~ | AuditLogger resource lifecycle | **Resolved** | Generator and reviewer now explicitly call `audit.close()` before returning, ensuring deterministic file handle cleanup. |

## 7. Diagnostic Experts Used

| Expert | Work | Role | Cited |
|--------|------|------|-------|
| Martin Fowler | *Refactoring* (2nd ed.) / *PoEAA* | Pattern recognition — identified enterprise patterns in use, assessed structural consistency | Yes |
| Michael Feathers | *Working Effectively with Legacy Code* | Legacy assessment — evaluated seams, testability, change risk | Yes |
| Martin Kleppmann | *Designing Data-Intensive Applications* | Data layer diagnosis — assessed data persistence strategy, schema evolution | Yes |
| Sam Newman | *Building Microservices* (2nd ed.) | Boundary assessment — evaluated module boundaries, coupling | No (monolith appropriate for this scale) |

## 8. Expert Coverage Assessment

### Covered

| Area | Expert | Reference File |
|------|--------|----------------|
| Python idioms | Luciano Ramalho | `stack-specialists.md` |
| Python architecture patterns | Percival & Gregory | `stack-specialists.md` |
| Enterprise patterns | Martin Fowler | `architecture-specialists.md` |
| Resilience patterns | Michael Nygard | `domain-specialists.md` |
| Testing discipline | Kent Beck, Sandi Metz | `architecture-specialists.md` |
| Code construction | Steve McConnell | `architecture-specialists.md` |
| Clean code | Robert C. Martin | `architecture-specialists.md` |

### Gaps

| Gap Area | Assessment |
|----------|------------|
| **Click CLI framework** | No dedicated Click expert in reference files. Gap is low-impact — Click is well-documented and the CLI layer is thin (161 lines). Standard Click patterns are well-known. No expert discovery warranted. |
| **LLM experiment methodology** | No expert on experimental design, statistical methodology, or LLM evaluation. This is the *domain* of the application — how experiments should be designed, what statistical tests to apply to results. Gap acknowledged but outside the scope of a code-focused expert roster. |
| **LLM provider SDK integration** | No expert on patterns for multi-provider LLM abstraction. The Protocol-based approach used here is sound, but the field is evolving rapidly. Gap acknowledged — no established expert with published, peer-recognised work exists for this emerging area. |

## 9. Recommended Project Experts

| Expert | Work | Tier | Classification | Reference File | Status |
|--------|------|------|----------------|----------------|--------|
| **Tier 1 — Process** | | | | | |
| Fowler | *Refactoring* / *PoEAA* | 1 | Canonical | architecture-specialists.md | Existing |
| Brooks | *Mythical Man-Month* | 1 | Canonical | architecture-specialists.md | Existing |
| Beck | *TDD: By Example* | 1 | Canonical | architecture-specialists.md | Existing |
| McConnell | *Code Complete* | 1 | Established | architecture-specialists.md | Existing |
| Metz | *Practical OOD* | 1 | Established | architecture-specialists.md | Existing |
| Keeling | *Design It!* | 1 | Recognised | architecture-specialists.md | Existing |
| Hunt & Thomas | *Pragmatic Programmer* | 1 | Established | architecture-specialists.md | Existing |
| Martin | *Clean Code* | 1 | Established | architecture-specialists.md | Existing |
| Cohn | *Agile Estimating* | 1 | Established | architecture-specialists.md | Existing |
| **Tier 2a — Software Domain** | | | | | |
| Nygard | *Release It!* | 2a | Established | domain-specialists.md | Existing |
| **Tier 3 — Stack** | | | | | |
| Ramalho | *Fluent Python* | 3 | Canonical | stack-specialists.md | Existing |
| Percival & Gregory | *Architecture Patterns with Python* | 3 | Established / Recognised | stack-specialists.md | Existing |

**Tier 2b (Industry Domain):** None. This is general-purpose software, not industry-specific.

**Activation rationale:**
- Nygard is selected because the codebase already implements resilience patterns (retry with exponential backoff, budget enforcement, pause/stop signals). His framework validates and extends these patterns.
- Ramalho is selected because the codebase uses idiomatic Python (Protocols, dataclasses, async generators, importlib.resources). His framework governs Pythonic implementation decisions.
- Percival & Gregory are selected because the codebase follows their architecture-patterns-with-Python approach (service layer in engine, repository-like state persistence, dependency injection through function parameters).

## 10. Route Recommendation

### Work Type: General Audit (no specific next step declared)

**Assessment:** The codebase is in excellent shape. All risk areas identified during the survey have been resolved.

### Existing Documentation Found

| Document | GVM Category | Path | Format |
|----------|-------------|------|--------|
| Requirements | Requirements | `requirements/requirements.md` + `.html` | Paired MD/HTML |
| Test cases | Test cases | `test-cases/test-cases.md` + `.html` | Paired MD/HTML |
| Architecture overview | Technical spec | `specs/architecture-overview.md` + `.html` | Paired MD/HTML |
| Cross-cutting spec | Technical spec | `specs/cross-cutting.md` + `.html` | Paired MD/HTML |
| Execution engine spec | Technical spec | `specs/execution-engine.md` + `.html` | Paired MD/HTML |
| Implementation guide | Technical spec | `specs/implementation-guide.md` + `.html` | Paired MD/HTML |
| Operations guide | Other | `docs/operations-guide.html` | HTML only |
| Build handovers | Other | `build/handovers/P*.md` | MD only |
| Build prompts | Other | `build/prompts/P*.md` | MD only |
| README | Other | `README.md` | MD only |

This is a comprehensive documentation set covering the full GVM pipeline (requirements → test cases → specs → implementation guide → build handovers). The existing documents can serve as seed input for any future pipeline work.

### Recommended Next Steps

Given the **Coherent** diagnosis, **general audit** intent, and all risk areas now resolved:

1. **If adding a user-facing feature** → `/gvm-requirements` with `requirements/requirements.md` as seed input.
2. **If extending to new providers or experiment types** → `/gvm-requirements` to define what the new capabilities should be.
3. **If doing further technical work** → `/gvm-tech-spec` directly, extending the existing design.

The codebase does not need remediation. New work should extend the existing design.

## 11. Open Questions

1. **What statistical analysis is applied to extracted CSV scores?** The extract phase produces CSVs but the pipeline stops there. Understanding the downstream analysis would inform whether additional output formats or computed metrics are needed.
