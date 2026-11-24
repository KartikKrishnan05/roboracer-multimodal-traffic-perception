#!/bin/bash
# Slurm job for the full Experiment 01 run on avs-jetson-thor1.
# Follows the lab Slurm guide: job name starts with "kartik-", honest --cpus/--mem, --time set.
# Thor specifics (sinfo 2026-11-19): only partition "main", no GPU gres configured -> no --gres line (would be rejected);
# add "#SBATCH --gres=shard:N" if the admin adds shards. Docker containers run OUTSIDE the job's cgroup, so Slurm cannot
# enforce limits on them: docker gets the same --cpus/--memory as requested below.
# Submit from the repo root:  sbatch scripts/exp01.sbatch      (quick test: sbatch --export=ALL,MAX_FRAMES=200 scripts/exp01.sbatch)
# Other script: sbatch --export=ALL,SCRIPT=scripts/custom_images.sh scripts/exp01.sbatch
# Watch: squeue -u $USER ; tail -f kartik-exp01-<jobid>.log ; cancel: scancel <jobid>
#SBATCH --job-name=kartik-exp01
#SBATCH --comment="kartik: experiment 01 mono depth KITTI"
#SBATCH --partition=main
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=24:00:00
#SBATCH --output=%x-%j.log
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:-$HOME/kartik/roboracer-multimodal-traffic-perception}"
B=$HOME/kartik
echo "job $SLURM_JOB_ID on $(hostname), commit $(git rev-parse --short HEAD)"
docker run --rm --runtime nvidia --gpus all --cpus=8 --memory=48g --ipc=host --ulimit memlock=-1 --ulimit stack=67108864 \
  --name "kartik-exp01-$SLURM_JOB_ID" \
  -e MAX_FRAMES="${MAX_FRAMES:-0}" -e ENC="${ENC:-vitl}" -e CAMERA_ONLY="${CAMERA_ONLY:-1}" -e ONLY_ZIPDEPTH="${ONLY_ZIPDEPTH:-0}" -e NAME="${NAME:-iphone}" -e CALIB="${CALIB:-drive_20261124_151951}" -e CAM_H="${CAM_H:-0.10}" \
  -v "$PWD":/workspace/code -v $B/data:/data -v $B/checkpoints:/checkpoints \
  -v $B/results:/results -v $B/.cache:/root/.cache \
  kartik/perception:latest bash "${SCRIPT:-scripts/experiment01.sh}"
