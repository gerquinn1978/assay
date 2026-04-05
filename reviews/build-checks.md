# Build Checks — Assay

Active checks are loaded by `/gvm-build` during prompt generation and applied during the code review loop. Retired checks remain as historical records.

---

## Active Checks

### BC-001: Single source of truth for provider registry

**ID:** BC-001
**Status:** active
**Created:** R7 (2026-04-04)
**Last triggered:** R7
**Originating expert:** Hunt & Thomas (*The Pragmatic Programmer*)
**Promotion reason:** Systemic — flagged R2→R3→R4→R5→R6 (5 consecutive rounds)
**Source findings:** Provider set in two places (config.py VALID_PROVIDERS + factory.py _REGISTRY)

**Root cause pattern:** When a set of valid values (provider names, phase labels, error codes) is defined in more than one place, edits to one copy silently diverge from the other.

**Check:** Any new constant, enum, or set that defines "valid values" for a domain concept must have exactly one authoritative definition. Validation code must import from or derive from that definition, not duplicate it.

---

### BC-002: No duplicated computation across phases

**ID:** BC-002
**Status:** active
**Created:** R7 (2026-04-04)
**Last triggered:** R7
**Originating expert:** Hunt & Thomas (*The Pragmatic Programmer*)
**Promotion reason:** Systemic — flagged R2→R3→R4→R5→R6 (5 consecutive rounds)
**Source findings:** Token summation duplicated in generator.py and reviewer.py

**Root cause pattern:** When the same computation (aggregation, formatting, derivation) appears in multiple callers, a fix or change to one caller silently leaves the other stale.

**Check:** Any computation that aggregates or derives from shared state (e.g., CostTracker, ExperimentState) must be a method or property on the owning object, not inline code in each consumer.

---

### BC-003: Resource lifecycle via context managers

**ID:** BC-003
**Status:** active
**Created:** R7 (2026-04-04)
**Last triggered:** R7
**Originating expert:** Brooks (*The Mythical Man-Month*), Ramalho (*Fluent Python*)
**Promotion reason:** Systemic — flagged R2→R3→R4→R5→R6→R7 (6 consecutive rounds)
**Source findings:** AuditLogger implements __enter__/__exit__ but callers use bare instantiation + explicit close()

**Root cause pattern:** When a class manages a system resource (file handle, network connection, lock) and implements the context manager protocol, callers that bypass `with` risk resource leaks on exception paths.

**Check:** Any class that implements `__enter__`/`__exit__` must be used via `with` at all call sites. If bare construction + explicit `close()` is found, flag it as a build check violation.

---

## Retired Checks

*None yet.*
