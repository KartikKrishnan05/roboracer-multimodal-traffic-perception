#!/usr/bin/env bash
# Run INSIDE the container: all mono models + YOLO + visuals on own images (e.g. iPhone), no labels/LiDAR/stereo.
# Raw images must be in /data/$NAME_raw/<subfolders>. Submit: sbatch --export=ALL,SCRIPT=scripts/custom_images.sh scripts/exp01.sbatch
set -euo pipefail
NAME=${NAME:-iphone}; ENC=${ENC:-vitl}
D=/data/$NAME; R=/results/$NAME; S=$D/ImageSets/all.txt
cd /workspace/code/src/custom_images
python prepare.py $(for f in /data/${NAME}_raw/*/; do echo --src "$f"; done) --out $D
cd /workspace/code/src/experiment01
python run_depth_anything.py --repo /opt/repos/Depth-Anything-V2/metric_depth --encoder "$ENC" \
  --ckpt /checkpoints/depth_anything_v2_metric_vkitti_${ENC}.pth --kitti $D --split $S --out $R/depth_dav2
python run_unidepth.py --intrinsics none --kitti $D --split $S --out $R/depth_unidepth_noK
rm -rf $R/depth_zipdepth
python run_zipdepth.py --repo /opt/repos/ZipDepth --ckpt /checkpoints/zipdepth_base.pth --kitti $D --split $S \
  --calib_kitti /data/kitti/training --calib_split /data/kitti/ImageSets/train.txt --out $R/depth_zipdepth
python run_yolo.py --model /checkpoints/yolov8x.pt --kitti $D --split $S --out $R/yolo --all_classes
cd /workspace/code/src/custom_images
python vis_custom.py --root $D --split $S --boxes $R/yolo --out $R/vis \
  --method unidepth_noK=$R/depth_unidepth_noK --method dav2=$R/depth_dav2 --method zipdepth=$R/depth_zipdepth
echo "Done. Visuals: $R/vis (per image) and $R/vis/videos (per video)"
