from dataclasses import dataclass, field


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
    concurrency: dict[str, int] = field(default_factory=dict)
