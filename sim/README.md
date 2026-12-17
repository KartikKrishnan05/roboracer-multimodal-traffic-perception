# 2D simulation of car06 in the model city

f1tenth_gym 1.0.0 (branch `v1.0.0`, gymnasium API) on the LiDAR map of the model city (drives of 2026-12-16).
`city_sim.py` puts car06 on the start mark and follows a route with pure pursuit. For now the route is the
recorded LiDAR trajectory of one drive; later it will be the lane centre lines (map → lanes → self-driving).

## Install (Mac, once)

```bash
conda create -n f1tenth python=3.11 -y && conda activate f1tenth
pip install --only-binary=:all: "gymnasium>=0.29.1,<0.30" "numpy<2.3" pillow scipy numba pyyaml "pygame>=2.5.2,<3" \
    "opencv-python-headless>=4.9,<5" "yamldataclassconfig>=1.5,<2" "requests>=2.31" "shapely>=2.0.2" matplotlib
curl -sSL https://codeload.github.com/f1tenth/f1tenth_gym/tar.gz/refs/heads/v1.0.0 | tar xz
pip install --no-deps ./f1tenth_gym-1.0.0
```

Pitfalls found on 2026-12-17:
- `pip install git+…@v1.0.0` with dependency resolution ran > 10 min and was killed. Installing the wheels first,
  then the package with `--no-deps`, takes ~30 s.
- `yamldataclassconfig` must be < 2 (2.x raises `ConfigNotLoadedError`).
- `objc[…]: Class SDL… is implemented in both …cv2… and …pygame…` warnings: OpenCV and pygame each bundle SDL2
  (on macOS even `opencv-python-headless` 4.14 does). Harmless in all runs so far; if the window ever crashes, this is the first suspect.

## Run

```bash
python sim/city_sim.py                     # window, follows drive1 at 0.8 m/s
python sim/city_sim.py --drive 4 --speed 1.0
python sim/city_sim.py --headless --out run.csv
```

Maps are read from the thesis repo next to this one (`bachelorthesis/data/city_map_2026-12-16/lidar_map/sim/`).
`city_map_drive.yaml` (obstacles only up to the car's height) is used when it exists, else `city_map.yaml`.

## Behaviour of the gym to know
- The map is passed as a `Track` object. By name, the gym downloads unknown tracks from api.f1tenth.org.
- The gym needs a reference line for its reset functions; the route is set as `raceline`/`centerline`.
- `done` is also set after two laps past the start pose; the routes pass the start mark often, so it is ignored.
- Contact: iTTC check of a box wheelbase × `width` around the pose. On contact the gym zeroes `state[3:]`,
  which includes the **heading**, so the run stops at the first contact.
- Parameters: `car06.yaml` (wheelbase and steering limit measured by Kaidong Guo; the rest are gym defaults, marked).

## Status 2026-12-17
Pure pursuit follows the recorded routes to ~6 cm mean distance, but every run stops at a contact caused by
the map, not by the controller:
1. Right next to the start mark there is a blob that is most likely the car's own rear body: while standing,
   the LiDAR sees it at 0.35–0.5 m, and the 0.35 m range filter does not remove it. Fix: a self-filter in
   `src/mapping/lidar_odometry.py`, then rebuild the maps.
2. Sign plates and traffic-light arms above the car are in the 0.03–0.60 m obstacle band. Fix: the driving map
   with `--max_h` = car height (`height_m` in `car06.yaml`).
With the start blob cleared in memory (probe only), the runs reached 13–27 % of the route before touching sign blobs
along the top road (x 4.6–6.3, y 0.3–0.56).
