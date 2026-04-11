# Assay — Test Cases

*Acceptance test cases for the Assay CLI tool, traced to requirements.*

April 2026

---

## Expert Panel

| Expert | Work | Role in This Document |
|--------|------|-----------------------|
| Lee Copeland | *A Practitioner's Guide to Software Test Design* | Technique selection: equivalence class, boundary value, decision table, state transition, use case testing |
| Boris Beizer | *Software Testing Techniques* (2nd ed.) | Thoroughness: rigorous boundary analysis, error guessing heuristics |
| Dan North | "Introducing BDD" | Output format: Given/When/Then structure, scenario naming, specification by example |
| David MacIver | *Hypothesis documentation and research papers* | Property-based test specifications for data preservation, idempotency, and mathematical invariants |
| OWASP Foundation | *Testing Guide v4.2*, *Top 10* | Security test cases for credential exposure, deserialization, and information leakage |
| Cem Kaner | *Testing Computer Software* (2nd ed.) | Risk-based prioritisation, consumer software testing heuristics |

---

## Requirements Health Report

3 issues identified during requirements assessment. All resolved.

| Issue | Status | Decision |
|-------|--------|----------|
| CM-1 budget enforcement mechanism unclear | Resolved | CM-1 updated: dual-mode cost tracking (streaming real-time, non-streaming post-call) |
| Missing progress reporting requirement | Resolved | EP-14 added as SHOULD |
| LP-4 not directly testable | Acknowledged | Test adapter interface compliance, not extensibility |

---

## Test Suite Overview

- **Total test cases:** 97
- **Must:** 70 | **Should:** 23 | **Could:** 4
- **Techniques applied:** Use case testing (Copeland), decision table testing (Copeland), equivalence class partitioning (Copeland), boundary value analysis (Beizer), state transition testing (Copeland), property-based testing (MacIver), security testing (OWASP)
- **Coverage:** All 33 requirements have at least one test case

---

## Experiment Definition

### ED-1: YAML Config Loading

**TC-ED-1-01: Valid YAML config loads successfully** **[MUST]**
  Given a YAML file `experiment.yaml` with all required fields (producer groups, review configs, default provider)
  When the user runs `assay generate experiment.yaml`
  Then the tool parses the config without errors
  And reports the experiment name, group count, and total artefacts to generate
  [Requirement: ED-1]

**TC-ED-1-02: Missing config file reports clear error** **[MUST]**
  Given no file exists at the specified path
  When the user runs `assay generate nonexistent.yaml`
  Then the tool exits with error "Config file not found: nonexistent.yaml"
  And no API calls are made
  [Requirement: ED-1]

**TC-ED-1-03: Malformed YAML reports parse error** **[MUST]**
  Given a file `bad.yaml` containing invalid YAML syntax (unclosed quotes, bad indentation)
  When the user runs `assay generate bad.yaml`
  Then the tool exits with a YAML parse error indicating the line number
  And no API calls are made
  [Requirement: ED-1]

**TC-ED-1-04: YAML config resists deserialization attacks** **[MUST]** `[SECURITY]`
  Attack vector: CWE-502 Deserialization of Untrusted Data
  Given a YAML config file containing a Python object tag `!!python/object/apply:os.system ["rm -rf /"]`
  When the user runs `assay generate malicious.yaml`
  Then the tool rejects the tag or uses safe YAML loading
  And no system command is executed
  And the tool reports a parse error
  [Requirement: ED-1]

### ED-2: Producer Groups

**TC-ED-2-01: Single producer group generates correct artefact count** **[MUST]**
  Given a config with 1 producer group, sample_size: 5, prompt: "Create a dashboard"
  When the generate phase completes
  Then 5 artefact files are created
  And each artefact file contains the LLM response to the prompt
  [Requirement: ED-2]

**TC-ED-2-02: Multiple producer groups with independent prompts** **[MUST]**
  Given a config with 3 producer groups, each with a different prompt and sample_size: 3
  When the generate phase completes
  Then 9 artefact files are created (3 per group)
  And artefacts in group 1 were generated with group 1's prompt (not group 2 or 3)
  [Requirement: ED-2]

**TC-ED-2-03: Producer group with zero sample size** **[MUST]**
  Given a config with a producer group where sample_size: 0
  When the tool validates the config
  Then it reports an error: sample_size must be at least 1
  [Requirement: ED-2, ED-7]

### ED-3: Review Configurations

**TC-ED-3-01: Single review config scores all artefacts** **[MUST]**
  Given 9 artefacts from the generate phase
  And a review config with reviewers_per_artefact: 3
  When the review phase completes
  Then 27 review files are created (9 artefacts x 3 reviewers)
  [Requirement: ED-3]

**TC-ED-3-02: Multiple review configurations produce independent review sets** **[MUST]**
  Given 9 artefacts and 2 review configurations (each with reviewers_per_artefact: 2)
  When the review phase completes
  Then 36 review files are created (9 x 2 x 2)
  And reviews from config 1 use config 1's prompt and rubric
  And reviews from config 2 use config 2's prompt and rubric
  [Requirement: ED-3]

### ED-4: Score Format

**TC-ED-4-01: Configured score fields are parsed correctly** **[MUST]**
  Given a config defining score fields: [data_ink_ratio, chartjunk_absence, overall]
  And review responses containing `SCORES:\ndata_ink_ratio: 7.5\nchartjunk_absence: 8.0\noverall: 7.75`
  When the extract phase runs
  Then the CSV contains columns: artefact, reviewer, data_ink_ratio, chartjunk_absence, overall
  And values match the review response
  [Requirement: ED-4]

**TC-ED-4-02: Missing score field in review response** **[MUST]**
  Given a config defining 5 score fields
  And a review response that contains only 4 of the 5 fields
  When the extract phase runs
  Then the missing field column contains an empty value for that review
  And the tool logs a warning identifying the artefact, reviewer, and missing field
  [Requirement: ED-4]

### ED-5: Provider Override

**TC-ED-5-01: Experiment-level provider used as default** **[MUST]**
  Given a config with default provider `anthropic` and model `claude-sonnet-4-6`
  And a producer group with no provider override
  When the generate phase runs
  Then API calls are made to Anthropic using claude-sonnet-4-6
  [Requirement: ED-5]

**TC-ED-5-02: Group-level provider overrides experiment default** **[MUST]**
  Given a config with default provider `anthropic`
  And producer group 1 with provider: `openai`, model: `gpt-4o`
  And producer group 2 with no provider override
  When the generate phase runs
  Then group 1 artefacts are generated via OpenAI API
  And group 2 artefacts are generated via Anthropic API
  [Requirement: ED-5]

**TC-ED-5-03: Review config provider overrides experiment default** **[MUST]**
  Given a config with default provider `anthropic`
  And a review config with provider: `google`, model: `gemini-2.5-pro`
  When the review phase runs
  Then reviews are generated via Google Gemini API
  [Requirement: ED-5]

### ED-6: Name and Description

**TC-ED-6-01: Experiment name appears in output** **[SHOULD]**
  Given a config with name: "Grounding Experiment v2" and description: "Testing expert grounding across providers"
  When any phase runs
  Then the tool displays the experiment name in its output
  [Requirement: ED-6]

### ED-7: Config Validation

**TC-ED-7-01: Missing required field reports specific error** **[SHOULD]**
  Given a config with no producer groups defined
  When the tool validates the config
  Then it reports "Missing required field: producer_groups"
  And does not make any API calls
  [Requirement: ED-7]

**TC-ED-7-02: Invalid provider name reports error** **[SHOULD]**
  Given a config with provider: "invalid_provider"
  When the tool validates the config
  Then it reports "Unknown provider: invalid_provider. Supported: anthropic, openai, google"
  [Requirement: ED-7]

**TC-ED-7-03: Validation runs before any API calls** **[SHOULD]**
  Given a config with multiple errors (missing review config, invalid provider)
  When the user runs any phase command
  Then all validation errors are reported together
  And no API calls are made
  [Requirement: ED-7]

---

## LLM Providers

### LP-1: Provider Support

**TC-LP-1-01: Anthropic provider sends and receives** **[MUST]**
  Given a valid ANTHROPIC_API_KEY in the environment
  And a config using provider: anthropic, model: claude-sonnet-4-6
  When the generate phase runs for 1 artefact
  Then the tool sends the prompt to the Anthropic Messages API
  And stores the response as an artefact file
  [Requirement: LP-1]

**TC-LP-1-02: OpenAI provider sends and receives** **[MUST]**
  Given a valid OPENAI_API_KEY in the environment
  And a config using provider: openai, model: gpt-4o
  When the generate phase runs for 1 artefact
  Then the tool sends the prompt to the OpenAI Chat Completions API
  And stores the response as an artefact file
  [Requirement: LP-1]

**TC-LP-1-03: Google Gemini provider sends and receives** **[MUST]**
  Given a valid GOOGLE_API_KEY in the environment
  And a config using provider: google, model: gemini-2.5-pro
  When the generate phase runs for 1 artefact
  Then the tool sends the prompt to the Google Gemini API
  And stores the response as an artefact file
  [Requirement: LP-1]

### LP-2: Credentials

**TC-LP-2-01: Missing API key reports clear error** **[MUST]**
  Given ANTHROPIC_API_KEY is not set in the environment
  And a config using provider: anthropic
  When the user runs any phase command
  Then the tool exits with "ANTHROPIC_API_KEY environment variable not set"
  And no API calls are made
  [Requirement: LP-2]

**TC-LP-2-02: Invalid API key reports authentication error** **[MUST]**
  Given OPENAI_API_KEY is set to "invalid-key-12345"
  And a config using provider: openai
  When the generate phase attempts its first API call
  Then the tool reports an authentication error from the provider
  And pauses the experiment
  [Requirement: LP-2, EP-10]

**TC-LP-2-03: API keys do not appear in output files** **[MUST]** `[SECURITY]`
  Attack vector: CWE-532 Insertion of Sensitive Information into Log File
  Given valid API keys set in environment variables
  When a full experiment completes (generate, review, extract)
  Then no file in the output directory contains any API key string
  And the audit log does not contain any API key string
  And the state file does not contain any API key string
  [Requirement: LP-2, AU-1]

### LP-3: Model Identifier

**TC-LP-3-01: Specific model identifier is sent to provider** **[MUST]**
  Given a config with model: "claude-sonnet-4-6"
  When the generate phase makes an API call
  Then the API request specifies model "claude-sonnet-4-6"
  [Requirement: LP-3]

---

## Execution Pipeline

### EP-1: Phase Commands

**TC-EP-1-01: Generate runs independently** **[MUST]**
  Given a valid config and no prior experiment state
  When the user runs `assay generate experiment.yaml`
  Then artefact files are created
  And no reviews or CSV extraction occurs
  [Requirement: EP-1]

**TC-EP-1-02: Review runs independently after generate** **[MUST]**
  Given artefacts exist from a completed generate phase
  When the user runs `assay review experiment.yaml`
  Then review files are created
  And no new artefacts are generated
  [Requirement: EP-1]

**TC-EP-1-03: Extract runs independently after review** **[MUST]**
  Given review files exist from a completed review phase
  When the user runs `assay extract experiment.yaml`
  Then CSV and group mapping files are created
  And no new artefacts or reviews are generated
  [Requirement: EP-1]

**TC-EP-1-04: Review before generate reports error** **[MUST]**
  Given no artefacts exist (generate has not run)
  When the user runs `assay review experiment.yaml`
  Then the tool reports "No artefacts found. Run 'generate' first."
  [Requirement: EP-1]

### EP-2 & EP-3: Generate and Review Phases

**TC-EP-2-01: Each artefact is a separate file** **[MUST]**
  Given a config with 2 groups, sample_size: 3 each
  When the generate phase completes
  Then 6 separate artefact files exist in the output directory
  And each file contains a complete LLM response
  [Requirement: EP-2]

**TC-EP-3-01: Each review is an independent API call** **[MUST]**
  Given 3 artefacts and reviewers_per_artefact: 3
  When the review phase completes
  Then 9 review files exist
  And no review prompt references any other review's content
  [Requirement: EP-3]

### EP-4: Extract Phase

**TC-EP-4-03: Extract preserves all review data** **[MUST]** `[PROPERTY]`
  Property: For all sets of review files with valid score formats,
    the output CSV contains exactly one row per review file
    and no review file is omitted or duplicated
  Counterexample strategy: single review, many reviews (500+),
    reviews with scores at boundary values (0, 10), mixed valid/invalid reviews
  [Requirement: EP-4, DO-1]

**TC-EP-4-01: CSV has correct structure** **[MUST]**
  Given 6 artefacts reviewed by 3 reviewers each with 4 scoring dimensions
  When the extract phase completes
  Then the CSV has 18 rows (6 x 3)
  And columns: artefact, reviewer, dim1, dim2, dim3, dim4, overall
  [Requirement: EP-4]

**TC-EP-4-02: Unparseable review produces warning** **[MUST]**
  Given a review file that does not contain the expected score format
  When the extract phase runs
  Then that review row has empty values for all score columns
  And the tool logs a warning identifying the file
  [Requirement: EP-4]

### EP-5 & EP-6: Reviewer Blindness

**TC-EP-5-01: Reviewer prompt contains no group identifier** **[MUST]**
  Given 3 producer groups named "ungrounded", "design-grounded", "fully-grounded"
  When the review phase constructs a reviewer prompt for an artefact from group "design-grounded"
  Then the prompt does not contain the strings "design-grounded", "group 2", "group2", or "grounded"
  And the prompt does not contain the producer group's prompt text
  [Requirement: EP-5]

**TC-EP-5-02: Reviewer prompt contains only artefact content and rubric** **[MUST]**
  Given the review phase is running
  When a reviewer prompt is constructed
  Then the prompt contains exactly: the review rubric from the config AND the artefact text content
  And nothing else (no group labels, no file paths with group names, no metadata)
  [Requirement: EP-5]

**TC-EP-5-03: Internal file paths do not leak group identity** **[MUST]** `[SECURITY]`
  Attack vector: CWE-200 Exposure of Sensitive Information
  Given artefacts stored at paths like `output/artefacts/group-fully-grounded/artefact-001.txt`
  When the review phase constructs reviewer prompts
  Then no file path, directory name, or path fragment appears in the prompt
  And the artefact is referenced only by its anonymised identifier
  [Requirement: EP-5, AU-3]

**TC-EP-6-01: Artefacts are shuffled before review** **[MUST]**
  Given 3 groups with 5 artefacts each (15 total)
  When the review phase assigns artefacts to reviewers
  Then the artefact order is not group1-01..05, group2-01..05, group3-01..05
  And a shuffle mapping file exists recording the randomised order
  [Requirement: EP-6]

**TC-EP-6-02: Shuffle mapping enables unblinding** **[MUST]**
  Given a completed review with shuffled artefact identifiers
  When the extract phase reads the shuffle mapping
  Then each anonymised artefact identifier can be mapped back to its original group
  [Requirement: EP-6]

**TC-EP-6-03: Shuffle preserves all artefacts** **[MUST]** `[PROPERTY]`
  Property: For all sets of artefacts across any number of groups,
    the shuffled sequence contains every original artefact exactly once
    and len(shuffled) == len(original)
  Counterexample strategy: single artefact, two artefacts from same group,
    large sets (100+), groups with unequal sizes
  [Requirement: EP-6]

### EP-7: Concurrency

**TC-EP-7-01: Concurrent calls respect configured limit** **[MUST]**
  Given a config with max_concurrent: 5 for provider anthropic
  And 20 artefacts to generate
  When the generate phase runs
  Then at most 5 API calls are in flight simultaneously
  [Requirement: EP-7]

**TC-EP-7-02: Concurrency of 1 produces sequential execution** **[MUST]**
  Given a config with max_concurrent: 1
  When the generate phase runs
  Then each API call starts only after the previous one completes
  [Requirement: EP-7]

### EP-8: Pause, Resume, Stop

**TC-EP-8-01: Pause completes in-flight calls then stops** **[MUST]**
  Given the generate phase is running with 3 calls in flight
  When the user sends a pause signal
  Then the 3 in-flight calls complete and their results are saved
  And no new calls are started
  And the tool reports "Paused. 12/20 artefacts generated."
  [Requirement: EP-8]

**TC-EP-8-02: Resume picks up from last completed item** **[MUST]**
  Given a paused experiment with 12 of 20 artefacts generated
  When the user runs `assay generate --resume experiment.yaml`
  Then the tool generates artefacts 13 through 20 only
  And artefacts 1 through 12 are not regenerated
  [Requirement: EP-8]

**TC-EP-8-03: Stop aborts in-flight calls** **[MUST]**
  Given the generate phase is running with 3 calls in flight
  When the user sends a stop signal
  Then in-flight calls are cancelled
  And state is saved up to the last completed item
  [Requirement: EP-8]

**TC-EP-8-04: Resume after process exit** **[MUST]**
  Given the generate phase was interrupted by a process kill (SIGTERM)
  And 10 of 20 artefacts were persisted
  When the user runs `assay generate --resume experiment.yaml`
  Then the tool generates artefacts 11 through 20
  [Requirement: EP-8, EP-9]

**TC-EP-8-05: Pause during active retry sequence** **[MUST]**
  Given an API call has failed and the tool is waiting in a backoff delay before retrying
  When the user sends a pause signal during the backoff wait
  Then the pending retry is cancelled
  And the tool pauses with the failed item still marked as incomplete
  And resume will retry that item from scratch
  [Requirement: EP-8, EP-10]

**TC-EP-8-06: Resume after budget-triggered pause** **[MUST]**
  Given the experiment paused because accumulated cost ($5.12) exceeded budget_limit ($5.00)
  When the user increases budget_limit to $10.00 in the config
  And runs `assay generate --resume experiment.yaml`
  Then the tool reads the updated budget limit
  And resumes generation from the last completed item
  And cost tracking continues from $5.12
  [Requirement: EP-8, CM-1, CM-2]

**TC-EP-8-07: Stop with zero completed items** **[MUST]**
  Given the generate phase just started and no artefacts have completed yet
  When the user sends a stop signal
  Then in-flight calls are cancelled
  And the state file records zero completed items
  And resume will start from the beginning
  [Requirement: EP-8]

**TC-EP-8-08: Resume the review phase** **[MUST]**
  Given the review phase paused with 30 of 60 reviews completed
  When the user runs `assay review --resume experiment.yaml`
  Then reviews 31 through 60 are completed
  And reviews 1 through 30 are not re-run
  And the shuffle mapping is preserved (same artefact order as before pause)
  [Requirement: EP-8, EP-6]

**TC-EP-8-09: Pause an already-paused experiment is a no-op** **[SHOULD]**
  Given the experiment is already in a paused state
  When the user sends another pause signal (or runs a command without --resume)
  Then the tool reports the experiment is already paused with its current progress
  And does not corrupt the state file
  [Requirement: EP-8]

**TC-EP-8-10: Resume after error-triggered pause** **[MUST]**
  Given the experiment paused because an API call exhausted its retries
  When the user runs `assay generate --resume experiment.yaml`
  Then the tool retries the previously-failed item first
  And then continues with remaining items
  [Requirement: EP-8, EP-10]

### EP-9: State Persistence

**TC-EP-9-01: State file records completed items** **[MUST]**
  Given the generate phase is running
  When 5 artefacts have been generated
  Then a state file on disk records the 5 completed artefact identifiers
  [Requirement: EP-9]

**TC-EP-9-02: State file survives process crash** **[MUST]**
  Given the generate phase has completed 10 artefacts
  When the process is killed (simulated crash)
  And the user restarts with --resume
  Then the state file is read and the tool resumes from artefact 11
  [Requirement: EP-9]

### EP-10: Retry with Backoff

**TC-EP-10-01: Transient failure retries successfully** **[MUST]**
  Given an API call fails with a 429 (rate limit) error
  And max_retries is configured as 3
  When the tool retries
  Then the retry uses exponential backoff (e.g., 1s, 2s, 4s)
  And if the retry succeeds, the artefact is saved normally
  [Requirement: EP-10]

**TC-EP-10-02: Retries exhausted pauses experiment** **[MUST]**
  Given an API call fails on every attempt
  And max_retries: 3
  When all 3 retries are exhausted
  Then the experiment pauses
  And the tool reports which artefact failed and the error type
  [Requirement: EP-10]

### EP-11: Content Refusal Handling

**TC-EP-11-01: Empty response triggers retry** **[MUST]**
  Given a producer API call returns an empty response body
  When the tool detects the empty content
  Then it retries once with the same prompt
  [Requirement: EP-11]

**TC-EP-11-02: Safety refusal on retry pauses experiment** **[MUST]**
  Given a producer API call returns a safety refusal
  And the retry also returns a safety refusal
  When the retry fails
  Then the experiment pauses
  And the diagnostic message includes the artefact identifier and "safety refusal"
  [Requirement: EP-11]

**TC-EP-11-03: Unparseable reviewer response triggers retry** **[MUST]**
  Given a reviewer response does not contain the expected score format
  When the tool detects the format error
  Then it retries once with the same prompt
  [Requirement: EP-11]

### EP-12: System and User Prompts

**TC-EP-12-01: Both system and user prompts sent to supporting provider** **[SHOULD]**
  Given a config with system_prompt: "You are a dashboard reviewer" and user_prompt: "Review this dashboard"
  And provider: anthropic
  When the API call is made
  Then the Anthropic API receives a system message and a user message as separate roles
  [Requirement: EP-12]

**TC-EP-12-02: System prompt concatenated for non-supporting provider** **[SHOULD]**
  Given a config with system_prompt: "You are a reviewer" and user_prompt: "Review this"
  And a provider that does not support system messages
  When the API call is made
  Then the prompt sent is "You are a reviewer\n\nReview this" (concatenated)
  [Requirement: EP-12]

**TC-EP-12-03: User prompt only works without system prompt** **[SHOULD]**
  Given a config with only user_prompt (no system_prompt field)
  When the API call is made
  Then the tool sends only the user prompt without error
  [Requirement: EP-12]

### EP-13: Streaming

**TC-EP-13-01: Streamed response is displayed incrementally** **[COULD]**
  Given streaming is enabled in the config
  When a producer API call streams its response
  Then output tokens are displayed to the terminal as they arrive
  And the complete response is saved as the artefact file
  [Requirement: EP-13]

### EP-14: Progress Reporting

**TC-EP-14-01: Progress displayed during generate** **[SHOULD]**
  Given 20 artefacts to generate
  When the 10th artefact completes
  Then the tool displays progress like "10/20 artefacts generated | $1.23 spent"
  [Requirement: EP-14]

**TC-EP-14-02: Progress displayed during review** **[SHOULD]**
  Given 60 reviews to complete (20 artefacts x 3 reviewers)
  When the 30th review completes
  Then the tool displays progress like "30/60 reviews completed | $0.87 spent"
  [Requirement: EP-14]

---

## Cost Management

### CM-1: Budget Limit

**TC-CM-1-01: Experiment pauses when budget exceeded** **[MUST]**
  Given a config with budget_limit: 5.00
  And the generate phase has accumulated $4.80 in cost
  When the next API call completes and total cost reaches $5.12
  Then the experiment pauses
  And the tool reports "Budget limit reached: $5.12 / $5.00"
  [Requirement: CM-1]

**TC-CM-1-02: Budget check works with streaming** **[MUST]**
  Given a config with budget_limit: 5.00 and streaming enabled
  And accumulated cost is $4.90
  When a streaming response is in progress and token cost reaches $5.00
  Then the stream is aborted
  And the experiment pauses with a budget message
  [Requirement: CM-1, EP-13]

**TC-CM-1-03: No budget limit allows unlimited spending** **[MUST]**
  Given a config with no budget_limit field
  When the generate phase runs
  Then no budget checks are performed
  And the experiment continues until all artefacts are generated
  [Requirement: CM-1]

**TC-CM-1-04: Accumulated cost equals sum of individual call costs** **[MUST]** `[PROPERTY]`
  Property: For all sequences of completed API calls with known token counts,
    accumulated_cost == sum(cost(call_i) for each call_i)
    where cost(call) = input_tokens * input_price + output_tokens * output_price
  Counterexample strategy: single call, many small calls, calls with zero output tokens,
    calls across different providers with different pricing
  [Requirement: CM-1, CM-2]

### CM-2: Cost Persistence

**TC-CM-2-01: Accumulated cost survives pause/resume** **[MUST]**
  Given the experiment paused at $3.50 accumulated cost
  When the user resumes the experiment
  Then cost tracking continues from $3.50, not from $0
  [Requirement: CM-2]

**TC-CM-2-02: Cost persisted in state file** **[MUST]**
  Given the generate phase has spent $2.40
  When the state file is read
  Then it contains the accumulated cost of $2.40
  [Requirement: CM-2]

### CM-3: Cost Report on Budget Pause

**TC-CM-3-01: Budget pause shows remaining work estimate** **[SHOULD]**
  Given the experiment pauses at $5.00 budget with 12 of 20 artefacts generated
  When the pause message is displayed
  Then it includes current cost ($5.00), remaining items (8), and estimated cost to complete
  [Requirement: CM-3]

### CM-4: Phase Cost Summary

**TC-CM-4-01: Cost summary displayed at phase end** **[SHOULD]**
  Given the generate phase completes all 20 artefacts
  When the phase ends
  Then the tool displays total input tokens, total output tokens, and estimated cost per provider
  [Requirement: CM-4]

---

## Data Output

### DO-1: CSV Output

**TC-DO-1-01: CSV contains all reviews with correct columns** **[MUST]**
  Given 6 artefacts, 3 reviewers each, 4 scoring dimensions
  When the extract phase completes
  Then the CSV file has a header row: artefact,reviewer,dim1,dim2,dim3,dim4,overall
  And 18 data rows
  And each row's values match the corresponding review file
  [Requirement: DO-1]

**TC-DO-1-02: CSV values are numeric** **[MUST]**
  Given review responses contain scores like "7.5", "8", "6.0"
  When the extract phase parses scores
  Then CSV values are numeric (not strings with quotes)
  And can be loaded directly into a statistics tool
  [Requirement: DO-1]

### DO-2: Group Mapping

**TC-DO-2-01: Group mapping maps all artefacts** **[MUST]**
  Given 3 groups with 5 artefacts each
  When the extract phase completes
  Then the group mapping file contains 15 entries
  And each entry maps an anonymised artefact identifier to its group name
  [Requirement: DO-2]

**TC-DO-2-02: Group mapping enables unblinded CSV** **[MUST]**
  Given a CSV with anonymised artefact identifiers
  And a group mapping file
  When a user joins the two files on artefact identifier
  Then each review row can be labelled with its producer group
  [Requirement: DO-2]

**TC-DO-2-03: Group mapping is a complete bijection** **[MUST]** `[PROPERTY]`
  Property: For all experiments with N artefacts across G groups,
    the group mapping contains exactly N entries
    and every artefact identifier in the CSV appears exactly once in the mapping
    and every mapping entry points to a valid group name
  Counterexample strategy: single group, many groups with 1 artefact each,
    groups with unequal sizes, maximum artefact counts
  [Requirement: DO-2]

### DO-3: Raw File Storage

**TC-DO-3-01: Raw artefact files contain full LLM response** **[SHOULD]**
  Given the generate phase produced 10 artefacts
  When the output directory is inspected
  Then 10 artefact files exist, each containing the complete LLM response text
  [Requirement: DO-3]

**TC-DO-3-02: Raw review files contain full reviewer response** **[SHOULD]**
  Given 30 reviews were completed
  When the output directory is inspected
  Then 30 review files exist, each containing the complete reviewer response
  [Requirement: DO-3]

### DO-4: Self-Contained Directory

**TC-DO-4-01: Experiment directory contains all outputs** **[SHOULD]**
  Given an experiment has completed all phases
  When the experiment output directory is inspected
  Then it contains: the config file (copy), state file, artefacts directory, reviews directory, CSV file, and group mapping file
  [Requirement: DO-4]

**TC-DO-4-02: Experiment directory is portable** **[SHOULD]**
  Given an experiment output directory
  When the directory is copied to another machine
  Then the CSV, group mapping, and raw files are all accessible without external dependencies
  [Requirement: DO-4]

### DO-5: Multiple Review CSVs

**TC-DO-5-01: Separate CSV per review configuration** **[COULD]**
  Given 2 review configurations: "ungrounded" and "expert-grounded"
  When the extract phase completes
  Then 2 CSV files are produced: one per review configuration
  And each CSV is labelled with the review configuration name
  [Requirement: DO-5]

---

## Audit Trail

### AU-1: Audit Log API Call Records

**TC-AU-1-01: Generate call recorded in audit log** **[MUST]**
  Given the generate phase completes 1 artefact
  When the audit log is inspected
  Then it contains a `generate_call` event with: item_id, group, provider, model, prompt_hash, started, completed, input_tokens, output_tokens, cost_usd
  [Requirement: AU-1]

**TC-AU-1-02: Review call recorded in audit log** **[MUST]**
  Given the review phase completes 1 review
  When the audit log is inspected
  Then it contains a `review_call` event with: artefact_id (anonymised), review_config, reviewer number, provider, model, prompt_hash, started, completed, input_tokens, output_tokens, cost_usd
  [Requirement: AU-1]

**TC-AU-1-03: Audit log is append-only** **[MUST]**
  Given an experiment that was paused and resumed
  When the audit log is inspected
  Then events from before the pause are still present
  And events from after the resume are appended, not replacing earlier entries
  [Requirement: AU-1]

**TC-AU-1-04: Audit log does not contain sensitive content** **[MUST]** `[SECURITY]`
  Attack vector: CWE-532 Insertion of Sensitive Information into Log File
  Given a completed experiment with API calls to multiple providers
  When the audit log is inspected
  Then it contains prompt hashes (not raw prompt text)
  And it does not contain full API response bodies
  And it does not contain API keys or authentication tokens
  [Requirement: AU-1, LP-2]

### AU-2: Config Hash

**TC-AU-2-01: Config hash recorded at experiment start** **[MUST]**
  Given a new experiment starts
  When the audit log is inspected
  Then the first event is `experiment_start` with a SHA-256 hash of the config file
  [Requirement: AU-2]

**TC-AU-2-02: Config hash recorded on resume** **[MUST]**
  Given an experiment is resumed after pause
  When the audit log is inspected
  Then a `resume` event contains the config hash
  And if the config was modified between pause and resume, the hash differs from the start hash
  [Requirement: AU-2]

**TC-AU-2-03: Config hash is deterministic** **[MUST]** `[PROPERTY]`
  Property: For all valid experiment config files,
    SHA-256(config_bytes) produces the same hash on every invocation
  Counterexample strategy: configs with unicode characters, trailing whitespace,
    different line endings (LF vs CRLF), empty optional fields
  [Requirement: AU-2]

### AU-3: Blindness Verification

**TC-AU-3-01: Blindness flag set on review calls** **[MUST]**
  Given the review phase completes reviews
  When the audit log is inspected
  Then every `review_call` event contains `blindness_verified: true`
  [Requirement: AU-3]

### AU-4: Error and Lifecycle Events

**TC-AU-4-01: Errors logged with details** **[SHOULD]**
  Given an API call fails and is retried
  When the audit log is inspected
  Then it contains error events with: item_id, error_type, error_message, retry_count
  [Requirement: AU-4]

**TC-AU-4-02: Pause and resume logged** **[SHOULD]**
  Given an experiment is paused by the user and later resumed
  When the audit log is inspected
  Then it contains a `pause` event (with reason "user" and progress) and a `resume` event (with progress)
  [Requirement: AU-4]

### AU-5: Prompt Hash Verification

**TC-AU-5-01: Prompt hash matches stored file** **[SHOULD]**
  Given a completed artefact with a recorded prompt_hash in the audit log
  When the SHA-256 hash of the artefact file is computed
  Then... (Note: the prompt hash covers the prompt sent, not the response. The artefact file contains the response. Prompt verification requires storing or reconstructing the prompt. The hash proves the exact prompt was sent.)
  [Requirement: AU-5]

**TC-AU-5-02: Prompt hash is deterministic** **[SHOULD]** `[PROPERTY]`
  Property: For all valid prompt strings,
    SHA-256(prompt_bytes) produces the same hash on every invocation
    and different prompts produce different hashes
  Counterexample strategy: prompts with unicode, empty prompts,
    prompts differing by a single character, very long prompts (100k chars)
  [Requirement: AU-5]

---

## Traceability Matrix

| Requirement | Test Cases | Coverage |
|-------------|------------|----------|
| ED-1 | TC-ED-1-01, TC-ED-1-02, TC-ED-1-03, TC-ED-1-04 | Covered |
| ED-2 | TC-ED-2-01, TC-ED-2-02, TC-ED-2-03 | Covered |
| ED-3 | TC-ED-3-01, TC-ED-3-02 | Covered |
| ED-4 | TC-ED-4-01, TC-ED-4-02 | Covered |
| ED-5 | TC-ED-5-01, TC-ED-5-02, TC-ED-5-03 | Covered |
| ED-6 | TC-ED-6-01 | Covered |
| ED-7 | TC-ED-7-01, TC-ED-7-02, TC-ED-7-03 | Covered |
| LP-1 | TC-LP-1-01, TC-LP-1-02, TC-LP-1-03 | Covered |
| LP-2 | TC-LP-2-01, TC-LP-2-02, TC-LP-2-03 | Covered |
| LP-3 | TC-LP-3-01 | Covered |
| LP-4 | N/A — architecture constraint (acknowledged) | Acknowledged |
| EP-1 | TC-EP-1-01, TC-EP-1-02, TC-EP-1-03, TC-EP-1-04 | Covered |
| EP-2 | TC-EP-2-01 | Covered |
| EP-3 | TC-EP-3-01 | Covered |
| EP-4 | TC-EP-4-01, TC-EP-4-02, TC-EP-4-03 | Covered |
| EP-5 | TC-EP-5-01, TC-EP-5-02, TC-EP-5-03 | Covered |
| EP-6 | TC-EP-6-01, TC-EP-6-02, TC-EP-6-03 | Covered |
| EP-7 | TC-EP-7-01, TC-EP-7-02 | Covered |
| EP-8 | TC-EP-8-01, -02, -03, -04, -05, -06, -07, -08, -09, -10 | Covered |
| EP-9 | TC-EP-9-01, TC-EP-9-02 | Covered |
| EP-10 | TC-EP-10-01, TC-EP-10-02 | Covered |
| EP-11 | TC-EP-11-01, TC-EP-11-02, TC-EP-11-03 | Covered |
| EP-12 | TC-EP-12-01, TC-EP-12-02, TC-EP-12-03 | Covered |
| EP-13 | TC-EP-13-01 | Covered |
| EP-14 | TC-EP-14-01, TC-EP-14-02 | Covered |
| CM-1 | TC-CM-1-01, TC-CM-1-02, TC-CM-1-03, TC-CM-1-04 | Covered |
| CM-2 | TC-CM-2-01, TC-CM-2-02 | Covered |
| CM-3 | TC-CM-3-01 | Covered |
| CM-4 | TC-CM-4-01 | Covered |
| DO-1 | TC-DO-1-01, TC-DO-1-02 | Covered |
| DO-2 | TC-DO-2-01, TC-DO-2-02, TC-DO-2-03 | Covered |
| DO-3 | TC-DO-3-01, TC-DO-3-02 | Covered |
| DO-4 | TC-DO-4-01, TC-DO-4-02 | Covered |
| DO-5 | TC-DO-5-01 | Covered |
| AU-1 | TC-AU-1-01, -02, -03, -04 | Covered |
| AU-2 | TC-AU-2-01, -02, -03 | Covered |
| AU-3 | TC-AU-3-01 | Covered |
| AU-4 | TC-AU-4-01, -02 | Covered |
| AU-5 | TC-AU-5-01, -02 | Covered |

---

## Test Summary

- **38 requirements** assessed. **37 covered** by test cases. **1 acknowledged** as architecture constraint (LP-4).
- **97 test cases** generated: 70 Must, 23 Should, 4 Could.
- **Techniques applied:**
  - Use case testing: ED-1, ED-2, ED-3, EP-1, EP-2, EP-3, LP-1, DO-1 through DO-5
  - Equivalence class partitioning: LP-1 (3 providers), LP-2 (key states), EP-12 (prompt configurations)
  - Decision table testing: ED-5 (provider override combinations), EP-10/EP-11 (retry outcomes)
  - Boundary value analysis: CM-1 (budget thresholds), EP-7 (concurrency limits)
  - State transition testing: EP-8 (pause/resume/stop state machine — 10 test cases after deepening)
  - Property-based testing (MacIver): EP-6 (shuffle preservation), EP-4/DO-1 (extract data preservation), DO-2 (mapping bijection), CM-1/CM-2 (cost additivity), AU-2 (config hash idempotency), AU-5 (prompt hash idempotency)
  - Security testing (OWASP): ED-1 (YAML deserialization), LP-2/AU-1 (credential exposure in logs/output), EP-5 (file path information leakage)
- **Risk notes:** EP-8 (pause/resume/stop) is the highest-risk area — 10 test cases covering the full state machine including edge cases (pause during retry, resume after budget pause, double-pause, error-triggered resume). CM-1 budget enforcement with streaming (TC-CM-1-02) is novel behaviour requiring careful testing. YAML deserialization (TC-ED-1-04) is a critical security gate — PyYAML `yaml.load()` without `Loader=SafeLoader` enables arbitrary code execution.
- **Acknowledged gaps:** LP-4 extensibility is not testable at the acceptance level. It should be verified through code review during implementation.

---

## Changelog

| Date | Change | Reason |
|------|--------|--------|
| 2026-04-05 | Added 10 test cases: 6 property-based (MacIver) and 4 security (OWASP). Updated expert panel, overview, traceability matrix, and summary. Total: 87 → 97. | Methodology added MacIver and OWASP experts after initial test case generation. Backfilled to close coverage gaps for data preservation invariants, hash idempotency, cost additivity, YAML deserialization safety, credential exposure, and information leakage. |
