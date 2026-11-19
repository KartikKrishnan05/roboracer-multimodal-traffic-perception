#!/usr/bin/env bash
# Run INSIDE the container: downloads model weights + KITTI val split into mounted folders.
# URLs written from memory (2026-11-19): if one fails, take the link from the repo's README.
set -euo pipefail
mkdir -p /checkpoints /data/kitti/ImageSets

# Depth Anything V2, metric outdoor (Virtual KITTI) — Large and Small
for v in Large:vitl Small:vits; do
  name=${v%%:*}; enc=${v##*:}
  f=/checkpoints/depth_anything_v2_metric_vkitti_${enc}.pth
  [ -f "$f" ] || wget -O "$f" "https://huggingface.co/depth-anything/Depth-Anything-V2-Metric-VKITTI-${name}/resolve/main/depth_anything_v2_metric_vkitti_${enc}.pth"
done

# UniDepthV2 (CC BY-NC 4.0): weights come from Hugging Face on first use -> cached in /root/.cache (mounted)
python -c "from unidepth.models import UniDepthV2; UniDepthV2.from_pretrained('lpiccinelli/unidepth-v2-vitl14')"
# ZipDepth (MIT): checkpoint ships with the repo
cp -n /opt/repos/ZipDepth/checkpoints/zipdepth_base.pth /checkpoints/ 2>/dev/null || \
  wget -O /checkpoints/zipdepth_base.pth https://github.com/fabiotosi92/ZipDepth/raw/main/checkpoints/zipdepth_base.pth

# RAFT-Stereo (uses the repo's own download script)
if [ ! -f /checkpoints/raftstereo-sceneflow.pth ]; then
  (cd /tmp && bash /opt/repos/RAFT-Stereo/download_models.sh && cp models/*.pth /checkpoints/)
fi

# YOLO (ultralytics downloads it on first use; fetch now so timing runs are clean)
(cd /checkpoints && python -c "from ultralytics import YOLO; YOLO('yolov8x.pt')")

# Standard KITTI train/val split (3712/3769) from OpenPCDet
for s in train val; do
  [ -f /data/kitti/ImageSets/$s.txt ] || wget -O /data/kitti/ImageSets/$s.txt \
    "https://raw.githubusercontent.com/open-mmlab/OpenPCDet/master/data/kitti/ImageSets/$s.txt"
done
wc -l /data/kitti/ImageSets/*.txt
ls -lh /checkpoints
