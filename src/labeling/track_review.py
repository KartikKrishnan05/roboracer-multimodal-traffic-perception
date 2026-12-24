#!/usr/bin/env python3
"""Track-level re-check of a drive's boxes with context (Claude's labelling pass, 2026-12-22).

  build  : link the current boxes (reviewed frames: the person's boxes; others: proposals) of consecutive frames into
           tracks (same object), write <out>/tracks.json and context sheets <out>/sheet_NNN.jpg. A sheet tile shows the
           full frame (box in magenta) + three context crops (first, largest, last box of the track, 4x the box size)
           and the track's class / sign-type counts. Tracks that overlap frames the person saved carry that person's
           decision ("kartik": class/type or "deleted") and are not put on sheets.
  apply  : <out>/decisions.json {track_id: code} -> proposals of the unreviewed frames. Codes: B (back of a light with a 267 plate -> 267 box on the plate), StVO code (sign with
           that type), L light, C car, P person, Y cyclist, K cone, I ignore, X delete, = keep as is.
           Tracks with a "kartik" decision get it automatically (unless decisions.json overrides).

  python track_review.py build --seq drive2 --out ~/thesis-local/review/claude_pass/drive2
  python track_review.py apply --seq drive2 --out ~/thesis-local/review/claude_pass/drive2
"""
import argparse, collections, json, os
import cv2
import numpy as np

LETTER = {"L": "traffic_light", "C": "car", "P": "person", "Y": "cyclist", "K": "cone", "I": "ignore"}


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1])); i = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0


def link_cost(a, b):
    """small = same object in consecutive frames; None = cannot be the same."""
    wa, ha = a[2] - a[0], a[3] - a[1]; wb, hb = b[2] - b[0], b[3] - b[1]
    if max(ha / max(hb, 1e-3), hb / max(ha, 1e-3)) > 1.7:
        return None
    d = np.hypot((a[0] + a[2] - b[0] - b[2]) / 2, (a[1] + a[3] - b[1] - b[3]) / 2)
    lim = 0.8 * max(wa, ha, wb, hb) + 12
    return None if d > lim else d / lim - iou(a, b)


def only_stamps(path):
    """Stamps of a frames.csv (column stamp_ns) or a JSON list; None = all frames."""
    if not path:
        return None
    if path.endswith(".json"):
        return {str(s) for s in json.load(open(path))}
    import csv
    return {r["stamp_ns"] for r in csv.DictReader(open(path))}


def load(root, seq):
    P = json.load(open(os.path.join(root, "proposals", seq + ".json")))
    rp = os.path.join(root, "reviewed", seq + ".json")
    rev = json.load(open(rp)) if os.path.exists(rp) else {}
    return P, rev


def build(a):
    P, rev = load(a.root, a.seq); F = P["frames"]; stamps = sorted(F, key=int)
    keep = only_stamps(a.only)
    if keep is not None:
        stamps = [s for s in stamps if s in keep]
    os.makedirs(a.out, exist_ok=True)
    # nodes: (frame index, src, j) with box
    gcache = {}

    def patch(s, b):  # 24x24 grey patch of a box, for the appearance check
        if s not in gcache:
            if len(gcache) > 8:
                gcache.pop(next(iter(gcache)))
            gcache[s] = cv2.cvtColor(cv2.imread(os.path.join(P["frames_dir"], s + ".jpg")), cv2.COLOR_BGR2GRAY)
        g = gcache[s]; H, W = g.shape; x0, y0, x1, y1 = b
        x0, y0, x1, y1 = int(max(0, x0)), int(max(0, y0)), int(min(W, x1)), int(min(H, y1))
        if x1 - x0 < 2 or y1 - y0 < 2:
            return None
        p = cv2.resize(g[y0:y1, x0:x1], (24, 24)).astype(np.float32).ravel(); p -= p.mean()
        return p / (np.linalg.norm(p) + 1e-6)

    tracks = []  # list of lists of (i, src, j)
    open_t = []  # (track idx, last i, last box, last patch)
    for i, s in enumerate(stamps):
        items = [("prop", j, b) for j, b in enumerate(F[s])] if s not in rev else []
        # reviewed frames: link the person's boxes AND the proposal boxes he deleted (to learn "deleted")
        if s in rev:
            items = [("rev", j, b) for j, b in enumerate(rev[s]["boxes"])]
            items += [("del", j, b) for j, b in enumerate(F[s]) if not any(iou(b["box"], r["box"]) > 0.3 for r in rev[s]["boxes"])]
        cand = []
        pats = [patch(s, b["box"]) for (src, j, b) in items]
        for ti, (tk, li, lb, lp) in enumerate(open_t):
            if i - li > a.max_gap + 1:
                continue
            for k, (src, j, b) in enumerate(items):
                c = link_cost(lb, b["box"])
                if c is None or lp is None or pats[k] is None:
                    continue
                ncc = float(lp @ pats[k])
                if ncc < a.min_ncc:
                    continue
                cand.append((c - ncc, ti, k))
        used_t, used_k = set(), set()
        for c, ti, k in sorted(cand):
            if ti in used_t or k in used_k:
                continue
            used_t.add(ti); used_k.add(k)
            tk = open_t[ti][0]; src, j, b = items[k]
            tracks[tk].append((i, src, j)); open_t[ti] = (tk, i, b["box"], pats[k])
        for k, (src, j, b) in enumerate(items):
            if k not in used_k:
                tracks.append([(i, src, j)]); open_t.append((len(tracks) - 1, i, b["box"], pats[k]))
        open_t = [t for t in open_t if i - t[1] <= a.max_gap + 1]

    def box_of(n):
        i, src, j = n; s = stamps[i]
        return (rev[s]["boxes"][j] if src == "rev" else F[s][j])

    out = {}
    for tid, nodes in enumerate(tracks):
        bx = [box_of(n) for n in nodes]
        cls = collections.Counter(b["cls"] + ("/" + b["sign"] if b.get("sign") else "") for (n, b) in zip(nodes, bx) if n[1] != "del")
        kart = None
        nr = [n for n in nodes if n[1] in ("rev", "del")]
        if nr:
            kept = [box_of(n) for n in nr if n[1] == "rev"]
            if not kept:
                kart = "X"
            else:
                c = collections.Counter((b["cls"], b.get("sign")) for b in kept).most_common(1)[0][0]
                kart = c[1] if c[0] == "traffic_sign" and c[1] else {v: k for k, v in LETTER.items()}.get(c[0], "=")
        big = max(range(len(nodes)), key=lambda k: (bx[k]["box"][3] - bx[k]["box"][1]) * (bx[k]["box"][2] - bx[k]["box"][0]))
        out[str(tid)] = dict(nodes=[[stamps[i], src, j] for i, src, j in nodes], n=len(nodes),
                             n_unrev=sum(1 for n in nodes if n[1] == "prop"), cls=dict(cls), kartik=kart, big=big,
                             flag=any(b.get("flag") for b in bx), maxh=max(b["box"][3] - b["box"][1] for b in bx))
    json.dump(out, open(os.path.join(a.out, "tracks.json"), "w"))
    todo = [t for t, v in out.items() if v["kartik"] is None and v["n_unrev"] > 0]
    print(a.seq, "tracks", len(out), "with Kartik's decision", sum(v["kartik"] is not None for v in out.values()),
          "to check", len(todo), "single-frame", sum(out[t]["n"] == 1 for t in todo))
    # sheets: 8 tracks per sheet (2 columns x 4 rows), sorted by class then size
    todo.sort(key=lambda t: (sorted(out[t]["cls"])[0] if out[t]["cls"] else "", -out[t]["maxh"]))
    cache = {}

    def img(s):
        if s not in cache:
            if len(cache) > 30:
                cache.pop(next(iter(cache)))
            cache[s] = cv2.imread(os.path.join(P["frames_dir"], s + ".jpg"))
        return cache[s]

    def ctx(s, b, size=150):
        im = img(s).copy(); H, W = im.shape[:2]; x0, y0, x1, y1 = map(int, b["box"])
        cv2.rectangle(im, (x0 - 1, y0 - 1), (x1 + 1, y1 + 1), (255, 0, 255), 1)
        m = int(max(30, 1.6 * max(x1 - x0, y1 - y0)))
        c = im[max(0, y0 - m):min(H, y1 + m), max(0, x0 - m):min(W, x1 + m)]
        return cv2.resize(c, (size, size))

    tiles = []
    for t in todo:
        v = out[t]; nodes = v["nodes"]; ks = sorted({0, v["big"], len(nodes) - 1})
        s_big, src, j = nodes[v["big"]]; b_big = F[s_big][j] if src != "rev" else rev[s_big]["boxes"][j]
        full = img(s_big).copy(); x0, y0, x1, y1 = map(int, b_big["box"])
        cv2.rectangle(full, (x0 - 3, y0 - 3), (x1 + 3, y1 + 3), (255, 0, 255), 3)
        full = cv2.resize(full, (240, 150))
        crops = []
        for k in ks:
            s, src, j = nodes[k]; crops.append(ctx(s, F[s][j] if src != "rev" else rev[s]["boxes"][j]))
        while len(crops) < 3:
            crops.append(np.zeros((150, 150, 3), np.uint8))
        row = np.hstack([full] + crops)
        bar = np.zeros((16, row.shape[1], 3), np.uint8)
        cl = " ".join("%s:%d" % kv for kv in sorted(v["cls"].items(), key=lambda kv: -kv[1])[:3])
        cv2.putText(bar, "T%s  n=%d  h=%dpx  %s%s" % (t, v["n"], v["maxh"], cl, "  FLAG" if v["flag"] else ""), (3, 12), 0, 0.4,
                    (0, 255, 255), 1)
        tiles.append(np.vstack([bar, row]))
    per = 8
    for k in range(0, len(tiles), per):
        part = tiles[k:k + per]
        while len(part) % 2:
            part.append(np.zeros_like(part[0]))
        rows = [np.hstack([part[r], np.full((part[r].shape[0], 6, 3), 60, np.uint8), part[r + 1]]) for r in range(0, len(part), 2)]
        cv2.imwrite(os.path.join(a.out, "sheet_%03d.jpg" % (k // per)), np.vstack(rows))
    json.dump(todo, open(os.path.join(a.out, "todo.json"), "w"))
    print("sheets", (len(tiles) + per - 1) // per)


def apply(a):
    P, rev = load(a.root, a.seq); F = P["frames"]
    T = json.load(open(os.path.join(a.out, "tracks.json")))
    dp = os.path.join(a.out, "decisions.json"); D = json.load(open(dp)) if os.path.exists(dp) else {}
    n = collections.Counter(); drop = collections.defaultdict(set)
    for t, v in T.items():
        code = D.get(t, v["kartik"])
        if code is None or code == "=":
            continue
        for s, src, j in v["nodes"]:
            if src != "prop":
                continue
            b = F[s][j]
            if code == "X":
                drop[s].add(j); n["deleted"] += 1; continue
            if code == "B":  # back of a light carrying a 267 plate: no light box, the plate gets a 267 box
                x0, y0, x1, y1 = b["box"]; w = x1 - x0; cy = y0 + a.plate_cy * (y1 - y0); r = a.plate_d * w / 2
                b["box"] = [round(v, 1) for v in (x0 + w / 2 - r, cy - r, x0 + w / 2 + r, cy + r)]
                code = "267"
            if code in LETTER:
                b["cls"] = LETTER[code]; b.pop("sign", None)
            else:
                b["cls"] = "traffic_sign"; b["sign"] = code
            b["maybe"] = False; b.pop("flag", None); b["decided"] = "claude-ctx" if t in D else "kartik-track"
            n[b["cls"]] += 1
    for s, js in drop.items():
        F[s] = [b for j, b in enumerate(F[s]) if j not in js]
    P["claude"]["flagged_frames"] = sum(any(b.get("flag") for b in bs) for bs in F.values())
    P["claude"]["track_review"] = dict(time="2026-12-22", **n)
    pp = os.path.join(a.root, "proposals", a.seq + ".json")
    json.dump(P, open(pp + ".tmp", "w")); os.replace(pp + ".tmp", pp)
    print(a.seq, dict(n), "flagged frames now", P["claude"]["flagged_frames"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["build", "apply"])
    ap.add_argument("--seq", required=True)
    ap.add_argument("--root", default=os.path.expanduser("~/thesis-local/review"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--max_gap", type=int, default=2)
    ap.add_argument("--min_ncc", type=float, default=0.5, help="appearance check between linked boxes")
    ap.add_argument("--plate_cy", type=float, default=0.6, help="code B: plate centre, share of the housing height")
    ap.add_argument("--plate_d", type=float, default=0.7, help="code B: plate diameter, share of the housing width")
    ap.add_argument("--only", default=None, help="frames.csv (stamp_ns column) or JSON list: only these frames are used (e.g. the frames a detector ran on)")
    a = ap.parse_args()
    build(a) if a.cmd == "build" else apply(a)
