# 3D reconstruction of the city (Gaussian splat)

Camera frames from the rover bags, with poses from the LiDAR odometry (`src/mapping/`), go into a COLMAP-format dataset that [Brush](https://github.com/ArthurBrussee/brush) (v0.3.0, runs on Metal on the Mac) can train.
COLMAP/SfM is not needed, because the poses come from the LiDAR.

## Pipeline

| Step | Command | Output |
|---|---|---|
| 1. Odometry and frame export | `python src/mapping/lidar_odometry.py <bag> --out maps/driveN --images_out frames/driveN` | poses_tum.txt, map_points.npz, `<stamp_ns>.jpg`, camera_info.json |
| 2. Merge drives, level | `merge_maps.py`, then `make_2d_map.py --yaw_deg -0.84` | maps/merged/align.json, transform.json |
| 3. Splat dataset | `python src/recon/make_splat_dataset.py --maps maps --frames frames --calib <thesis>/data/calibration/car06_2026-12-11 --out splat_data --drives drive1 drive2 ...` | images/, masks/, sparse/0/{cameras,images,points3D}.txt, colored_points.ply |
| 4. Train | `brush_app splat_data --with-viewer --max-resolution 960 --export-path splat_out` | city_<iter>.ply |

## Camera pose

`T_map_cam = T_level · T_ref_from_drive · T_odo_livox(t_cam + offset) · T_livox_cam`

- `T_livox_cam` and `offset` (−3.3 ms) come from the camera–LiDAR calibration by Kaidong Guo (`car06_cam_lidar_extrinsic_final.json`).
- `T_odo_livox` is interpolated with Slerp and a linear fit.
- `T_ref_from_drive` comes from merge_maps, and `T_level` (floor levelling plus yaw) from make_2d_map.

## Images

- Undistortion uses the 14-coefficient OpenCV model and gives a PINHOLE camera with f = fx and the principal point at the image centre.
- The bumper mask is computed from the data: the median frame, Otsu thresholding on the lower half, then components touching the bottom edge.
- Frames are kept when the car moved at least 5 cm or turned 3°. The blurriest 10 % (Laplacian variance) are dropped.

## Check

Project LiDAR points at city height (0.01–0.7 m) into the images: they have to land on the facades and stop at the rooflines. Checked on 2026-12-17 for drive1/2.
