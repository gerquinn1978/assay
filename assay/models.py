from dataclasses import dataclass, field
from types import MappingProxyType


@dataclass(frozen=True)
class ScoreField:
    name: str
    field_type: str = "float"


@dataclass(frozen=True)
class ScoreFormat:
    fields: tuple[ScoreField, ...]
    header: str = "SCORES:"


@dataclass(frozen=True)
class ProducerGroup:
    name: str
    user_prompt: str
    sample_size: int
    system_prompt: str | None = None
    provider: str | None = None
    model: str | None = None


@dataclass(frozen=True)
class ReviewConfig:
    name: str
    user_prompt: str
    reviewers_per_artefact: int
    system_prompt: str | None = None
    provider: str | None = None
    model: str | None = None
    include_artefacts: tuple[str, ...] | None = None  # Filter to specific artefact IDs
    score_format: ScoreFormat | None = None  # Override top-level score_format for this review


@dataclass(frozen=True)
class ExperimentConfig:
    default_provider: str
    default_model: str
    producer_groups: tuple[ProducerGroup, ...]
    review_configs: tuple[ReviewConfig, ...]
    score_format: ScoreFormat
    name: str | None = None
    description: str | None = None
    budget_limit: float | None = None
    max_retries: int = 3
    timeout: float = 120.0
    max_backoff: float = 60.0
    artefact_extension: str = ".txt"
    streaming: bool = False  # Applies to generate phase only; review always uses non-streaming
    concurrency: MappingProxyType[str, int] = field(
        default_factory=lambda: MappingProxyType({}),
        hash=False,
    )

    def required_providers(self) -> frozenset[str]:
        """Collect all provider names needed by this config."""
        needed = {self.default_provider}
        for pg in self.producer_groups:
            if pg.provider:
                needed.add(pg.provider)
        for rc in self.review_configs:
            if rc.provider:
                needed.add(rc.provider)
        return frozenset(needed)
