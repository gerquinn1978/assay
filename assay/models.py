from dataclasses import dataclass, field


@dataclass
class ScoreField:
    name: str
    field_type: str = "float"


@dataclass
class ScoreFormat:
    fields: list[ScoreField]
    header: str = "SCORES:"


@dataclass
class ProducerGroup:
    name: str
    user_prompt: str
    sample_size: int
    system_prompt: str | None = None
    provider: str | None = None
    model: str | None = None


@dataclass
class ReviewConfig:
    name: str
    user_prompt: str
    reviewers_per_artefact: int
    system_prompt: str | None = None
    provider: str | None = None
    model: str | None = None


@dataclass
class ExperimentConfig:
    default_provider: str
    default_model: str
    producer_groups: list[ProducerGroup]
    review_configs: list[ReviewConfig]
    score_format: ScoreFormat
    name: str | None = None
    description: str | None = None
    budget_limit: float | None = None
    max_retries: int = 3
    concurrency: dict[str, int] = field(default_factory=dict)
