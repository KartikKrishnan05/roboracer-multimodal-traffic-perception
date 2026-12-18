# RoboRacer multimodal traffic perception

Code for Kartik Krishnan's bachelor thesis (TUM AVS). Experiment guide: `docs/experiment-01-depth-and-3d.md` in the thesis repo.

## Rules for all code on the Jetson Thor

- **Slurm for heavy runs** (lab Slurm guide): anything longer than a few minutes goes through `sbatch`/`srun`; `./scripts/run.sh` only for short tests, debugging, looking at results. Job names start with `kartik-`, request honest `--cpus-per-task`/`--mem`/`--time`, `--nice=100` if it can wait, only cancel own `kartik-` jobs. Every new experiment gets a job script next to its run script (no `-it` in batch jobs, log via `#SBATCH --output`). Setup (checked 2026-11-19 with `sinfo`/`scontrol`): one partition `main` (default, no time limit, node avs-jetson-thor1, 14 CPUs, 125 GB). No GPU gres/shards configured and no `debug` partition (differs from the lab guide), so no `--gres` line until the admin adds shards. Docker containers escape the job's cgroup, so pass the same limits to docker (`--cpus`, `--memory`). Template: `scripts/exp01.sbatch` in the code repo.
- **Docker only**, image `kartik/perception` from the NGC PyTorch base (aarch64, Thor). Never pip-install torch/torchvision/numpy over NVIDIA's builds: filter them (and xformers/triton) out of third-party requirements, install packages with `--no-deps` (numpy 1.26 pin, see 2026-11-19 build fix).
- **Shared account `avs_jetson`:** only use `~/kartik/` (code, data, checkpoints, results, .cache).
- **Code repo:** `roboracer-multimodal-traffic-perception` (GitHub `origin`). Sync to the Thor with `git pull` there before building.
- FPS measured on the Thor is not FPS on the car's Orin Nano; measure deployment speed on the car.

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
