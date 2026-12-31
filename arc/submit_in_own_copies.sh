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
#   bash ../arc/submit_in_own_copies.sh CAMPAIGN RUNS.tsv [--build-base | --base LABEL] [--dry-run]
# --build-base  build the networks up to elec_s_140.nc in the working copy, with the cost file of the config,
#               and stop there. Generator costs enter at add_electricity, so runs with another cost file than
#               the shared network's (2050 instead of 2030 inputs) need a network of their own.
# --base LABEL  read the network that LABEL of the same campaign built with --build-base, once it has finished,
#               instead of the shared one.
# --dry-run     make the working copies and print the sbatch lines without submitting.
#
# RUNS.tsv has one line per job, with its fields separated by tabs; lines that start with # are skipped:
#   label  partition  CPUs  memory  time limit  config file  [opts to solve, where not all of the config's]
# The job ids are written to _runs/<campaign>/submissions.tsv. arc/collect_own_copies.sh moves the results
# into the shared results folder afterwards.
set -euo pipefail

USAGE="Usage: bash ../arc/submit_in_own_copies.sh CAMPAIGN RUNS.tsv [--build-base | --base LABEL] [--dry-run]"
[[ $# -ge 2 ]] || { echo "$USAGE" >&2; exit 2; }
CAMPAIGN=$1; RUNS=$2; shift 2
DRY_RUN=""; BUILD_BASE=""; BASE_LABEL=""
while [[ $# -gt 0 ]]; do
  case $1 in
    --dry-run) DRY_RUN=1 ;;
    --build-base) BUILD_BASE=1 ;;
    --base) BASE_LABEL=${2:?"--base needs a label"}; shift ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
  shift
done
[[ -z $BUILD_BASE || -z $BASE_LABEL ]] || { echo "$USAGE" >&2; exit 2; }
RUN_NAME=${RUN_NAME:-europe-year-140}
[[ -f Snakefile && -d "networks/$RUN_NAME" && -f "$RUNS" ]] || { echo "Run from pypsa-earth/, with an existing RUNS file." >&2; exit 2; }

MAIN=$PWD
ROOT=$(cd .. && pwd)
CAMPAIGN_DIR="$ROOT/_runs/$CAMPAIGN"
SUBMISSIONS="$CAMPAIGN_DIR/submissions.tsv"
# The folder whose networks and resources the working copies read.
BASE=$MAIN; if [[ -n $BASE_LABEL ]]; then BASE="$CAMPAIGN_DIR/$BASE_LABEL/pypsa-earth"; fi
if [[ -z $BUILD_BASE && ! -f "$BASE/networks/$RUN_NAME/elec_s_140.nc" ]]; then
  echo "ERROR: no elec_s_140.nc in $BASE/networks/$RUN_NAME" >&2; exit 3
fi
mkdir -p "$CAMPAIGN_DIR"
[[ -f "$SUBMISSIONS" ]] || printf 'jobid\tcluster\tlabel\tpartition\tcpus\tmem\ttime\tconfig\topts\tsubmitted\n' > "$SUBMISSIONS"

make_copy() {  # label, opts to solve, cost file
  local top="$CAMPAIGN_DIR/$1" work="$CAMPAIGN_DIR/$1/pypsa-earth" path name networks
  [[ ! -e "$top" ]] || { echo "ERROR: $top exists already." >&2; exit 3; }
  mkdir -p "$work/networks/$RUN_NAME" "$work/resources/$RUN_NAME" "$work/results" "$work/logs"
  ln -s "$ROOT/arc" "$top/arc"
  cp -p Snakefile config.default.yaml config.yaml config.tutorial.yaml sitecustomize.py "$work/"
  cp -rp scripts configs envs "$work/"
  ln -s "$MAIN/data" "$MAIN/cutouts" "$work/"
  networks="base.nc elec.nc elec_s.nc elec_s_140.nc"
  if [[ -n $BUILD_BASE ]]; then
    networks="base.nc"
    # simplify_network and cluster_network write their node regions here, so the copy has a folder of its own.
    mkdir "$work/resources/$RUN_NAME/bus_regions"
    cp -p "$BASE/resources/$RUN_NAME/bus_regions"/regions_{onshore,offshore}.geojson "$work/resources/$RUN_NAME/bus_regions/"
    echo "$3" > "$work/networks/$RUN_NAME/elec_cost_file.txt"
  fi
  for name in $networks; do
    ln "$BASE/networks/$RUN_NAME/$name" "$work/networks/$RUN_NAME/$name"
  done
  for path in "$BASE/resources/$RUN_NAME"/*; do
    name=$(basename "$path")
    if [[ -n $BUILD_BASE && $name == bus_regions ]]; then continue; fi
    # The demand of the ammonia plants is made again from the current node regions (build_ammonia_demand).
    if [[ $name == ammonia_demand_* ]]; then continue; fi
    if [[ -d $path ]]; then ln -s "$path" "$work/resources/$RUN_NAME/$name"; else ln "$path" "$work/resources/$RUN_NAME/$name"; fi
  done
  if [[ -n $2 ]]; then printf 'scenario:\n  opts: [%s]\n' "$2" > "$work/opts.yaml"; fi
}

grep -v '^#' "$RUNS" | while IFS=$'\t' read -r label partition cpus mem time config opts; do
  [[ -n $label ]] || continue
  [[ -f $config ]] || { echo "ERROR: no config $config" >&2; exit 3; }
  cost_file=$(sed -nE 's|^  file: "?(data/costs[^" ]*)"?.*|\1|p' "$config")
  # A run may use a variant of the cost file that built the network (costs_td2030_cheapbatt.csv for
  # costs_td2030.csv) if they differ only in the stores, which add_extra_components adds.
  built_with=$(cat "$BASE/networks/$RUN_NAME/elec_cost_file.txt" 2>/dev/null || true)
  if [[ -z $BUILD_BASE && -n $built_with && $cost_file != "${built_with%.csv}"* ]]; then
    echo "ERROR: $config uses ${cost_file:-no cost file}, but the network was built with $built_with (see --build-base)." >&2; exit 3
  fi
  make_copy "$label" "$opts" "$cost_file"
  target=solve_all_networks
  allowed="add_extra_components prepare_network solve_network solve_all_networks"
  if grep -q '^ *opts:.*NH3dem\|^ *- .*NH3dem' "$config"; then allowed="$allowed build_ammonia_demand"; fi
  if [[ -n $BUILD_BASE ]]; then
    target="networks/$RUN_NAME/elec_s_140.nc"; allowed="add_electricity simplify_network cluster_network"
  fi
  files=("$config"); if [[ -n $opts ]]; then files+=(opts.yaml); fi
  line=(sbatch --parsable --clusters=arc --partition="$partition" --cpus-per-task="$cpus" --mem="$mem" --time="$time"
    --job-name="$label" ../arc/jobs/02_build_networks_and_solve_power.sh "$label" "${files[@]}")
  if [[ -n $DRY_RUN ]]; then echo "$label: ${line[*]}"; continue; fi
  raw=$(cd "$CAMPAIGN_DIR/$label/pypsa-earth" && ARC_TARGET="$target" ARC_ALLOWED_RULES="$allowed" "${line[@]}" < /dev/null)
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "${raw%%;*}" "${raw##*;}" "$label" "$partition" "$cpus" "$mem" "$time" \
    "$config" "$opts" "$(date +%FT%R)" | tee -a "$SUBMISSIONS"
done
