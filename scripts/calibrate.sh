#!/usr/bin/env bash
# Run INSIDE the container (short job, run.sh is fine): camera intrinsics from a checkerboard video.
# Put the video in ~/kartik/data/calib/ (= /data/calib/ in the container). Usage from the repo root:
#   ./scripts/run.sh bash scripts/calibrate.sh <video file> [start s] [end s] [square m]
#   ./scripts/run.sh bash scripts/calibrate.sh drive_20261124_151951.mp4 0 38 0.024
set -euo pipefail
VIDEO=${1:?video file name in /data/calib}
START=${2:-0}; END=${3:-38}; SQUARE=${4:-0.024}
OUT=/results/calib/${VIDEO%.*}
python /workspace/code/src/calibration/calibrate_video.py --video "/data/calib/$VIDEO" --square "$SQUARE" \
  --start "$START" --end "$END" --out "$OUT"
echo "Done: $OUT (camera_info.yaml, report.txt, coverage.png, undistort_*.jpg)"
