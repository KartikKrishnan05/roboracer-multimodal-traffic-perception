#!/usr/bin/env python3
"""Pre-decide every proposal box of a sequence, so the human reviewer mostly presses Enter.

Phase "sheets":
  1. link boxes of the same class across frames into tracks (one track = one object)
  2. decide automatically where it is safe:
       measured  - track contains a box snapped to a measured object -> that class (+ StVO type from the map)
       map-only  - only projected map hints, no detector box -> ignore (greyed, not flagged)
       tiny      - largest box < --tiny px -> ignore (type unreadable; greyed, not flagged)
       carried   - decided on an earlier (cross-sequence) sheet
  3. all other tracks go onto crop sheets (one crop per track = its largest box), grouped by class and,
     for signs, by the crop classifier's predicted type. Claude looks at every sheet and records a code
     per crop with decide.py.
Phase "apply": codes -> final boxes, written into the proposal file the review tool shows:
  StVO code   traffic_sign with that type      L / C / P / Y   traffic_light / car / person / cyclist
  X           not an object: box deleted       B               back of a sign: ignore (greyed)
  U           unsure: ignore (greyed) + the frame is FLAGGED for a close look
Boxes keep "flag": true when unsure; the proposal file gets "claude": {"ready", "flagged_frames", ...}.

  python predecide.py sheets --seq drive2 --root ~/thesis-local/review --cls_model signcls_v1.pt
  python predecide.py apply  --seq drive2 --root ~/thesis-local/review
"""
import argparse, collections, json, os, time
import numpy as np
import cv2

GROUP = {"traffic_sign": "sign", "traffic_light": "light", "car": "car", "person": "person", "cyclist": "cyclist",
         "ignore": "ignore"}
LETTER = {"L": "traffic_light", "C": "car", "P": "person", "Y": "cyclist"}
DEFAULT = {"light": "L", "car": "C", "person": "P", "cyclist": "Y"}
CAT = os.path.expanduser("~/Desktop/thesis/bachelorthesis/data/city_map_2026-12-16/model_world/sign_images")


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    i = ix * iy; u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0


def px(b):
    return max(b[2] - b[0], b[3] - b[1])


def close(a, b, k):
    if iou(a, b) > 0.2:
        return True
    sa, sb = px(a), px(b)
    if not 0.5 < sa / max(sb, 1e-6) < 2.0:
        return False
    d = ((a[0] + a[2] - b[0] - b[2]) ** 2 + (a[1] + a[3] - b[1] - b[3]) ** 2) ** 0.5 / 2
    return d < k * max(sa, sb)


def build_tracks(P, k=1.2, gap=3, segment=None):
    """-> {tid: [(stamp, box_index)]}, every box of every frame in exactly one track.
    segment: stamp -> clip id; tracks never cross a clip boundary (capture series)."""
    stamps = sorted(P["frames"], key=lambda s: (len(s), s))
    tracks, last, nid, seg = {}, {}, 0, None
    for i, st in enumerate(stamps):
        if segment is not None and segment.get(st) != seg:
            seg = segment.get(st); last = {}
        boxes = P["frames"][st]
        for g in set(GROUP.get(b["cls"], b["cls"]) for b in boxes):
            idx = [j for j, b in enumerate(boxes) if GROUP.get(b["cls"], b["cls"]) == g]
            live = [t for t, (li, lb, lg) in last.items() if lg == g and i - li <= gap]
            pairs = sorted(((iou(boxes[j]["box"], last[t][1]), j, t) for j in idx for t in live
                            if close(boxes[j]["box"], last[t][1], k * (i - last[t][0]))), reverse=True)
            ub, ut = set(), set()
            for _, j, t in pairs:
                if j in ub or t in ut:
                    continue
                ub.add(j); ut.add(t); tracks[t].append((st, j)); last[t] = (i, boxes[j]["box"], g)
            for j in idx:
                if j not in ub:
                    nid += 1; t = "%s:%d" % (P["seq"], nid); tracks[t] = [(st, j)]; last[t] = (i, boxes[j]["box"], g)
    return tracks


def crop(im, b, p=0.35):
    x0, y0, x1, y1 = b; w, h = x1 - x0, y1 - y0
    return im[int(max(0, y0 - p * h)):int(y1 + p * h), int(max(0, x0 - p * w)):int(x1 + p * w)]


def carried_decisions(root):
    """decisions from the first, cross-sequence sign sheets -> {(seq, stamp, rounded box): code}"""
    sd = os.path.join(root, "sheets"); out = {}
    if not os.path.exists(os.path.join(sd, "decisions.json")):
        return out
    dec = json.load(open(os.path.join(sd, "decisions.json"))); index = json.load(open(os.path.join(sd, "index.json")))
    summ = {}
    for f in os.listdir(os.path.join(root, "tracks")):
        if f.startswith("tracks_"):
            summ.update(json.load(open(os.path.join(root, "tracks", f))))
    for sh, ov in dec.items():
        ent = index[sh]
        for i, tid in enumerate(ent["tracks"]):
            code = ov.get(str(i), ov.get("*", ent["pred"]))
            code = "U" if code == "O" else code
            st, b = summ[tid]["rep"]
            out[(tid.split(":")[0], st, tuple(round(v) for v in b))] = code
    return out


def sheets(a):
    P = json.load(open(os.path.join(a.root, "backup_proposals", a.seq + ".json")))
    fi = os.path.join(a.root, "frames", a.seq + "_index.json")
    segment = {r["stamp"]: r["clip"] for r in json.load(open(fi))} if os.path.exists(fi) else None
    tracks = build_tracks(P, segment=segment)
    carried = carried_decisions(a.root)
    auto, todo = {}, collections.defaultdict(list)
    for tid, mem in tracks.items():
        bs = [P["frames"][st][j] for st, j in mem]
        meas = [b for b in bs if "measured" in b.get("srcs", [])]
        rep_st, rep_j = max(mem, key=lambda m: (not P["frames"][m[0]][m[1]]["maybe"], px(P["frames"][m[0]][m[1]]["box"])))
        rep = P["frames"][rep_st][rep_j]
        key = (a.seq, rep_st, tuple(round(v) for v in rep["box"]))
        if key in carried:
            auto[tid] = {"code": carried[key], "how": "claude-early"}; continue
        if meas:
            c = collections.Counter(b["cls"] for b in meas).most_common(1)[0][0]
            if c == "traffic_sign":
                types = collections.Counter(b.get("sign") for b in meas if b.get("sign"))
                if types:
                    auto[tid] = {"code": types.most_common(1)[0][0], "how": "measured"}; continue
                if c == "traffic_sign" and P["seq"] != "photos_1124":
                    pass  # measured sign without a type -> sheet
            elif c == "ignore":
                auto[tid] = {"code": "B", "how": "measured"}; continue
            else:
                auto[tid] = {"code": {v: k for k, v in LETTER.items()}[c], "how": "measured"}; continue
        if all(b.get("srcs") == ["map"] for b in bs):
            auto[tid] = {"code": "B", "how": "map-only"}; continue
        if max(px(b["box"]) for b in bs) < a.tiny:
            auto[tid] = {"code": "B", "how": "tiny"}; continue
        g = GROUP.get(rep["cls"], rep["cls"])
        todo[g].append((tid, rep_st, rep["box"], max(b["score"] for b in bs)))
    # sign tracks: predicted type from the crop classifier (weighted over the track's boxes)
    pred = {}
    if todo.get("sign"):
        from ultralytics import YOLO
        m = YOLO(a.cls_model); names = m.names; ims = {}
        for tid, *_ in todo["sign"]:
            crops, w = [], []
            for st, j in tracks[tid]:
                b = P["frames"][st][j]["box"]
                if px(b) < 8:
                    continue
                if st not in ims:
                    ims[st] = cv2.imread(os.path.join(P["frames_dir"], st + ".jpg"))
                c = crop(ims[st], b, 0.15)
                if c.size:
                    crops.append(c); w.append(min(px(b), 40))
            if not crops:
                pred[tid] = ("other", 0.0); continue
            v = sum(r.probs.data.cpu().numpy() * wi for r, wi in zip(m.predict(crops, imgsz=96, verbose=False), w))
            v = v / v.sum(); pred[tid] = (names[int(v.argmax())], float(v.max()))
            if len(ims) > 300:
                ims.clear()
    od = os.path.join(a.root, "sheets", a.seq); os.makedirs(od, exist_ok=True)
    index, n, TS, COLS = {}, 0, 110, 10
    groups = []
    for g in ("sign", "light", "car", "person", "cyclist"):
        items = todo.get(g, [])
        if g == "sign":  # one list sorted by predicted type, each crop labelled with its prediction
            groups.append((g, "pred", sorted(((pred[it[0]][1],) + it for it in items), key=lambda x: (pred[x[1]][0], x[0]))))
        elif items:
            groups.append((g, DEFAULT[g], sorted((it[3],) + it for it in items)))
    cache = {}
    for g, p_, L in groups:
        for s in range(0, len(L), a.per_sheet):
            chunk = L[s:s + a.per_sheet]; rows = (len(chunk) + COLS - 1) // COLS
            sheet = np.full((60 + rows * (TS + 16), COLS * TS, 3), 30, np.uint8)
            ref = os.path.join(CAT, "stvo_%s.png" % p_)
            if False and os.path.exists(ref):
                r = cv2.imread(ref, cv2.IMREAD_UNCHANGED)
                if r.ndim == 3 and r.shape[2] == 4:
                    al = r[:, :, 3:] / 255.0; r = (r[:, :, :3] * al + 255 * (1 - al)).astype(np.uint8)
                sheet[4:56, 4:56] = cv2.resize(r, (52, 52))
            cv2.putText(sheet, "%s %s: %s  (%d tracks, sheet %d)" % (a.seq, g, p_, len(chunk), n), (70, 38), 0, 0.75,
                        (255, 255, 255), 2)
            ids = []
            for i, (conf, tid, st, b, sc) in enumerate(chunk):
                if st not in cache:
                    if len(cache) > 200:
                        cache.clear()
                    cache[st] = cv2.imread(os.path.join(P["frames_dir"], st + ".jpg"))
                cr = crop(cache[st], b)
                f = TS / max(cr.shape[:2]); cr = cv2.resize(cr, (max(1, int(cr.shape[1] * f)), max(1, int(cr.shape[0] * f))),
                                                            interpolation=cv2.INTER_CUBIC)
                y = 60 + (i // COLS) * (TS + 16); x = (i % COLS) * TS
                sheet[y:y + cr.shape[0], x:x + cr.shape[1]] = cr
                lab = "%d %s" % (i, pred[tid][0]) if g == "sign" else "%d %.2f" % (i, conf)
                cv2.putText(sheet, lab, (x + 2, y + TS + 12), 0, 0.42, (0, 255, 255) if conf > 0.8 else (0, 160, 255), 1)
                ids.append(tid)
            cv2.imwrite(os.path.join(od, "sheet_%03d_%s_%s.jpg" % (n, g, p_)), sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])
            index[str(n)] = {"group": g, "default": DEFAULT.get(g), "tracks": ids,
                             **({"preds": [pred[t][0] for t in ids]} if g == "sign" else {})}; n += 1
    state = {"seq": a.seq, "tracks": {t: m for t, m in tracks.items()}, "auto": auto, "index": index}
    json.dump(state, open(os.path.join(od, "state.json"), "w"))
    how = collections.Counter(v["how"] for v in auto.values())
    print("%s: %d tracks; auto %s; %d tracks on %d sheets -> %s" % (a.seq, len(tracks), dict(how),
                                                                   sum(len(v["tracks"]) for v in index.values()), n, od))


def apply(a):
    od = os.path.join(a.root, "sheets", a.seq)
    state = json.load(open(os.path.join(od, "state.json")))
    dec = json.load(open(os.path.join(od, "decisions.json"))) if os.path.exists(os.path.join(od, "decisions.json")) else {}
    missing = [s for s in state["index"] if s not in dec]
    if missing and not a.force:
        raise SystemExit("sheets without decisions: %s" % missing)
    P = json.load(open(os.path.join(a.root, "backup_proposals", a.seq + ".json")))
    code = {t: (v["code"], v["how"]) for t, v in state["auto"].items()}
    for s, ent in state["index"].items():
        ov = dec.get(s, {})
        for i, t in enumerate(ent["tracks"]):
            dflt = ent["preds"][i] if "preds" in ent else ent["default"]
            code[t] = (ov.get(str(i), ov.get("*", dflt)), "claude")
    out = {st: [] for st in P["frames"]}
    for t, mem in state["tracks"].items():
        c, how = code.get(t, ("U", "none"))
        for st, j in mem:
            b = dict(P["frames"][st][j]); b["maybe"] = False; b["decided"] = how
            b.pop("flag", None)
            if c == "X":
                continue
            if c in ("B", "U"):
                b["cls"] = "ignore"; b.pop("sign", None)
                if c == "U":
                    b["flag"] = True
            elif c in LETTER:
                b["cls"] = LETTER[c]; b.pop("sign", None)
            else:
                b["cls"] = "traffic_sign"; b["sign"] = c
            out[st].append(b)
    # duplicates (two tracks on one object, e.g. one detector called it a light, the other a sign)
    flagged = 0
    for st, bs in out.items():
        bs.sort(key=lambda b: (b["cls"] == "ignore", -("measured" in b.get("srcs", [])), -b.get("score", 0)))
        keep = []
        for b in bs:
            if any(iou(b["box"], k["box"]) > 0.6 and (k["cls"] == b["cls"] or b["cls"] == "ignore") for k in keep):
                continue
            keep.append(b)
        out[st] = keep; flagged += any(b.get("flag") for b in keep)
    P["frames"] = out
    P["claude"] = {"ready": True, "flagged_frames": flagged, "frames": len(out), "time": time.strftime("%Y-%m-%d %H:%M"),
                   "decided": dict(collections.Counter(h for _, h in code.values()))}
    pf = os.path.join(a.root, "proposals", a.seq + ".json")
    json.dump(P, open(pf + ".tmp", "w")); os.replace(pf + ".tmp", pf)
    print("%s ready: %d frames, %d flagged -> %s" % (a.seq, len(out), flagged, pf))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["sheets", "apply"])
    ap.add_argument("--seq", required=True)
    ap.add_argument("--root", default=os.path.expanduser("~/thesis-local/review"))
    ap.add_argument("--cls_model", default=os.path.expanduser("~/thesis-local/review/signcls/weights/signcls_v1.pt"))
    ap.add_argument("--tiny", type=float, default=12.0)
    ap.add_argument("--per_sheet", type=int, default=70)
    ap.add_argument("--force", action="store_true", help="apply although some sheets are undecided (they become U)")
    a = ap.parse_args()
    sheets(a) if a.phase == "sheets" else apply(a)


if __name__ == "__main__":
    main()
