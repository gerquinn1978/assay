# Changelog

## [v0.1.0] — 2026-04-04

### Added
- Three-phase CLI: `assay generate`, `assay review`, `assay extract`
- Anthropic, OpenAI, and Google Gemini provider adapters
- YAML experiment configuration with pre-execution validation
- Reviewer blindness with shuffle mapping and anonymised artefact IDs
- Concurrent API dispatch with per-provider semaphore limits
- Pause/resume/stop with atomic state persistence (survives crashes)
- Exponential backoff retry with interruptible sleep and content-error retry
- Budget tracking with cost accumulation, mid-stream abort, and estimated remaining cost
- Optional streaming for generate phase
- CSV score extraction with group mapping for statistical unblinding
- Append-only JSONL audit trail with config hashes and blindness verification
- Configurable timeout and max backoff per experiment
- API key validation at startup with clear error messages
- `.env` file support for API key loading
