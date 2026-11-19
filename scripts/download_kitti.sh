#!/usr/bin/env bash
# Download KITTI 3D Object Detection on the Jetson (run on the HOST, not in the container).
# 1) Register + log in at https://www.cvlibs.net/datasets/kitti/eval_object.php?obj_benchmark=3d
#    and accept the licence (CC BY-NC-SA 3.0, non-commercial).
# 2) The download links on that page point to files like
#    https://s3.eu-central-1.amazonaws.com/avg-kitti/data_object_image_2.zip  (pattern from memory: check
#    by right-click > copy link on the page; set KITTI_URL below if it differs).
# Usage: ./scripts/download_kitti.sh            camera only (left image, calib, labels, ~12 GB)
#        ./scripts/download_kitti.sh stereo     + right image (~12 GB more)
#        ./scripts/download_kitti.sh all        + LiDAR (~29 GB more)
set -euo pipefail 
KITTI_URL=${KITTI_URL:-https://s3.eu-central-1.amazonaws.com/avg-kitti}
DEST=${DEST:-$HOME/kartik/data/kitti}
MODE=${1:-camera}
FILES="data_object_calib.zip data_object_label_2.zip data_object_image_2.zip"
[ "$MODE" = stereo ] || [ "$MODE" = all ] && FILES="$FILES data_object_image_3.zip"
[ "$MODE" = all ] && FILES="$FILES data_object_velodyne.zip"

mkdir -p "$DEST/zips"          # separate lines so set -e stops on failure
cd "$DEST"
df -h "$DEST"
for f in $FILES; do
  wget -c -O "zips/$f" "$KITTI_URL/$f"     # -c resumes interrupted downloads
  unzip -q -n "zips/$f" -d "$DEST"
  rm "zips/$f"                              # free space (159 GB free on the Jetson)
done
rmdir zips 2>/dev/null || true
for d in image_2 image_3 calib label_2 velodyne; do
  [ -d training/$d ] && echo "training/$d: $(ls training/$d | wc -l) files (expect 7481)"
done
