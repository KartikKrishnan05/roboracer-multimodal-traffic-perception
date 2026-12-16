#!/usr/bin/env bash
# Start the OAK-D Pro W 97 camera bridge (rover/camera/oak_bridge_node.py, ROS 2 Foxy). Claude, 2026-12-09.
# Usage: rover/scripts/oak.sh                 # raw RGB + left + right + depth (aligned to RGB) + IMU, 15 fps, projector off
#        MJPEG=true rover/scripts/oak.sh      # additionally /oak/rgb/image_raw/compressed (for drives)
#        FPS=10 LASER=0.5 rover/scripts/oak.sh   # other rate / projector on (only for the G5 projector test)
# Extra ROS parameters can be appended, e.g.:  rover/scripts/oak.sh -p lr:=false
set -eo pipefail
source /opt/ros/foxy/setup.bash
DIR="$(cd "$(dirname "$0")/.." && pwd)"
SESSION=${SESSION:-$(date +%F)}
extra=()
for a in "$@"; do extra+=("$a"); done
exec python3 "$DIR/camera/oak_bridge_node.py" --ros-args \
  -p fps:=${FPS:-15.0} -p mjpeg:=${MJPEG:-false} -p laser:=${LASER:-0.0} -p align:=${ALIGN:-rgb} \
  -p calib_dir:="${ROVER_ROOT:-$HOME/kartik/rover}/$SESSION/meta" "${extra[@]}"
