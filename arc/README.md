# ARC Cluster Scripts

This directory contains scripts for running PyPSA-Earth on the Oxford ARC (Advanced Research Computing) cluster.

## Scripts

### `arc_initial_setup.sh`
Interactive setup script for first-time ARC setup.

### `arc_check_run_inputs.sh`
Preflight checker for profile-reuse scenarios.

What it does:
- Reads the scenario config
- Verifies expected renewable profile files in `resources/<run.name>/renewable_profiles/`
- Prints an exact rebuild command if required profiles are missing

Usage:
```bash
cd pypsa-earth
../arc/arc_check_run_inputs.sh configs/scenarios/config.europe-year-140-co2-zero-h2-power.yaml
```

### `build-pypsa-earth-env`
SLURM job script to build the conda environment.

### `jobs/01_build_profiles.sh`
Step 1 submission script.

What it does:
- Builds renewable profiles (Atlite-heavy stage) for the given config
- Uses standard PyPSA-Earth/Snakemake dependency resolution

Usage:
```bash
cd pypsa-earth
sbatch ../arc/jobs/01_build_profiles.sh <run-label> <config-file> [additional-configs...]
```

### `jobs/02_build_networks_and_solve_power.sh`
Step 2 submission script (power workflow).

What it does:
- Runs `solve_all_networks` for non-sector scenarios
- Includes profile preflight checks using `arc_check_run_inputs.sh`
- Supports the H2-power scenario (`Store: [H2]` and `Link: [CCGT H2]`)
- With `ARC_ALLOWED_RULES` set, stops if the dry-run lists any other rule
- With `ARC_TARGET` set, builds that file instead of solving

Usage:
```bash
cd pypsa-earth
sbatch ../arc/jobs/02_build_networks_and_solve_power.sh <run-label> <config-file> [additional-configs...]
```

Example:
```bash
cd pypsa-earth
sbatch ../arc/jobs/01_build_profiles.sh \
  europe-year-140-profiles \
  configs/scenarios/config.europe-year-140-profiles.yaml

sbatch ../arc/jobs/02_build_networks_and_solve_power.sh \
  europe-year-140-co2-zero-h2-power \
  configs/scenarios/config.europe-year-140-co2-zero-h2-power.yaml
```

### `submit_in_own_copies.sh` and `collect_own_copies.sh`
Submit scenarios that share a `run.name` so that they run at the same time.

Job 02 rebuilds the intermediate networks of `networks/<run.name>/`, so two scenarios with the same `run.name` cannot run at the same time in one folder. `submit_in_own_copies.sh` gives each job a working copy, `_runs/<campaign>/<label>/`, that reads the shared network and data through links and writes its own intermediates, results and logs. Each job stops before it builds anything if its dry-run lists a rule beyond those that follow `elec_s_140.nc` (`ARC_ALLOWED_RULES` in job 02). The runs, with their resources, are listed in a file in `arc/runs/`.

Usage:
```bash
cd pypsa-earth
bash ../arc/submit_in_own_copies.sh 2026-12-27 ../arc/runs/2026-12-27.tsv     # add --dry-run to only make the copies
bash ../arc/collect_own_copies.sh 2026-12-27                                  # move finished results to results/
```

Generator costs enter the network at `add_electricity`, so runs with 2050 costs cannot read the shared network, which has 2030 costs; the script refuses them. One job first builds a network with 2050 costs in its own copy (`--build-base`), and once it has finished the runs read that network (`--base`):
```bash
bash ../arc/submit_in_own_copies.sh 2026-12-31 ../arc/runs/2026-12-31-td50-base.tsv --build-base
bash ../arc/submit_in_own_copies.sh 2026-12-31 ../arc/runs/2026-12-31-td50.tsv --base td50-base
```

## Directory Structure on ARC

```
/data/<group>/<user>/
├── pypsa-earth-green-auklet/
│   ├── pypsa-earth/
│   │   ├── Snakefile
│   │   ├── configs/scenarios/
│   │   └── scripts/
│   ├── arc/
│   ├── _runs/                 (working copies of submit_in_own_copies.sh)
│   ├── notebooks/
│   └── results/
├── envs/
└── licenses/
```

## Workflow

### ARC commands via SSH (automation-safe)

Use non-interactive SSH with one quoted remote command:

```bash
ssh <user>@arc-login.arc.ox.ac.uk 'cd /data/<group>/<user>/pypsa-earth-green-auklet/pypsa-earth && <command>'
```

Examples:

```bash
# Check queue
ssh <user>@arc-login.arc.ox.ac.uk 'squeue -u <user>'

# Validate profile inputs
ssh <user>@arc-login.arc.ox.ac.uk 'cd /data/<group>/<user>/pypsa-earth-green-auklet/pypsa-earth && ../arc/arc_check_run_inputs.sh configs/scenarios/config.europe-year-140-co2-zero-h2-power.yaml'

# Submit profile build
ssh <user>@arc-login.arc.ox.ac.uk 'cd /data/<group>/<user>/pypsa-earth-green-auklet/pypsa-earth && sbatch ../arc/jobs/01_build_profiles.sh europe-year-140-profiles configs/scenarios/config.europe-year-140-profiles.yaml'

# Submit power solve
ssh <user>@arc-login.arc.ox.ac.uk 'cd /data/<group>/<user>/pypsa-earth-green-auklet/pypsa-earth && sbatch ../arc/jobs/02_build_networks_and_solve_power.sh europe-year-140-co2-zero-h2-power configs/scenarios/config.europe-year-140-co2-zero-h2-power.yaml'
```

### Interactive SSH

```bash
ssh <user>@arc-login.arc.ox.ac.uk
cd /data/<group>/<user>/pypsa-earth-green-auklet/pypsa-earth
```

Then run:

```bash
sbatch ../arc/jobs/01_build_profiles.sh europe-year-140-profiles configs/scenarios/config.europe-year-140-profiles.yaml
sbatch ../arc/jobs/02_build_networks_and_solve_power.sh europe-year-140-co2-zero-h2-power configs/scenarios/config.europe-year-140-co2-zero-h2-power.yaml
```

## Monitor

```bash
squeue -u <user>
tail -f logs/snakemake-*-build-profiles.log
tail -f logs/snakemake-*-solve-power.log
sacct -j <jobid> --format=JobID,JobName,State,Elapsed,MaxRSS,NodeList
```

## Download Results

```bash
rsync -av --progress <user>@arc-login.arc.ox.ac.uk:/data/<group>/<user>/pypsa-earth-green-auklet/results/europe-year-140/ results/europe-year-140/
```

## Troubleshooting

### Snakemake lock

```bash
cd pypsa-earth
snakemake --unlock
```

### Gurobi license

```bash
echo "$GRB_LICENSE_FILE"
```

### Out of memory
Increase SLURM memory in the job script (`#SBATCH --mem=...`).
