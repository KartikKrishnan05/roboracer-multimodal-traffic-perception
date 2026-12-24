#!/bin/bash
# FINAL test scoring (drive1 + cartrip2), run once 2026-12-24. Threshold per detector = its best F1 on val.
PY=/opt/homebrew/Caskroom/miniforge/base/envs/perception/bin/python; C=/Users/kartikkrishnan/Desktop/thesis/roboracer-multimodal-traffic-perception/src/detection
T=~/thesis-local/thor/eval/cache; cd ~/thesis-local; mkdir -p eval/test_final
for d in own_v2 own_v1 gdino_base owlv2_base yolo26x_coco yolo26x_obj365 yoloe26x yoloworld_v8x; do
  for s in drive1 cartrip2; do [ -f $T/$d/$s/run.json ] || { echo "MISSING $d/$s"; exit 1; }; done
  thr=$($PY -c "import json;print(json.load(open('eval/val_thor/$d/metrics.json'))['thr'])")
  $PY $C/eval_boxes.py --data datasets/labels_v2_reviewed --split test --det $d=$T/$d --thr $thr --out eval/test_final | grep -E "mAP|ego region"; tail -1 eval/test_final/summary.md >> eval/test_final/all.md
done
