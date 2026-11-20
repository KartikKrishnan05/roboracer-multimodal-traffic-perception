#!/usr/bin/env bash
# Run INSIDE the container: experiment 01 (mono vs. stereo vs. LiDAR on KITTI val).
# Quick test first: MAX_FRAMES=200 bash scripts/experiment01.sh
set -euo pipefail
K=/data/kitti/training
S=/data/kitti/ImageSets/val.txt
R=/results
ENC=${ENC:-vitl}                       # vits if memory/time is tight
CAMERA_ONLY=${CAMERA_ONLY:-1}          # 1 = mono only, no stereo, no LiDAR (needs only image_2, calib, label_2); 0 = all
MAX=${MAX_FRAMES:-0}
ONLY_ZIPDEPTH=${ONLY_ZIPDEPTH:-0}   # 1 = rerun only ZipDepth + evaluation, keep the other models' outputs
cd /workspace/code/src/experiment01

if [ "$MAX" -gt 0 ]; then head -n "$MAX" "$S" > /tmp/split.txt; S=/tmp/split.txt; fi
echo "frames: $(wc -l < $S)"
nvidia-smi || true
cat /opt/repos/VERSIONS.txt

if [ "$ONLY_ZIPDEPTH" = 0 ]; then
python run_depth_anything.py --repo /opt/repos/Depth-Anything-V2/metric_depth --encoder "$ENC" \
  --ckpt /checkpoints/depth_anything_v2_metric_vkitti_${ENC}.pth \
  --kitti $K --split $S --out $R/depth_mono_dav2_${ENC}

MF=""; [ "$MAX" -gt 0 ] && MF="--max_frames $MAX"
UD_MODEL=${UD_MODEL:-lpiccinelli/unidepth-v2-vitl14}   # ...-vits14 if memory is tight
# UniDepthV2 with KITTI intrinsics and with self-estimated intrinsics
python run_unidepth.py --model "$UD_MODEL" --intrinsics gt   --kitti $K --split $S --out $R/depth_mono_unidepth $MF
python run_unidepth.py --model "$UD_MODEL" --intrinsics none --kitti $K --split $S --out $R/depth_mono_unidepth_noK $MF
fi
rm -rf $R/depth_mono_zipdepth   # stale outputs must not survive a rerun
# ZipDepth (relative depth -> global metric calibration on 300 KITTI train frames, never val)
python run_zipdepth.py --repo /opt/repos/ZipDepth --ckpt /checkpoints/zipdepth_base.pth \
  --kitti $K --split $S --calib_split /data/kitti/ImageSets/train.txt --out $R/depth_mono_zipdepth $MF

if [ "$CAMERA_ONLY" = 0 ] && [ "$ONLY_ZIPDEPTH" = 0 ]; then
python run_raft_stereo.py --repo /opt/repos/RAFT-Stereo --ckpt /checkpoints/raftstereo-sceneflow.pth \
  --kitti $K --split $S --out $R/depth_stereo_raft
fi

[ "$ONLY_ZIPDEPTH" = 0 ] && python run_yolo.py --model /checkpoints/yolov8x.pt --kitti $K --split $S --out $R/yolo

M="--method mono_dav2=$R/depth_mono_dav2_${ENC} --method mono_unidepth=$R/depth_mono_unidepth --method mono_unidepth_noK=$R/depth_mono_unidepth_noK --method mono_zipdepth=$R/depth_mono_zipdepth"
[ "$CAMERA_ONLY" = 0 ] && M="$M --method stereo_raft=$R/depth_stereo_raft --method lidar=LIDAR"
python eval_depth.py --kitti $K --split $S --out $R/eval_gtboxes $M
python eval_depth.py --kitti $K --split $S --out $R/eval_yolo --boxes $R/yolo $M

echo "Done. Results: $R/eval_gtboxes/summary.md and $R/eval_yolo/summary.md"
