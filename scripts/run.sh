#!/usr/bin/env bash
# Start the container with GPU and all folders mounted.
# Usage: ./scripts/run.sh            -> interactive shell
#        ./scripts/run.sh <command>  -> run a command, e.g. ./scripts/run.sh bash scripts/experiment01.sh
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGE=${IMAGE:-kartik/perception:latest}
BASE=${KARTIK_HOME:-$HOME/kartik}          # everything of Kartik lives here on the shared account
mkdir -p "$BASE/data" "$BASE/checkpoints" "$BASE/results"

docker run --rm -it \
  --runtime nvidia --gpus all \
  --ipc=host --ulimit memlock=-1 --ulimit stack=67108864 \
  --name "kartik-perception-$$" \
  -v "$PWD":/workspace/code \
  -v "$BASE/data":/data \
  -v "$BASE/checkpoints":/checkpoints \
  -v "$BASE/results":/results \
  -v "$BASE/.cache":/root/.cache \
  "$IMAGE" "${@:-bash}"
