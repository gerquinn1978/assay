#!/usr/bin/env bash
# Run the Doumont isolation arms. Prior runs never varied Doumont alone — the
# name-grounding config adds Jorion, Hull, Doumont and Zinsser as one block, so
# the near-null on message_driven_structure could not be attributed to his name
# rather than to the block. Arm B drops only Doumont; C restores only his name.
# C minus B is the isolated bare-name effect. D adds the writing-reference.md
# "Apply for:" gloss; E replaces the gloss with the four principle bullets.
# Google only — it showed the widest name-vs-principles gap (5.17 against 9.98)
# and so has the most room to move. Run from the repository root.
#
# Sequential: generate -> strip -> review -> extract. `assay` resolves the
# experiment directory through the shared experiments/experiments/.last-experiment
# pointer, so the pointer is rewritten before every non-generate phase.
#
# Usage:
#   bash experiments/run-doumont-isolation.sh
#   bash experiments/run-doumont-isolation.sh --resume
#
# --resume passes --resume to generate and review, reusing the newest existing
# run directory instead of starting a fresh one.

set -euo pipefail
cd "$(dirname "$0")/.."

POINTER="experiments/experiments/.last-experiment"
PROVIDER="google"
RESUME=""

for arg in "$@"; do
    case "$arg" in
        --resume) RESUME="--resume" ;;
        *) echo "ERROR: unknown argument '$arg'" >&2; exit 1 ;;
    esac
done

point_at_run_dir() {
    local run_dir
    run_dir=$(ls -dt experiments/experiments/dashboard-doumont-isolation-"$PROVIDER"-* 2>/dev/null | head -n1 || true)
    if [[ -z "$run_dir" ]]; then
        echo "ERROR: no run directory for $PROVIDER — generate must have failed" >&2
        exit 1
    fi
    basename "$run_dir" > "$POINTER"
    echo "$run_dir"
}

config="experiments/dashboard-doumont-isolation-${PROVIDER}.yaml"
if [[ ! -f "$config" ]]; then
    echo "ERROR: $config not found" >&2
    exit 1
fi

echo "=== doumont-isolation: ${PROVIDER} — generate ==="
if [[ -n "$RESUME" ]]; then
    point_at_run_dir >/dev/null
fi
assay generate $RESUME --config "$config"

run_dir=$(point_at_run_dir)
echo "=== doumont-isolation: ${PROVIDER} — ${run_dir##*/} ==="

# Strip HTML comments so a reviewer cannot infer the producing group.
assay strip   --config "$config"
assay review  $RESUME --config "$config"
assay extract --config "$config"

echo
echo "Run complete. Per-rubric score CSVs are in ${run_dir}/results/."
echo "Key contrast: message_driven_structure, doumont-name minus panel-minus-doumont."
