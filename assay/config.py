from pathlib import Path

import yaml

from assay.errors import ConfigError
from assay.models import (
    ExperimentConfig,
    ProducerGroup,
    ReviewConfig,
    ScoreField,
    ScoreFormat,
)

VALID_PROVIDERS = {"anthropic", "openai", "google"}


def load_config(path: Path) -> ExperimentConfig:
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")

    try:
        raw = yaml.safe_load(path.read_text())
    except yaml.YAMLError as e:
        raise ConfigError(f"Malformed YAML in {path}: {e}") from e

    if not isinstance(raw, dict):
        raise ConfigError(f"Config file must contain a YAML mapping, got {type(raw).__name__}")

    config = _parse_config(raw)
    _validate_config(config)
    return config


def _parse_config(raw: dict) -> ExperimentConfig:
    try:
        producer_groups = [
            ProducerGroup(
                name=pg["name"],
                user_prompt=pg["user_prompt"],
                sample_size=pg["sample_size"],
                system_prompt=pg.get("system_prompt"),
                provider=pg.get("provider"),
                model=pg.get("model"),
            )
            for pg in raw.get("producer_groups", [])
        ]

        review_configs = [
            ReviewConfig(
                name=rc["name"],
                user_prompt=rc["user_prompt"],
                reviewers_per_artefact=rc["reviewers_per_artefact"],
                system_prompt=rc.get("system_prompt"),
                provider=rc.get("provider"),
                model=rc.get("model"),
            )
            for rc in raw.get("review_configs", [])
        ]

        raw_score = raw.get("score_format", {})
        score_fields = [
            ScoreField(
                name=f["name"],
                field_type=f.get("field_type", "float"),
            )
            for f in raw_score.get("fields", [])
        ]
        score_format = ScoreFormat(
            fields=tuple(score_fields),
            header=raw_score.get("header", "SCORES:"),
        )

        return ExperimentConfig(
            name=raw.get("name"),
            description=raw.get("description"),
            default_provider=raw["default_provider"],
            default_model=raw["default_model"],
            budget_limit=raw.get("budget_limit"),
            max_retries=raw.get("max_retries", 3),
            producer_groups=tuple(producer_groups),
            review_configs=tuple(review_configs),
            score_format=score_format,
            concurrency=raw.get("concurrency", {}),
        )
    except KeyError as e:
        raise ConfigError(f"Missing required config field: {e}") from e


def _validate_config(config: ExperimentConfig) -> None:
    errors: list[str] = []

    if config.default_provider not in VALID_PROVIDERS:
        errors.append(
            f"Invalid default provider '{config.default_provider}'. "
            f"Must be one of: {', '.join(sorted(VALID_PROVIDERS))}"
        )

    if not config.producer_groups:
        errors.append("At least one producer group is required")

    for pg in config.producer_groups:
        if pg.sample_size < 1:
            errors.append(f"Producer group '{pg.name}': sample_size must be >= 1")
        if pg.provider and pg.provider not in VALID_PROVIDERS:
            errors.append(f"Producer group '{pg.name}': invalid provider override '{pg.provider}'")

    if not config.review_configs:
        errors.append("At least one review config is required")

    for rc in config.review_configs:
        if rc.reviewers_per_artefact < 1:
            errors.append(f"Review config '{rc.name}': reviewers_per_artefact must be >= 1")
        if rc.provider and rc.provider not in VALID_PROVIDERS:
            errors.append(f"Review config '{rc.name}': invalid provider override '{rc.provider}'")

    if not config.score_format.fields:
        errors.append("Score format must have at least one field")

    if errors:
        raise ConfigError("Config validation failed:\n- " + "\n- ".join(errors))
