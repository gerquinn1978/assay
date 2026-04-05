# Assay — Architecture Overview

*How the system fits together. Synthesised from cross-cutting and execution engine specs.*

April 2026

---

## Expert Panel

| Expert | Work | Role in This Document |
|--------|------|-----------------------|
| Simon Brown | C4 Model | System context and container description |
| Frederick Brooks | *The Mythical Man-Month* | Conceptual integrity review |
| Michael Keeling | *Design It!* | Key decisions summary |

---

## System Context (C4 Level 1)

Assay is a single-user CLI tool that runs on the researcher's machine. It orchestrates controlled experiments by calling LLM provider APIs, storing results on the local filesystem, and producing structured data for external statistical analysis.

**Users:** One researcher (Quinn) who defines experiments, runs them, and analyses results.

**External systems:**
- **Anthropic API** — Claude models. Accessed via `anthropic` Python SDK + httpx.
- **OpenAI API** — GPT models. Accessed via `openai` Python SDK + httpx.
- **Google Gemini API** — Gemini models. Accessed via `google-genai` Python SDK + httpx.
- **Local filesystem** — Stores configs, state, artefacts, reviews, extracted data, and the audit log.

There is no database, no web server, and no network communication beyond HTTPS calls to provider APIs.

---

## Container Diagram (C4 Level 2)

One container: the **Assay CLI application** (Python process).

Internal structure:

```
┌─────────────────────────────────────────────────────┐
│  Assay CLI (Python)                                 │
│                                                     │
│  ┌──────────┐  ┌───────────────────────────────┐    │
│  │ CLI      │  │ Engine                        │    │
│  │ (Click)  │──│  Generator                    │    │
│  │          │  │  Reviewer                     │    │
│  │ generate │  │  Extractor                    │    │
│  │ review   │  │  State Manager                │    │
│  │ extract  │  │  Cost Tracker                 │    │
│  └──────────┘  └──────────┬────────────────────┘    │
│                           │                         │
│  ┌──────────┐  ┌──────────┴──────────┐              │
│  │ Config   │  │ Provider Adapters   │              │
│  │ (YAML)   │  │  Anthropic          │──── HTTPS ──── Anthropic API
│  │          │  │  OpenAI             │──── HTTPS ──── OpenAI API
│  └──────────┘  │  Google             │──── HTTPS ──── Google API
│                └─────────────────────┘              │
│                           │                         │
│                ┌──────────┴──────────┐              │
│                │ Output Writer       │              │
│                │  Artefacts          │──── Files ──── Local Filesystem
│                │  Reviews            │              │
│                │  CSV/Mapping        │              │
│                │  State/Audit        │              │
│                └─────────────────────┘              │
└─────────────────────────────────────────────────────┘
```

**Communication patterns:**
- CLI → Engine: synchronous function calls (Click command handlers call async engine functions via `asyncio.run()`)
- Engine → Provider Adapters: async API calls, constrained by per-provider semaphores
- Engine → Output Writer: synchronous file writes (artefacts, reviews, state, audit log)
- Engine → State Manager: atomic JSON writes after each completed item

---

## Key Decisions

| ADR | Decision | Rationale |
|-----|----------|-----------|
| ADR-001 | asyncio + httpx | I/O-bound workload; all provider SDKs support async |
| ADR-002 | Click CLI | Mature subcommand support; standard for Python CLIs |
| ADR-003 | PyYAML | Standard YAML; safe_load for security |
| ADR-004 | JSON state file | Human-readable, debuggable; atomic writes prevent corruption |
| ADR-005 | Provider Protocol | Structural subtyping; adding a provider = one class with two methods |
| ADR-006 | State machine with per-item tracking | Enables resume from any interruption point |
| ADR-007 | SIGINT for pause, double-SIGINT for stop | Unix convention; graceful vs immediate shutdown |
| ADR-008 | asyncio.Semaphore per provider | Configurable concurrency; natural backpressure |
| ADR-009 | Append-only audit log | Methodological defensibility; machine-verifiable experiment integrity |

---

## Quality Attributes

| Attribute | Requirement | Architectural Tactic |
|-----------|-------------|---------------------|
| **Resilience** | EP-8, EP-9: survive crash, rate limits, budget exhaustion | Atomic state writes; resume from any interruption |
| **Cost awareness** | CM-1, CM-2: budget limits with persistence | Per-call cost tracking; streaming abort; persisted across sessions |
| **Methodological integrity** | EP-5, EP-6: reviewer blindness | Shuffle + anonymise; prompt construction excludes group info; audit log verifies |
| **Extensibility** | LP-4: new providers without core changes | Protocol-based adapter interface |
| **Debuggability** | All: user can inspect state | JSON state file, raw artefact/review files, audit log — all human-readable |

---

## Conceptual Integrity Review (Brooks)

**Consistent vocabulary:**
- "Artefact" = producer output (never "dashboard", "response", "output")
- "Review" = reviewer output (never "score", "evaluation")
- "Group" = producer group (never "condition", "treatment")
- "Phase" = pipeline step: generate, review, extract (never "stage", "step")

**Consistent patterns:**
- All file writes use the same atomic write pattern (temp + rename)
- All API calls go through the same dispatch loop (semaphore → call → state update → cost update)
- All errors follow the same escalation: retry → pause → report
- All progress reporting uses the same format: `[phase] N/M items | $X.XX spent`

**Proportional complexity:**
- State management is the most complex component (state machine, crash recovery, resume logic) — appropriate, as this is the highest-risk area
- Config parsing and CSV extraction are simple — appropriate, as these are well-understood I/O
- Provider adapters are thin wrappers — appropriate, as the SDKs do the heavy lifting

**Verdict:** The system coheres. A reader of this overview can predict what they'd find in each spec. The vocabulary is consistent, the patterns are uniform, and complexity is proportional to risk.

---

## Spec Index

| Spec | Purpose |
|------|---------|
| [Cross-Cutting](cross-cutting.md) | Tech stack (asyncio/httpx/Click/PyYAML), project structure, config schema, provider adapter Protocol, error handling, output directory, testing conventions |
| [Execution Engine](execution-engine.md) | Pipeline phases (generate/review/extract), state machine, concurrency, pause/resume/stop, cost tracking, retry logic, reviewer blindness, score extraction, audit trail |
