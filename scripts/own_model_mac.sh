#!/bin/bash
# Own detector from measured labels (Claude, 2026-12-20; Kartik: "just do the best possible detector with everything you have").
# Labels: (a) drive2/3/4 + cartrip1-4 frames: measured object positions (city_objects.yaml; parked car from the trip
#   LiDAR maps) projected with the LiDAR poses, outline from a Grounding DINO box ONLY where it matches a measured
#   object (project_gt_labels.py --snap); unmatched measured objects and people/vehicles are greyed out.
#   (b) Kartik's reviewed 11-24 labels (715 images).
# Test (never trained on): drive1 (map GT), 12-15 distance series, 12-16 car series, stop11 empty scene.
# Usage: bash scripts/own_model_mac.sh [steps]   steps: wait labels dataset train test rescore (default: all)
set -u
source /opt/homebrew/Caskroom/miniforge/base/etc/profile.d/conda.sh && conda activate perception
R=$(cd "$(dirname "$0")/.." && pwd); C=$R/src/detection; L=~/thesis-local; D=$L/detections; Wt=$L/weights
K=/Volumes/KARTIK; EGO=$L/city3d/ego_mask.png; GT=$L/gt/city_objects.yaml; M=$L/city3d/maps
CAL=$R/rover/config/calib/car06
STEPS=${1:-"wait labels dataset train test rescore"}
MODEL=${MODEL:-yolo26s}; BATCH=${BATCH:-4}; WORKERS=${WORKERS:-2}; NAME=${NAME:-${MODEL}_own_v1}; EPOCHS=${EPOCHS:-60}
LB=$L/labels/own_v1; DS=$L/datasets/own_v1
ST=$D/own_model_status.txt
log() { echo "$(date +%H:%M) $*" >> $ST; }
cd $R
if [[ $STEPS == *wait* ]]; then
  until grep -q DONE $D/boxsrc_status.txt 2>/dev/null; do sleep 120; done; log "box-source runs done"
fi
if [[ $STEPS == *labels* ]]; then
  rm -rf $LB; mkdir -p $LB
  for n in drive2 drive3 drive4 cartrip1 cartrip2 cartrip3 cartrip4; do
    FRD=$L/city3d/frames/$n; [ $n = drive2 ] && FRD=$L/city3d/frames_e2/drive2
    S=""; [ -f $L/labels/static/$n.yaml ] && S="--static $L/labels/static/$n.yaml"
    python $C/project_gt_labels.py --frames $FRD --maps $M --drive $n --gt $GT --calib $CAL --ego_mask $EGO \
      --out $LB/$n --snap $D/gdino_base/$n/detections.csv --ignore_model $Wt/yolo26x.pt --sheet 12 $S > $LB/$n.log 2>&1
    log "labels $n $? $(tail -1 $LB/$n.log)"
  done
fi
if [[ $STEPS == *dataset* ]]; then
  rm -rf $DS; mkdir -p $L/datasets
  B=$K/thesis/bachelorthesis/data
  python $C/make_yolo_dataset.py --coco $B/processed/drive_20261124/prelabel_reviewed/annotations_coco.json:$B/raw/drive_20261124/frames_2fps \
      --out $DS > $DS.log 2>&1; log "coco part $?"
  # drive frames: cartrip2 = validation (model selection only), the rest training
  python - $LB $DS <<'E'
import os, sys, glob, json
lb, ds = sys.argv[1:]
st = json.load(open(os.path.join(ds, "stats.json")))
add = {}
for n in sorted(os.listdir(lb)):
    if not os.path.isdir(os.path.join(lb, n)):
        continue
    split = "val" if n == "cartrip2" else "train"
    k = b = 0
    for img in glob.glob(os.path.join(lb, n, "images", "*.jpg")):
        name = os.path.basename(img)[:-4]
        os.symlink(img, os.path.join(ds, "images", split, name + ".jpg"))
        lab = os.path.join(lb, n, "labels", name + ".txt")
        os.symlink(lab, os.path.join(ds, "labels", split, name + ".txt"))
        k += 1; b += sum(1 for _ in open(lab))
    add[n] = dict(split=split, images=k, boxes=b)
st["own_v1_drive_frames"] = add
json.dump(st, open(os.path.join(ds, "stats.json"), "w"), indent=1)
print(json.dumps(add))
E
  log "dataset $? $(python -c "import json;s=json.load(open('$DS/stats.json'));print(s.get('train'),s.get('val'))")"
fi
if [[ $STEPS == *train* ]]; then
  (cd $L && yolo detect train model=$Wt/$MODEL.pt data=$DS/data.yaml imgsz=1280 epochs=$EPOCHS batch=$BATCH device=mps \
      project=$L/train name=$NAME exist_ok=True patience=20 workers=$WORKERS > $L/train_$NAME.log 2>&1); log "train $NAME $?"
fi
G15=$L/rover-data/2026-12-15/gt; G16=$L/rover-data/2026-12-16/gt; STOP11=$K/rover/2026-12-16/bags/13_static_stop11
EXCL="F010 F011 F050 F068 F079 F090"
if [[ $STEPS == *test* ]]; then
  BW=$L/train/$NAME/weights/best.pt; O=$D/$NAME; mkdir -p $O; A="--detector yolo --weights $BW"
  DET="$A" FR=$L/city3d/frames_e2 EV=1 bash scripts/detect_mac.sh $O drive1; log "$NAME drive1 done"
  python $C/detect_drive.py --captures $G15 --ego_mask $EGO --every 4 --out $O/captures_2026-12-15 $A > $O/captures.log 2>&1
  python $C/evaluate_captures.py $O/captures_2026-12-15 --gt $G15 --exclude $EXCL >> $O/captures.log 2>&1; log "$NAME captures15 $?"
  python $C/detect_drive.py --captures $G16 --ego_mask $EGO --every 1 --out $O/cars_2026-12-16 $A > $O/cars16.log 2>&1
  python $C/evaluate_captures.py $O/cars_2026-12-16 --gt $G16 --target car --other >> $O/cars16.log 2>&1; log "$NAME cars16 $?"
  python $C/detect_drive.py --bag $STOP11 --static --ego_mask $EGO --every 5 --out $O/stop11_empty $A > $O/stop11.log 2>&1; log "$NAME stop11 $?"
fi
if [[ $STEPS == *rescore* ]]; then
  # same (updated) ground truth for every detector: re-score drive1 (light_C13 / light_C14 added 2026-12-20)
  for n in gdino_base yolo26x yolo26x-objv1-150 yoloe-26x-seg yolov8x-worldv2 $NAME; do
    [ -f $D/$n/drive1/detections.csv ] && python $C/evaluate_drive.py $D/$n/drive1 --gt $GT --map $M/merged > $D/$n/drive1/rescore.log 2>&1
  done; log "rescore done"
fi
log "own_model DONE"
