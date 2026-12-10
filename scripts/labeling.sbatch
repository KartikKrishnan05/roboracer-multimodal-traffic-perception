#!/bin/bash
# Slurm job for pre-labelling (GTSRB classifier training + Grounding DINO) on avs-jetson-thor1. Same rules as exp01.sbatch:
# kartik- job name, honest limits, no --gres (none configured), docker gets the same --cpus/--memory.
# Submit from the repo root:  sbatch --export=ALL,NAME=drive scripts/labeling.sbatch   (test: ...,MAX_FRAMES=30)
#SBATCH --job-name=kartik-prelabel
#SBATCH --comment="kartik: pre-labels for CVAT (Grounding DINO + GTSRB classifier)"
#SBATCH --partition=main
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=06:00:00
#SBATCH --nice=100
#SBATCH --output=%x-%j.log
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:-$HOME/kartik/roboracer-multimodal-traffic-perception}"
B=$HOME/kartik
echo "job $SLURM_JOB_ID on $(hostname), commit $(git rev-parse --short HEAD)"
docker run --rm --runtime nvidia --gpus all --cpus=8 --memory=32g --ipc=host --ulimit memlock=-1 --ulimit stack=67108864 \
  --name "kartik-prelabel-$SLURM_JOB_ID" \
  -e NAME="${NAME:-drive}" -e MAX_FRAMES="${MAX_FRAMES:-0}" -e BOX_THR="${BOX_THR:-0.30}" -e EPOCHS="${EPOCHS:-15}" \
  -e OUT_SUB="${OUT_SUB:-prelabel}" -e PROMPT="${PROMPT:-traffic sign . traffic light . toy car .}" \
  -v "$PWD":/workspace/code -v $B/data:/data -v $B/checkpoints:/checkpoints \
  -v $B/results:/results -v $B/.cache:/root/.cache \
  kartik/perception:latest bash scripts/labeling.sh
