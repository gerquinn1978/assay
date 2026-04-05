# Assay

*Requirements for a CLI tool that runs controlled multi-agent experiments across LLM providers, measuring how prompt conditions affect output quality.*

April 2026 -- Living Document

---

## Expert Panel

| Expert | Work | Role in This Document |
|--------|------|-----------------------|
| Karl Wiegers | *Software Requirements* (3rd ed.) | Requirements classification, MoSCoW prioritisation, ambiguity detection |
| Gause & Weinberg | *Exploring Requirements* | Context-free questioning, assumption surfacing, naming ambiguity resolution |
| Jeff Patton | *User Story Mapping* | Workflow discovery, broad-to-specific elicitation |
| Alan Cooper | *About Face* (4th ed.) | Persona definition, goal-directed requirements |
| Clayton Christensen | *Competing Against Luck* | Job statement framing, functional/emotional/social dimensions |
| Bob Moesta | *Demand-Side Sales 101* | Four forces of progress, "tell me about the last time" technique |
| Robertson & Robertson | *Mastering the Requirements Process* (3rd ed.) | Non-functional requirements categories, fit criteria (Volere) |

---

## Purpose & Vision

When a researcher wants to test whether a specific prompting technique (such as expert grounding) produces measurably better output across different LLM providers, they want to define experiment groups with different prompts, run producer agents to generate artefacts, run reviewer agents to score those artefacts on pre-defined dimensions, and collect structured results -- so they can perform rigorous statistical analysis of the differences.

The tool automates the logistics of running controlled AI experiments: dispatching API calls with the right prompts, enforcing reviewer blindness, managing concurrency and costs, persisting state for pause/resume, and producing clean data for analysis. The researcher focuses on experimental design; the tool handles execution.

> Motivated by the Grounded Vibe Methodology experiment, which tested expert-grounded prompting across 60 dashboards with 360 reviews. That experiment was run manually through Claude Code. This tool generalises and automates the pattern.

---

## Target User

**Quinn** -- a technical researcher who designs controlled experiments to evaluate AI output quality. Comfortable with Python, YAML configuration, statistical analysis, and LLM APIs. Runs experiments from the command line. Analyses results in Python or R. Wants the experiment execution to be reliable, resumable, and cost-aware so the research focus stays on experimental design and interpretation, not on API plumbing.

---

## Experiment Definition

**ED-1** **[MUST]**
An experiment is defined in a YAML configuration file that specifies all parameters needed to run the experiment without further user input.

**ED-2** **[MUST]**
Each experiment defines one or more **producer groups**. Each group has its own complete prompt text (not a template or override -- fully independent prompts per group), a sample size (number of artefacts to generate), and an LLM provider/model to use.

**ED-3** **[MUST]**
Each experiment defines one or more **review configurations**. Each review configuration specifies: the review prompt (including scoring dimensions and rubric), the number of independent reviewers per artefact, and the LLM provider/model to use for reviewing.

**ED-4** **[MUST]**
The experiment config specifies the expected structured output format for review scores so the tool can parse results automatically. The format must be defined in the config, not hard-coded.

> The original experiment used a `SCORES:` block with `key: value` lines. The tool should support defining arbitrary score field names and types in the config.

**ED-5** **[MUST]**
The default LLM provider/model is set at the experiment level. Individual producer groups and review configurations can override the provider/model, enabling cross-model experiments within a single run.

**ED-6** **[SHOULD]**
The experiment config supports a human-readable name and description for documentation and result identification.

**ED-7** **[SHOULD]**
The tool validates the experiment config before execution, reporting errors (missing required fields, invalid provider names, malformed prompts) before any API calls are made.

---

## LLM Providers

**LP-1** **[MUST]**
Support Anthropic (Claude), OpenAI (GPT), and Google (Gemini) as LLM providers.

**LP-2** **[MUST]**
Provider credentials are read from environment variables: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_API_KEY`.

**LP-3** **[MUST]**
The experiment config specifies the model identifier (e.g., `claude-sonnet-4-6`, `gpt-4o`, `gemini-2.5-pro`) per group or at the experiment level.

**LP-4** **[SHOULD]**
Adding support for a new LLM provider requires implementing a provider adapter with a consistent interface, without modifying the core experiment execution logic.

> Wiegers: this is a maintainability requirement. The architecture should isolate provider-specific code behind a common interface.

---

## Execution Pipeline

### Phase Commands

**EP-1** **[MUST]**
The pipeline consists of separate CLI commands for each phase: **generate** (run producer agents), **review** (run reviewer agents), and **extract** (parse scores into structured output). Each command can be run independently.

**EP-2** **[MUST]**
The `generate` phase sends each producer group's prompt to the configured LLM provider, once per sample, and stores each response as a separate artefact file.

**EP-3** **[MUST]**
The `review` phase sends each artefact to the configured reviewer LLM with the review prompt and scoring rubric. Each artefact is reviewed by the configured number of independent reviewers. Each review is a separate API call with no shared context between reviewers.

**EP-4** **[MUST]**
The `extract` phase parses all review responses according to the score format defined in the experiment config and produces a CSV file with one row per review, columns for each scoring dimension, plus artefact identifier and reviewer number.

### Reviewer Blindness

**EP-5** **[MUST]**
The review phase must not include any group identifier, group label, producer prompt, or other metadata that would reveal which group an artefact belongs to in the reviewer's prompt context. Reviewers see only the artefact content and the review rubric.

**EP-6** **[MUST]**
Artefacts are presented to reviewers in a shuffled order, not grouped by producer group. The shuffle mapping is persisted so results can be unblinded after review.

### Concurrency and Execution Control

**EP-7** **[MUST]**
The maximum number of concurrent API calls is configurable per provider in the experiment config.

**EP-8** **[MUST]**
The user can **pause** a running experiment, which completes in-flight API calls and persists current state. The user can **resume** a paused experiment, which picks up from the last completed item. The user can **stop** an experiment, which aborts in-flight calls and persists state up to the last completed item.

**EP-9** **[MUST]**
Experiment state (which artefacts have been generated, which reviews have been completed) is persisted to disk so that resume works after the process exits, including after a crash, rate limit exhaustion, or budget limit hit.

> This addresses the user's scenario: hitting a provider's session rate limit, waiting for it to refresh, then resuming exactly where the experiment left off.

**EP-10** **[MUST]**
When an API call fails, the tool retries with exponential backoff (configurable retry count). If retries are exhausted, the experiment pauses and reports the failure. The user can investigate and resume.

**EP-11** **[MUST]**
When a producer or reviewer returns empty content, a safety refusal, or an unparseable response, the tool retries once with the same prompt. If the retry also fails, the experiment pauses with a diagnostic message identifying the artefact and failure type.

**EP-12** **[SHOULD]**
Producer group and review configuration prompts support separate `system_prompt` and `user_prompt` fields. Providers that support system messages send them as the system role; providers that do not concatenate the system prompt before the user prompt.

**EP-13** **[COULD]**
The tool streams API responses and displays incremental output during generation, providing real-time progress feedback for long-running artefact production.

**EP-14** **[SHOULD]**
During execution, the tool displays progress: items completed, items remaining, and cumulative cost so far.

---

## Cost Management

**CM-1** **[MUST]**
The experiment config supports a **budget limit** in USD. The tool tracks cumulative cost from API response token usage. When streaming is active, cost is tracked in real-time as tokens arrive, allowing the tool to abort a stream mid-response if the budget threshold is reached. When not streaming, cost is checked after each completed call and the experiment pauses if the budget is exceeded.

**CM-2** **[MUST]**
Cost tracking is persisted as part of experiment state so that resumed experiments continue from the accumulated cost, not from zero.

**CM-3** **[SHOULD]**
When the experiment pauses due to budget limit, the tool reports the current cost, remaining work, and estimated cost to complete.

**CM-4** **[SHOULD]**
The tool reports a cost summary at the end of each phase showing total tokens used and estimated cost per provider.

---

## Data Output

**DO-1** **[MUST]**
The `extract` command produces a CSV file with one row per review. Columns include: artefact identifier, reviewer number, each scoring dimension defined in the config, and the overall score.

**DO-2** **[MUST]**
The extract command produces a separate **group mapping file** that maps each artefact identifier to its producer group. This is the unblinding key.

**DO-3** **[SHOULD]**
Raw artefacts (producer outputs) and raw reviews (reviewer responses) are stored as individual files in the experiment output directory, preserving the full text for manual inspection.

**DO-4** **[SHOULD]**
The experiment output directory structure is self-contained: config, state, artefacts, reviews, and extracted data all live under a single experiment directory that can be archived or shared.

**DO-5** **[COULD]**
When multiple review configurations are used, the extract command produces a separate CSV per review configuration, clearly labelled.

---

## Audit Trail

**AU-1** **[MUST]**
The tool produces an append-only audit log for each experiment run that records every API call, including: item identifier, provider, model, prompt hash, timestamps (start/end), token counts, and cost.

**AU-2** **[MUST]**
The audit log records a SHA-256 hash of the experiment config at experiment start and on each resume, enabling verification that the experiment was run with the claimed configuration.

**AU-3** **[MUST]**
For each review API call, the audit log records a blindness verification flag confirming the reviewer prompt was constructed without group identifiers.

**AU-4** **[SHOULD]**
The audit log records all errors, retries, pauses, and resumes with timestamps and reasons, providing a complete timeline of experiment execution.

**AU-5** **[SHOULD]**
The audit log records prompt hashes (SHA-256) that can be verified against the stored artefact and review files, proving the files contain the actual API responses.

---

## Assumptions

- **Single user system** -- no multi-tenancy, no authentication, no concurrent users.
- **Network access available** -- the tool requires internet access to reach LLM provider APIs.
- **API keys pre-configured** -- the user has valid API keys for the providers they want to use, set as environment variables before running the tool.
- **Python 3.10+** -- the target environment supports modern Python.
- **Statistical analysis done externally** -- the tool produces clean data files; the user performs analysis in their preferred tool (Python/scipy, R, or an LLM).
- **Text-based artefacts** -- all producer outputs are text that can be stored as files and included in reviewer prompts. Binary artefacts (images, audio) are out of scope.

---

## Constraints

- **API rate limits** -- each LLM provider imposes rate limits. The tool must respect these through configurable concurrency and retry-with-backoff.
- **API cost** -- experiments can be expensive. The budget limit mechanism is a hard constraint, not a suggestion.
- **Context window limits** -- reviewer prompts include the full artefact text. Very large artefacts may exceed a model's context window. The tool does not chunk or summarise artefacts; the user must design prompts and artefact sizes that fit within the target model's limits.

---

## Out of Scope

- **Built-in statistical analysis** -- no ANOVA, no effect sizes, no report generation. Data export only.
- **Web UI** -- CLI only. No browser-based interface for defining or monitoring experiments.
- **Cross-run comparison** -- each experiment run is independent. Comparing results across runs is done manually with the exported CSVs.
- **Criteria generation** -- review dimensions and rubrics are always pre-defined by the user. No automated criteria derivation from agent consensus.
- **Binary artefacts** -- images, audio, video as producer outputs.
- **Model parameter tuning** -- no control over temperature, top_p, or seed values. The tool uses provider defaults.
- **Multi-user collaboration** -- no shared experiment state, no access control.

---

## Open Questions

All open questions have been resolved during elicitation.

---

## Requirements Index

| ID | Domain | Summary | Priority |
|----|--------|---------|----------|
| ED-1 | Experiment Definition | Experiment defined in YAML config file | **[MUST]** |
| ED-2 | Experiment Definition | Producer groups with independent prompts, sample size, and provider | **[MUST]** |
| ED-3 | Experiment Definition | Review configurations with prompt, rubric, reviewer count, and provider | **[MUST]** |
| ED-4 | Experiment Definition | Configurable structured output format for score parsing | **[MUST]** |
| ED-5 | Experiment Definition | Default provider at experiment level with per-group override | **[MUST]** |
| ED-6 | Experiment Definition | Human-readable experiment name and description | **[SHOULD]** |
| ED-7 | Experiment Definition | Config validation before execution | **[SHOULD]** |
| LP-1 | LLM Providers | Support Anthropic, OpenAI, and Google providers | **[MUST]** |
| LP-2 | LLM Providers | Credentials from environment variables | **[MUST]** |
| LP-3 | LLM Providers | Model identifier configurable per group or experiment | **[MUST]** |
| LP-4 | LLM Providers | Extensible provider adapter interface | **[SHOULD]** |
| EP-1 | Execution Pipeline | Separate CLI commands per phase: generate, review, extract | **[MUST]** |
| EP-2 | Execution Pipeline | Generate phase sends prompts and stores artefact files | **[MUST]** |
| EP-3 | Execution Pipeline | Review phase sends artefacts to reviewers independently | **[MUST]** |
| EP-4 | Execution Pipeline | Extract phase parses scores into CSV | **[MUST]** |
| EP-5 | Execution Pipeline | No group identifiers in reviewer prompt context | **[MUST]** |
| EP-6 | Execution Pipeline | Shuffled artefact order with persisted mapping | **[MUST]** |
| EP-7 | Execution Pipeline | Configurable max concurrent API calls per provider | **[MUST]** |
| EP-8 | Execution Pipeline | Pause, resume, and stop with state persistence | **[MUST]** |
| EP-9 | Execution Pipeline | Experiment state persisted to disk for crash recovery | **[MUST]** |
| EP-10 | Execution Pipeline | Retry with backoff, pause on exhaustion | **[MUST]** |
| EP-11 | Execution Pipeline | Content refusal handling: retry once then pause | **[MUST]** |
| EP-12 | Execution Pipeline | Separate system_prompt and user_prompt fields | **[SHOULD]** |
| EP-13 | Execution Pipeline | Streaming output for real-time progress | **[COULD]** |
| EP-14 | Execution Pipeline | Progress display: completed, remaining, cost | **[SHOULD]** |
| CM-1 | Cost Management | Budget limit in USD with auto-pause | **[MUST]** |
| CM-2 | Cost Management | Cost tracking persisted across resume | **[MUST]** |
| CM-3 | Cost Management | Cost report on budget pause | **[SHOULD]** |
| CM-4 | Cost Management | Cost summary at end of each phase | **[SHOULD]** |
| DO-1 | Data Output | CSV with one row per review, configurable columns | **[MUST]** |
| DO-2 | Data Output | Group mapping file for unblinding | **[MUST]** |
| DO-3 | Data Output | Raw artefacts and reviews stored as files | **[SHOULD]** |
| DO-4 | Data Output | Self-contained experiment output directory | **[SHOULD]** |
| DO-5 | Data Output | Separate CSV per review configuration | **[COULD]** |
| AU-1 | Audit Trail | Append-only audit log with API call details | **[MUST]** |
| AU-2 | Audit Trail | Config hash at start and resume | **[MUST]** |
| AU-3 | Audit Trail | Blindness verification flag per review call | **[MUST]** |
| AU-4 | Audit Trail | Error/retry/pause/resume timeline | **[SHOULD]** |
| AU-5 | Audit Trail | Prompt hashes for file verification | **[SHOULD]** |

---

## Priority Model

| Level | Meaning |
|-------|---------|
| **[MUST]** | Non-negotiable. The tool fails its purpose without this. |
| **[SHOULD]** | Expected for a usable tool. Omit only with clear justification. |
| **[COULD]** | Desirable enhancement. Include if effort is low. |
| **[WONT]** | Explicitly deferred to a future version. Not in scope for this release. |
