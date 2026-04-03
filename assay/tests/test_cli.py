import subprocess
import sys

import pytest
import yaml
from click.testing import CliRunner

from assay.cli import cli


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def valid_config_path(tmp_path):
    config = {
        "default_provider": "anthropic",
        "default_model": "claude-sonnet-4-6",
        "producer_groups": [
            {"name": "control", "user_prompt": "Write an essay", "sample_size": 3},
        ],
        "review_configs": [
            {"name": "quality", "user_prompt": "Rate this essay", "reviewers_per_artefact": 2},
        ],
        "score_format": {
            "fields": [{"name": "clarity"}],
        },
    }
    path = tmp_path / "experiment.yaml"
    path.write_text(yaml.dump(config))
    return path


# --- Command existence and option acceptance ---


class TestGenerateCommand:
    def test_exists_and_accepts_config(self, runner, valid_config_path):
        """Generate command accepts --config and doesn't fail on bad args."""
        result = runner.invoke(cli, ["generate", "--config", str(valid_config_path)])
        # May fail due to missing API keys, but should not be exit code 2 (bad usage)
        assert result.exit_code != 2

    def test_accepts_resume_flag(self, runner, valid_config_path):
        result = runner.invoke(cli, ["generate", "--config", str(valid_config_path), "--resume"])
        # --resume without existing experiment dir should fail gracefully
        assert result.exit_code == 1
        assert "no experiment directory" in result.output.lower()


class TestReviewCommand:
    def test_exists_and_accepts_config(self, runner, valid_config_path):
        result = runner.invoke(cli, ["review", "--config", str(valid_config_path)])
        # No experiment dir found
        assert result.exit_code == 1

    def test_accepts_resume_flag(self, runner, valid_config_path):
        result = runner.invoke(cli, ["review", "--config", str(valid_config_path), "--resume"])
        assert result.exit_code == 1


class TestExtractCommand:
    def test_exists_and_accepts_config(self, runner, valid_config_path):
        result = runner.invoke(cli, ["extract", "--config", str(valid_config_path)])
        # No experiment dir found
        assert result.exit_code == 1

    def test_does_not_accept_resume(self, runner, valid_config_path):
        result = runner.invoke(cli, ["extract", "--config", str(valid_config_path), "--resume"])
        assert result.exit_code != 0


# --- Error handling ---


class TestErrorHandling:
    def test_missing_config_file_exits_with_error(self, runner):
        result = runner.invoke(cli, ["generate", "--config", "/nonexistent/config.yaml"])
        assert result.exit_code != 0

    def test_missing_config_option_is_required(self, runner):
        result = runner.invoke(cli, ["generate"])
        assert result.exit_code != 0
        assert "config" in result.output.lower()

    def test_invalid_config_exits_with_error(self, runner, tmp_path):
        bad_path = tmp_path / "bad.yaml"
        bad_path.write_text("not: valid: yaml: {{{}}")
        result = runner.invoke(cli, ["generate", "--config", str(bad_path)])
        assert result.exit_code == 1


# --- Entry point ---


class TestEntryPoint:
    def test_python_m_assay_works(self):
        result = subprocess.run(
            [sys.executable, "-m", "assay", "--help"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert result.returncode == 0
        assert "generate" in result.stdout
        assert "review" in result.stdout
        assert "extract" in result.stdout
