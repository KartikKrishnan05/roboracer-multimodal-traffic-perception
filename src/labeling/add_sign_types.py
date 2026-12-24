#!/usr/bin/env python3
"""Fill the StVO sign type into proposal boxes that came from a measured object.

A measured sign box carries the object id (e.g. "9"); the plate is found again in parts_<seq>.csv
(nearest projected plate of that object in the frame) and its `stvo` code is read from
city_objects.yaml (street-name plates -> 437, blank plates -> unknown). Other boxes keep no type and
the reviewer picks it in the tool.

  python add_sign_types.py --gt city_objects.yaml --labels labels/own_v1 review/proposals/drive*.json ...
"""
import argparse, csv, glob, json, os
import numpy as np
import yaml


def plate_codes(gt):
    """object id -> [code of plate0, plate1, ...]"""
    d = yaml.safe_load(open(gt)); out = {}
    for o in d.get("objects", []):
        codes = []
        for p in o.get("plates", []) or []:
            codes.append(str(p["stvo"]) if "stvo" in p else "437" if p.get("type") == "street_name" else None)
        out[str(o["id"])] = codes
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gt", required=True)
    ap.add_argument("--labels", required=True, help="project_gt_labels root (one dir per seq)")
    ap.add_argument("proposals", nargs="+")
    a = ap.parse_args()
    codes = plate_codes(a.gt)
    for pf in a.proposals:
        P = json.load(open(pf)); seq = P["seq"]
        parts = {}
        for f in glob.glob(os.path.join(a.labels, seq, "parts_*.csv")):
            for r in csv.DictReader(open(f)):
                if r["cls"] == "traffic_sign" and r["part"].startswith("plate"):
                    b = [float(r[k]) for k in ("x0", "y0", "x1", "y1")]
                    parts.setdefault((r["stamp_ns"], r["object"]), []).append((int(r["part"][5:].split("_")[0]), b))
        n = typed = 0
        for stamp, boxes in P["frames"].items():
            for b in boxes:
                if b["cls"] != "traffic_sign" or not b.get("obj"):
                    continue
                n += 1
                cand = parts.get((stamp, b["obj"]), [])
                if not cand:
                    continue
                cx, cy = (b["box"][0] + b["box"][2]) / 2, (b["box"][1] + b["box"][3]) / 2
                i = min(cand, key=lambda c: np.hypot((c[1][0] + c[1][2]) / 2 - cx, (c[1][1] + c[1][3]) / 2 - cy))[0]
                cl = codes.get(b["obj"], [])
                if i < len(cl) and cl[i]:
                    b["sign"] = cl[i]; typed += 1
        json.dump(P, open(pf + ".tmp", "w")); os.replace(pf + ".tmp", pf)
        print("%s: %d/%d measured sign boxes typed" % (seq, typed, n))


if __name__ == "__main__":
    main()
