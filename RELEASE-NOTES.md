# v0.1.0 — 2026-04-04

First release. All MUST requirements implemented and verified across 7 rounds of expert code review.

## What's New

- **ED-1–7**: YAML-based experiment configuration with validation before execution
- **LP-1–3**: Anthropic, OpenAI, and Google Gemini providers with status-code-aware retry
- **EP-1–4**: Three-phase CLI — `assay generate`, `assay review`, `assay extract`
- **EP-5–6**: Reviewer blindness with shuffle mapping and anonymised IDs
- **EP-7–9**: Concurrent dispatch with per-provider semaphores, pause/resume/stop with atomic state persistence
- **EP-10–11**: Exponential backoff retry with interruptible sleep and content-error retry
- **EP-12**: System prompt support across all providers (native system role)
- **EP-13**: Optional streaming for generate phase (`streaming: true`)
- **CM-1–2**: Budget tracking with per-call cost accumulation and mid-stream abort
- **CM-3**: Budget pause message with estimated cost to complete
- **DO-1–5**: CSV score extraction with group mapping for unblinding
- **AU-1–5**: Append-only JSONL audit log with config hashes and blindness verification

## Quality Summary

- Code review: **Ship** — 7 rounds, 0 critical, 0 important remaining (R7 post-fix)
- Doc review: 6.0/10 — 3 important accuracy issues found and fixed
- Tests: 205 passing
- Static analysis: bandit 0 findings, radon complexity below grade C
- Build checks: 3 active (single source of truth, no duplication, context managers)

## Known Issues

- Streaming budget checks are advisory — concurrent tasks may overshoot by one request
- No jitter in exponential backoff — high concurrency can trigger lock-step retries
- AuditLogger not used as context manager (build check BC-003 — tracked)
- OpenAI streaming path has no dedicated tests
