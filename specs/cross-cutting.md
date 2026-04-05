# Assay — Cross-Cutting Specification

*Tech stack, project structure, conventions, and shared abstractions for the Assay CLI tool.*

April 2026

---

## Expert Panel

| Expert | Work | Role in This Document |
|--------|------|-----------------------|
| Paul Clements | *Documenting Software Architectures* (2nd ed.) | Specification decomposition |
| Simon Brown | C4 Model | Container boundaries, zoom-level framework |
| George Fairbanks | *Just Enough Software Architecture* | Risk-driven depth calibration |
| Michael Keeling | *Design It!* | ADR-style decision capture, ASR identification |
| Martin Fowler | *Patterns of Enterprise Application Architecture* | Pragmatic patterns, anti-bloat |
| Luciano Ramalho | *Fluent Python* (2nd ed.) | Pythonic patterns, async/await, dataclasses |
| Percival & Gregory | *Architecture Patterns with Python* | Service layer, repository pattern, TDD |
| Kent Beck | *Test-Driven Development* | Test-first discipline |

---

## Design Decisions

### ADR-001: Python with asyncio for concurrent API calls

**Status:** Accepted

**Context:**
The tool makes many independent API calls (60+ artefacts, 180+ reviews). These are I/O-bound operations where concurrency provides significant speedup. [Requirement: EP-7]

**Options Considered:**
1. **asyncio + httpx** — Standard library async with httpx for async HTTP. All 3 provider SDKs support async natively. Lightest dependency footprint.
2. **asyncio + provider SDKs only** — Use provider SDKs directly for HTTP. Less control over connection pooling.
3. **threading + provider SDKs** — ThreadPoolExecutor with sync calls. Simpler mental model but less efficient for I/O.

**Decision:**
asyncio + httpx. The provider SDKs (anthropic, openai, google-genai) all support async interfaces. httpx provides a unified async HTTP client for any provider-specific needs. asyncio's semaphore maps directly to the configurable concurrency requirement.

**Consequences:**
All pipeline execution code is async. The CLI entry points use `asyncio.run()`. Signal handling (pause/stop) integrates with the event loop.

---

### ADR-002: Click for CLI framework

**Status:** Accepted

**Context:**
The tool needs subcommands (`assay generate`, `assay review`, `assay extract`) with shared options. [Requirement: EP-1]

**Options Considered:**
1. **Click** — Mature, decorator-based, native subcommand support. Standard for Python CLIs.
2. **Typer** — Built on Click, type-hint-based. Less boilerplate but adds a dependency on top of Click.
3. **argparse** — Standard library. No dependencies but verbose for subcommands.

**Decision:**
Click. Mature, well-documented, directly supports the subcommand pattern. No unnecessary abstraction layer.

**Consequences:**
Each phase command is a Click command. Shared options (config path, --resume flag) are handled via Click groups.

---

### ADR-003: PyYAML for configuration

**Status:** Accepted

**Context:**
Experiments are defined in YAML config files. [Requirement: ED-1]

**Decision:**
PyYAML with `yaml.safe_load()`. Standard, widely used, no security concerns with safe loading.

**Consequences:**
Config files are validated after parsing, not during. PyYAML handles syntax errors; the tool handles semantic validation.

---

### ADR-004: File-based state persistence

**Status:** Accepted

**Context:**
Experiment state must survive process crashes and enable pause/resume. [Requirement: EP-9]

**Options Considered:**
1. **JSON state file** — Simple, human-readable, easy to debug. Atomic writes via write-to-temp-then-rename.
2. **SQLite** — ACID transactions, query capability. Heavier than needed for a single-user CLI.
3. **Pickle** — Fast serialisation but not human-readable, security concerns.

**Decision:**
JSON state file. The state is small (list of completed item IDs, accumulated cost, shuffle mapping). JSON is debuggable — users can inspect state when troubleshooting. Atomic writes (write to temp file, then `os.rename()`) prevent corruption on crash.

**Consequences:**
State is loaded on resume, updated after each completed item, written atomically. No database dependency.

---

### ADR-005: Provider adapter interface

**Status:** Accepted

**Context:**
Three LLM providers now, extensible to more. Each has a different SDK and API shape. [Requirement: LP-1, LP-4]

**Decision:**
Define a Python Protocol (Ramalho: structural subtyping) that all providers implement:

```python
class LLMProvider(Protocol):
    async def generate(
        self,
        model: str,
        system_prompt: str | None,
        user_prompt: str,
        stream: bool = False,
    ) -> GenerateResult: ...

    async def generate_stream(
        self,
        model: str,
        system_prompt: str | None,
        user_prompt: str,
    ) -> AsyncIterator[StreamChunk]: ...
```

Each provider adapter wraps its SDK and conforms to this protocol. The execution engine calls the protocol, never a specific SDK.

**Consequences:**
Adding a new provider means implementing one class with two methods. Core execution logic never changes. Provider-specific error mapping happens inside each adapter.

---

## Project Structure

```
assay/
├── __init__.py
├── __main__.py          # Entry point: python -m assay
├── cli.py               # Click commands: generate, review, extract
├── config.py            # YAML config loading and validation
├── models.py            # Dataclasses: ExperimentConfig, ProducerGroup, ReviewConfig, etc.
├── providers/
│   ├── __init__.py
│   ├── base.py          # LLMProvider Protocol, GenerateResult, StreamChunk
│   ├── anthropic.py     # Anthropic adapter
│   ├── openai.py        # OpenAI adapter
│   └── google.py        # Google Gemini adapter
├── engine/
│   ├── __init__.py
│   ├── generator.py     # Generate phase: dispatch prompts, store artefacts
│   ├── reviewer.py      # Review phase: shuffle, dispatch reviews, store responses
│   ├── extractor.py     # Extract phase: parse scores, produce CSV
│   ├── state.py         # State persistence: load, save, atomic write
│   └── cost.py          # Cost tracking: accumulate, check budget, estimate
├── output/
│   ├── __init__.py
│   └── writer.py        # File output: artefacts, reviews, CSV, group mapping
└── tests/
    ├── __init__.py
    ├── test_config.py
    ├── test_providers.py
    ├── test_generator.py
    ├── test_reviewer.py
    ├── test_extractor.py
    ├── test_state.py
    └── test_cost.py
```

[Requirement: DO-4 — self-contained experiment output is separate from the tool's source]

---

## Config Schema

The YAML config maps to these dataclasses (Ramalho: leverage the data model):

```python
@dataclass
class ExperimentConfig:
    name: str | None                    # ED-6
    description: str | None             # ED-6
    default_provider: str               # ED-5
    default_model: str                  # ED-5
    budget_limit: float | None          # CM-1
    max_retries: int = 3                # EP-10
    producer_groups: list[ProducerGroup] # ED-2
    review_configs: list[ReviewConfig]  # ED-3
    score_format: ScoreFormat           # ED-4
    concurrency: dict[str, int]         # EP-7: provider_name -> max_concurrent

@dataclass
class ProducerGroup:
    name: str
    system_prompt: str | None           # EP-12
    user_prompt: str                    # ED-2
    sample_size: int                    # ED-2
    provider: str | None                # ED-5: override
    model: str | None                   # ED-5: override

@dataclass
class ReviewConfig:
    name: str
    system_prompt: str | None           # EP-12
    user_prompt: str                    # ED-3
    reviewers_per_artefact: int         # ED-3
    provider: str | None                # ED-5: override
    model: str | None                   # ED-5: override

@dataclass
class ScoreFormat:
    header: str = "SCORES:"            # ED-4
    fields: list[ScoreField]           # ED-4

@dataclass
class ScoreField:
    name: str                           # e.g., "data_ink_ratio"
    field_type: str = "float"           # float or int
```

**Validation rules (ED-7):**
- At least one producer group with sample_size >= 1
- At least one review config with reviewers_per_artefact >= 1
- Provider names must be in {"anthropic", "openai", "google"}
- If a group overrides provider, the override must be valid
- Score format must have at least one field
- All validation errors collected and reported together before any API calls

---

## Experiment Output Directory

Each experiment run creates a directory:

```
output/{experiment-name}-{timestamp}/
├── config.yaml              # Copy of the experiment config
├── state.json               # Persisted state (completed items, cost, shuffle map)
├── audit.jsonl              # Append-only audit log (see execution-engine spec ADR-009)
├── artefacts/               # Producer outputs
│   ├── artefact-001.txt
│   ├── artefact-002.txt
│   └── ...
├── reviews/                 # Reviewer responses
│   ├── {review-config-name}/
│   │   ├── artefact-001-review-1.txt
│   │   ├── artefact-001-review-2.txt
│   │   └── ...
├── results/                 # Extracted data
│   ├── scores.csv           # DO-1
│   ├── group-mapping.csv    # DO-2
│   └── {review-config-name}-scores.csv  # DO-5 (if multiple review configs)
└── shuffle-mapping.json     # EP-6: anonymised ID -> group mapping
```

[Requirement: DO-3, DO-4]

---

## Error Handling Conventions

Following McConnell (defensive programming) and R.C. Martin (structured error handling):

1. **Startup errors** — fail fast with clear messages. Missing env vars, invalid config, missing prerequisites all abort before any API calls.
2. **API errors** — retry with exponential backoff (EP-10). After retries exhausted, pause experiment (not crash). Error includes: which item failed, the error type, the provider's error message.
3. **Content errors** — empty response, safety refusal, unparseable output. Retry once (EP-11). If retry fails, pause with diagnostic.
4. **State errors** — corrupted state file. Report the corruption and suggest `--fresh` to start over. Never silently overwrite.
5. **Budget errors** — pause gracefully (CM-1). Report cost, remaining work, estimate.

**Error types** (Python exceptions):

```python
class AssayError(Exception): ...
class ConfigError(AssayError): ...       # Validation failures
class ProviderError(AssayError):         # API call failures
    provider: str
    retryable: bool
class ContentError(AssayError):          # Empty/refused/unparseable responses
    artefact_id: str
    failure_type: str  # "empty", "refusal", "unparseable"
class BudgetExceededError(AssayError):   # Budget limit reached
    spent: float
    limit: float
class StateError(AssayError): ...        # State file corruption
```

---

## Provider Adapter Details

Each adapter wraps its SDK and maps to the common `LLMProvider` protocol.

**Response mapping:**

| Provider SDK | System Prompt | User Prompt | Token Usage |
|---|---|---|---|
| `anthropic` | `system` parameter | `messages[0].content` | `response.usage.input_tokens`, `response.usage.output_tokens` |
| `openai` | `messages[0]` with `role: "system"` | `messages[1]` with `role: "user"` | `response.usage.prompt_tokens`, `response.usage.completion_tokens` |
| `google-genai` | `GenerateContentConfig.system_instruction` | `client.aio.models.generate_content(model, contents)` | `response.usage_metadata.prompt_token_count`, `response.usage_metadata.candidates_token_count` |

**Cost calculation:**
Each adapter returns token counts in a `GenerateResult`. The cost module maps token counts to USD using provider-specific pricing (configurable, with sensible defaults).

```python
@dataclass
class GenerateResult:
    content: str
    input_tokens: int
    output_tokens: int
    model: str
    provider: str
```

**EP-12 system prompt handling:**
- Anthropic: native `system` parameter
- OpenAI: system message in messages array
- Google: `system_instruction` parameter
- If `system_prompt` is None, omit it (don't send empty string)

---

## Testing Conventions

Following Beck (TDD) and Metz (test the public API):

- **pytest** as the test framework
- **Tests co-located** in `assay/tests/` (not a separate top-level directory)
- **Mock at boundaries only** (Metz): mock the LLM API responses, not internal functions. Use httpx's mock transport or provider SDK test utilities.
- **Test names describe behaviour**: `test_missing_api_key_reports_clear_error` not `test_lp2`
- **Each test case from test-cases.md maps to one or more pytest tests**
- **Fixtures** for common config objects, mock provider responses, temporary experiment directories

---

## Dependencies

```
# Core
click>=8.0
pyyaml>=6.0
httpx>=0.27

# Provider SDKs
anthropic>=0.40
openai>=1.50
google-genai>=1.0

# Dev
pytest>=8.0
pytest-asyncio>=0.24
```

[Requirement: LP-1, LP-2]
