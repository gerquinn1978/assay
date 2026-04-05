import asyncio
import logging
import os
from pathlib import Path

import click
from dotenv import dotenv_values

from assay.config import load_config
from assay.errors import ConfigError, StateError
from assay.providers.factory import create_providers

logger = logging.getLogger(__name__)


def _find_experiment_dir(config_path: Path) -> Path | None:
    """Find the most recent experiment directory for this config.

    Checks .last-experiment pointer first (I6), then falls back to glob.
    """
    experiments_dir = config_path.parent / "experiments"
    if not experiments_dir.is_dir():
        return None
    pointer = experiments_dir / ".last-experiment"
    if pointer.exists():
        name = pointer.read_text(encoding="utf-8").strip()
        if name and Path(name).name == name:  # No path separators
            candidate = experiments_dir / name
            if (
                candidate.resolve().is_relative_to(experiments_dir.resolve())
                and candidate.is_dir()
                and (candidate / "state.json").exists()
            ):
                return candidate

    exp_dirs = sorted(experiments_dir.glob("*-*-*"), key=lambda d: d.stat().st_mtime, reverse=True)
    for d in exp_dirs:
        if d.is_dir() and (d / "state.json").exists():
            return d
    return None


def _load_env() -> None:
    """Load .env from cwd and report which keys were set (not the values)."""
    env_path = Path.cwd() / ".env"
    if not env_path.is_file():
        return
    values = dotenv_values(env_path)
    loaded = []
    for key, val in values.items():
        if val is not None:
            os.environ.setdefault(key, val)
            loaded.append(key)
    if loaded:
        logger.debug("Loaded from .env: %s", ", ".join(loaded))


@click.group()
def cli() -> None:
    """Assay — LLM experiment runner."""
    _load_env()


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
        providers = create_providers(cfg.required_providers(), timeout=cfg.timeout)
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
        providers = create_providers(cfg.required_providers(), timeout=cfg.timeout)
    except ConfigError as e:
        click.echo(str(e), err=True)
        raise SystemExit(1)

    exp_dir = _find_experiment_dir(config_path)
    if exp_dir is None:
        click.echo("No experiment directory found. Run 'generate' first.", err=True)
        raise SystemExit(1)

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


@cli.command()
@click.option(
    "--config", required=True, type=click.Path(exists=True), help="Path to YAML config file."
)
def strip(config: str) -> None:
    """Strip comments from artefact files to prevent group identity leakage."""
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

    from assay.engine.sanitiser import sanitise_artefacts

    artefacts_dir = exp_dir / "artefacts"
    modified = sanitise_artefacts(artefacts_dir, extension=cfg.artefact_extension)
    click.echo(f"Stripped comments from {len(modified)} artefacts in {artefacts_dir}")
    if modified:
        click.echo("Modified artefacts:")
        for artefact_id in modified:
            click.echo(f"  {artefact_id}")
