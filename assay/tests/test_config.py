import pytest
import yaml
from pathlib import Path

from assay.errors import (
    AssayError,
    ConfigError,
    ProviderError,
    ContentError,
    BudgetExceededError,
    StateError,
)
from assay.models import ExperimentConfig, ProducerGroup, ReviewConfig, ScoreFormat, ScoreField
from assay.config import load_config


# --- Error hierarchy tests ---


def test_all_errors_inherit_from_assay_error():
    assert issubclass(ConfigError, AssayError)
    assert issubclass(ProviderError, AssayError)
    assert issubclass(ContentError, AssayError)
    assert issubclass(BudgetExceededError, AssayError)
    assert issubclass(StateError, AssayError)


def test_provider_error_has_provider_and_retryable():
    err = ProviderError("timeout", provider="anthropic", retryable=True)
    assert err.provider == "anthropic"
    assert err.retryable is True


def test_content_error_has_artefact_id_and_failure_type():
    err = ContentError("empty", artefact_id="art-001", failure_type="empty")
    assert err.artefact_id == "art-001"
    assert err.failure_type == "empty"


def test_budget_exceeded_has_spent_and_limit():
    err = BudgetExceededError("over budget", spent=5.50, limit=5.00)
    assert err.spent == 5.50
    assert err.limit == 5.00


# --- Model construction tests ---


def test_score_field_defaults():
    sf = ScoreField(name="clarity")
    assert sf.name == "clarity"
    assert sf.field_type == "float"


def test_score_format_defaults():
    sf = ScoreFormat(fields=[ScoreField(name="quality")])
    assert sf.header == "SCORES:"
    assert len(sf.fields) == 1


def test_producer_group_optional_fields():
    pg = ProducerGroup(name="control", user_prompt="Write something", sample_size=5)
    assert pg.system_prompt is None
    assert pg.provider is None
    assert pg.model is None


def test_review_config_optional_fields():
    rc = ReviewConfig(name="expert", user_prompt="Rate this", reviewers_per_artefact=3)
    assert rc.system_prompt is None
    assert rc.provider is None
    assert rc.model is None


def test_experiment_config_defaults():
    cfg = ExperimentConfig(
        default_provider="anthropic",
        default_model="claude-sonnet-4-20250514",
        producer_groups=[ProducerGroup(name="g1", user_prompt="test", sample_size=1)],
        review_configs=[ReviewConfig(name="r1", user_prompt="rate", reviewers_per_artefact=1)],
        score_format=ScoreFormat(fields=[ScoreField(name="q")]),
    )
    assert cfg.name is None
    assert cfg.description is None
    assert cfg.budget_limit is None
    assert cfg.max_retries == 3
    assert cfg.concurrency == {}


# --- Config loading tests ---


@pytest.fixture
def valid_config_yaml(tmp_path):
    config = {
        "default_provider": "anthropic",
        "default_model": "claude-sonnet-4-20250514",
        "producer_groups": [
            {"name": "control", "user_prompt": "Write an essay", "sample_size": 3},
            {"name": "treatment", "user_prompt": "Write a creative essay", "sample_size": 3},
        ],
        "review_configs": [
            {"name": "quality", "user_prompt": "Rate this essay", "reviewers_per_artefact": 2},
        ],
        "score_format": {
            "fields": [{"name": "clarity"}, {"name": "coherence"}],
        },
    }
    path = tmp_path / "experiment.yaml"
    path.write_text(yaml.dump(config))
    return path


def test_load_valid_config(valid_config_yaml):
    cfg = load_config(valid_config_yaml)
    assert isinstance(cfg, ExperimentConfig)
    assert cfg.default_provider == "anthropic"
    assert len(cfg.producer_groups) == 2
    assert cfg.producer_groups[0].name == "control"
    assert cfg.producer_groups[0].sample_size == 3
    assert len(cfg.review_configs) == 1
    assert cfg.review_configs[0].reviewers_per_artefact == 2
    assert len(cfg.score_format.fields) == 2


def test_load_config_with_all_optional_fields(tmp_path):
    config = {
        "name": "grounding experiment",
        "description": "Testing LLM grounding",
        "default_provider": "openai",
        "default_model": "gpt-4o",
        "budget_limit": 10.0,
        "max_retries": 5,
        "concurrency": {"openai": 3, "anthropic": 2},
        "producer_groups": [
            {
                "name": "g1",
                "system_prompt": "You are an expert writer.",
                "user_prompt": "Write",
                "sample_size": 2,
                "provider": "anthropic",
                "model": "claude-sonnet-4-20250514",
            },
        ],
        "review_configs": [
            {
                "name": "r1",
                "system_prompt": "You are a reviewer.",
                "user_prompt": "Rate",
                "reviewers_per_artefact": 1,
                "provider": "google",
                "model": "gemini-2.0-flash",
            },
        ],
        "score_format": {
            "header": "RESULTS:",
            "fields": [{"name": "score", "field_type": "int"}],
        },
    }
    path = tmp_path / "full.yaml"
    path.write_text(yaml.dump(config))
    cfg = load_config(path)
    assert cfg.name == "grounding experiment"
    assert cfg.budget_limit == 10.0
    assert cfg.max_retries == 5
    assert cfg.concurrency == {"openai": 3, "anthropic": 2}
    assert cfg.producer_groups[0].provider == "anthropic"
    assert cfg.review_configs[0].provider == "google"
    assert cfg.score_format.header == "RESULTS:"
    assert cfg.score_format.fields[0].field_type == "int"


def test_load_config_missing_file():
    with pytest.raises(ConfigError, match="not found"):
        load_config(Path("/nonexistent/config.yaml"))


def test_load_config_malformed_yaml(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text(":\n  - :\n  -\n\t\x00")
    with pytest.raises(ConfigError):
        load_config(path)


# --- Validation tests ---


def test_validate_missing_producer_groups(tmp_path):
    config = {
        "default_provider": "anthropic",
        "default_model": "claude-sonnet-4-20250514",
        "producer_groups": [],
        "review_configs": [
            {"name": "r1", "user_prompt": "rate", "reviewers_per_artefact": 1},
        ],
        "score_format": {"fields": [{"name": "q"}]},
    }
    path = tmp_path / "empty_groups.yaml"
    path.write_text(yaml.dump(config))
    with pytest.raises(ConfigError, match="producer"):
        load_config(path)


def test_validate_zero_sample_size(tmp_path):
    config = {
        "default_provider": "anthropic",
        "default_model": "claude-sonnet-4-20250514",
        "producer_groups": [
            {"name": "g1", "user_prompt": "test", "sample_size": 0},
        ],
        "review_configs": [
            {"name": "r1", "user_prompt": "rate", "reviewers_per_artefact": 1},
        ],
        "score_format": {"fields": [{"name": "q"}]},
    }
    path = tmp_path / "zero_sample.yaml"
    path.write_text(yaml.dump(config))
    with pytest.raises(ConfigError, match="sample_size"):
        load_config(path)


def test_validate_invalid_provider(tmp_path):
    config = {
        "default_provider": "invalid_provider",
        "default_model": "some-model",
        "producer_groups": [
            {"name": "g1", "user_prompt": "test", "sample_size": 1},
        ],
        "review_configs": [
            {"name": "r1", "user_prompt": "rate", "reviewers_per_artefact": 1},
        ],
        "score_format": {"fields": [{"name": "q"}]},
    }
    path = tmp_path / "bad_provider.yaml"
    path.write_text(yaml.dump(config))
    with pytest.raises(ConfigError, match="provider"):
        load_config(path)


def test_validate_invalid_group_provider_override(tmp_path):
    config = {
        "default_provider": "anthropic",
        "default_model": "claude-sonnet-4-20250514",
        "producer_groups": [
            {"name": "g1", "user_prompt": "test", "sample_size": 1, "provider": "fakellm"},
        ],
        "review_configs": [
            {"name": "r1", "user_prompt": "rate", "reviewers_per_artefact": 1},
        ],
        "score_format": {"fields": [{"name": "q"}]},
    }
    path = tmp_path / "bad_override.yaml"
    path.write_text(yaml.dump(config))
    with pytest.raises(ConfigError, match="provider"):
        load_config(path)


def test_validate_missing_score_fields(tmp_path):
    config = {
        "default_provider": "anthropic",
        "default_model": "claude-sonnet-4-20250514",
        "producer_groups": [
            {"name": "g1", "user_prompt": "test", "sample_size": 1},
        ],
        "review_configs": [
            {"name": "r1", "user_prompt": "rate", "reviewers_per_artefact": 1},
        ],
        "score_format": {"fields": []},
    }
    path = tmp_path / "no_fields.yaml"
    path.write_text(yaml.dump(config))
    with pytest.raises(ConfigError, match="(?si)score.*field"):
        load_config(path)


def test_validate_missing_review_configs(tmp_path):
    config = {
        "default_provider": "anthropic",
        "default_model": "claude-sonnet-4-20250514",
        "producer_groups": [
            {"name": "g1", "user_prompt": "test", "sample_size": 1},
        ],
        "review_configs": [],
        "score_format": {"fields": [{"name": "q"}]},
    }
    path = tmp_path / "no_reviews.yaml"
    path.write_text(yaml.dump(config))
    with pytest.raises(ConfigError, match="review"):
        load_config(path)


def test_validate_zero_reviewers_per_artefact(tmp_path):
    config = {
        "default_provider": "anthropic",
        "default_model": "claude-sonnet-4-20250514",
        "producer_groups": [
            {"name": "g1", "user_prompt": "test", "sample_size": 1},
        ],
        "review_configs": [
            {"name": "r1", "user_prompt": "rate", "reviewers_per_artefact": 0},
        ],
        "score_format": {"fields": [{"name": "q"}]},
    }
    path = tmp_path / "zero_reviewers.yaml"
    path.write_text(yaml.dump(config))
    with pytest.raises(ConfigError, match="reviewers_per_artefact"):
        load_config(path)


def test_validate_collects_all_errors(tmp_path):
    """Multiple validation errors are collected and reported together (ED-7)."""
    config = {
        "default_provider": "invalid_provider",
        "default_model": "some-model",
        "producer_groups": [],
        "review_configs": [],
        "score_format": {"fields": []},
    }
    path = tmp_path / "many_errors.yaml"
    path.write_text(yaml.dump(config))
    with pytest.raises(ConfigError) as exc_info:
        load_config(path)
    error_msg = str(exc_info.value)
    assert "producer" in error_msg.lower()
    assert "review" in error_msg.lower()
    assert "provider" in error_msg.lower()
    assert "score" in error_msg.lower() or "field" in error_msg.lower()
