#!/usr/bin/env python3
"""Set up the cross-review experiment.

The original three experiments (dashboard-{anthropic,openai,google}) had each
model review its OWN dashboards. This script sets up the off-diagonal of the
3x3 matrix: each model reviews the dashboards produced by the OTHER two models,
using the exact same review rubrics.

Structure: one config + one experiment directory per (producer x reviewer)
pair — six in total. Keeping each reviewer model in its own config means one
`assay review` invocation drives exactly one model, never two concurrently.

For each pair (producer P reviewed by reviewer R) it:
  1. Derives experiments/cross-review-<P>-by-<R>.yaml from the original
     dashboard-<P>.yaml. The review rubrics (user_prompt + score_format) are
     copied verbatim; only the reviewer provider/model is changed.
  2. Pre-seeds experiments/experiments/cross-review-<P>-by-<R>-<ts>/ with
     copies of P's 60 existing dashboards and a state.json marking the
     generate phase complete, so `assay review` can run against them.

Re-running is safe: configs are overwritten, seeded dirs are created fresh
only if none exists for that config name.

Usage:  python experiments/setup-cross-review.py
"""

from __future__ import annotations

import copy
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import yaml

EXPERIMENTS_DIR = Path(__file__).parent
RUNS_DIR = EXPERIMENTS_DIR / "experiments"

# Reviewer model IDs — identical to what each original run used (EP: only the
# reviewed model's identity changes; the reviewer model is held constant).
MODEL_IDS = {
    "anthropic": "claude-opus-4-6",
    "openai": "gpt-5.4",
    "google": "gemini-3.1-pro-preview",
}

# Producer model -> original completed run directory holding its 60 dashboards.
ORIGINAL_RUNS = {
    "anthropic": "dashboard-grounding-anthropic-20260405-184220",
    "openai": "dashboard-grounding-openai-20260405-164549",
    "google": "dashboard-grounding-google-20260405-150242",
}


def build_config(producer: str, reviewer: str) -> dict:
    """Derive the cross-review config for one (producer, reviewer) pair."""
    original = yaml.safe_load(
        (EXPERIMENTS_DIR / f"dashboard-{producer}.yaml").read_text(encoding="utf-8")
    )

    review_configs: list[dict] = []
    for rc in original["review_configs"]:
        # Skip partial re-run configs (e.g. google's "reblind-review"): these
        # apply an existing rubric to a subset via include_artefacts and are not
        # a distinct review criterion. A cross-review applies each full rubric
        # to every artefact.
        if rc.get("include_artefacts"):
            print(f"    skipping partial re-run config '{rc['name']}' (include_artefacts set)")
            continue
        new_rc = copy.deepcopy(rc)  # rubric name kept verbatim (one reviewer per config)
        new_rc["provider"] = reviewer
        new_rc["model"] = MODEL_IDS[reviewer]
        review_configs.append(new_rc)

    config = copy.deepcopy(original)
    config["name"] = f"cross-review-{producer}-by-{reviewer}"
    config["description"] = (
        f"Cross-model review: the {reviewer} model ({MODEL_IDS[reviewer]}) reviews the "
        f"{producer} model's market risk dashboards, using the identical rubrics from the "
        f"original dashboard-{producer} experiment. Review-only — artefacts are pre-seeded "
        f"from {ORIGINAL_RUNS[producer]}; do NOT run `generate` against this config. "
        f"producer_groups below are retained only to document how the dashboards were made."
    )
    # The reviewer is the only model exercised; generate never runs.
    config["default_provider"] = reviewer
    config["default_model"] = MODEL_IDS[reviewer]
    config["review_configs"] = review_configs
    return config


def seed_run_dir(producer: str, config_name: str) -> Path | None:
    """Create a pre-seeded experiment directory. Returns it, or None if one exists."""
    existing = sorted(RUNS_DIR.glob(f"{config_name}-*"))
    if existing:
        print(f"    seeded dir already exists: {existing[-1].name} (skipping)")
        return None

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = RUNS_DIR / f"{config_name}-{ts}"
    artefacts_dir = run_dir / "artefacts"
    artefacts_dir.mkdir(parents=True)

    src_artefacts = RUNS_DIR / ORIGINAL_RUNS[producer] / "artefacts"
    artefact_ids: list[str] = []
    for src in sorted(src_artefacts.glob("*.html")):
        shutil.copy2(src, artefacts_dir / src.name)
        artefact_ids.append(src.stem)

    # group = artefact id without its trailing "-NN" index (e.g. "fully-grounded")
    artefact_groups = {aid: aid.rsplit("-", 1)[0] for aid in artefact_ids}

    state = {
        "experiment_id": run_dir.name,
        "generate": {
            "status": "completed",
            "completed": artefact_ids,
            "failed": {},
            "total": len(artefact_ids),
        },
        "review": {"status": "not_started", "completed": [], "failed": {}, "total": 0},
        "cost": {},
        "shuffle_mapping": {},
        "artefact_groups": artefact_groups,
    }
    (run_dir / "state.json").write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(f"    seeded {run_dir.name} with {len(artefact_ids)} dashboards")
    return run_dir


def cleanup_obsolete() -> None:
    """Remove artefacts from the earlier 3-config (two-reviewers-per-config) layout."""
    removed = []
    for stale in EXPERIMENTS_DIR.glob("cross-review-*-dashboards.yaml"):
        stale.unlink()
        removed.append(stale.name)
    for stale in RUNS_DIR.glob("cross-review-*-dashboards-*"):
        if stale.is_dir():
            shutil.rmtree(stale)
            removed.append(stale.name + "/")
    if removed:
        print("Removed obsolete 3-config layout:")
        for name in removed:
            print(f"  - {name}")
        print()


def main() -> None:
    print(f"Cross-review setup ({datetime.now(timezone.utc).date()})\n")
    cleanup_obsolete()

    pairs = [(p, r) for p in MODEL_IDS for r in MODEL_IDS if p != r]
    for producer, reviewer in pairs:
        config_name = f"cross-review-{producer}-by-{reviewer}"
        print(f"{producer} dashboards reviewed by {reviewer}:")

        config = build_config(producer, reviewer)
        config_path = EXPERIMENTS_DIR / f"{config_name}.yaml"
        with config_path.open("w", encoding="utf-8") as f:
            f.write("# Generated by setup-cross-review.py — review-only cross-model config\n")
            yaml.safe_dump(config, f, sort_keys=False, default_flow_style=False, width=1000)
        print(f"    wrote {config_path.name}")

        seed_run_dir(producer, config_name)
        print()

    print("Done. To run the cross-review (one reviewer model at a time):")
    print("  bash experiments/run-cross-review.sh")


if __name__ == "__main__":
    main()
