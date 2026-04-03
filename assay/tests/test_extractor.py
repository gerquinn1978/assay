"""Tests for extract phase — score parsing, CSV output, group mapping (P3-C02).

Test cases: TC-EP-4-01, -02, TC-DO-1-01, -02, TC-DO-2-01, -02, TC-DO-5-01
"""

import csv
from pathlib import Path

from assay.engine.state import ExperimentState, PhaseState, save_state
from assay.models import (
    ExperimentConfig,
    ProducerGroup,
    ReviewConfig,
    ScoreField,
    ScoreFormat,
)


def _make_config(
    groups: list[dict] | None = None,
    review_configs: list[dict] | None = None,
    score_fields: list[str] | None = None,
) -> ExperimentConfig:
    if groups is None:
        groups = [
            {"name": "control", "user_prompt": "Write", "sample_size": 2},
            {"name": "treatment", "user_prompt": "Write better", "sample_size": 2},
        ]
    if score_fields is None:
        score_fields = ["quality"]
    if review_configs is None:
        review_configs = [
            {"name": "quality", "user_prompt": "Rate 1-5", "reviewers_per_artefact": 1},
        ]
    return ExperimentConfig(
        default_provider="anthropic",
        default_model="claude-sonnet-4-6",
        producer_groups=[
            ProducerGroup(
                name=g["name"],
                user_prompt=g["user_prompt"],
                sample_size=g["sample_size"],
            )
            for g in groups
        ],
        review_configs=[
            ReviewConfig(
                name=rc["name"],
                user_prompt=rc["user_prompt"],
                reviewers_per_artefact=rc["reviewers_per_artefact"],
            )
            for rc in review_configs
        ],
        score_format=ScoreFormat(fields=[ScoreField(name=f) for f in score_fields]),
    )


def _setup_experiment(
    tmp_path: Path,
    config: ExperimentConfig,
    shuffle_mapping: dict[str, str],
    review_contents: dict[str, str],
) -> Path:
    """Create experiment dir with completed review phase."""
    exp_dir = tmp_path / "test-exp-20260403-120000"
    exp_dir.mkdir()
    (exp_dir / "artefacts").mkdir()
    (exp_dir / "reviews").mkdir()
    (exp_dir / "results").mkdir()

    # Write review files
    completed_reviews = []
    for review_id, content in review_contents.items():
        # review_id is like "quality/artefact-001-r1"
        parts = review_id.split("/")
        config_name = parts[0]
        filename = parts[1] + ".txt"
        review_dir = exp_dir / "reviews" / config_name
        review_dir.mkdir(parents=True, exist_ok=True)
        (review_dir / filename).write_text(content)
        completed_reviews.append(review_id)

    # Build artefact IDs from config
    all_artefact_ids = []
    for group in config.producer_groups:
        for i in range(1, group.sample_size + 1):
            all_artefact_ids.append(f"{group.name}-{i:02d}")

    # State: review completed
    state = ExperimentState(
        experiment_id=exp_dir.name,
        generate=PhaseState(
            status="completed",
            completed=all_artefact_ids,
            total=len(all_artefact_ids),
        ),
        review=PhaseState(
            status="completed",
            completed=completed_reviews,
            total=len(completed_reviews),
        ),
        shuffle_mapping=shuffle_mapping,
    )
    save_state(state, exp_dir / "state.json")
    return exp_dir


# --- parse_scores tests ---


def test_parse_scores_extracts_values():
    """TC-EP-4-01: parse_scores extracts numeric values for configured fields."""
    from assay.engine.extractor import parse_scores

    content = "Some commentary\nSCORES:\nquality: 4\nclarity: 3.5"
    score_format = ScoreFormat(fields=[ScoreField(name="quality"), ScoreField(name="clarity")])

    scores = parse_scores(content, score_format)

    assert scores == {"quality": 4.0, "clarity": 3.5}


def test_parse_scores_missing_field_returns_none():
    """TC-EP-4-02: Missing field returns None and doesn't crash."""
    from assay.engine.extractor import parse_scores

    content = "SCORES:\nquality: 4"
    score_format = ScoreFormat(fields=[ScoreField(name="quality"), ScoreField(name="clarity")])

    scores = parse_scores(content, score_format)

    assert scores["quality"] == 4.0
    assert scores["clarity"] is None


def test_parse_scores_entirely_unparseable():
    """TC-EP-4-02: Entirely unparseable content returns all None."""
    from assay.engine.extractor import parse_scores

    content = "This review has no scores at all."
    score_format = ScoreFormat(fields=[ScoreField(name="quality"), ScoreField(name="clarity")])

    scores = parse_scores(content, score_format)

    assert scores == {"quality": None, "clarity": None}


def test_parse_scores_integer_values():
    """TC-DO-1-02: Integer scores are parsed as floats."""
    from assay.engine.extractor import parse_scores

    content = "SCORES:\nquality: 8"
    score_format = ScoreFormat(fields=[ScoreField(name="quality")])

    scores = parse_scores(content, score_format)

    assert scores["quality"] == 8.0
    assert isinstance(scores["quality"], float)


# --- CSV output tests ---


def test_csv_correct_structure(tmp_path):
    """TC-EP-4-01, TC-DO-1-01: CSV has correct rows and columns."""
    from assay.engine.extractor import run_extract

    config = _make_config(
        groups=[
            {"name": "g1", "user_prompt": "Write", "sample_size": 3},
            {"name": "g2", "user_prompt": "Write", "sample_size": 3},
        ],
        review_configs=[
            {"name": "quality", "user_prompt": "Rate", "reviewers_per_artefact": 3},
        ],
        score_fields=["dim1", "dim2", "dim3", "dim4"],
    )

    shuffle_mapping = {
        "g1-01": "artefact-001",
        "g1-02": "artefact-002",
        "g1-03": "artefact-003",
        "g2-01": "artefact-004",
        "g2-02": "artefact-005",
        "g2-03": "artefact-006",
    }

    # 6 artefacts x 3 reviewers = 18 reviews
    review_contents = {}
    for i in range(1, 7):
        for r in range(1, 4):
            review_id = f"quality/artefact-{i:03d}-r{r}"
            review_contents[review_id] = (
                f"Commentary\nSCORES:\ndim1: {i}\ndim2: {i + 1}\ndim3: {i + 2}\ndim4: {i + 3}"
            )

    exp_dir = _setup_experiment(tmp_path, config, shuffle_mapping, review_contents)
    run_extract(config, exp_dir)

    csv_path = exp_dir / "results" / "scores.csv"
    assert csv_path.exists()

    with open(csv_path) as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    # 6 artefacts x 3 reviewers = 18 rows
    assert len(rows) == 18
    # Check columns
    assert "artefact" in reader.fieldnames
    assert "reviewer" in reader.fieldnames
    assert "dim1" in reader.fieldnames
    assert "dim2" in reader.fieldnames
    assert "dim3" in reader.fieldnames
    assert "dim4" in reader.fieldnames


def test_csv_values_are_numeric(tmp_path):
    """TC-DO-1-02: CSV values are numeric (parseable as float)."""
    from assay.engine.extractor import run_extract

    config = _make_config(
        score_fields=["quality"],
    )
    shuffle_mapping = {
        "control-01": "artefact-001",
        "control-02": "artefact-002",
        "treatment-01": "artefact-003",
        "treatment-02": "artefact-004",
    }
    review_contents = {
        "quality/artefact-001-r1": "SCORES:\nquality: 7.5",
        "quality/artefact-002-r1": "SCORES:\nquality: 8",
        "quality/artefact-003-r1": "SCORES:\nquality: 6.0",
        "quality/artefact-004-r1": "SCORES:\nquality: 9",
    }

    exp_dir = _setup_experiment(tmp_path, config, shuffle_mapping, review_contents)
    run_extract(config, exp_dir)

    csv_path = exp_dir / "results" / "scores.csv"
    with open(csv_path) as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    for row in rows:
        val = row["quality"]
        assert val != ""
        float(val)  # Should not raise


def test_csv_unparseable_review_has_empty_values(tmp_path):
    """TC-EP-4-02: Unparseable review file produces empty values in CSV."""
    from assay.engine.extractor import run_extract

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 2}],
        score_fields=["quality", "clarity"],
    )
    shuffle_mapping = {
        "g1-01": "artefact-001",
        "g1-02": "artefact-002",
    }
    review_contents = {
        "quality/artefact-001-r1": "SCORES:\nquality: 4\nclarity: 3",
        "quality/artefact-002-r1": "This review has no scores whatsoever.",
    }

    exp_dir = _setup_experiment(tmp_path, config, shuffle_mapping, review_contents)
    run_extract(config, exp_dir)

    csv_path = exp_dir / "results" / "scores.csv"
    with open(csv_path) as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    # artefact-001 should have values
    row_001 = [r for r in rows if r["artefact"] == "artefact-001"][0]
    assert row_001["quality"] == "4.0"
    assert row_001["clarity"] == "3.0"

    # artefact-002 should have empty values
    row_002 = [r for r in rows if r["artefact"] == "artefact-002"][0]
    assert row_002["quality"] == ""
    assert row_002["clarity"] == ""


# --- Group mapping tests ---


def test_group_mapping_maps_all_artefacts(tmp_path):
    """TC-DO-2-01: Group mapping contains all artefacts."""
    from assay.engine.extractor import run_extract

    config = _make_config(
        groups=[
            {"name": "g1", "user_prompt": "Write", "sample_size": 5},
            {"name": "g2", "user_prompt": "Write", "sample_size": 5},
            {"name": "g3", "user_prompt": "Write", "sample_size": 5},
        ],
        score_fields=["quality"],
    )
    shuffle_mapping = {}
    idx = 1
    for gname in ["g1", "g2", "g3"]:
        for i in range(1, 6):
            shuffle_mapping[f"{gname}-{i:02d}"] = f"artefact-{idx:03d}"
            idx += 1

    review_contents = {}
    for i in range(1, 16):
        review_contents[f"quality/artefact-{i:03d}-r1"] = f"SCORES:\nquality: {i % 5 + 1}"

    exp_dir = _setup_experiment(tmp_path, config, shuffle_mapping, review_contents)
    run_extract(config, exp_dir)

    mapping_path = exp_dir / "results" / "group-mapping.csv"
    assert mapping_path.exists()

    with open(mapping_path) as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    assert len(rows) == 15
    assert "anonymised_id" in reader.fieldnames
    assert "group" in reader.fieldnames

    # Every anonymised ID should map to a group
    for row in rows:
        assert row["anonymised_id"].startswith("artefact-")
        assert row["group"] in ("g1", "g2", "g3")


def test_group_mapping_enables_join(tmp_path):
    """TC-DO-2-02: Group mapping can be joined with scores CSV."""
    from assay.engine.extractor import run_extract

    config = _make_config(score_fields=["quality"])
    shuffle_mapping = {
        "control-01": "artefact-001",
        "control-02": "artefact-002",
        "treatment-01": "artefact-003",
        "treatment-02": "artefact-004",
    }
    review_contents = {
        "quality/artefact-001-r1": "SCORES:\nquality: 4",
        "quality/artefact-002-r1": "SCORES:\nquality: 5",
        "quality/artefact-003-r1": "SCORES:\nquality: 3",
        "quality/artefact-004-r1": "SCORES:\nquality: 4",
    }

    exp_dir = _setup_experiment(tmp_path, config, shuffle_mapping, review_contents)
    run_extract(config, exp_dir)

    # Load both CSVs
    with open(exp_dir / "results" / "scores.csv") as f:
        scores_rows = list(csv.DictReader(f))
    with open(exp_dir / "results" / "group-mapping.csv") as f:
        mapping_rows = list(csv.DictReader(f))

    # Build lookup
    group_lookup = {r["anonymised_id"]: r["group"] for r in mapping_rows}

    # Join: every score row's artefact should be in the mapping
    for row in scores_rows:
        assert row["artefact"] in group_lookup
        group = group_lookup[row["artefact"]]
        assert group in ("control", "treatment")


# --- Multiple review configs ---


def test_separate_csv_per_review_config(tmp_path):
    """TC-DO-5-01: Multiple review configs produce separate CSVs."""
    from assay.engine.extractor import run_extract

    config = _make_config(
        groups=[{"name": "g1", "user_prompt": "Write", "sample_size": 2}],
        review_configs=[
            {"name": "ungrounded", "user_prompt": "Rate", "reviewers_per_artefact": 1},
            {
                "name": "expert-grounded",
                "user_prompt": "Rate with expertise",
                "reviewers_per_artefact": 1,
            },
        ],
        score_fields=["quality"],
    )
    shuffle_mapping = {
        "g1-01": "artefact-001",
        "g1-02": "artefact-002",
    }
    review_contents = {
        "ungrounded/artefact-001-r1": "SCORES:\nquality: 3",
        "ungrounded/artefact-002-r1": "SCORES:\nquality: 4",
        "expert-grounded/artefact-001-r1": "SCORES:\nquality: 5",
        "expert-grounded/artefact-002-r1": "SCORES:\nquality: 4",
    }

    exp_dir = _setup_experiment(tmp_path, config, shuffle_mapping, review_contents)
    run_extract(config, exp_dir)

    # Should produce separate CSVs per config
    csv1 = exp_dir / "results" / "ungrounded-scores.csv"
    csv2 = exp_dir / "results" / "expert-grounded-scores.csv"
    assert csv1.exists()
    assert csv2.exists()

    with open(csv1) as f:
        rows1 = list(csv.DictReader(f))
    with open(csv2) as f:
        rows2 = list(csv.DictReader(f))

    assert len(rows1) == 2
    assert len(rows2) == 2


def test_single_review_config_uses_scores_csv(tmp_path):
    """Single review config produces scores.csv (not config-name-scores.csv)."""
    from assay.engine.extractor import run_extract

    config = _make_config(score_fields=["quality"])
    shuffle_mapping = {
        "control-01": "artefact-001",
        "control-02": "artefact-002",
        "treatment-01": "artefact-003",
        "treatment-02": "artefact-004",
    }
    review_contents = {
        "quality/artefact-001-r1": "SCORES:\nquality: 4",
        "quality/artefact-002-r1": "SCORES:\nquality: 5",
        "quality/artefact-003-r1": "SCORES:\nquality: 3",
        "quality/artefact-004-r1": "SCORES:\nquality: 4",
    }

    exp_dir = _setup_experiment(tmp_path, config, shuffle_mapping, review_contents)
    run_extract(config, exp_dir)

    assert (exp_dir / "results" / "scores.csv").exists()
    # Should NOT have config-named file
    assert not (exp_dir / "results" / "quality-scores.csv").exists()
