#!/usr/bin/env bash
# Run INSIDE the container: (1) train the GTSRB sign classifier once, (2) Grounding DINO pre-labels + sign type for CVAT.
# Needs the prepared frames of NAME (src/custom_images/prepare.py layout: /data/$NAME/image_2, ImageSets/all.txt).
# Submit: sbatch --export=ALL,NAME=drive scripts/labeling.sbatch       quick test: add MAX_FRAMES=30
# Output: /results/$NAME/prelabel/{annotations_coco.json,preview/,crops/,summary.csv}
set -euo pipefail
# Second (recall) pass: OUT_SUB=prelabel_pass2 BOX_THR=0.20 PROMPT="..." writes to a separate folder.
NAME=${NAME:-drive}; D=/data/$NAME; R=/results/$NAME/${OUT_SUB:-prelabel}; CLF=/checkpoints/gtsrb_resnet18.pt
PROMPT=${PROMPT:-"traffic sign . traffic light . toy car ."}
cd /workspace/code/src/labeling
if [ ! -f "$CLF" ]; then python train_gtsrb.py --data /data/gtsrb --out "$CLF" --epochs "${EPOCHS:-15}"; fi
python prelabel.py --root $D --split $D/ImageSets/all.txt --out $R --sign_clf "$CLF" \
  --prompt "$PROMPT" --box_thr "${BOX_THR:-0.30}" --max_frames "${MAX_FRAMES:-0}"
echo "Done. Check $R/preview, then import $R/annotations_coco.json in CVAT (COCO 1.0) together with $D/image_2"
