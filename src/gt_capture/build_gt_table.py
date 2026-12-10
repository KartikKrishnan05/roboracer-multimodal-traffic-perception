"""Collect all gt_capture.py captures of one or more sessions into gt_static.csv (rover-day protocol C4). Claude, 2026-12-09.
Keeps the latest valid capture per clip_id (drops 'superseded' and 'skipped'), one row per object, and adds the frame files
of each stream (middle frame = default frame for hand-drawn boxes in CVAT) and the matching empty-scene capture (G0)
that was taken last before it (background for LiDAR/stereo).
Usage: python src/gt_capture/build_gt_table.py /data/rosbags/2026-12-XX/gt [more gt dirs] --out /data/rover/gt_static.csv
"""
import argparse, csv, json, os


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("gt_dirs", nargs="+"); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows = []
    for g in a.gt_dirs:
        cap = list(csv.DictReader(open(os.path.join(g, "captures.csv"))))
        status = {}
        for r in cap:  # last status line per clip wins (redo -> superseded -> ok again)
            status[r["clip_id"]] = r["status"]
        last_ok = {}
        for r in cap:
            if r["status"] in ("ok", "check"):
                last_ok.setdefault(r["clip_id"], []).append(r)
        # keep only the newest capture block per clip (rows written in one capture share the same time)
        empty_bg = ""
        for clip, rs in sorted(last_ok.items(), key=lambda kv: kv[1][-1]["time"]):
            if status[clip] not in ("ok", "check"):
                continue
            t = rs[-1]["time"]; rs = [r for r in rs if r["time"] == t]
            d = os.path.join(g, clip)
            meta = json.load(open(os.path.join(d, "meta.json"))) if os.path.exists(os.path.join(d, "meta.json")) else {}
            files = meta.get("files", {})
            if rs[0]["series"] == "G0":
                empty_bg = clip
            for r in rs:
                row = dict(session_dir=os.path.abspath(g), background_clip=empty_bg if rs[0]["series"] != "G0" else "", **r)
                for k in ("rgb", "left", "right", "depth"):
                    fs = files.get(k, [])
                    row["%s_frame" % k] = "%s/%s" % (k, fs[len(fs) // 2]) if fs else ""
                rows.append(row)
    if not rows:
        raise SystemExit("no captures found")
    keys = list(rows[0].keys())
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    n_check = sum(r["status"] == "check" for r in rows)
    print("wrote %d object rows from %d dirs to %s (%d marked 'check': car moving or a stream missing)" % (len(rows), len(a.gt_dirs), a.out, n_check))


if __name__ == "__main__":
    main()
