"""Cost tracking and budget enforcement for experiment execution.

Converts token counts from API responses to USD using per-model pricing,
accumulates costs across calls, and enforces optional budget limits.
"""

from __future__ import annotations

import logging
import math
from importlib import resources
from typing import Any

import yaml

from assay.errors import BudgetExceededError, StateError
from assay.providers.base import GenerateResult

logger = logging.getLogger(__name__)


def _load_pricing() -> dict[str, dict[str, dict[str, float]]]:
    """Load pricing from YAML data file (I5)."""
    pricing_file = resources.files("assay.data").joinpath("pricing.yaml")
    return yaml.safe_load(pricing_file.read_text(encoding="utf-8"))


PRICING: dict[str, dict[str, dict[str, float]]] = _load_pricing()


def calculate_cost(result: GenerateResult, warned: set[tuple[str, str]] | None = None) -> float:
    """Calculate USD cost from a GenerateResult's token counts.

    Returns 0.0 and logs a warning for unknown provider/model combinations.
    Pass a `warned` set to suppress duplicate warnings within a tracker's lifetime.
    """
    provider_pricing = PRICING.get(result.provider, {})
    model_pricing = provider_pricing.get(result.model)
    if model_pricing is None:
        # Fallback: try prefix match for versioned model IDs (e.g. gpt-5.4-2026-03-05 -> gpt-5.4)
        for known_model, pricing in provider_pricing.items():
            if result.model.startswith(known_model):
                model_pricing = pricing
                break
    if model_pricing is None:
        if warned is not None:
            key = (result.provider, result.model)
            if key not in warned:
                warned.add(key)
                logger.warning(
                    "No pricing for %s/%s — cost will be reported as $0.00. "
                    "Update assay/data/pricing.yaml to track costs for this model.",
                    result.provider,
                    result.model,
                )
        return 0.0
    return (
        result.input_tokens * model_pricing["input"]
        + result.output_tokens * model_pricing["output"]
    ) / 1_000_000


def provisional_cost(provider: str, model: str, input_tokens: int, output_tokens: int) -> float:
    """Estimate cost from raw token counts without a GenerateResult."""
    provider_pricing = PRICING.get(provider, {})
    model_pricing = provider_pricing.get(model)
    if model_pricing is None:
        for known_model, pricing in provider_pricing.items():
            if model.startswith(known_model):
                model_pricing = pricing
                break
    if model_pricing is None:
        return 0.0
    return (
        input_tokens * model_pricing["input"] + output_tokens * model_pricing["output"]
    ) / 1_000_000


class CostTracker:
    """Accumulates costs across API calls and enforces budget limits."""

    def __init__(self, budget_limit: float | None = None) -> None:
        self._budget_limit = budget_limit
        self._total_usd: float = 0.0
        self._providers: dict[str, dict[str, int | float]] = {}
        self._warned_models: set[tuple[str, str]] = set()

    @property
    def total_usd(self) -> float:
        return self._total_usd

    @property
    def budget_limit(self) -> float | None:
        return self._budget_limit

    def record(self, result: GenerateResult) -> None:
        """Record cost from an API call result."""
        cost = calculate_cost(result, warned=self._warned_models)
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

    @property
    def total_input_tokens(self) -> int:
        """Sum of input tokens across all providers."""
        return sum(int(p.get("input_tokens", 0)) for p in self._providers.values())

    @property
    def total_output_tokens(self) -> int:
        """Sum of output tokens across all providers."""
        return sum(int(p.get("output_tokens", 0)) for p in self._providers.values())

    @property
    def total_tokens(self) -> int:
        """Sum of all tokens across all providers."""
        return self.total_input_tokens + self.total_output_tokens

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
        if (
            isinstance(total, bool)
            or not isinstance(total, (int, float))
            or total < 0
            or not math.isfinite(total)
        ):
            raise StateError(f"Invalid total_usd in state: {total}")
        tracker._total_usd = total
        for name, provider_data in data.get("providers", {}).items():
            # Validate per-provider fields (finding 7: prevent poisoned state)
            validated: dict[str, int | float] = {}
            for field_name, field_type in [
                ("input_tokens", int),
                ("output_tokens", int),
                ("usd", float),
            ]:
                val = provider_data.get(field_name, 0)
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    raise StateError(f"Invalid {field_name} for provider {name}: {val}")
                num = field_type(val)
                if num < 0 or not math.isfinite(num):
                    raise StateError(f"Invalid {field_name} for provider {name}: {val}")
                validated[field_name] = num
            tracker._providers[name] = validated
        return tracker
