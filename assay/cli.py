import asyncio
from pathlib import Path

import click

from assay.config import load_config
from assay.errors import ConfigError, StateError
from assay.providers.factory import create_providers


def _find_experiment_dir(config_path: Path) -> Path | None:
    """Find the most recent experiment directory for this config.

    Checks .last-experiment pointer first (I6), then falls back to glob.
    """
    output_dir = config_path.parent
    pointer = output_dir / ".last-experiment"
    if pointer.exists():
        name = pointer.read_text(encoding="utf-8").strip()
        candidate = output_dir / name
        if candidate.is_dir() and (candidate / "state.json").exists():
            return candidate

    exp_dirs = sorted(output_dir.glob("*-*-*"), reverse=True)
    for d in exp_dirs:
        if d.is_dir() and (d / "state.json").exists():
            return d
    return None


def _get_needed_providers(config) -> set[str]:
    """Collect all provider names needed by the config."""
    needed = {config.default_provider}
    for pg in config.producer_groups:
        if pg.provider:
            needed.add(pg.provider)
    for rc in config.review_configs:
        if rc.provider:
            needed.add(rc.provider)
    return needed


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

    providers = create_providers(_get_needed_providers(cfg))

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

    providers = create_providers(_get_needed_providers(cfg))

    from assay.engine.reviewer import run_review

    try:
        result = asyncio.run(run_review(cfg, providers, exp_dir))
    except StateError as e:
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
    except (StateError, RuntimeError) as e:
        click.echo(str(e), err=True)
        raise SystemExit(1)

    click.echo(f"Extract complete. {len(result.scores_files)} CSV(s) in {exp_dir / 'results'}")
