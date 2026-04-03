"""Extract phase — parse review scores, produce CSV output.

Parses review files for score values, writes a scores CSV (one row per
review), and writes a group mapping CSV that maps anonymised IDs back
to producer groups. Supports multiple review configs with separate CSVs.
"""

from __future__ import annotations

import csv
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from assay.engine.state import load_state
from assay.models import ExperimentConfig, ScoreFormat

logger = logging.getLogger(__name__)


@dataclass
class ExtractResult:
    """Result of an extract phase run."""

    experiment_dir: Path
    scores_files: list[Path]
    group_mapping_file: Path


def parse_scores(content: str, score_format: ScoreFormat) -> dict[str, float | None]:
    """Parse score values from a review response.

    For each configured field, searches for a line matching
    ``{field_name}: {numeric_value}``. Returns None for missing fields.
    """
    scores: dict[str, float | None] = {}
    for field in score_format.fields:
        pattern = rf"{re.escape(field.name)}:\s*(\d+(?:\.\d+)?)"
        match = re.search(pattern, content)
        scores[field.name] = float(match.group(1)) if match else None
    return scores


def _write_scores_csv(
    csv_path: Path,
    review_dir: Path,
    review_config_name: str,
    score_format: ScoreFormat,
    shuffle_mapping: dict[str, str],
) -> int:
    """Write a scores CSV for one review config. Returns row count."""
    # Collect all anonymised IDs from the shuffle mapping
    anon_ids = sorted(set(shuffle_mapping.values()))

    # Determine reviewer numbers from files
    config_dir = review_dir / review_config_name
    if not config_dir.exists():
        logger.warning("Review directory not found: %s", config_dir)
        return 0

    field_names = [f.name for f in score_format.fields]
    rows: list[dict[str, str]] = []

    for anon_id in anon_ids:
        # Find all review files for this artefact
        review_files = sorted(config_dir.glob(f"{anon_id}-r*.txt"))
        for review_file in review_files:
            # Extract reviewer number from filename: artefact-001-r1.txt -> 1
            stem = review_file.stem  # artefact-001-r1
            reviewer_num = stem.split("-r")[-1]

            content = review_file.read_text()
            scores = parse_scores(content, score_format)

            row: dict[str, str] = {
                "artefact": anon_id,
                "reviewer": reviewer_num,
            }
            for fname in field_names:
                val = scores.get(fname)
                row[fname] = str(val) if val is not None else ""
            rows.append(row)

    # Write CSV
    columns = ["artefact", "reviewer"] + field_names
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)

    return len(rows)


def _write_group_mapping_csv(
    csv_path: Path,
    shuffle_mapping: dict[str, str],
) -> None:
    """Write group mapping CSV from shuffle mapping.

    Maps anonymised_id to group name (extracted from original_id prefix).
    """
    rows: list[dict[str, str]] = []
    for original_id, anon_id in sorted(shuffle_mapping.items(), key=lambda x: x[1]):
        # Original ID format: "{group_name}-{nn}" -> extract group name
        # Handle group names with hyphens: everything except the last -NN segment
        parts = original_id.rsplit("-", 1)
        group_name = parts[0]
        rows.append({"anonymised_id": anon_id, "group": group_name})

    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["anonymised_id", "group"])
        writer.writeheader()
        writer.writerows(rows)


def run_extract(
    config: ExperimentConfig,
    experiment_dir: Path,
) -> ExtractResult:
    """Run the extract phase of an experiment."""
    state_path = experiment_dir / "state.json"
    state = load_state(state_path)

    if state is None:
        raise RuntimeError(f"No state file found at {state_path}")
    if state.review.status != "completed":
        raise RuntimeError(f"Review phase not complete (status: {state.review.status})")

    reviews_dir = experiment_dir / "reviews"
    results_dir = experiment_dir / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    shuffle_mapping = state.shuffle_mapping

    # Write scores CSV(s)
    scores_files: list[Path] = []
    multiple_configs = len(config.review_configs) > 1

    for rc in config.review_configs:
        if multiple_configs:
            csv_path = results_dir / f"{rc.name}-scores.csv"
        else:
            csv_path = results_dir / "scores.csv"

        row_count = _write_scores_csv(
            csv_path, reviews_dir, rc.name, config.score_format, shuffle_mapping
        )
        scores_files.append(csv_path)
        logger.info("Wrote %d rows to %s", row_count, csv_path)

    # Write group mapping CSV
    group_mapping_path = results_dir / "group-mapping.csv"
    _write_group_mapping_csv(group_mapping_path, shuffle_mapping)
    logger.info("Wrote group mapping to %s", group_mapping_path)

    return ExtractResult(
        experiment_dir=experiment_dir,
        scores_files=scores_files,
        group_mapping_file=group_mapping_path,
    )
