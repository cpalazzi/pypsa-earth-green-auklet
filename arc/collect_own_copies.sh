#!/bin/bash
# Move the finished results of arc/submit_in_own_copies.sh into the shared results folder, with their logs.
#
# Usage, from pypsa-earth/ on the ARC login node (file operations only), as often as needed:
#   bash ../arc/collect_own_copies.sh CAMPAIGN [LABEL ...]     default: every label of the campaign
# A label is skipped while its job is queued or running. A result that already exists in the shared folder is
# not overwritten.
set -euo pipefail

[[ $# -ge 1 ]] || { echo "Usage: bash ../arc/collect_own_copies.sh CAMPAIGN [LABEL ...]" >&2; exit 2; }
CAMPAIGN=$1; shift
RUN_NAME=${RUN_NAME:-europe-year-140}
[[ -f Snakefile ]] || { echo "Run from pypsa-earth/." >&2; exit 2; }
CAMPAIGN_DIR="$(cd .. && pwd)/_runs/$CAMPAIGN"
RESULTS="results/$RUN_NAME/networks"; LOGS="logs/$RUN_NAME/solve_network"
mkdir -p "$RESULTS" "$LOGS"

if [[ $# -eq 0 ]]; then set -- $(tail -n +2 "$CAMPAIGN_DIR/submissions.tsv" | cut -f3 | sort -u); fi
ACTIVE=$(squeue -M all -h -u "$USER" -o %j 2>/dev/null || true)
for label in "$@"; do
  if grep -qxF -- "$label" <<< "$ACTIVE"; then echo "$label: still queued or running"; continue; fi
  work="$CAMPAIGN_DIR/$label/pypsa-earth"; found=0
  for path in "$work/$RESULTS"/*.nc; do
    [[ -f $path ]] || continue
    found=1; name=$(basename "$path")
    if [[ -e "$RESULTS/$name" ]]; then echo "$label: $name is already in $RESULTS, left where it is"; continue; fi
    mv -n "$path" "$RESULTS/"; echo "$label: $name"
  done
  if [[ $found == 0 ]]; then echo "$label: no result to move"; fi
  cp -pn "$work/$LOGS"/* "$LOGS/" 2>/dev/null || true
done
