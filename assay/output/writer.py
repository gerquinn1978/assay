import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path


def sanitise_name(name: str) -> str:
    """Sanitise a name for use in filesystem paths (C1)."""
    return re.sub(r"[^\w\-]", "_", name)


def create_experiment_dir(
    base_dir: Path,
    experiment_name: str,
    config_path: Path,
) -> Path:
    """Create the experiment output directory structure.

    Returns the path to the created experiment directory.
    """
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    name = sanitise_name(experiment_name or "experiment")
    exp_dir = base_dir / "experiments" / f"{name}-{timestamp}"
    exp_dir.mkdir(parents=True)
    (exp_dir / "artefacts").mkdir()
    (exp_dir / "reviews").mkdir()
    shutil.copy2(config_path, exp_dir / "config.yaml")
    return exp_dir


def validate_path(file_path: Path, parent_dir: Path) -> None:
    """Validate that file_path resolves within parent_dir (C2).

    Uses containment check (is_relative_to) rather than exact-parent equality,
    so nested subdirectories are also validated correctly.
    """
    if not file_path.resolve().is_relative_to(parent_dir.resolve()):
        raise ValueError(f"Path traversal detected: {file_path} not in {parent_dir}")


def atomic_write_text(path: Path, content: str) -> None:
    """Write text atomically using temp-rename pattern (I3, ADR-004)."""
    fd, tmp_path = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        Path(tmp_path).replace(path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def write_artefact(artefacts_dir: Path, artefact_id: str, content: str, extension: str = ".txt") -> Path:
    """Write an artefact file and return its path."""
    safe_id = sanitise_name(artefact_id)
    path = artefacts_dir / f"{safe_id}{extension}"
    validate_path(path, artefacts_dir)
    atomic_write_text(path, content)
    return path
