#!/usr/bin/env python3
"""Local web tool to check / correct box proposals frame by frame (stdlib only).

  python review_server.py --root ~/thesis-local/review            # then open http://127.0.0.1:8765

Reads   <root>/proposals/<seq>.json   (prelabel.py)
Writes  <root>/reviewed/<seq>.json    {stamp: {"boxes": [{"cls", "box"}], "status": "ok"|"edited", "t": unix}}
Only reviewed frames are used by export_review.py.

  --claude   show only the frames Claude labelled (<root>/claude_pass/<seq>/done.json), test sets drive1 + cartrip2 first;
             start with ./check_claude.sh
"""
import argparse, json, os, sys, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
LOCK = threading.Lock()
PROPS, REVIEWED = {}, {}
SIGNS = []
# sign types in the city without an image in the catalogue (codes from the StVO sign catalogue)
EXTRA_SIGNS = [{"code": "206", "meaning": "stop (ex_stop)", "img": None},
               {"code": "136", "meaning": "warning: children (ex_30_people, to confirm)", "img": None},
               {"code": "437", "meaning": "street name plate", "img": None},
               {"code": "214", "meaning": "mandatory direction: straight or right (in the city, confirmed by Kartik 2026-12-22)", "img": None},
               {"code": "other", "meaning": "other / unreadable type", "img": None}]


MTIME = {}


def load(root):
    """(Re)load proposal files that are new or changed (prelabel may still be running)."""
    pd = os.path.join(root, "proposals"); rd = os.path.join(root, "reviewed"); os.makedirs(rd, exist_ok=True)
    for f in sorted(os.listdir(pd)):
        fp = os.path.join(pd, f)
        if f.endswith(".json") and MTIME.get(f) != os.path.getmtime(fp):
            MTIME[f] = os.path.getmtime(fp)
            p = json.load(open(fp))
            PROPS[p["seq"]] = p
            rp = os.path.join(rd, p["seq"] + ".json")
            if p["seq"] not in REVIEWED:
                REVIEWED[p["seq"]] = json.load(open(rp)) if os.path.exists(rp) else {}


def save(root, seq):
    rp = os.path.join(root, "reviewed", seq + ".json")
    json.dump(REVIEWED[seq], open(rp + ".tmp", "w"), indent=0); os.replace(rp + ".tmp", rp)


ONLY = {}  # --claude: seq -> set of stamps to show


def stamps_of(seq):
    fr = PROPS[seq]["frames"]
    return [s for s in fr if s in ONLY[seq]] if ONLY else list(fr)


def seq_list():
    if ONLY:
        return [s for s in dict.fromkeys(["drive1", "cartrip2"] + ORDER) if s in PROPS and s in ONLY]  # test sets first
    return sorted(PROPS, key=lambda s: ORDER.index(s) if s in ORDER else 99)


ORDER = ["signs_1215", "cars_1216", "drive2", "drive3", "drive4", "cartrip1", "cartrip2", "cartrip3", "cartrip4", "drive1"]


class H(BaseHTTPRequestHandler):
    root = None

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-store" if ctype != "image/jpeg" else "max-age=3600")
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path in ("/", "/index.html"):
            return self.send(200, open(os.path.join(HERE, "review.html"), "rb").read(), "text/html; charset=utf-8")
        if u.path == "/api/seqs":
            with LOCK:
                load(self.root)
            seqs = seq_list()
            vis = {s: set(stamps_of(s)) for s in seqs}
            fl = {s: [st for st, bs in PROPS[s]["frames"].items() if st in vis[s] and any(b.get("flag") for b in bs)] for s in seqs}
            return self.send(200, [{"seq": s, "n": len(vis[s]), "reviewed": len(vis[s] & set(REVIEWED[s])),
                                    "test": s in ("drive1", "cartrip2"), "mode": "claude" if ONLY else "all", "ready": PROPS[s].get("claude", {}).get("ready", False),
                                    "flagged": len(fl[s]) if ONLY else PROPS[s].get("claude", {}).get("flagged_frames", 0),
                                    "flagged_stamps": fl[s]}
                                   for s in seqs])
        if u.path == "/api/seq":
            p = PROPS[q["seq"]]; st = stamps_of(q["seq"])
            return self.send(200, {"stamps": sorted(st, key=lambda s: (len(s), s)), "size": p["size"],
                                   "classes": p["classes"], "reviewed": [s for s in REVIEWED[q["seq"]] if s in set(st)],
                                   "mode": "claude" if ONLY else "all"})
        if u.path == "/api/frame":
            s = q["seq"]
            return self.send(200, {"proposals": PROPS[s]["frames"].get(q["stamp"], []),
                                   "review": REVIEWED[s].get(q["stamp"])})
        if u.path == "/api/signs":
            return self.send(200, SIGNS)
        if u.path.startswith("/signimg/"):
            f = os.path.join(H.signs_dir, os.path.basename(u.path))
            return self.send(200, open(f, "rb").read(), "image/png")
        if u.path == "/img":
            f = os.path.join(PROPS[q["seq"]]["frames_dir"], q["stamp"] + ".jpg")
            return self.send(200, open(f, "rb").read(), "image/jpeg")
        self.send(404, {"error": "not found"})

    def do_POST(self):
        u = urlparse(self.path)
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if u.path == "/api/save":
            with LOCK:
                REVIEWED[d["seq"]][d["stamp"]] = {"boxes": d["boxes"], "status": d.get("status", "ok"), "t": int(time.time())}
                save(self.root, d["seq"])
            return self.send(200, {"ok": True, "reviewed": len(REVIEWED[d["seq"]])})
        if u.path == "/api/unsave":
            with LOCK:
                REVIEWED[d["seq"]].pop(d["stamp"], None); save(self.root, d["seq"])
            return self.send(200, {"ok": True})
        self.send(404, {"error": "not found"})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.expanduser("~/thesis-local/review"))
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--signs", default=os.path.expanduser(
        "~/Desktop/thesis/bachelorthesis/data/city_map_2026-12-16/model_world/sign_images/catalogue.yaml"),
        help="StVO catalogue (code -> meaning, image) for the sign-type picker")
    ap.add_argument("--claude", action="store_true", help="show only the frames Claude labelled (claude_pass/<seq>/done.json)")
    a = ap.parse_args()
    load(a.root)
    if a.claude:
        for seq in PROPS:
            f = os.path.join(a.root, "claude_pass", seq, "done.json")
            if os.path.exists(f):
                ONLY[seq] = set(json.load(open(f)))
    H.root = a.root; H.signs_dir = os.path.dirname(a.signs)
    import yaml
    for code, v in yaml.safe_load(open(a.signs)).items():
        SIGNS.append({"code": str(code), "meaning": v["meaning"], "img": v["file"]})
    SIGNS.extend(EXTRA_SIGNS)
    print("review tool%s: http://127.0.0.1:%d  (%s)" % (" (Claude's frames only)" if ONLY else "", a.port, ", ".join(
        "%s %d/%d" % (s, len(set(stamps_of(s)) & set(REVIEWED[s])), len(stamps_of(s))) for s in seq_list())))
    sys.stdout.flush(); ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()


if __name__ == "__main__":
    main()
