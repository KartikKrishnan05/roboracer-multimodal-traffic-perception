#!/usr/bin/env python3
"""Reviewed frames (review_server.py) -> YOLO dataset. Only frames a person accepted are exported, plus (--claude SEQ ...)
the unreviewed frames Claude finished box by box (track review with context crops, missed-object search, gap fill):
exactly the stamps listed in <root>/claude_pass/<seq>/done.json (the odd 0.2 s frames of drive3/4 are not listed; those of
cartrip1-4 were added 2026-12-23, carried over from both neighbours, claude_pass/midfill.py). sources.csv says who labelled
each image.

"ignore" boxes are greyed out (114) in the exported image and get no label, so they teach neither
object nor background.  Sequences are split by name (whole drives, no frame leakage).

  python export_review.py --root ~/thesis-local/review --out ~/thesis-local/datasets/reviewed_v1 \
      [--val cartrip4] [--test drive1 cartrip2] [--extra_yaml datasets/own_v1/data.yaml]
Split since 2026-12-23 (Kartik): test = drive1 + cartrip2 (drive1 has no cars / persons / cyclists), val = cartrip4.

Standstill thinning (2026-12-23, Kartik saw long runs of identical frames): a frame of a drive is only exported if the car
moved >= --min_move m or turned >= --min_turn deg since the last exported frame (LiDAR SLAM poses
<poses>/<seq>/poses_tum.txt), or its number of cars / persons / cyclists differs from that frame (they can move; static
classes cannot, so a change there is label noise). Frames without a pose within 0.15 s are compared by image difference
(--max_imgdiff). Applies to all splits, so test/val metrics are not dominated by one parked view. Dropped -> thinned.csv.
--min_move 0 --min_turn 0 turns it off.
"""
import argparse, bisect, collections, json, math, os
import cv2
import numpy as np

CLASSES = ["traffic_sign", "traffic_light", "car", "person", "cyclist", "cone"]  # cone added 2026-12-22 (Kartik)
MOVERS = {"car", "person", "cyclist"}  # while the car stands still only these can change; sign/light/cone changes are label noise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.expanduser("~/thesis-local/review"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--val", nargs="*", default=["cartrip4"])
    ap.add_argument("--test", nargs="*", default=["drive1", "cartrip2"], help="exported to test/, never train/val")
    ap.add_argument("--generic_signs", action="store_true", help="one traffic_sign class instead of one class per StVO type")
    ap.add_argument("--pad", type=float, default=2.0, help="px added around ignore boxes")
    ap.add_argument("--claude", nargs="*", default=[], help="also export Claude-decided unreviewed frames of these sequences")
    ap.add_argument("--poses", default=os.path.expanduser("~/thesis-local/city3d/maps"), help="<poses>/<seq>/poses_tum.txt")
    ap.add_argument("--min_move", type=float, default=0.03, help="m since the last exported frame (0 = off)")
    ap.add_argument("--min_turn", type=float, default=2.0, help="deg since the last exported frame (0 = off)")
    ap.add_argument("--ignore_only", action="store_true",
                    help="only write <out>/ignore/<split>/<image>.txt (ignore boxes in px, x0 y0 x1 y1, padded as in the export) "
                         "for an existing export; images, labels and the other files are not touched (box evaluator)")
    ap.add_argument("--max_imgdiff", type=float, default=1.0, help="no pose: mean grey difference (0-255, 160x100) below = same view")
    a = ap.parse_args()

    def thin(seq, frames, frames_dir):  # stamp -> (boxes, by)  ->  set of stamps to drop (car standing still, same labels)
        pf = os.path.join(a.poses, seq, "poses_tum.txt")
        if not os.path.exists(pf) or (a.min_move <= 0 and a.min_turn <= 0):
            return set()
        T = np.loadtxt(pf); ts = T[:, 0]

        def pose(stamp):
            t = int(stamp) / 1e9; i = min(max(bisect.bisect_left(ts, t), 1), len(ts) - 1)
            i = i if abs(ts[i] - t) < abs(ts[i - 1] - t) else i - 1
            if abs(ts[i] - t) > 0.15:
                return None
            x, y, z, w = T[i, 4:8]
            return T[i, 1], T[i, 2], math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
        drop, last, lab0, img0 = set(), None, None, None
        for stamp, (boxes, _) in sorted(frames.items()):
            p = pose(stamp); lab = collections.Counter(b["cls"] for b in boxes if b["cls"] in MOVERS)
            g = cv2.imread(os.path.join(frames_dir, stamp + ".jpg"), cv2.IMREAD_GRAYSCALE)
            g = cv2.GaussianBlur(cv2.resize(g, (160, 100), interpolation=cv2.INTER_AREA), (5, 5), 0).astype(np.float32)
            if img0 is not None and lab == lab0:
                if p is not None and last is not None:
                    turn = abs((p[2] - last[2] + math.pi) % (2 * math.pi) - math.pi) * 180 / math.pi
                    still = math.hypot(p[0] - last[0], p[1] - last[1]) < a.min_move and turn < a.min_turn
                else:  # no pose: same image (mean grey difference; moving ~10, standing ~0.2)
                    still = float(np.abs(g - img0).mean()) < a.max_imgdiff
                if still:
                    drop.add(stamp); continue
            last, lab0, img0 = p, lab, g
        return drop

    def frames_of(seq, rev):  # stamp -> (boxes, by)
        out = {s: (r["boxes"], "kartik") for s, r in rev.items()}
        if seq in a.claude:
            prop = json.load(open(os.path.join(a.root, "proposals", seq + ".json")))
            done = json.load(open(os.path.join(a.root, "claude_pass", seq, "done.json")))
            for s in done:
                bs = prop["frames"][s]
                if s not in out:
                    assert all(not b.get("maybe") and not b.get("flag") for b in bs), (seq, s, "undecided box")
                    out[s] = (bs, "claude")
        return out
    seqs = sorted({f[:-5] for f in os.listdir(os.path.join(a.root, "reviewed"))} | set(a.claude))
    stats = {}
    names = list(CLASSES)
    if not a.generic_signs:  # one class per sign type seen in the reviewed frames (untyped -> sign_other)
        codes = set()
        for seq in seqs:
            rp = os.path.join(a.root, "reviewed", seq + ".json")
            for bs, _ in frames_of(seq, json.load(open(rp)) if os.path.exists(rp) else {}).values():
                codes |= {b.get("sign") or "other" for b in bs if b["cls"] == "traffic_sign"}
        names = CLASSES[1:] + ["sign_" + c for c in sorted(codes)]

    def cls_name(b):
        if b["cls"] != "traffic_sign" or a.generic_signs:
            return b["cls"]
        return "sign_" + (b.get("sign") or "other")
    if a.ignore_only:
        return write_ignore(a, seqs, frames_of, thin)
    os.makedirs(a.out, exist_ok=True); src = open(os.path.join(a.out, "sources.csv"), "w"); src.write("image,seq,stamp_ns,split,by\n")
    thf = open(os.path.join(a.out, "thinned.csv"), "w"); thf.write("seq,stamp_ns,split,by\n")
    for seq in seqs:
        rp = os.path.join(a.root, "reviewed", seq + ".json"); rev = json.load(open(rp)) if os.path.exists(rp) else {}
        prop = json.load(open(os.path.join(a.root, "proposals", seq + ".json")))
        split = "test" if seq in a.test else "val" if seq in a.val else "train"
        di = os.path.join(a.out, "images", split); dl = os.path.join(a.out, "labels", split)
        os.makedirs(di, exist_ok=True); os.makedirs(dl, exist_ok=True)
        st = stats.setdefault(split, {"images": 0, "edited": 0, "ignore": 0, "by_claude": 0, "thinned": 0})
        frames = frames_of(seq, rev); drop = thin(seq, frames, prop["frames_dir"])
        for stamp, (boxes, by) in sorted(frames.items()):
            if stamp in drop:
                st["thinned"] += 1; thf.write("%s,%s,%s,%s\n" % (seq, stamp, split, by)); continue
            im = cv2.imread(os.path.join(prop["frames_dir"], stamp + ".jpg")); H, W = im.shape[:2]
            orig = im.copy(); keep = []  # labelled boxes are restored after greying (an ignore region must not hide them)
            lines = []
            for b in boxes:
                x0, y0, x1, y1 = [float(v) for v in b["box"]]
                x0, x1 = max(0, min(x0, x1)), min(W, max(x0, x1)); y0, y1 = max(0, min(y0, y1)), min(H, max(y0, y1))
                if x1 - x0 < 1 or y1 - y0 < 1:
                    continue
                if b["cls"] == "ignore":
                    p = a.pad; im[int(max(0, y0 - p)):int(min(H, y1 + p)), int(max(0, x0 - p)):int(min(W, x1 + p))] = 114
                    st["ignore"] += 1; continue
                cn = cls_name(b)
                keep.append((int(y0), int(-(-y1 // 1)), int(x0), int(-(-x1 // 1))))
                lines.append("%d %.6f %.6f %.6f %.6f" % (names.index(cn), (x0 + x1) / 2 / W, (y0 + y1) / 2 / H,
                                                         (x1 - x0) / W, (y1 - y0) / H))
                st[cn] = st.get(cn, 0) + 1
            for ya, yb, xa, xb in keep:
                im[ya:yb, xa:xb] = orig[ya:yb, xa:xb]
            name = "%s_%s" % (seq, stamp)
            cv2.imwrite(os.path.join(di, name + ".jpg"), im, [cv2.IMWRITE_JPEG_QUALITY, 95])
            open(os.path.join(dl, name + ".txt"), "w").write("\n".join(lines) + ("\n" if lines else ""))
            st["images"] += 1; st["by_claude"] += by == "claude"
            st["edited"] += by == "kartik" and rev[stamp].get("status") == "edited"
            src.write("%s,%s,%s,%s,%s\n" % (name, seq, stamp, split, by))
    y = os.path.join(a.out, "data.yaml")
    with open(y, "w") as f:
        f.write("path: %s\ntrain: images/train\nval: images/val\n" % os.path.abspath(a.out))
        if "test" in stats:
            f.write("test: images/test\n")
        f.write("names:\n" + "".join("  %d: %s\n" % (i, c) for i, c in enumerate(names)))
    json.dump(stats, open(os.path.join(a.out, "stats.json"), "w"), indent=1)
    print(json.dumps(stats), "->", y)


def write_ignore(a, seqs, frames_of, thin):
    """Ignore boxes of the exported images (same frames, same thinning, same padding), for the box evaluator."""
    n = {}
    for seq in seqs:
        rp = os.path.join(a.root, "reviewed", seq + ".json"); rev = json.load(open(rp)) if os.path.exists(rp) else {}
        prop = json.load(open(os.path.join(a.root, "proposals", seq + ".json")))
        split = "test" if seq in a.test else "val" if seq in a.val else "train"
        d = os.path.join(a.out, "ignore", split); os.makedirs(d, exist_ok=True)
        frames = frames_of(seq, rev); drop = thin(seq, frames, prop["frames_dir"])
        W, H = prop.get("size", (1280, 800))
        for stamp, (boxes, _) in sorted(frames.items()):
            if stamp in drop:
                continue
            lines = []
            for b in boxes:
                if b["cls"] != "ignore":
                    continue
                x0, y0, x1, y1 = [float(v) for v in b["box"]]
                x0, x1 = max(0, min(x0, x1)), min(W, max(x0, x1)); y0, y1 = max(0, min(y0, y1)), min(H, max(y0, y1))
                if x1 - x0 < 1 or y1 - y0 < 1:
                    continue
                p = a.pad
                lines.append("%.1f %.1f %.1f %.1f" % (max(0, x0 - p), max(0, y0 - p), min(W, x1 + p), min(H, y1 + p)))
            open(os.path.join(d, "%s_%s.txt" % (seq, stamp)), "w").write("\n".join(lines) + ("\n" if lines else ""))
            n[split] = n.get(split, 0) + 1
    print("ignore files per split:", n)


if __name__ == "__main__":
    main()
