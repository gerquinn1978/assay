"""Doumont-ladder figures before and after the re-blind substitution.

Three ladder artefacts kept an expert name in visible text and were reviewed
with it. They were redacted and re-scored under both rubrics (the run's
reblind-review and reblind-grounded-review conditions; see redactions.txt in
the run directory). This script recomputes every ladder figure the book quotes,
first from the original score files (which must reproduce the published values)
and then with the re-blind rows substituted for those artefacts' first-pass rows.

Unit of analysis: the dashboard. A dashboard's score is the mean of its three
reviews; a group's score is the mean of its 20 dashboard scores.

Usage: python experiments/analysis/ladder_reblind.py   (from the assay root)
Writes ladder_reblind.json beside this script.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

RUN = Path("experiments/experiments/dashboard-doumont-isolation-google-20260815-221453/results")
OUT = Path(__file__).with_name("ladder_reblind.json")

GROUPS = [
    "ungrounded",
    "panel-minus-doumont",
    "doumont-name",
    "doumont-name-gloss",
    "doumont-name-principles",
]

# Values as published before the re-blind (Ch.3 Table 3.1, Ch.15 §15.7, as of
# 2026-10-07). The original computation must reproduce these to two decimals before
# anything else is trusted. The book's current, re-blind-substituted figures are gated
# by ch15_stats.py (LADDER_TARGETS).
PUBLISHED = {
    ("B", "message_driven_structure"): [5.58, 5.40, 5.32, 8.27, 9.95],
    ("B", "overall"): {"ungrounded": 8.29, "doumont-name-principles": 9.07},
    ("A", "overall"): {"ungrounded": 8.36, "doumont-name-principles": 8.09},
    ("B", "completeness"): {"ungrounded": 8.33, "doumont-name-principles": 7.38},
    ("A", "completeness"): {"ungrounded": 7.35, "doumont-name-principles": 5.60},
}


def read(path: Path) -> list[dict]:
    with path.open() as f:
        return list(csv.DictReader(f))


def group_means(rows: list[dict], mapping: dict[str, str], field: str) -> dict[str, float]:
    per_dash: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        per_dash[r["artefact"]].append(float(r[field]))
    for aid, vals in per_dash.items():
        assert len(vals) == 3, (aid, field, len(vals))
    per_group: dict[str, list[float]] = defaultdict(list)
    for aid, vals in per_dash.items():
        per_group[mapping[aid]].append(sum(vals) / 3)
    for g, vals in per_group.items():
        assert len(vals) == 20, (g, len(vals))
    return {g: sum(v) / len(v) for g, v in per_group.items()}


def substitute(original: list[dict], reblind: list[dict]) -> list[dict]:
    replaced = {r["artefact"] for r in reblind}
    kept = [r for r in original if r["artefact"] not in replaced]
    assert len(kept) == len(original) - 3 * len(replaced)
    return kept + reblind


def main() -> None:
    mapping = {r["anonymised_id"]: r["group"] for r in read(RUN / "group-mapping.csv")}
    data = {
        "A": (read(RUN / "ungrounded-review-scores.csv"), read(RUN / "reblind-review-scores.csv")),
        "B": (read(RUN / "grounded-review-scores.csv"), read(RUN / "reblind-grounded-review-scores.csv")),
    }
    reblind_ids = sorted({r["artefact"] for r in data["B"][1]})
    assert reblind_ids == sorted({r["artefact"] for r in data["A"][1]})

    fields = {
        "A": [k for k in data["A"][0][0] if k not in ("artefact", "reviewer")],
        "B": [k for k in data["B"][0][0] if k not in ("artefact", "reviewer")],
    }

    result: dict = {
        "reblind_artefacts": {aid: mapping[aid] for aid in reblind_ids},
        "rubrics": {},
    }
    for rubric, (orig, rb) in data.items():
        sub = substitute(orig, rb)
        result["rubrics"][rubric] = {}
        for field in fields[rubric]:
            before = group_means(orig, mapping, field)
            after = group_means(sub, mapping, field)
            result["rubrics"][rubric][field] = {
                g: {"before": round(before[g], 4), "after": round(after[g], 4),
                    "shift": round(after[g] - before[g], 4)}
                for g in GROUPS
            }

    # Gate: the original computation must reproduce the published figures.
    mismatches = []
    for (rubric, field), pub in PUBLISHED.items():
        cells = result["rubrics"][rubric][field]
        items = zip(GROUPS, pub) if isinstance(pub, list) else pub.items()
        for g, v in items:
            if round(cells[g]["before"], 2) != v:
                mismatches.append((rubric, field, g, cells[g]["before"], v))
    if mismatches:
        raise SystemExit(f"Original data does not reproduce published values: {mismatches}")

    mds = {g: result["rubrics"]["B"]["message_driven_structure"][g] for g in GROUPS}
    derived = {}
    for when in ("before", "after"):
        m = {g: mds[g][when] for g in GROUPS}
        name_step = m["doumont-name"] - m["panel-minus-doumont"]
        gloss_step = m["doumont-name-gloss"] - m["panel-minus-doumont"]
        total = m["doumont-name-principles"] - m["panel-minus-doumont"]
        derived[when] = {
            "bare_name_vs_panel": round(name_step, 4),
            "one_line_vs_panel": round(gloss_step, 4),
            "one_line_vs_name": round(m["doumont-name-gloss"] - m["doumont-name"], 4),
            "one_line_share_of_total_gain": round(gloss_step / total, 4),
        }
    result["message_driven_structure_steps"] = derived
    result["max_abs_group_shift"] = {
        rubric: max(abs(c["shift"]) for f in r.values() for c in f.values())
        for rubric, r in result["rubrics"].items()
    }

    OUT.write_text(json.dumps(result, indent=2) + "\n")
    print("Published values reproduced from original data.")
    print("Re-blind artefacts:", result["reblind_artefacts"])
    for (rubric, field), _ in PUBLISHED.items():
        cells = result["rubrics"][rubric][field]
        print(f"{rubric} {field}: " + "  ".join(
            f"{g} {c['before']:.3f}->{c['after']:.3f}" for g, c in cells.items()))
    print("MDS steps:", json.dumps(derived))
    print("Max |shift| per rubric, any field, any group:", result["max_abs_group_shift"])


if __name__ == "__main__":
    main()
