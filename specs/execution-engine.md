# Assay — Execution Engine Specification

*Pipeline phases, state management, concurrency, pause/resume/stop, cost tracking, reviewer blindness, and score extraction.*

April 2026

---

## Expert Panel

| Expert | Work | Role in This Document |
|--------|------|-----------------------|
| George Fairbanks | *Just Enough Software Architecture* | Risk-driven depth: thorough for state management, light for simple I/O |
| Michael Keeling | *Design It!* | ADR capture for engine design decisions |
| Luciano Ramalho | *Fluent Python* (2nd ed.) | Async patterns, generators for streaming, Protocol-based dispatch |
| Kent Beck | *Test-Driven Development* | Test-first for state transitions and error handling |
| Sandi Metz | *Practical Object-Oriented Design* (2nd ed.) | Mock at boundaries: mock providers, test engine logic directly |

---

## Purpose

This spec covers the core execution engine — the component that orchestrates API calls, manages state, tracks costs, and produces output. It addresses:

- EP-1 through EP-14 (Execution Pipeline)
- CM-1 through CM-4 (Cost Management)
- DO-1 through DO-5 (Data Output)

This is the highest-risk area of the system (Fairbanks). The state management and pause/resume logic is novel; everything else follows well-understood patterns.

---

## Design Decisions

### ADR-006: Experiment state machine

**Status:** Accepted

**Context:**
Each phase (generate, review) has a lifecycle: not started → running → paused → completed. Pause can be triggered by the user (signal), the budget limit, or an unrecoverable error. Resume must pick up from the last completed item. [Requirement: EP-8, EP-9]

**Decision:**
Each phase tracks its own state as a list of completed item IDs. The state file is a JSON document with this structure:

```json
{
  "experiment_id": "grounding-exp-20260403-143000",
  "generate": {
    "status": "paused",
    "completed": ["g1-01", "g1-02", "g1-03", "g2-01"],
    "failed": {"g2-02": "safety_refusal"},
    "total": 60
  },
  "review": {
    "status": "not_started",
    "completed": [],
    "failed": {},
    "total": 180
  },
  "cost": {
    "total_usd": 3.47,
    "input_tokens": 125000,
    "output_tokens": 890000,
    "by_provider": {
      "anthropic": {"usd": 2.10, "input_tokens": 80000, "output_tokens": 600000},
      "openai": {"usd": 1.37, "input_tokens": 45000, "output_tokens": 290000}
    }
  },
  "shuffle_mapping": {
    "artefact-001": "g1-01",
    "artefact-002": "g3-05",
    "..."
  }
}
```

**Consequences:**
- Resume reads the state file and skips completed items
- Failed items are retried on resume (TC-EP-8-10)
- The shuffle mapping is generated once during the first review run and persisted for consistency across pause/resume (TC-EP-8-08)
- State file is updated after each completed item via atomic write (write to `.state.json.tmp`, then `os.rename()`)

---

### ADR-007: Signal handling for pause and stop

**Status:** Accepted

**Context:**
The user needs to pause (graceful) or stop (immediate) a running experiment from the terminal. [Requirement: EP-8]

**Decision:**
- **SIGINT (Ctrl+C once)** = pause. Set a flag that the event loop checks before dispatching new calls. In-flight calls complete. State is saved.
- **SIGINT (Ctrl+C twice within 2 seconds)** = stop. Cancel in-flight calls via `asyncio.Task.cancel()`. Save state up to last completed item.
- **SIGTERM** = same as stop (process is being killed).

The pause flag is an `asyncio.Event` that the task dispatcher checks before starting each new call.

**Consequences:**
- Single Ctrl+C is graceful: "Pausing... completing 3 in-flight calls"
- Double Ctrl+C is immediate: "Stopping... cancelling in-flight calls"
- SIGTERM from OS process manager works correctly
- The `--resume` flag on CLI commands triggers resume logic

---

### ADR-008: Concurrency model

**Status:** Accepted

**Context:**
Configurable max concurrent API calls per provider. [Requirement: EP-7]

**Decision:**
Use `asyncio.Semaphore` per provider, sized to the configured `max_concurrent` value. All API calls acquire the semaphore before execution.

```python
# Pseudocode
semaphores: dict[str, asyncio.Semaphore] = {
    provider: asyncio.Semaphore(limit)
    for provider, limit in config.concurrency.items()
}

async def dispatch(provider: str, task: Callable) -> Result:
    async with semaphores[provider]:
        return await task()
```

Work items are fed to a task pool via `asyncio.TaskGroup` (Python 3.11+). The pause flag is checked before each new task dispatch.

**Consequences:**
- Concurrency is per-provider, not global. Anthropic at 5 and OpenAI at 10 can run simultaneously.
- The semaphore naturally handles backpressure.
- `asyncio.TaskGroup` propagates exceptions cleanly.

---

## Pipeline Phases

### Generate Phase

**Entry:** `assay generate experiment.yaml [--resume]`

**Flow:**
1. Load and validate config (ConfigError on failure)
2. If `--resume`: load state file, determine remaining items
3. If not resume: create experiment output directory, copy config, initialise state
4. For each producer group, for each sample (1..sample_size):
   - Check pause flag → if set, save state and exit
   - Check budget → if exceeded, save state and exit with BudgetExceededError
   - Acquire provider semaphore
   - Call `provider.generate()` or `provider.generate_stream()`
   - On success: save artefact file, update state (add to completed), update cost
   - On failure: retry with backoff (EP-10). On content error: retry once (EP-11). If exhausted: save state, record in failed, exit with diagnostic
5. On completion: report cost summary (CM-4), set status to "completed"

**Artefact naming:**
Internal IDs use group-qualified names: `{group_name}-{nn}` (e.g., `ungrounded-01`, `design-grounded-15`). These are the source-of-truth identifiers stored in the state file.

[Requirement: EP-2, EP-7, EP-8, EP-9, EP-10, EP-11, CM-1, CM-2]
[Test: TC-EP-2-01, TC-EP-8-01 through -10, TC-EP-9-01, -02, TC-CM-1-01 through -03]

### Review Phase

**Entry:** `assay review experiment.yaml [--resume]`

**Flow:**
1. Load config and state. Verify generate phase is complete (EP-1-04 error if not).
2. If first run (not resume):
   - Build shuffle mapping: assign anonymised IDs (`artefact-001` through `artefact-{N}`) in random order. Persist to state file. (EP-6)
3. If resume: load existing shuffle mapping from state.
4. For each review config, for each artefact (in shuffled order), for each reviewer (1..reviewers_per_artefact):
   - Check pause flag and budget (same as generate)
   - Build reviewer prompt: review rubric + artefact content. **No group identifiers, no producer prompt, no metadata.** (EP-5)
   - Call `provider.generate()` with the reviewer prompt
   - On success: save review file, update state, update cost
   - On failure: same retry/pause logic as generate
5. On completion: report cost summary, set status to "completed"

**Reviewer prompt construction (EP-5 — critical for methodological integrity):**

```python
def build_reviewer_prompt(review_config: ReviewConfig, artefact_content: str) -> str:
    """Build the prompt sent to a reviewer.
    
    MUST NOT include: group name, group index, producer prompt, 
    original filename, or any other metadata that could reveal 
    which group the artefact belongs to.
    """
    parts = []
    if review_config.system_prompt:
        # system_prompt handled separately via EP-12
        pass
    parts.append(review_config.user_prompt)
    parts.append("\n---\n")
    parts.append(artefact_content)
    return "\n".join(parts)
```

[Requirement: EP-3, EP-5, EP-6, EP-12]
[Test: TC-EP-3-01, TC-EP-5-01, -02, TC-EP-6-01, -02]

### Extract Phase

**Entry:** `assay extract experiment.yaml`

**Flow:**
1. Load config and state. Verify review phase is complete.
2. For each review file:
   - Read the file content
   - Find the score header (from config: `score_format.header`, default `"SCORES:"`)
   - Parse each configured field: find `{field_name}: {value}` line, extract numeric value
   - If a field is missing: log warning, leave cell empty
   - If the file is entirely unparseable: log warning, leave all cells empty
3. Write CSV: header row + one row per review (DO-1)
4. Write group mapping CSV from shuffle mapping in state file (DO-2)
5. If multiple review configs: write separate CSV per config (DO-5)

**Score parsing:**

```python
def parse_scores(content: str, score_format: ScoreFormat) -> dict[str, float | None]:
    """Parse score values from a review response."""
    scores = {}
    for field in score_format.fields:
        pattern = rf'{re.escape(field.name)}:\s*(\d+(?:\.\d+)?)'
        match = re.search(pattern, content)
        scores[field.name] = float(match.group(1)) if match else None
    return scores
```

[Requirement: EP-4, DO-1, DO-2, DO-5]
[Test: TC-EP-4-01, -02, TC-DO-1-01, -02, TC-DO-2-01, -02, TC-DO-5-01]

---

## State Management (High Risk — Fairbanks: thorough)

This is the most architecturally significant component. It must handle:
- Normal completion
- User-initiated pause (SIGINT)
- User-initiated stop (double SIGINT)
- Process crash (SIGKILL, power failure)
- Budget exhaustion
- Retry exhaustion

### State transitions

```
States: NOT_STARTED, RUNNING, PAUSED_USER, PAUSED_BUDGET, PAUSED_ERROR, COMPLETED

Transitions:
  NOT_STARTED → RUNNING         (phase command without --resume)
  RUNNING → PAUSED_USER         (SIGINT)
  RUNNING → PAUSED_BUDGET       (budget exceeded)
  RUNNING → PAUSED_ERROR        (retries exhausted)
  RUNNING → COMPLETED           (all items done)
  PAUSED_* → RUNNING            (--resume)
  
  On crash: state file reflects last atomic write.
  Resume from any PAUSED or crashed state reads completed items and continues.
```

### Atomic state writes

State is written after every completed item. The write must be atomic to prevent corruption:

```python
import json, os, tempfile

def save_state(state: ExperimentState, path: Path) -> None:
    """Atomically write state to disk."""
    data = state.to_dict()
    fd, tmp_path = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, indent=2)
        os.rename(tmp_path, str(path))
    except:
        os.unlink(tmp_path)
        raise
```

This guarantees the state file is always either the previous valid state or the new valid state — never a partial write.

### Resume logic

```python
async def resume_generate(config: ExperimentConfig, state: ExperimentState):
    completed = set(state.generate.completed)
    failed = dict(state.generate.failed)
    
    # Build full work list
    work_items = []
    for group in config.producer_groups:
        for i in range(1, group.sample_size + 1):
            item_id = f"{group.name}-{i:02d}"
            if item_id not in completed:
                work_items.append((group, item_id))
    
    # Failed items go first (TC-EP-8-10)
    failed_items = [(g, id) for g, id in work_items if id in failed]
    remaining_items = [(g, id) for g, id in work_items if id not in failed]
    work_items = failed_items + remaining_items
    
    # Continue with normal dispatch loop
    await dispatch_all(work_items, config, state)
```

[Requirement: EP-8, EP-9]
[Test: TC-EP-8-01 through -10, TC-EP-9-01, -02]

---

## Cost Tracking

### Cost accumulation

After each API call, the result includes token counts. The cost module converts these to USD:

```python
# Pricing per 1M tokens (configurable defaults)
PRICING = {
    "anthropic": {
        "claude-sonnet-4-6": {"input": 3.0, "output": 15.0},
        "claude-opus-4-6": {"input": 15.0, "output": 75.0},
    },
    "openai": {
        "gpt-4o": {"input": 2.5, "output": 10.0},
    },
    "google": {
        "gemini-2.5-pro": {"input": 1.25, "output": 10.0},
    },
}

def calculate_cost(result: GenerateResult) -> float:
    prices = PRICING.get(result.provider, {}).get(result.model, {"input": 0, "output": 0})
    return (result.input_tokens * prices["input"] + result.output_tokens * prices["output"]) / 1_000_000
```

### Budget enforcement

**Non-streaming mode:**
After each completed call, check `state.cost.total_usd >= config.budget_limit`. If exceeded, pause.

**Streaming mode (CM-1 + EP-13):**
During streaming, accumulate output token count as chunks arrive. After each chunk, check if `accumulated_cost + chunk_cost >= budget_limit`. If so, abort the stream and pause.

```python
async def generate_with_budget(provider, config, state):
    async for chunk in provider.generate_stream(...):
        state.cost.output_tokens += chunk.token_count
        current_cost = calculate_cost_from_state(state.cost)
        if config.budget_limit and current_cost >= config.budget_limit:
            raise BudgetExceededError(spent=current_cost, limit=config.budget_limit)
        yield chunk
```

### Cost persistence

Cost is part of the state file (ADR-006). It survives pause/resume. On resume, the budget check uses the persisted cost, not zero.

[Requirement: CM-1, CM-2, CM-3, CM-4]
[Test: TC-CM-1-01, -02, -03, TC-CM-2-01, -02, TC-CM-3-01, TC-CM-4-01]

---

## Retry Logic

### API error retry (EP-10)

```python
async def with_retry(fn, max_retries: int, item_id: str) -> GenerateResult:
    for attempt in range(max_retries + 1):
        try:
            return await fn()
        except ProviderError as e:
            if not e.retryable or attempt == max_retries:
                raise
            delay = 2 ** attempt  # 1s, 2s, 4s, 8s...
            logger.warning(f"{item_id}: attempt {attempt+1} failed, retrying in {delay}s")
            await asyncio.sleep(delay)
```

### Content error retry (EP-11)

Content errors (empty response, safety refusal, unparseable output) get exactly one retry:

```python
result = await with_retry(fn, max_retries=config.max_retries, item_id=item_id)
if is_content_error(result):
    logger.warning(f"{item_id}: content error ({classify_error(result)}), retrying once")
    result = await fn()  # Single retry, no backoff
    if is_content_error(result):
        raise ContentError(artefact_id=item_id, failure_type=classify_error(result))
```

[Requirement: EP-10, EP-11]
[Test: TC-EP-10-01, -02, TC-EP-11-01, -02, -03]

---

## Progress Reporting (EP-14)

During execution, display progress after each completed item:

```
[generate] 15/60 artefacts | $2.34 spent | 3 in-flight
[review]   45/180 reviews  | $1.87 spent | 5 in-flight
```

On pause: `Paused. 15/60 artefacts generated. $2.34 spent.`
On budget: `Budget limit reached: $5.12 / $5.00. 42/60 artefacts generated. Est. $2.80 to complete.`
On phase complete: `Generate complete. 60 artefacts. $4.21 total. Input: 215K tokens. Output: 1.2M tokens.`

[Requirement: EP-14, CM-3, CM-4]
[Test: TC-EP-14-01, -02, TC-CM-3-01, TC-CM-4-01]

---

## Audit Trail

An experiment must be defensible if challenged. The tool produces an audit log that proves: the correct process was followed, blindness was maintained, and the data was not tampered with.

### ADR-009: Structured audit log

**Status:** Accepted

**Context:**
If a reviewer of the experiment questions the methodology (was blindness enforced? were prompts really independent? was there contamination?), the researcher needs evidence. The raw artefact and review files prove *what* was produced, but not *how* the process was executed.

**Decision:**
The tool writes a structured audit log (`audit.jsonl`) — one JSON line per event — to the experiment output directory. The log is append-only and written at the same time as state updates.

**Audit events:**

| Event | What's Logged |
|-------|--------------|
| `experiment_start` | Config hash (SHA-256 of the YAML file), timestamp, tool version |
| `generate_call` | Item ID, group name, provider, model, prompt hash, timestamp_start, timestamp_end, token counts, cost |
| `generate_error` | Item ID, error type, error message, retry count |
| `review_call` | Anonymised artefact ID, review config name, reviewer number, provider, model, prompt hash, timestamp_start, timestamp_end, token counts, cost |
| `review_error` | Anonymised artefact ID, error type, error message, retry count |
| `shuffle_created` | SHA-256 hash of the shuffle mapping (the mapping itself is in state.json) |
| `blindness_check` | For each review call, a boolean confirming the reviewer prompt was constructed without group identifiers |
| `pause` | Reason (user/budget/error), timestamp, progress at pause |
| `resume` | Timestamp, progress at resume, config hash (to detect if config was modified between pause and resume) |
| `phase_complete` | Phase name, total items, total cost, total tokens |

**Prompt hashing:** The full prompt text is stored in the artefact/review files. The audit log stores a SHA-256 hash of the prompt, enabling verification that the prompt in the file matches what was actually sent.

**Config hash on resume:** If the user modifies the config between pause and resume (e.g., increasing budget_limit), the audit log records both the original and resumed config hashes. This makes mid-experiment changes visible.

**Consequences:**
- The audit log is a complete timeline of the experiment execution
- Combined with the raw files, it provides full reproducibility evidence
- The config hash proves the experiment was run with the claimed configuration
- The blindness check provides machine-verifiable evidence that reviewer prompts contained no group identifiers

### Audit log format

```jsonl
{"event": "experiment_start", "timestamp": "2026-04-03T14:30:00Z", "config_hash": "sha256:abc123...", "tool_version": "0.1.0"}
{"event": "generate_call", "item_id": "ungrounded-01", "group": "ungrounded", "provider": "anthropic", "model": "claude-sonnet-4-6", "prompt_hash": "sha256:def456...", "started": "2026-04-03T14:30:01Z", "completed": "2026-04-03T14:30:15Z", "input_tokens": 1200, "output_tokens": 15000, "cost_usd": 0.24}
{"event": "review_call", "artefact_id": "artefact-042", "review_config": "expert-grounded", "reviewer": 2, "provider": "anthropic", "model": "claude-sonnet-4-6", "prompt_hash": "sha256:789abc...", "blindness_verified": true, "started": "2026-04-03T15:10:22Z", "completed": "2026-04-03T15:10:35Z", "input_tokens": 18000, "output_tokens": 800, "cost_usd": 0.07}
```

---

## Testing Strategy

**High-risk areas (thorough testing):**
- State persistence and resume: test with simulated crashes, partial writes, corrupted state files
- Pause/resume state machine: test all transitions including edge cases (TC-EP-8-01 through -10)
- Budget enforcement with streaming: test threshold detection mid-stream (TC-CM-1-02)

**Medium-risk areas (standard testing):**
- Retry logic: test success-on-retry and exhaustion scenarios
- Reviewer blindness: verify prompt construction contains no group identifiers
- Score extraction: test with valid, partial, and unparseable review files

**Low-risk areas (minimal testing):**
- CSV writing: verify structure with a simple integration test
- File output: verify files are created in the right locations

**Mock strategy (Metz):**
- Mock the LLM providers (return canned responses) — these are the boundary
- Test the engine logic directly — state transitions, budget checks, retry counts, prompt construction
- For integration tests: use a fake provider that returns configurable responses (success, error, refusal, partial scores)
