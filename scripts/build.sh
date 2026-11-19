#!/usr/bin/env bash
# Build the image on the Jetson. Usage: ./scripts/build.sh [base-image]
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGE=${IMAGE:-kartik/perception:latest}
ARGS=()
[ $# -ge 1 ] && ARGS+=(--build-arg "BASE_IMAGE=$1")
docker build "${ARGS[@]}" -t "$IMAGE" -f docker/Dockerfile .
echo "Built $IMAGE"
