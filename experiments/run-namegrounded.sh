#!/usr/bin/env bash
# Run the name-grounding replication: producers are grounded by expert NAME and
# CITED WORKS only (no enumerated principles), so the manipulation is expert
# recall rather than an embedded design checklist. Run from the repository root.
#
# One provider per pass, fully sequential: generate -> strip -> review -> extract.
# This matters because `assay` resolves the experiment directory through the
# shared experiments/experiments/.last-experiment pointer — running two configs'
# phases interleaved would point the second config at the first config's run.
# The script rewrites that pointer before every non-generate phase.
#
# Usage:
#   bash experiments/run-namegrounded.sh                 # all three, in sequence
#   bash experiments/run-namegrounded.sh anthropic       # one provider
#   bash experiments/run-namegrounded.sh anthropic --resume
#
# --resume passes --resume to generate and review, reusing the newest existing
# run directory for that provider instead of starting a fresh one.

set -euo pipefail
cd "$(dirname "$0")/.."

POINTER="experiments/experiments/.last-experiment"

PROVIDERS=(anthropic openai google)
RESUME=""

for arg in "$@"; do
    case "$arg" in
        --resume) RESUME="--resume" ;;
        anthropic|openai|google) PROVIDERS=("$arg") ;;
        *) echo "ERROR: unknown argument '$arg'" >&2; exit 1 ;;
    esac
done

point_at_run_dir() {
    # $1 = provider. Writes the newest matching run dir into the pointer file.
    local run_dir
    run_dir=$(ls -dt experiments/experiments/dashboard-name-grounding-"$1"-* 2>/dev/null | head -n1 || true)
    if [[ -z "$run_dir" ]]; then
        echo "ERROR: no run directory for $1 — generate must have failed" >&2
        exit 1
    fi
    basename "$run_dir" > "$POINTER"
    echo "$run_dir"
}

for provider in "${PROVIDERS[@]}"; do
    config="experiments/dashboard-namegrounded-${provider}.yaml"
    if [[ ! -f "$config" ]]; then
        echo "ERROR: $config not found" >&2
        exit 1
    fi

    echo "=== name-grounding: ${provider} — generate ==="
    if [[ -n "$RESUME" ]]; then
        point_at_run_dir "$provider" >/dev/null
    fi
    assay generate $RESUME --config "$config"

    run_dir=$(point_at_run_dir "$provider")
    echo "=== name-grounding: ${provider} — ${run_dir##*/} ==="

    # Strip HTML comments so a reviewer cannot infer the producing group.
    assay strip   --config "$config"
    assay review  $RESUME --config "$config"
    assay extract --config "$config"
    echo
done

echo "Run complete. Per-rubric score CSVs are in each run's results/ directory."
