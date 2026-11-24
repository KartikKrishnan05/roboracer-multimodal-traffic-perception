#!/usr/bin/env bash
# Run INSIDE the container, AFTER custom_images.sh and custom_calibrated.sh for the same NAME (reuses their depth maps).
# Rescales every depth map so its fitted floor plane is at the known camera height, adds a geometric floor-distance
# map, and renders a 1:10-scale visual (colour scale 0-3 m).
# Submit: sbatch --export=ALL,SCRIPT=scripts/custom_groundscale.sh,NAME=drive,CALIB=drive_20261124_151951,CAM_H=0.10 scripts/exp01.sbatch
# Outputs in /results/$NAME: depth_<m>_gs/ (+ scale.csv), depth_geo/, vis_gs/
set -euo pipefail
NAME=${NAME:-drive}; CALIB=${CALIB:-drive_20261124_151951}; CAM_H=${CAM_H:-0.10}
D=/data/$NAME; R=/results/$NAME; S=$D/ImageSets/all.txt; CI=/results/calib/$CALIB/camera_info.yaml
cd /workspace/code/src/calibration
python ground_scale.py --camera_info "$CI" --root $D --split $S --res $R --cam_height "$CAM_H" --plane_from unidepth_K \
  --method unidepth_noK --method unidepth_K --method dav2 --method zipdepth | tee $R/ground_scale_summary.txt
cd /workspace/code/src/custom_images
python vis_custom.py --root $D --split $S --boxes $R/yolo --out $R/vis_gs --vmax 3 --prec 2 \
  --method unidepth_K=$R/depth_unidepth_K --method unidepth_K_gs=$R/depth_unidepth_K_gs \
  --method unidepth_noK_gs=$R/depth_unidepth_noK_gs --method dav2_gs=$R/depth_dav2_gs \
  --method zipdepth_gs=$R/depth_zipdepth_gs --method geo=$R/depth_geo
echo "Done. Compare: $R/vis_gs ; scales: $R/ground_scale_summary.txt and $R/depth_*_gs/scale.csv"
