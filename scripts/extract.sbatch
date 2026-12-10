#!/bin/bash
# Slurm job: extract all rover bags of one session. Same rules as exp01.sbatch (kartik- name, honest limits, no --gres,
# docker gets the same --cpus/--memory). CPU only, no GPU needed.
# Submit from the repo root:  sbatch --export=ALL,SESSION=2026-12-XX scripts/extract.sbatch
#   optional: ONLY=drive (only bags whose name contains it), EVERY_DRIVE=2, MSG_DIR=/data/msgs (extra .msg definitions)
#SBATCH --job-name=kartik-extract
#SBATCH --comment="kartik: rosbag extraction (rover day)"
#SBATCH --partition=main
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=06:00:00
#SBATCH --nice=100
#SBATCH --output=%x-%j.log
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:-$HOME/kartik/roboracer-multimodal-traffic-perception}"
B=$HOME/kartik
echo "job $SLURM_JOB_ID on $(hostname), commit $(git rev-parse --short HEAD), session $SESSION"
docker run --rm --cpus=4 --memory=16g \
  --name "kartik-extract-$SLURM_JOB_ID" \
  -e SESSION="$SESSION" -e ONLY="${ONLY:-}" -e EVERY_DRIVE="${EVERY_DRIVE:-1}" -e MSG_DIR="${MSG_DIR:-}" \
  -v "$PWD":/workspace/code -v $B/data:/data -v $B/results:/results \
  kartik/perception:latest bash scripts/extract.sh
