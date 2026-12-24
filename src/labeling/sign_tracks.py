#!/usr/bin/env python3
"""Link sign boxes of consecutive frames into tracks (one track = one physical sign), so a sign type
only has to be decided once per track.

Writes "track" (seq-unique id) into every traffic_sign box of the proposal files and a summary
tracks_<seq>.json: per track its frames, the typed members' votes and a representative (largest) box.
Types from measured members are propagated to the untyped members of the same track when the vote is
unanimous (b["sign_src"] = "track").

  python sign_tracks.py review/proposals/*.json --out review/tracks
"""
import argparse, collections, json, os


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    i = ix * iy; u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0


def close(a, b, k):
    """same sign in the next frame: overlapping, or centre moved less than k box sizes, similar size"""
    if iou(a, b) > 0.2:
        return True
    sa, sb = max(a[2] - a[0], a[3] - a[1]), max(b[2] - b[0], b[3] - b[1])
    if not 0.5 < sa / max(sb, 1e-6) < 2.0:
        return False
    d = ((a[0] + a[2] - b[0] - b[2]) ** 2 + (a[1] + a[3] - b[1] - b[3]) ** 2) ** 0.5 / 2
    return d < k * max(sa, sb)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("proposals", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--k", type=float, default=1.0, help="max centre shift between frames in box sizes")
    ap.add_argument("--gap", type=int, default=2, help="frames a track may skip")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for pf in a.proposals:
        P = json.load(open(pf)); seq = P["seq"]
        stamps = sorted(P["frames"], key=lambda s: (len(s), s))
        tracks = {}  # id -> dict(last_idx, last_box, members)
        nid = 0
        for i, st in enumerate(stamps):
            boxes = [b for b in P["frames"][st] if b["cls"] == "traffic_sign"]
            live = [t for t in tracks.values() if i - t["last"] <= a.gap]
            pairs = sorted(((iou(b["box"], t["box"]), j, t["id"]) for j, b in enumerate(boxes) for t in live
                            if close(b["box"], t["box"], a.k * (i - t["last"]))), reverse=True)
            used_b, used_t = set(), set()
            for _, j, tid in pairs:
                if j in used_b or tid in used_t:
                    continue
                used_b.add(j); used_t.add(tid)
                t = tracks[tid]; t["last"] = i; t["box"] = boxes[j]["box"]; t["members"].append((st, j)); boxes[j]["track"] = tid
            for j, b in enumerate(boxes):
                if j not in used_b:
                    nid += 1; tid = "%s:%d" % (seq, nid)
                    tracks[tid] = {"id": tid, "last": i, "box": b["box"], "members": [(st, j)]}; b["track"] = tid
        # votes + propagation
        summ = {}
        by_track = collections.defaultdict(list)
        for st in stamps:
            for b in P["frames"][st]:
                if b["cls"] == "traffic_sign":
                    by_track[b["track"]].append((st, b))
        prop = 0
        for tid, mem in by_track.items():
            votes = collections.Counter(b["sign"] for _, b in mem if b.get("sign") and "measured" in b.get("srcs", []))
            if len(votes) == 1:
                code = next(iter(votes))
                for _, b in mem:
                    if not b.get("sign"):
                        b["sign"] = code; b["sign_src"] = "track"; prop += 1
            rep_st, rep = max(mem, key=lambda m: (not m[1]["maybe"], (m[1]["box"][2] - m[1]["box"][0]) * (m[1]["box"][3] - m[1]["box"][1])))
            summ[tid] = {"n": len(mem), "solid": sum(not b["maybe"] for _, b in mem), "votes": dict(votes),
                         "typed": all(b.get("sign") for _, b in mem), "rep": [rep_st, rep["box"]],
                         "max_px": max(max(b["box"][2] - b["box"][0], b["box"][3] - b["box"][1]) for _, b in mem)}
        json.dump(P, open(pf + ".tmp", "w")); os.replace(pf + ".tmp", pf)
        json.dump(summ, open(os.path.join(a.out, "tracks_%s.json" % seq), "w"))
        un = [t for t in summ.values() if not t["typed"]]
        print("%s: %d tracks, %d typed by propagation, %d tracks still untyped (%d with a solid box >= 15 px)" % (
            seq, len(summ), prop, len(un), sum(1 for t in un if t["solid"] and t["max_px"] >= 15)))


if __name__ == "__main__":
    main()
