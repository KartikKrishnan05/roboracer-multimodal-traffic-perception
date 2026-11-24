#!/usr/bin/env bash
# Run INSIDE the container, AFTER custom_images.sh has run for the same NAME (reuses its prepared images, depth and YOLO).
# Adds the measured camera intrinsics: UniDepth with our K, focal-corrected DA V2 and ZipDepth, and a comparison visual.
# Submit: sbatch --export=ALL,SCRIPT=scripts/custom_calibrated.sh,NAME=drive,CALIB=drive_20261124_151951 scripts/exp01.sbatch
# Outputs in /results/$NAME: depth_unidepth_K, depth_dav2_fc, depth_zipdepth_fc, vis_calib/
set -euo pipefail
NAME=${NAME:-drive}; CALIB=${CALIB:-drive_20261124_151951}
D=/data/$NAME; R=/results/$NAME; S=$D/ImageSets/all.txt; CI=/results/calib/$CALIB/camera_info.yaml
test -f "$CI" || { echo "missing $CI (run scripts/calibrate.sh first)"; exit 1; }
cd /workspace/code/src/calibration
python write_kitti_calib.py --camera_info "$CI" --root $D --split $S
for m in dav2 zipdepth; do
  python focal_correct.py --camera_info "$CI" --root $D --split $S --inp $R/depth_$m --out $R/depth_${m}_fc
done
cd /workspace/code/src/experiment01
python run_unidepth.py --intrinsics gt --kitti $D --split $S --out $R/depth_unidepth_K
cd /workspace/code/src/custom_images
python vis_custom.py --root $D --split $S --boxes $R/yolo --out $R/vis_calib \
  --method unidepth_noK=$R/depth_unidepth_noK --method unidepth_K=$R/depth_unidepth_K \
  --method dav2=$R/depth_dav2 --method dav2_fc=$R/depth_dav2_fc \
  --method zipdepth=$R/depth_zipdepth --method zipdepth_fc=$R/depth_zipdepth_fc
echo "Done. Compare: $R/vis_calib ; factors in $R/depth_*_fc/focal_correction.txt"
