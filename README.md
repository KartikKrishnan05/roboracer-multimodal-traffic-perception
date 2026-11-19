# RoboRacer multimodal traffic perception

Code for Kartik Krishnan's bachelor thesis (TUM AVS). Experiment guide: `docs/experiment-01-depth-and-3d.md` in the thesis repo.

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
