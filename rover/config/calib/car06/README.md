# car06 calibration (2026-12-11)

**Source:** Kaidong Guo (car06 calibration and driving-dynamics reports, 2026-12-11, in German). Not produced in this
thesis: credit it when used. The original reports (Markdown + PDF) and the raw EEPROM dump are in the thesis repo,
`data/calibration/car06_2026-12-11/`. Copied here 2026-12-15 by Claude; summary translated, numbers unchanged.

Valid for car06 (the car used in this thesis, confirmed by Kartik 2026-12-15) **as long as the camera and LiDAR mounts
have not moved since 2026-12-11**. Quick check: rover UI live view, "camera + LiDAR overlay" (points must sit on
object edges). The camera's factory calibration on the device is identical to `../../oak_factory_calib.json`
(dumped 2026-12-09), so it is the same camera.

| File | Content |
|---|---|
| `car06_cam_lidar_extrinsic_final.json` | `T_livox_cam` (4×4, `p_livox = R·p_cam + t`), quaternion, RPY, static-TF command, the three solutions A/B/C, time offset |
| `car06_oak_rgb_intrinsics_1280x800.yaml` | ROS `camera_info` for the RGB camera, 1280×800 (`rational_polynomial`, first 8 coefficients) |
| `car06_oak_rgb_intrinsics_640x400.yaml` | same for 640×400 (full image scaled ×0.5, no crop: f and c × 0.5, distortion unchanged) |
| `car06_oak_rgb_intrinsics_opencv.json` | K + all 14 OpenCV distortion coefficients (k1 k2 p1 p2 k3 k4 k5 k6 s1–s4 τx τy) |
| `vergleich_ABC.txt` | comparison of the three independent extrinsic solutions |

## Results

| | Value |
|---|---|
| Camera | OAK-D-PRO-W-97, RGB = OV9782 (CAM_A), 1280×800, HFOV ≈ 127° |
| Intrinsics | factory (EEPROM, 2025-08-21): fx 566.256, fy 565.949, cx 641.959, cy 388.611 px; checked on the board data: reprojection error 0.14–0.43 px over 19 poses → no own recalibration needed |
| Extrinsic, camera optical frame in `livox_frame` | t = (55.3, 24.1, −23.5) mm; deviation from straight ahead: roll −0.53°, pitch +0.72° (down), yaw −0.43° |
| Uncertainty (≈ 1σ) | x ±1 mm, y ±3 mm, z ±4 mm, rotation ±0.1° |
| Repeatability | 3 independent solutions within 9 mm and 0.18°; ≤ 4.3 px in the image at 1 m, ≤ 1.2 px from 3 m |
| Time offset | camera stamp + (−3.3 ms) = LiDAR clock (gyro cross-correlation OAK IMU vs. Livox IMU, r = 0.998) |
| Heights | lens centre 125 mm above the floor (hand-measured); LiDAR origin ≈ 148 mm (floor plane in the LiDAR: 145–155 mm) |
| Camera in `base_link` | (0.325, 0.024, 0.087) m, using the bring-up TF `base_link → livox_frame` = (0.27, 0, 0.11) (not re-measured) |
| LiDAR tilt (from its floor plane) | ≈ 1.3–1.7° nose up, 0.5–0.9° roll |
| LiDAR coverage | only the upper half of the camera image (Mid-360 FoV starts ≈ 7° below horizontal); the floor right in front of the car is not seen |

Static TF (ROS 2):
```
ros2 run tf2_ros static_transform_publisher 0.0553 0.0241 -0.0235 \
  0.503579 -0.502643 0.501007 -0.492697 livox_frame oak_rgb_camera_optical_frame
```

Method (short): AprilGrid 6×6 tag36h11 (88 mm tags), 269 s recording at 30 Hz, 19 still poses at 1/1.5/2 m (centre, left,
right, turned ±30°, tilted). Board pose by PnP on the tag centres; board plane in the LiDAR by RANSAC; closed-form
solution (Kabsch) refined point-to-plane with Huber weights. Final = mean of solutions A and B.
Known limits: y/z vary by 5–8 mm between solutions (few tilted poses); small distance trend (+5…+8 mm at 1 m,
−4…−13 mm at 2 m, ≈ 1.6 %/m): board scale or LiDAR range error, not resolved.

## Car dynamics (same source, manual test drives on the lab floor)

| | Value |
|---|---|
| Wheelbase | 0.33 m (measured) |
| Max speed | 3.67 m/s wheel ≈ 3.72 m/s ground forward (command 5 m/s is capped by VESC `speed_max`), 1.81 m/s reverse |
| Max steering | ≈ 0.35 rad, turning radius ≈ 0.95 m (at low lateral acceleration) |
| Steering delay | 80 ms dead time + 80 ms first order (total 150–170 ms) |
| Acceleration | +2.5 / −2.0 m/s² (ramp model) |
| Lateral acceleration | 4.5–5 m/s² steady; grip saturates abruptly above ≈ 4.5 m/s² |
| `/odom` speed | 1.4 % too low (optimal `speed_to_erpm_gain` 7507 instead of 7614; nothing changed on the car) |
| Battery | 3S, 11.8 V at rest, min 11.6 V under load |
