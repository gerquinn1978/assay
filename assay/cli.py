import asyncio
from pathlib import Path

import click

from assay.config import load_config
from assay.errors import ConfigError


def _find_experiment_dir(config_path: Path) -> Path | None:
    """Find the most recent experiment directory for this config."""
    output_dir = config_path.parent
    exp_dirs = sorted(output_dir.glob("*-*-*"), reverse=True)
    for d in exp_dirs:
        if d.is_dir() and (d / "state.json").exists():
            return d
    return None


def _create_providers(config) -> dict:
    """Create provider instances from config. Returns provider map."""
    providers = {}
    needed = {config.default_provider}
    for pg in config.producer_groups:
        if pg.provider:
            needed.add(pg.provider)
    for rc in config.review_configs:
        if rc.provider:
            needed.add(rc.provider)

    for name in needed:
        if name == "anthropic":
            from assay.providers.anthropic import AnthropicProvider

            providers[name] = AnthropicProvider()
        elif name == "openai":
            from assay.providers.openai import OpenAIProvider

            providers[name] = OpenAIProvider()
        elif name == "google":
            from assay.providers.google import GoogleProvider

            providers[name] = GoogleProvider()

    return providers


@click.group()
def cli() -> None:
    """Assay — LLM experiment runner."""


@cli.command()
@click.option(
    "--config", required=True, type=click.Path(exists=True), help="Path to YAML config file."
)
@click.option("--resume", is_flag=True, default=False, help="Resume a previous run.")
def generate(config: str, resume: bool) -> None:
    """Run the generate phase of an experiment."""
    config_path = Path(config)
    try:
        cfg = load_config(config_path)
    except ConfigError as e:
        click.echo(str(e), err=True)
        raise SystemExit(1)

    output_base = config_path.parent

    resume_dir = None
    if resume:
        resume_dir = _find_experiment_dir(config_path)
        if resume_dir is None:
            click.echo("No experiment directory found to resume.", err=True)
            raise SystemExit(1)
        click.echo(f"Resuming from {resume_dir.name}")

    providers = _create_providers(cfg)

    from assay.engine.generator import run_generate

    result = asyncio.run(
        run_generate(cfg, output_base, providers, config_path, resume_dir=resume_dir)
    )
    click.echo(
        f"Generate complete. {result.artefacts_created} artefacts in {result.experiment_dir}"
    )


@cli.command()
@click.option(
    "--config", required=True, type=click.Path(exists=True), help="Path to YAML config file."
)
@click.option("--resume", is_flag=True, default=False, help="Resume a previous run.")
def review(config: str, resume: bool) -> None:
    """Run the review phase of an experiment."""
    config_path = Path(config)
    try:
        cfg = load_config(config_path)
    except ConfigError as e:
        click.echo(str(e), err=True)
        raise SystemExit(1)

    exp_dir = _find_experiment_dir(config_path)
    if exp_dir is None:
        click.echo("No experiment directory found. Run 'generate' first.", err=True)
        raise SystemExit(1)

    providers = _create_providers(cfg)

    from assay.engine.reviewer import run_review

    try:
        result = asyncio.run(run_review(cfg, providers, exp_dir))
    except RuntimeError as e:
        click.echo(str(e), err=True)
        raise SystemExit(1)

    click.echo(f"Review complete. {result.reviews_created} reviews in {exp_dir}")


@cli.command()
@click.option(
    "--config", required=True, type=click.Path(exists=True), help="Path to YAML config file."
)
def extract(config: str) -> None:
    """Run the extract phase of an experiment."""
    config_path = Path(config)
    try:
        cfg = load_config(config_path)
    except ConfigError as e:
        click.echo(str(e), err=True)
        raise SystemExit(1)

    exp_dir = _find_experiment_dir(config_path)
    if exp_dir is None:
        click.echo("No experiment directory found. Run 'generate' and 'review' first.", err=True)
        raise SystemExit(1)

    from assay.engine.extractor import run_extract

    try:
        result = run_extract(cfg, exp_dir)
    except RuntimeError as e:
        click.echo(str(e), err=True)
        raise SystemExit(1)

    click.echo(f"Extract complete. {len(result.scores_files)} CSV(s) in {exp_dir / 'results'}")
