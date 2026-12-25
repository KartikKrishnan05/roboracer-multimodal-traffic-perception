# RoboRacer multimodal traffic perception

Code for Kartik Krishnan's bachelor thesis (TUM AVS). Experiment guide: `docs/experiment-01-depth-and-3d.md` in the thesis repo.

## Rules for all code on the Jetson Thor

- **Slurm for heavy runs** (lab Slurm guide): anything longer than a few minutes goes through `sbatch`/`srun`; `./scripts/run.sh` only for short tests, debugging, looking at results. Job names start with `kartik-`, request honest `--cpus-per-task`/`--mem`/`--time`, `--nice=100` if it can wait, only cancel own `kartik-` jobs. Every new experiment gets a job script next to its run script (no `-it` in batch jobs, log via `#SBATCH --output`). Setup (checked 2026-11-19 with `sinfo`/`scontrol`): one partition `main` (default, no time limit, node avs-jetson-thor1, 14 CPUs, 125 GB). No GPU gres/shards configured and no `debug` partition (differs from the lab guide), so no `--gres` line until the admin adds shards. Docker containers escape the job's cgroup, so pass the same limits to docker (`--cpus`, `--memory`). Template: `scripts/exp01.sbatch` in the code repo.
- **Docker only**, image `kartik/perception` from the NGC PyTorch base (aarch64, Thor). Never pip-install torch/torchvision/numpy over NVIDIA's builds: filter them (and xformers/triton) out of third-party requirements, install packages with `--no-deps` (numpy 1.26 pin, see 2026-11-19 build fix).
- **Shared account `avs_jetson`:** only use `~/kartik/` (code, data, checkpoints, results, .cache).
- **Code repo:** `roboracer-multimodal-traffic-perception` (GitHub `origin`). Sync to the Thor with `git pull` there before building.
- FPS measured on the Thor is not FPS on the car's Orin Nano; measure deployment speed on the car.

## Detector evaluation on the Thor (own YOLO v2 + raw-detection cache)

Train YOLO26s on `labels_v2_reviewed` and run every detector once over drive1, cartrip2 (test) and cartrip4 (val) at a low score threshold, for the modular evaluation (thesis DECISIONS.md 2026-12-23). Slurm + Docker as above.

```bash
# Mac: copy data + weights (~4.1 GB; asks for the Thor password once). Weak connection: push-train (dataset + yolo26s.pt only)
bash scripts/thor_sync.sh push
# Thor:
cd ~/kartik/roboracer-multimodal-traffic-perception && git pull
./scripts/thor.sh check          # data, weights, image (Ultralytics >= 8.4, else ./scripts/build.sh), disk
./scripts/thor.sh smoke          # optional ~15 min test job: 1 short epoch + 20 frames per detector, prints s/frame
./scripts/thor.sh start          # training job, then the cache job (queued behind it)
./scripts/thor.sh status         # queue, progress, s/frame per detector, test mAP when done
./scripts/thor.sh log train      # follow a log (train|cache|smoke);  ./scripts/thor.sh stop  cancels own jobs
# Mac: results back to ~/thesis-local/thor/eval
bash scripts/thor_sync.sh pull
```
Restarting after a stop or crash is safe: training resumes from `last.pt`, and the cache skips finished detector/sequence pairs. Output on the Thor: `~/kartik/results/eval/{train,cache,logs}`.

More training variants (one at a time, `AFTER=<jobid>` queues behind a job): `NAME=v3_x DATASET=<folder> TRAIN_ARGS="key=value" ./scripts/thor.sh train`.

Scoring runs on the Mac with `src/detection/eval_boxes.py` (box AP, all detectors on the same labels). Checks outside the model city (real street photos, background swap), the final test script and the video writer are in `src/detection/eval_extra/`. Usage: `src/detection/README.md`; state and results: thesis repo `docs/detection-handover.md`.

**Sensor comparison A–E** (does live LiDAR or the depth camera help the detector?): `src/fusion/` with its own README. Mac with the USB stick: `bash scripts/fusion_prepare.sh`, then on the Thor `./scripts/fusion.sh start | status | stop`.

## City map, 2D sim, 3D splat (Mac)

All commands in order: `COMMANDS.md`.

## Rover data collection (ROS 2 Foxy, on the car)

Recording, joystick ground-truth capture, on-site check and extraction: see `rover/README.md`.

## Jetson Thor quickstart (everything runs in Docker)

Folders on the Jetson (shared account `avs_jetson`, only use `~/kartik`):
```
~/kartik/roboracer-multimodal-traffic-perception   this repo   -> /workspace/code
~/kartik/data/kitti/training                       KITTI       -> /data
~/kartik/checkpoints                               weights     -> /checkpoints
~/kartik/results                                   outputs     -> /results
```

```bash
./scripts/build.sh                                   # once (or after Dockerfile changes)
./scripts/run.sh bash scripts/download_checkpoints.sh   # once
./scripts/run.sh bash -c "MAX_FRAMES=200 bash scripts/experiment01.sh"   # quick test
./scripts/run.sh bash scripts/experiment01.sh        # full KITTI val run
./scripts/run.sh                                     # interactive shell
```

Mono models compared: Depth Anything V2 metric (vitl, CC BY-NC), UniDepthV2 (vitl14, CC BY-NC; with and without KITTI intrinsics), ZipDepth (MIT; relative depth, globally calibrated to metres on 300 train frames).
Only one model:  `./scripts/run.sh bash -c "cd src/experiment01 && python run_unidepth.py --kitti /data/kitti/training --split /data/kitti/ImageSets/val.txt --out /results/depth_mono_unidepth --max_frames 50"`

Not included yet: OpenPCDet/PointPillars and MMDetection3D/SMOKE (spconv/mmcv need source builds on aarch64 + CUDA 13; separate step).
