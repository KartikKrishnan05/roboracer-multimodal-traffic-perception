"""Camera intrinsic calibration from a checkerboard video (OpenCV pinhole + plumb_bob distortion).

Samples frames from [--start, --end] seconds, detects the checkerboard, keeps sharp and diverse views,
runs cv2.calibrateCamera and writes to --out:
  camera_info.yaml   ROS camera_info format (K, D, R, P, width, height)
  report.txt         RMS reprojection error, per-view errors, FOV, corner coverage of the image
  coverage.png       where the detected corners lie (empty regions = poorly constrained distortion)
  undistort_*.jpg    original | undistorted samples taken from the whole video

Example (inside the container):
  python calibrate_video.py --video /data/calib/drive.mp4 --square 0.024 --end 40 --out /results/calib
Without --cols/--rows, common inner-corner sizes are tried and the most frequent one is used.
"""
import argparse
import os

import cv2
import numpy as np

CANDIDATES = [(9, 6), (8, 6), (7, 5), (9, 7), (8, 5), (10, 7), (7, 6), (6, 4), (11, 8)]


def read_frames(cap, start, end, step):
    fps = cap.get(cv2.CAP_PROP_FPS)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    last = n if end is None else min(n, int(end * fps))
    for idx in range(int(start * fps), last, step):
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, img = cap.read()
        if ok:
            yield idx, img


def detect(gray, size):
    ok, corners = cv2.findChessboardCornersSB(gray, size, cv2.CALIB_CB_EXHAUSTIVE | cv2.CALIB_CB_ACCURACY)
    return corners if ok else None


def view_errors(objp, imgp, rvecs, tvecs, K, dist):
    errs = []
    for o, ip, r, t in zip(objp, imgp, rvecs, tvecs):
        pr, _ = cv2.projectPoints(o, r, t, K, dist)
        errs.append(np.sqrt(np.mean(np.sum((pr - ip) ** 2, axis=2))))
    return np.array(errs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--square", type=float, required=True, help="square edge in meters, e.g. 0.024")
    ap.add_argument("--cols", type=int, help="inner corners per row")
    ap.add_argument("--rows", type=int, help="inner corners per column")
    ap.add_argument("--start", type=float, default=0.0, help="seconds")
    ap.add_argument("--end", type=float, default=None, help="seconds")
    ap.add_argument("--step", type=int, default=5, help="use every n-th frame")
    ap.add_argument("--max_views", type=int, default=60)
    ap.add_argument("--rational", action="store_true", help="8-coefficient distortion model for wide lenses")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    cap = cv2.VideoCapture(a.video)
    if not cap.isOpened():
        raise SystemExit(f"cannot open {a.video}")
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS)

    size = (a.cols, a.rows) if a.cols and a.rows else None
    if size is None:
        hits = {}
        for _, img in read_frames(cap, a.start, a.end, max(a.step * 6, 30)):
            g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            for s in CANDIDATES:
                if detect(g, s) is not None:
                    hits[s] = hits.get(s, 0) + 1
                    break
        if not hits:
            raise SystemExit("No checkerboard found. Pass --cols/--rows (inner corners) and check --start/--end.")
        print("board size candidates (detections):", hits)
        size = max(hits, key=hits.get)
    print(f"using {size[0]}x{size[1]} inner corners, square {a.square} m, video {W}x{H} @ {fps:.1f} fps")

    obj = np.zeros((size[0] * size[1], 3), np.float32)
    obj[:, :2] = np.mgrid[0:size[0], 0:size[1]].T.reshape(-1, 2) * a.square

    views = []  # (frame idx, corners, sharpness)
    for idx, img in read_frames(cap, a.start, a.end, a.step):
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        c = detect(g, size)
        if c is None:
            continue
        x0, y0 = np.maximum(c.reshape(-1, 2).min(0).astype(int), 0)
        x1, y1 = c.reshape(-1, 2).max(0).astype(int)
        views.append((idx, c, cv2.Laplacian(g[y0:y1, x0:x1], cv2.CV_64F).var()))
    print(f"detected board in {len(views)} sampled frames")
    if len(views) < 8:
        raise SystemExit("Too few detections for a calibration (need >= 8, better 20+).")

    # drop the blurriest third, then greedily pick diverse views (position, size, tilt)
    sharp = np.array([v[2] for v in views])
    views = [v for v in views if v[2] >= np.percentile(sharp, 33)]

    def desc(c):
        p = c.reshape(-1, 2)
        ctr = p.mean(0) / [W, H]
        area = cv2.contourArea(cv2.convexHull(p)) / (W * H)
        top, bottom = p[size[0] - 1] - p[0], p[-1] - p[-size[0]]
        left, right = p[-size[0]] - p[0], p[-1] - p[size[0] - 1]
        tilt_x = np.linalg.norm(top) / max(np.linalg.norm(bottom), 1e-6) - 1
        tilt_y = np.linalg.norm(left) / max(np.linalg.norm(right), 1e-6) - 1
        return np.array([ctr[0], ctr[1], 2 * np.sqrt(area), 2 * tilt_x, 2 * tilt_y])

    D = np.array([desc(v[1]) for v in views])
    chosen = [int(np.argmax([v[2] for v in views]))]
    while len(chosen) < min(a.max_views, len(views)):
        d = np.min(np.linalg.norm(D[:, None] - D[chosen][None], axis=2), axis=1)
        d[chosen] = -1
        chosen.append(int(np.argmax(d)))
    views = [views[i] for i in chosen]

    flags = cv2.CALIB_RATIONAL_MODEL if a.rational else 0
    imgp = [v[1] for v in views]
    objp = [obj] * len(views)
    rms, K, dist, rvecs, tvecs = cv2.calibrateCamera(objp, imgp, (W, H), None, None, flags=flags)
    errs = view_errors(objp, imgp, rvecs, tvecs, K, dist)

    keep = errs <= 2 * np.median(errs)  # drop outlier views once and recalibrate
    if 8 <= keep.sum() < len(keep):
        views = [v for v, k in zip(views, keep) if k]
        imgp = [v[1] for v in views]
        objp = [obj] * len(views)
        rms, K, dist, rvecs, tvecs = cv2.calibrateCamera(objp, imgp, (W, H), None, None, flags=flags)
        errs = view_errors(objp, imgp, rvecs, tvecs, K, dist)

    pts = np.concatenate([c.reshape(-1, 2) for c in imgp])
    grid = np.zeros((4, 4), int)
    np.add.at(grid, (np.clip((pts[:, 1] / H * 4).astype(int), 0, 3), np.clip((pts[:, 0] / W * 4).astype(int), 0, 3)), 1)
    cov = np.zeros((H, W, 3), np.uint8)
    for p in pts:
        cv2.circle(cov, (int(p[0]), int(p[1])), 2, (0, 255, 0), -1)
    cv2.imwrite(os.path.join(a.out, "coverage.png"), cov)

    dists_m = [float(np.linalg.norm(t)) for t in tvecs]
    fov_h = 2 * np.degrees(np.arctan(W / (2 * K[0, 0])))
    fov_v = 2 * np.degrees(np.arctan(H / (2 * K[1, 1])))
    newK, _ = cv2.getOptimalNewCameraMatrix(K, dist, (W, H), 0)
    model = "rational_polynomial" if a.rational else "plumb_bob"

    def fl(m):
        return ", ".join(f"{x:.6f}" for x in np.asarray(m).ravel())

    with open(os.path.join(a.out, "camera_info.yaml"), "w") as f:
        f.write(f"image_width: {W}\nimage_height: {H}\ncamera_name: f1tenth_front\n")
        f.write(f"camera_matrix:\n  rows: 3\n  cols: 3\n  data: [{fl(K)}]\n")
        f.write(f"distortion_model: {model}\ndistortion_coefficients:\n  rows: 1\n  cols: {dist.size}\n  data: [{fl(dist)}]\n")
        f.write(f"rectification_matrix:\n  rows: 3\n  cols: 3\n  data: [{fl(np.eye(3))}]\n")
        f.write(f"projection_matrix:\n  rows: 3\n  cols: 4\n  data: [{fl(np.hstack([newK, np.zeros((3, 1))]))}]\n")

    rep = "\n".join([
        f"video: {a.video} ({W}x{H} @ {fps:.1f} fps), {a.start}-{a.end} s, step {a.step}",
        f"board: {size[0]}x{size[1]} inner corners, square {a.square} m, model {model}",
        f"views used: {len(views)}",
        f"RMS reprojection error: {rms:.3f} px (per-view mean {errs.mean():.3f}, max {errs.max():.3f}); target < 0.5",
        f"fx={K[0,0]:.1f} fy={K[1,1]:.1f} cx={K[0,2]:.1f} cy={K[1,2]:.1f}",
        f"dist: {fl(dist)}",
        f"FOV: {fov_h:.1f} deg horizontal, {fov_v:.1f} deg vertical",
        f"board distance in views: {min(dists_m):.2f}-{max(dists_m):.2f} m",
        "corner coverage, 4x4 grid (top row = top of image):",
        *["  " + " ".join(f"{v:5d}" for v in row) for row in grid],
        f"cells with corners: {(grid > 0).sum()}/16 (want 16/16, esp. the corner cells)",
    ])
    print(rep)
    with open(os.path.join(a.out, "report.txt"), "w") as f:
        f.write(rep + "\n")

    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    for i, idx in enumerate(np.linspace(0, n - 1, 6).astype(int)):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
        ok, img = cap.read()
        if ok:
            und = cv2.undistort(img, K, dist, None, newK)
            cv2.imwrite(os.path.join(a.out, f"undistort_{i}.jpg"), np.hstack([img, und]))


if __name__ == "__main__":
    main()
