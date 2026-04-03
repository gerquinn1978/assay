from pathlib import Path

import click

from assay.config import load_config
from assay.errors import ConfigError


def load_and_validate_config(config: str) -> None:
    """Load config file, raising SystemExit(1) on ConfigError."""
    try:
        load_config(Path(config))
    except ConfigError as e:
        click.echo(str(e), err=True)
        raise SystemExit(1)


@click.group()
def cli() -> None:
    """Assay — LLM experiment runner."""


@cli.command()
@click.option("--config", required=True, type=click.Path(), help="Path to YAML config file.")
@click.option("--resume", is_flag=True, default=False, help="Resume a previous run.")
def generate(config: str, resume: bool) -> None:
    """Run the generate phase of an experiment."""
    load_and_validate_config(config)
    msg = "Generate phase starting..."
    if resume:
        msg += " (resume mode)"
    click.echo(msg)


@cli.command()
@click.option("--config", required=True, type=click.Path(), help="Path to YAML config file.")
@click.option("--resume", is_flag=True, default=False, help="Resume a previous run.")
def review(config: str, resume: bool) -> None:
    """Run the review phase of an experiment."""
    load_and_validate_config(config)
    msg = "Review phase starting..."
    if resume:
        msg += " (resume mode)"
    click.echo(msg)


@cli.command()
@click.option("--config", required=True, type=click.Path(), help="Path to YAML config file.")
def extract(config: str) -> None:
    """Run the extract phase of an experiment."""
    load_and_validate_config(config)
    click.echo("Extract phase starting...")
