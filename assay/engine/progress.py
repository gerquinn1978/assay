"""Progress reporting — format progress messages for CLI display (EP-14).

Pure formatting functions. Integration into generator/reviewer dispatch
loops is handled by P4-C01.
"""

from __future__ import annotations


def _format_tokens(count: int) -> str:
    """Format token count with K/M suffix."""
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M"
    if count >= 1_000:
        return f"{count / 1_000:.0f}K"
    return str(count)


def format_progress(
    *,
    phase: str,
    completed: int,
    total: int,
    cost_usd: float,
) -> str:
    """Format in-progress message: [phase] N/M items | $X.XX spent."""
    label = "artefacts" if phase == "generate" else "reviews"
    return f"[{phase}] {completed}/{total} {label} | ${cost_usd:.2f} spent"


def format_pause(
    *,
    phase: str,
    completed: int,
    total: int,
    cost_usd: float,
) -> str:
    """Format pause message."""
    label = "artefacts generated" if phase == "generate" else "reviews completed"
    return f"Paused. {completed}/{total} {label}. ${cost_usd:.2f} spent."


def format_budget(
    *,
    phase: str,
    completed: int,
    total: int,
    cost_usd: float,
    budget_limit: float,
) -> str:
    """Format budget-exceeded message with estimated cost to complete."""
    label = "artefacts generated" if phase == "generate" else "reviews completed"
    remaining = total - completed
    if completed > 0 and remaining > 0:
        est_remaining = (cost_usd / completed) * remaining
        return (
            f"Budget limit reached: ${cost_usd:.2f} / ${budget_limit:.2f}. "
            f"{completed}/{total} {label}. "
            f"Est. ${est_remaining:.2f} to complete remaining {remaining}."
        )
    return (
        f"Budget limit reached: ${cost_usd:.2f} / ${budget_limit:.2f}. {completed}/{total} {label}."
    )


def format_complete(
    *,
    phase: str,
    total_items: int,
    total_cost_usd: float,
    total_input_tokens: int,
    total_output_tokens: int,
) -> str:
    """Format phase-complete message."""
    phase_name = phase.capitalize()
    label = "artefacts" if phase == "generate" else "reviews"
    return (
        f"{phase_name} complete. {total_items} {label}. "
        f"${total_cost_usd:.2f} total. "
        f"Input: {_format_tokens(total_input_tokens)} tokens. "
        f"Output: {_format_tokens(total_output_tokens)} tokens."
    )
