# Assay

A CLI tool for running controlled experiments across LLM providers. Define experiment groups with different prompts, generate artefacts, run blind reviews, and extract structured scores for statistical analysis.

Built for researchers who need reliable, resumable, cost-aware experiment execution — so the focus stays on experimental design, not API plumbing.

## Prerequisites

- Python 3.11+
- API keys for the providers you want to use (only need keys for providers you plan to use):
  - `ANTHROPIC_API_KEY` for Claude models — https://console.anthropic.com/settings/keys
  - `OPENAI_API_KEY` for GPT models — https://platform.openai.com/api-keys
  - `GOOGLE_API_KEY` for Gemini models — https://aistudio.google.com/apikey

## Installation

```bash
pip install -e .
```

## Quick Start

### 1. Define an experiment

Create `experiment.yaml`:

```yaml
name: "Grounding Experiment"
description: "Does expert grounding improve output quality?"
default_provider: anthropic
default_model: claude-sonnet-4-6

producer_groups:
  - name: control
    user_prompt: "Write a data visualisation dashboard in HTML."
    sample_size: 5

  - name: grounded
    user_prompt: "You are an expert in Tufte's data-ink ratio principles. Write a data visualisation dashboard in HTML."
    sample_size: 5

review_configs:
  - name: quality
    user_prompt: |
      Review this dashboard for visual quality. Score each dimension from 1-10.
      SCORES:
      data_ink_ratio: <score>
      clarity: <score>
      overall: <score>
    reviewers_per_artefact: 3

score_format:
  header: "SCORES:"
  fields:
    - name: data_ink_ratio
    - name: clarity
    - name: overall

budget_limit: 10.00
max_retries: 3

concurrency:
  anthropic: 5
```

### 2. Generate artefacts

```bash
assay generate --config experiment.yaml
```

Each producer group's prompt is sent to the configured LLM. Artefacts are saved as individual files.

### 3. Review artefacts

```bash
assay review --config experiment.yaml
```

Artefacts are shuffled and anonymised before review. Reviewers see only the artefact content and the rubric — no group labels, no producer prompts, no metadata.

### 4. Extract scores

```bash
assay extract --config experiment.yaml
```

Parses review responses into CSV files with one row per review and columns for each scoring dimension. A group mapping file enables unblinding for analysis.

## Pause and Resume

Experiments can be paused and resumed across process boundaries:

```bash
# Pause: Ctrl+C (completes in-flight calls, saves state)
# Resume from where you left off:
assay generate --resume --config experiment.yaml
assay review --resume --config experiment.yaml
```

State is persisted atomically — resume works after crashes, rate limit exhaustion, or budget limits.

## Cost Management

Set `budget_limit` in USD. The tool tracks cumulative cost from API token usage and pauses when the budget is exceeded. Cost persists across resume cycles.

When no `budget_limit` is set, the experiment runs to completion without cost checks.

## Config Reference

### Top-level fields

| Field | Required | Default | Description |
|-------|----------|---------|-------------|
| `name` | No | — | Human-readable experiment name |
| `description` | No | — | Experiment description |
| `default_provider` | Yes | — | `anthropic`, `openai`, or `google` |
| `default_model` | Yes | — | Model identifier (e.g. `claude-sonnet-4-6`) |
| `budget_limit` | No | None | Maximum spend in USD |
| `max_retries` | No | 3 | API retry count with exponential backoff (0–10) |
| `timeout` | No | 120.0 | API call timeout in seconds per provider |
| `max_backoff` | No | 60.0 | Maximum backoff delay in seconds between retries |
| `streaming` | No | false | Stream generate-phase responses (review always non-streaming) |
| `concurrency` | No | {} | Max concurrent calls per provider (e.g. `{anthropic: 5}`) |

### Producer group fields

| Field | Required | Description |
|-------|----------|-------------|
| `name` | Yes | Group identifier |
| `user_prompt` | Yes | The prompt sent to the LLM |
| `sample_size` | Yes | Number of artefacts to generate (>= 1) |
| `system_prompt` | No | System prompt (sent as system role if provider supports it) |
| `provider` | No | Override `default_provider` for this group |
| `model` | No | Override `default_model` for this group |

### Review config fields

| Field | Required | Description |
|-------|----------|-------------|
| `name` | Yes | Review configuration identifier |
| `user_prompt` | Yes | Review prompt including rubric |
| `reviewers_per_artefact` | Yes | Independent reviewers per artefact (>= 1) |
| `system_prompt` | No | System prompt for reviewers |
| `provider` | No | Override `default_provider` for reviews |
| `model` | No | Override `default_model` for reviews |

### Score format fields

| Field | Required | Default | Description |
|-------|----------|---------|-------------|
| `header` | No | `SCORES:` | Marker line before scores in review responses |
| `fields` | Yes | — | List of `{name, field_type}` objects |
| `fields[].name` | Yes | — | Score dimension name |
| `fields[].field_type` | No | `float` | Score type |

## Output Structure

Each experiment creates a self-contained directory:

```
experiments/
  experiment-name-20260403-141500/
    config.yaml          # Copy of the experiment config
    state.json           # Experiment state (for resume)
    audit.jsonl          # Append-only audit log
    artefacts/           # Raw producer outputs
      control-001.txt
      control-002.txt
      grounded-001.txt
      ...
    reviews/
      quality/           # Per review config
        artefact-001-r1.txt
        artefact-001-r2.txt
        ...
    results/
      scores.csv         # One row per review, one column per dimension
      group-mapping.csv  # Maps anonymised IDs to producer groups
  .last-experiment       # Pointer to most recent run (for --resume)
```

## Documentation

- [Operations Guide](docs/operations-guide.html) — prompt design, config patterns, output interpretation, troubleshooting, and a complete end-to-end recipe.

## Known Limitations

- **Streaming budget checks are advisory**: When `streaming: true`, mid-stream budget checks race against concurrent tasks. The budget may be exceeded by up to one full request before the limit takes effect.
- **No backoff jitter**: Concurrent tasks retry with identical delays, which can re-trigger rate limits in lock-step under high concurrency.
- **Text artefacts only**: Producer outputs must be text. Binary artefacts (images, audio) are out of scope.
- **No built-in analysis**: The tool produces clean CSV data. Statistical analysis is done externally in Python, R, or similar.

## Development

```bash
pip install -e ".[dev]"
pytest
```

205 tests. Provider-specific tests require the SDK packages to be installed (`anthropic`, `openai`, `google-genai`).
