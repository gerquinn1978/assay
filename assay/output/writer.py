import shutil
from datetime import datetime, timezone
from pathlib import Path


def create_experiment_dir(
    base_dir: Path,
    experiment_name: str,
    config_path: Path,
) -> Path:
    """Create the experiment output directory structure.

    Returns the path to the created experiment directory.
    """
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    name = experiment_name or "experiment"
    exp_dir = base_dir / f"{name}-{timestamp}"
    exp_dir.mkdir(parents=True)
    (exp_dir / "artefacts").mkdir()
    (exp_dir / "reviews").mkdir()
    (exp_dir / "results").mkdir()
    shutil.copy2(config_path, exp_dir / "config.yaml")
    return exp_dir


def write_artefact(artefacts_dir: Path, artefact_id: str, content: str) -> Path:
    """Write an artefact file and return its path."""
    path = artefacts_dir / f"{artefact_id}.txt"
    path.write_text(content)
    return path
