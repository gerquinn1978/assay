import math
from pathlib import Path
from types import MappingProxyType

import yaml

from assay.errors import ConfigError
from assay.models import (
    ExperimentConfig,
    ProducerGroup,
    ReviewConfig,
    ScoreField,
    ScoreFormat,
)
from assay.providers.factory import VALID_PROVIDERS


def load_config(path: Path) -> ExperimentConfig:
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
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
                include_artefacts=tuple(rc["include_artefacts"]) if rc.get("include_artefacts") else None,
                score_format=ScoreFormat(
                    fields=tuple(
                        ScoreField(name=f["name"], field_type=f.get("field_type", "float"))
                        for f in rc["score_format"]["fields"]
                    ),
                    header=rc["score_format"].get("header", "SCORES:"),
                ) if rc.get("score_format") else None,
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
            timeout=raw.get("timeout", 120.0),
            max_backoff=raw.get("max_backoff", 60.0),
            artefact_extension=raw.get("artefact_extension", ".txt"),
            streaming=bool(raw.get("streaming", False)),
            producer_groups=tuple(producer_groups),
            review_configs=tuple(review_configs),
            score_format=score_format,
            concurrency=MappingProxyType(raw.get("concurrency", {})),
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
        if pg.sample_size < 1 or pg.sample_size > 10000:
            errors.append(f"Producer group '{pg.name}': sample_size must be 1-10000")
        if pg.provider and pg.provider not in VALID_PROVIDERS:
            errors.append(f"Producer group '{pg.name}': invalid provider override '{pg.provider}'")

    if not config.review_configs:
        errors.append("At least one review config is required")

    for rc in config.review_configs:
        if rc.reviewers_per_artefact < 1 or rc.reviewers_per_artefact > 100:
            errors.append(f"Review config '{rc.name}': reviewers_per_artefact must be 1-100")
        if rc.provider and rc.provider not in VALID_PROVIDERS:
            errors.append(f"Review config '{rc.name}': invalid provider override '{rc.provider}'")

    if not config.score_format.fields:
        errors.append("Score format must have at least one field")

    # Numeric field type and bounds validation (bool is subclass of int — reject explicitly)
    if config.budget_limit is not None:
        if (
            isinstance(config.budget_limit, bool)
            or not isinstance(config.budget_limit, (int, float))
            or config.budget_limit <= 0
            or not math.isfinite(config.budget_limit)
        ):
            errors.append(
                f"budget_limit must be a positive finite number, got {config.budget_limit!r}"
            )
    if (
        isinstance(config.max_retries, bool)
        or not isinstance(config.max_retries, int)
        or config.max_retries < 0
        or config.max_retries > 10
    ):
        errors.append(f"max_retries must be an integer 0-10, got {config.max_retries!r}")
    if (
        isinstance(config.timeout, bool)
        or not isinstance(config.timeout, (int, float))
        or config.timeout <= 0
        or not math.isfinite(config.timeout)
    ):
        errors.append(f"timeout must be a positive finite number, got {config.timeout!r}")
    if (
        isinstance(config.max_backoff, bool)
        or not isinstance(config.max_backoff, (int, float))
        or config.max_backoff <= 0
        or not math.isfinite(config.max_backoff)
    ):
        errors.append(f"max_backoff must be a positive finite number, got {config.max_backoff!r}")
    for provider_name, limit in config.concurrency.items():
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            errors.append(f"concurrency['{provider_name}'] must be an integer >= 1, got {limit!r}")

    if errors:
        raise ConfigError("Config validation failed:\n- " + "\n- ".join(errors))
