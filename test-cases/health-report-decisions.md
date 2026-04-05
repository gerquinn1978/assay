# Health Report Decisions

## 2026-04-03

### Issue 1: CM-1 budget enforcement mechanism
**Status:** Resolved
**Decision:** CM-1 updated to specify dual-mode cost tracking: real-time token monitoring when streaming is active (can abort mid-stream), post-call check when not streaming (slight overshoot acceptable). Requirements updated in place.

### Issue 2: Missing progress reporting requirement
**Status:** Resolved
**Decision:** EP-14 added as SHOULD: progress display showing items completed, items remaining, and cumulative cost.

### Issue 3: LP-4 not directly testable
**Status:** Acknowledged
**Decision:** LP-4 is an architecture constraint (extensible provider adapter). Test cases will verify provider adapter interface compliance rather than testing extensibility directly.
