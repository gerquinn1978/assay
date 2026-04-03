"""Cost tracking and budget enforcement for experiment execution.

Converts token counts from API responses to USD using per-model pricing,
accumulates costs across calls, and enforces optional budget limits.
"""

from __future__ import annotations

import math
from importlib import resources
from typing import Any

import yaml

from assay.errors import BudgetExceededError
from assay.providers.base import GenerateResult


def _load_pricing() -> dict[str, dict[str, dict[str, float]]]:
    """Load pricing from YAML data file (I5)."""
    pricing_file = resources.files("assay.data").joinpath("pricing.yaml")
    return yaml.safe_load(pricing_file.read_text(encoding="utf-8"))


PRICING: dict[str, dict[str, dict[str, float]]] = _load_pricing()


def calculate_cost(result: GenerateResult) -> float:
    """Calculate USD cost from a GenerateResult's token counts.

    Returns 0.0 for unknown provider/model combinations.
    """
    prices = PRICING.get(result.provider, {}).get(result.model, {"input": 0.0, "output": 0.0})
    return (
        result.input_tokens * prices["input"] + result.output_tokens * prices["output"]
    ) / 1_000_000


class CostTracker:
    """Accumulates costs across API calls and enforces budget limits."""

    def __init__(self, budget_limit: float | None = None) -> None:
        self._budget_limit = budget_limit
        self._total_usd: float = 0.0
        self._providers: dict[str, dict[str, int | float]] = {}

    @property
    def total_usd(self) -> float:
        return self._total_usd

    @property
    def budget_limit(self) -> float | None:
        return self._budget_limit

    def record(self, result: GenerateResult) -> None:
        """Record cost from an API call result."""
        cost = calculate_cost(result)
        self._total_usd += cost

        if result.provider not in self._providers:
            self._providers[result.provider] = {
                "input_tokens": 0,
                "output_tokens": 0,
                "usd": 0.0,
            }

        entry = self._providers[result.provider]
        entry["input_tokens"] += result.input_tokens
        entry["output_tokens"] += result.output_tokens
        entry["usd"] += cost

    def check_budget(self) -> None:
        """Raise BudgetExceededError if budget limit is set and exceeded."""
        if self._budget_limit is None:
            return
        if self._total_usd >= self._budget_limit:
            raise BudgetExceededError(
                f"Budget exceeded: ${self._total_usd:.4f} >= ${self._budget_limit:.4f}",
                spent=self._total_usd,
                limit=self._budget_limit,
            )

    def record_and_check(self, result: GenerateResult) -> None:
        """Record cost and check budget atomically (C3).

        No await between record and check — atomic in asyncio's
        cooperative multitasking model.
        """
        self.record(result)
        self.check_budget()

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a dict for state persistence."""
        return {
            "total_usd": self._total_usd,
            "providers": {name: dict(data) for name, data in self._providers.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], budget_limit: float | None = None) -> CostTracker:
        """Restore from a persisted state dict.

        Validates total_usd is non-negative and finite (I7).
        """
        tracker = cls(budget_limit=budget_limit)
        total = data.get("total_usd", 0.0)
        if not isinstance(total, (int, float)) or total < 0 or not math.isfinite(total):
            raise ValueError(f"Invalid total_usd in state: {total}")
        tracker._total_usd = total
        for name, provider_data in data.get("providers", {}).items():
            tracker._providers[name] = dict(provider_data)
        return tracker
