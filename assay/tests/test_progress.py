"""Tests for progress reporting (P3-C04).

Test cases: TC-EP-14-01, TC-EP-14-02
"""


# --- format_progress ---


def test_format_progress_generate():
    """TC-EP-14-01: Progress format for generate phase."""
    from assay.engine.progress import format_progress

    result = format_progress(phase="generate", completed=10, total=20, cost_usd=1.23)
    assert "[generate]" in result
    assert "10/20" in result
    assert "$1.23" in result


def test_format_progress_review():
    """TC-EP-14-02: Progress format for review phase."""
    from assay.engine.progress import format_progress

    result = format_progress(phase="review", completed=30, total=60, cost_usd=0.87)
    assert "[review]" in result
    assert "30/60" in result
    assert "$0.87" in result


def test_format_progress_zero_cost():
    """Progress with zero cost."""
    from assay.engine.progress import format_progress

    result = format_progress(phase="generate", completed=0, total=10, cost_usd=0.0)
    assert "0/10" in result
    assert "$0.00" in result


# --- format_pause ---


def test_format_pause():
    """Pause message includes phase, progress, and cost."""
    from assay.engine.progress import format_pause

    result = format_pause(phase="generate", completed=15, total=60, cost_usd=2.34)
    assert "Paused" in result
    assert "15/60" in result
    assert "$2.34" in result


# --- format_budget ---


def test_format_budget():
    """Budget message includes cost, limit, progress, and estimated remaining (TC-CM-3-01)."""
    from assay.engine.progress import format_budget

    result = format_budget(
        phase="generate",
        completed=42,
        total=60,
        cost_usd=5.12,
        budget_limit=5.00,
    )
    assert "Budget" in result
    assert "$5.12" in result
    assert "$5.00" in result
    assert "42/60" in result
    # Estimated cost to complete: (5.12 / 42) * 18 ≈ $2.19
    assert "Est." in result
    assert "remaining 18" in result


def test_format_budget_zero_completed():
    """Budget message with zero completed items omits estimate."""
    from assay.engine.progress import format_budget

    result = format_budget(
        phase="generate",
        completed=0,
        total=20,
        cost_usd=0.50,
        budget_limit=0.40,
    )
    assert "Budget" in result
    assert "Est." not in result


# --- format_complete ---


def test_format_complete():
    """Complete message includes phase, count, and cost."""
    from assay.engine.progress import format_complete

    result = format_complete(
        phase="generate",
        total_items=60,
        total_cost_usd=4.21,
        total_input_tokens=215000,
        total_output_tokens=1200000,
    )
    assert "complete" in result.lower()
    assert "60" in result
    assert "$4.21" in result
