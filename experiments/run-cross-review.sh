#!/usr/bin/env bash
# Run the cross-review experiment: each model reviews the other two models'
# dashboards, ONE reviewer model per invocation. Run from the repository root.
#
# There are six (producer x reviewer) pairs. Each is an independent config and
# experiment directory, so a single `assay review` call drives exactly one
# reviewer model — openai and google never run concurrently.
#
# The `assay review` command locates an experiment directory via the
# experiments/experiments/.last-experiment pointer; this script sets that
# pointer to the matching pre-seeded directory before each pair.
#
# Pass a single pair (e.g. "anthropic-by-openai") to run just one;
# with no argument it runs all six in sequence.
#
# Usage:  bash experiments/run-cross-review.sh [<producer>-by-<reviewer>]

set -euo pipefail
cd "$(dirname "$0")/.."

POINTER="experiments/experiments/.last-experiment"

PAIRS=(
    anthropic-by-openai   anthropic-by-google
    openai-by-anthropic   openai-by-google
    google-by-anthropic   google-by-openai
)
if [[ $# -ge 1 ]]; then
    PAIRS=("$1")
fi

for pair in "${PAIRS[@]}"; do
    config="experiments/cross-review-${pair}.yaml"
    if [[ ! -f "$config" ]]; then
        echo "ERROR: $config not found — run: python experiments/setup-cross-review.py" >&2
        exit 1
    fi

    run_dir=$(ls -dt experiments/experiments/cross-review-"${pair}"-* 2>/dev/null | head -n1 || true)
    if [[ -z "$run_dir" ]]; then
        echo "ERROR: no seeded directory for $pair — run setup-cross-review.py first" >&2
        exit 1
    fi

    echo "=== cross-review: ${pair} (${run_dir##*/}) ==="
    basename "$run_dir" > "$POINTER"

    # Strip HTML comments so the reviewer cannot infer the producing model (blindness).
    assay strip   --config "$config"
    assay review  --config "$config"
    assay extract --config "$config"
    echo
done

echo "Cross-review complete. Per-rubric score CSVs are in each run's results/ directory."
