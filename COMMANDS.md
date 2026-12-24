# Commands: city map, 2D sim, 3D splat (Mac)

All commands for the chain **rover bags → LiDAR map → 2D sim → 3D splat**, as run on the Mac (M2, 16 GB) on 2026-12-17/18.
Details per step: `src/mapping/README.md`, `sim/README.md`, `src/recon/README.md`.

Paths used below (change them if your folders differ):

```bash
CODE=~/Desktop/thesis/roboracer-multimodal-traffic-perception   # this repo
THESIS=~/Desktop/thesis/bachelorthesis                          # thesis repo (maps, calibration)
W=~/Desktop/thesis/city3d                                       # working folder (big data, not in git)
BAGS=/Volumes/KARTIK/rover/2026-12-16/bags                      # USB stick (or the backup copy)
```

Bags: `05_drive_drive1`, `06_drive_drive2`, `07_drive_drive3`, `08_drive_drive4` (`02_drive_drive1` is the 0-byte bag from the USB dropout).

---

## 0. Setup (once)

```bash
# Python env for mapping + splat dataset
conda create -n city3d python=3.11 -y && conda activate city3d
pip install kiss-icp==1.3.0 rosbags numpy scipy opencv-python-headless backports.zstd

# Python env for the 2D sim: see sim/README.md "Install" (f1tenth_gym 1.0.0, needs its own env)

# Brush v0.3.0 (Gaussian splat trainer + viewer, Metal on Apple Silicon)
mkdir -p $W/tools/brush && cd $W/tools/brush
curl -LO https://github.com/ArthurBrussee/brush/releases/download/v0.3.0/brush-app-aarch64-apple-darwin.tar.xz
tar xf brush-app-aarch64-apple-darwin.tar.xz
BRUSH=$W/tools/brush/brush-app-aarch64-apple-darwin/brush_app
```

---

## 1. LiDAR odometry + camera frames, per drive

Each drive gives a trajectory (`poses_tum.txt`), a point map (`map_points.npz`), and every 3rd camera frame as JPG plus `camera_info.json`.

```bash
conda activate city3d
cd $W
python $CODE/src/mapping/lidar_odometry.py $BAGS/05_drive_drive1 --out maps/drive1 --images_out frames/drive1 > maps/drive1.log 2>&1
python $CODE/src/mapping/lidar_odometry.py $BAGS/06_drive_drive2 --out maps/drive2 --images_out frames/drive2 > maps/drive2.log 2>&1
python $CODE/src/mapping/lidar_odometry.py $BAGS/07_drive_drive3 --out maps/drive3 --images_out frames/drive3 > maps/drive3.log 2>&1
python $CODE/src/mapping/lidar_odometry.py $BAGS/08_drive_drive4 --out maps/drive4 --images_out frames/drive4 > maps/drive4.log 2>&1
```

- Progress: `tail maps/driveN.log` prints a line every 500 LiDAR frames.
- Time: ~7 min per drive on the desktop PC, 25–30 min on the Mac for drive1/2. drive3 took > 4.5 h on the Mac and was not finished.
- All four in the background (keeps running when the terminal is closed); writes `driveN exit <code> <time>` and `DONE` to `maps/status.txt`:
  ```bash
  cd $W && nohup bash -c '
    for d in 05_drive_drive1:drive1 06_drive_drive2:drive2 07_drive_drive3:drive3 08_drive_drive4:drive4; do
      n=${d##*:}
      python '$CODE'/src/mapping/lidar_odometry.py '$BAGS'/${d%%:*} --out maps/$n --images_out frames/$n > maps/$n.log 2>&1
      echo "$n exit $? $(date +%H:%M)" >> maps/status.txt
    done; echo DONE >> maps/status.txt' > maps/run.out 2>&1 &
  ```
- Do not run this at the same time as Brush training: both slow down a lot.
- Faster option, not yet tested: `--max_z 1.0` drops points more than 1 m above the LiDAR (hall walls/ceiling; ~53 % of the points, the city is ≤ 0.6 m). The 2D maps are unaffected (they use 0.03–0.6 m). To test: 600 frames of drive1 with and without it (`--max_frames 600`), and compare the time and the poses.

---

## 2. Merge the drives → 2D map → driving map → sim map

```bash
conda activate city3d
cd $W

# ICP-align all drives to drive1 (they all start on the tape mark) and merge them
python $CODE/src/mapping/merge_maps.py maps/drive1 maps/drive2 maps/drive3 maps/drive4 --out maps/merged

# Levelled 2D occupancy map (perception map: obstacles 0.03–0.60 m above the floor)
python $CODE/src/mapping/make_2d_map.py maps/merged --yaw_deg -0.84

# Driving map: only obstacles up to the car's height (sign plates/arms above the car are not obstacles)
# 0.20 = height_m in sim/car06.yaml (estimate, not measured yet)
python $CODE/src/mapping/make_2d_map.py maps/merged --yaw_deg -0.84 --max_h 0.20 --out_dir maps/merged_drive

# Sim maps: everything outside the city outline becomes wall
OUT=$THESIS/data/city_map_2026-12-16/lidar_map
python $CODE/src/mapping/make_sim_map.py maps/merged/map.yaml       $OUT/city_outline.yaml --out $OUT/sim/city_map
python $CODE/src/mapping/make_sim_map.py maps/merged_drive/map.yaml $OUT/city_outline.yaml --out $OUT/sim/city_map_drive
```

- Check `align.json`: `icp_rms_m` should be a few cm, `start_end_gap_xy_m` per drive < ~0.15 m.
- Check `map_preview.png` against the sketch.
- Copy the merged map files you want to keep into `$OUT/merged/` (the thesis repo holds the result, not the point clouds).

Optional, the car's own LiDAR returns (shows how close they are; 2026-12-17: all within 0.26 m):
```bash
python $CODE/src/mapping/ego_mask.py $BAGS/05_drive_drive1 --out $W/ego_mask
```

---

## 3. 2D sim (f1tenth_gym)

```bash
conda activate f1tenth
cd $CODE
python sim/city_sim.py --on_contact ghost             # window, follows drive1, drives on through contacts
python sim/city_sim.py --drive 4 --speed 1.0          # stops at the first contact (the real test)
python sim/city_sim.py --headless --out run.csv       # no window, log poses + contacts
```
Window keys: SPACE pause, `+`/`-` sim speed, ESC quit. The sim uses `city_map_drive.yaml` if it exists, else `city_map.yaml`.

---

## 4. 3D splat

### 4a. Build the dataset (camera frames + LiDAR poses → COLMAP format)

```bash
conda activate city3d
cd $W
python $CODE/src/recon/make_splat_dataset.py --maps maps --frames frames \
    --calib $THESIS/data/calibration/car06_2026-12-11 \
    --out splat_data_12 --drives drive1 drive2
# all four drives, once 1. and 2. are done for drive3/4:
#   --out splat_data_all --drives drive1 drive2 drive3 drive4
```
- ~2 min for drive1+2 → 2,037 frames, 626 MB.
- Output: `images/`, `masks/` (bumper masked out), `sparse/0/{cameras,images,points3D}.txt`, `colored_points.ply` (open it in any point-cloud viewer to check), `ego_mask.png`, `dataset.json`.
- Useful options: `--min_move 0.05` / `--min_rot_deg 3` (fewer, more different frames if larger), `--blur_drop 0.10` (share of blurriest frames dropped).

### 4b. Train with Brush

**Before you start:** charger plugged in, Low Power Mode off (System Settings → Battery). On battery with Low Power Mode, the GPU is throttled and the training barely moves. Also do not run step 1 at the same time.

```bash
cd $W
nohup $BRUSH $W/splat_data_12 --with-viewer \
    --total-steps 30000 --max-resolution 640 --subsample-frames 2 --max-splats 1000000 \
    --eval-split-every 20 --export-every 1000 \
    --export-path $W/splat_out_12 --export-name "city_{iter}.ply" \
    > $W/splat_out_12/train.log 2>&1 &
```
- The window shows the splat as it forms. You can fly around in it while it trains.
- Every 1000 steps it saves `splat_out_12/city_<step>.ply`; the last one is the result.
- Memory: `--max-resolution 960` with all 2,037 frames used up the 16 GB and stalled. 640 px with every 2nd frame works (headless test: 1.6 GB peak).
- Without a window (e.g. over ssh): leave out `--with-viewer`.
- Stop it: close the window, or `kill <PID>` with the PID from `pgrep -fl brush_app`. Do not `pkill -f` a pattern that also matches your own shell or ssh command.

### 4c. Look at a result

```bash
$BRUSH $W/splat_out_12/city_30000.ply --with-viewer   # opens the viewer with the trained splat (without --with-viewer it exits at once)
```

---

### Pause / resume a running training

```bash
P=$(pgrep -f "brush_app /Users" | head -1)
kill -STOP $P     # pause (survives closing the lid; a restart or shutdown ends it)
kill -CONT $P     # resume, with the charger in
```
If the process is gone, nothing is lost up to the last export: open the newest `splat_out_12/city_<step>.ply` (4c), or train again.

---

## 5. Gazebo world (walk through + drive)

Details and limits: `sim/gazebo/README.md`. Two worlds: the **modelled** one (clean shapes at the measured places,
default) and the photo one (reconstruction). Gazebo cannot load the splat.

```bash
cd $CODE; E=/opt/homebrew/Caskroom/miniforge/base/envs/city3d/bin/python; D=$THESIS/data/city_map_2026-12-16/model_world
# 1. photo world (~10 min; --every 4 for a quick preview); also gives the floor orthophoto
$E sim/gazebo/make_city_world.py --map_dir $W/maps/merged --splat $W/splat_data_12 \
   --outline $THESIS/data/city_map_2026-12-16/lidar_map/city_outline.yaml \
   --calib $THESIS/data/calibration/car06_2026-12-11 --out $W/gazebo_photo
# 2. layout data (walls, houses, floor classes) -> thesis repo
$E sim/gazebo/extract_layout.py --map_dir $W/maps/merged --splat $W/splat_data_12 \
   --outline $THESIS/data/city_map_2026-12-16/lidar_map/city_outline.yaml --photo_world $W/gazebo_photo --out $D
# 3. modelled world from the layout + city_objects.yaml (~2 s; rerun after editing city_objects.yaml)
$E sim/gazebo/make_model_world.py --data $D --outline $THESIS/data/city_map_2026-12-16/lidar_map/city_outline.yaml \
   --calib $THESIS/data/calibration/car06_2026-12-11 --lidar_height 0.157 --out $W/gazebo_model
# run: GUI + server; arrow keys drive (click into the 3D view first), right-click the car -> Follow
sim/gazebo/run_city.sh                                   # modelled world
sim/gazebo/run_city.sh $W/gazebo_photo/city.sdf          # photo world
```

---

## Mac checks

```bash
pmset -g batt; pmset -g | grep lowpowermode   # mains power? low power mode off (0)?
memory_pressure | tail -1                     # free memory %
pgrep -fl "brush_app|lidar_odometry"          # what is running
cat $W/maps/status.txt                        # background extraction progress
```
