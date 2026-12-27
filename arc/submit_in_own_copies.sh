#!/bin/bash
# Submit scenarios that share a run.name so that they can run at the same time, each in its own working copy.
#
# Job 02 rebuilds networks/<run.name>/elec_s_140_ec*.nc for every scenario, so two scenarios with the same
# run.name overwrite each other's files when they run at the same time in one folder. This script gives each
# job a folder, _runs/<campaign>/<label>/, that reads the shared network and data and writes its own
# intermediates, results and logs:
#   - the Snakefile, default configs, scripts/, configs/ and envs/ are copies, so a later edit cannot change
#     a queued job;
#   - data/, cutouts/ and the folders in resources/<run.name>/ are links to the shared ones;
#   - the networks up to elec_s_140.nc and the files in resources/<run.name>/ are hard links, which take no
#     space and keep their time stamps, so Snakemake does not rebuild them.
# Each job stops before it builds anything if its dry-run lists a rule beyond those that follow elec_s_140.nc
# (ARC_ALLOWED_RULES in job 02).
#
# Usage, from pypsa-earth/ on the ARC login node (file operations and sbatch only):
#   bash ../arc/submit_in_own_copies.sh CAMPAIGN RUNS.tsv [--dry-run]
# --dry-run makes the working copies and prints the sbatch lines without submitting.
#
# RUNS.tsv has one line per job, with its fields separated by tabs; lines that start with # are skipped:
#   label  partition  CPUs  memory  time limit  config file  [opts to solve, where not all of the config's]
# The job ids are written to _runs/<campaign>/submissions.tsv. arc/collect_own_copies.sh moves the results
# into the shared results folder afterwards.
set -euo pipefail

[[ $# -ge 2 ]] || { echo "Usage: bash ../arc/submit_in_own_copies.sh CAMPAIGN RUNS.tsv [--dry-run]" >&2; exit 2; }
CAMPAIGN=$1; RUNS=$2; DRY_RUN=${3:-}
RUN_NAME=${RUN_NAME:-europe-year-140}
[[ -f Snakefile && -d "networks/$RUN_NAME" && -f "$RUNS" ]] || { echo "Run from pypsa-earth/, with an existing RUNS file." >&2; exit 2; }

MAIN=$PWD
ROOT=$(cd .. && pwd)
CAMPAIGN_DIR="$ROOT/_runs/$CAMPAIGN"
SUBMISSIONS="$CAMPAIGN_DIR/submissions.tsv"
mkdir -p "$CAMPAIGN_DIR"
[[ -f "$SUBMISSIONS" ]] || printf 'jobid\tcluster\tlabel\tpartition\tcpus\tmem\ttime\tconfig\topts\tsubmitted\n' > "$SUBMISSIONS"

make_copy() {  # label, opts to solve
  local top="$CAMPAIGN_DIR/$1" work="$CAMPAIGN_DIR/$1/pypsa-earth" path name
  [[ ! -e "$top" ]] || { echo "ERROR: $top exists already." >&2; exit 3; }
  mkdir -p "$work/networks/$RUN_NAME" "$work/resources/$RUN_NAME" "$work/results" "$work/logs"
  ln -s "$ROOT/arc" "$top/arc"
  cp -p Snakefile config.default.yaml config.yaml config.tutorial.yaml sitecustomize.py "$work/"
  cp -rp scripts configs envs "$work/"
  ln -s "$MAIN/data" "$MAIN/cutouts" "$work/"
  for name in base.nc elec.nc elec_s.nc elec_s_140.nc; do
    ln "$MAIN/networks/$RUN_NAME/$name" "$work/networks/$RUN_NAME/$name"
  done
  for path in "$MAIN/resources/$RUN_NAME"/*; do
    name=$(basename "$path")
    # The demand of the ammonia plants is made again from the current node regions (build_ammonia_demand).
    if [[ $name == ammonia_demand_* ]]; then continue; fi
    if [[ -d $path ]]; then ln -s "$path" "$work/resources/$RUN_NAME/$name"; else ln "$path" "$work/resources/$RUN_NAME/$name"; fi
  done
  if [[ -n $2 ]]; then printf 'scenario:\n  opts: [%s]\n' "$2" > "$work/opts.yaml"; fi
}

grep -v '^#' "$RUNS" | while IFS=$'\t' read -r label partition cpus mem time config opts; do
  [[ -n $label ]] || continue
  [[ -f $config ]] || { echo "ERROR: no config $config" >&2; exit 3; }
  make_copy "$label" "$opts"
  allowed="add_extra_components prepare_network solve_network solve_all_networks"
  if grep -q '^ *opts:.*NH3dem\|^ *- .*NH3dem' "$config"; then allowed="$allowed build_ammonia_demand"; fi
  files=("$config"); if [[ -n $opts ]]; then files+=(opts.yaml); fi
  line=(sbatch --parsable --clusters=arc --partition="$partition" --cpus-per-task="$cpus" --mem="$mem" --time="$time"
    --job-name="$label" ../arc/jobs/02_build_networks_and_solve_power.sh "$label" "${files[@]}")
  if [[ $DRY_RUN == --dry-run ]]; then echo "$label: ${line[*]}"; continue; fi
  raw=$(cd "$CAMPAIGN_DIR/$label/pypsa-earth" && ARC_ALLOWED_RULES="$allowed" "${line[@]}" < /dev/null)
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "${raw%%;*}" "${raw##*;}" "$label" "$partition" "$cpus" "$mem" "$time" \
    "$config" "$opts" "$(date +%FT%R)" | tee -a "$SUBMISSIONS"
done
