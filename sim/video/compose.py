"""Operator-screen video of one closed-loop run (task M9; second layout, 6 Dec).

Run from sim/:

    python video/compose.py --run n16_s0001_present_midday_w0_v10000_info_walk
    python video/compose.py --run <run> --start 30 --end 65 --out ue/renders/video/test_clip_<run>.mp4
    python video/compose.py --run <run> --speed 2.0 --workers 4

Reads only what the driver (campaigns/closed_loop.py) wrote and renders nothing new:
    sim/ue/renders/closed_loop/<run>/          wide/, zoom/, frames.jsonl, reference.png, run.json, crowd.json
    sim/data/closed_loop/<run>.json            the same log as run.json; used when the folder has no run.json
plus the Python world (sim/world/world.py) for the map and the face law (sim/model/sensors.py) for the face cone.
Writes 1920x1080, 30 fps, H.264 yuv420p to sim/ue/renders/video/<run>.mp4 (or --out).

What the screen shows
    top          the four steps of the loop, the current one filled: search, fly to the front, zoom look, update
    left         the map: the drone, its path, what the wide camera sees, the tracks (the drone's belief), the face
                 cone of the person it is flying to, and, marked as truth, where everybody really is
    middle       the belief as bars, and the map key
    right, top   the wide frame with the detector's boxes and a magnified cut-out of the person being approached
    right, below the latest zoom look beside the reference photo, its score on the score axis (strangers, a match
                 from this viewpoint, this look) and what it did to the probability
    bottom       one sentence on what is happening, and a bar over the whole search with a tick for every look

Options
    --speed S         search seconds per video second. Default: chosen so the whole run comes to about
                      --target seconds of video (150) with the title card, closing card and the look holds.
    --start T0 --end T1   only this stretch of search time (no title or closing card unless it reaches the
                      start or the end of the run). Speed stays the one the full run would use.
    --hold H          video seconds each look stays on screen with the search paused (2.4): the first 40 % show
                      the look and its score, the rest what the score did to the belief
    --workers N       processes drawing frames (default 1; ffmpeg is one more)

Every number on screen comes from the log or frames.jsonl. Two things on the map are not what the drone knows and
are labelled so: where each person really is (frames.jsonl, "people") and the face cone, which is the face law of
model/sensors.py with today's params.py evaluated round the person's true position and heading at the flight level
of the look, without trees or buildings. The belief over path cells is not logged (only its total), so the map does
not shade paths. A frames folder made by an earlier run of the same name does not match the log in sim/data: the
folder's own run.json is used, and a note is printed when the two differ.
"""
import argparse
import bisect
import json
import math
import multiprocessing as mp
import pathlib
import shutil
import subprocess
import sys
import time

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SIM = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SIM / "world"))
sys.path.insert(0, str(SIM / "exchange"))
sys.path.insert(0, str(SIM / "model"))

W_, H_, FPS = 1920, 1080, 30
FFMPEG = "/opt/homebrew/bin/ffmpeg" if pathlib.Path("/opt/homebrew/bin/ffmpeg").exists() else (shutil.which("ffmpeg") or "ffmpeg")
FP_RANGE = 200.0                   # the footprint is drawn out to this ground distance [m]
WIDE_PX = (2028, 1520, 70.49)      # as campaigns/common.py WIDE: width, height [px], horizontal field of view [deg]
T_TITLE, T_ENDHOLD, T_CLOSE = 5.0, 3.0, 5.0      # video seconds of the title card, the last screen, the closing card
LOOK_SHARE = 0.4                   # share of a look hold that shows the look before the belief moves

INK = (30, 30, 30)
GREY = (110, 110, 110)
LIGHT = (225, 225, 225)
DRONE = (31, 78, 156)              # drone: blue
ACCENT = (178, 34, 24)             # missing person / declared / highest-probability track: red
WHITE = (255, 255, 255)
BOXC = (255, 214, 0)               # a detector box in the wide frame: yellow
TARGET = (255, 48, 48)             # the person the drone is flying to, in the wide frame: bright red
CONE = (232, 146, 20)              # face cone on the map: amber
TRUTH = (120, 120, 120)            # true positions on the map

# ---- layout (pixels) --------------------------------------------------------------------------------------------
MAP = dict(x0=15, y0=60, x1=321, y1=968)          # map panel
X_TOP, X_BOT, Y_LEFT, Y_RIGHT = 180.0, -830.0, 140.0, -200.0   # metres: north (up) = +x, Manhattan (left) = +y
SCALE = (MAP["y1"] - MAP["y0"]) / (X_TOP - X_BOT)
STRIP_X = 345                                      # left edge of the middle column
PHASE_Y = (10, 52)                                 # the strip of four steps
WIDE_BOX = (800, 70, 740, 555)                     # x, y, w, h of the wide frame
SIDE_X = 1560                                      # text and cut-out to the right of the wide frame
INSET = (1572, 305, 320, 320)
ZOOM_BOX = (800, 672, 300, 300)
REF_BOX = (1112, 672, 300, 300)
LOOK_X = 1432                                      # text and score axis to the right of the two faces
AXIS = (1432, 716, 468, 150)                       # the score axis
Z_AXIS = (-4.0, 12.0)
CAP_Y = 984                                        # the caption band starts here
PB = (345, 1470, 1046, 1060)                       # progress bar: x0, x1, y0, y1

PHASES = ["Search with the wide camera", "Fly to the front of a face", "Zoom look", "Update the belief"]


# ---- fonts and text ---------------------------------------------------------------------------------------------
_FONT_FILES = {
    False: ["/System/Library/Fonts/Supplemental/Georgia.ttf", "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
            "C:/Windows/Fonts/georgia.ttf", "C:/Windows/Fonts/times.ttf"],
    True: ["/System/Library/Fonts/Supplemental/Georgia Bold.ttf", "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf",
           "C:/Windows/Fonts/georgiab.ttf", "C:/Windows/Fonts/timesbd.ttf"],
}
_fonts = {}


def font(size, bold=False):
    key = (size, bold)
    if key not in _fonts:
        for p in _FONT_FILES[bold]:
            if pathlib.Path(p).exists():
                _fonts[key] = ImageFont.truetype(p, size)
                break
        else:
            import matplotlib
            name = "DejaVuSerif-Bold.ttf" if bold else "DejaVuSerif.ttf"
            _fonts[key] = ImageFont.truetype(str(pathlib.Path(matplotlib.get_data_path()) / "fonts" / "ttf" / name), size)
    return _fonts[key]


def text(d, xy, s, size=24, bold=False, fill=INK, anchor="la", halo=0):
    d.text(xy, s, font=font(size, bold), fill=fill, anchor=anchor, stroke_width=halo, stroke_fill=WHITE)


def width(s, size=24, bold=False):
    return font(size, bold).getlength(s)


def wrap(s, size, bold, maxw):
    lines, cur = [], ""
    for word in s.split():
        t = (cur + " " + word).strip()
        if width(t, size, bold) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def para(d, x, y, s, size, maxw, bold=False, fill=INK, lead=1.28):
    for ln in wrap(s, size, bold, maxw):
        text(d, (x, y), ln, size, bold, fill)
        y += int(size * lead)
    return y


class Texts:
    """Text collected while the shapes are drawn with OpenCV, and written in one pass with PIL afterwards."""

    def __init__(self):
        self.ops = []

    def put(self, xy, s, size=24, bold=False, fill=INK, anchor="la", halo=0):
        self.ops.append((xy, s, size, bold, fill, anchor, halo))

    def para(self, x, y, s, size, maxw, bold=False, fill=INK, lead=1.28):
        for ln in wrap(s, size, bold, maxw):
            self.put((x, y), ln, size, bold, fill)
            y += int(size * lead)
        return y

    def flush(self, arr):
        im = Image.fromarray(arr)
        d = ImageDraw.Draw(im)
        for xy, s, size, bold, fill, anchor, halo in self.ops:
            text(d, xy, s, size, bold, fill, anchor, halo)
        return np.asarray(im)


def pct(p):
    if p >= 0.9995:
        return "100%"
    if p >= 0.0995:
        return "%.0f%%" % (100 * p) if p >= 0.995 else "%.1f%%" % (100 * p)
    if p >= 0.001:
        return "%.2f%%" % (100 * p)
    if p > 0:
        return "%.3f%%" % (100 * p) if p >= 0.0001 else "<0.01%"
    return "0%"


def clock(s):
    s = int(round(s))
    if s >= 60 and s % 60 == 0:
        return "%d min" % (s // 60)
    return "%d s" % s if s < 60 else "%d min %02d s" % (s // 60, s % 60)


def metres(v):
    return "%g km" % (v / 1000.0) if v >= 1000 else "%g m" % v


def minus(x, fmt="%.1f"):
    """A number with a real minus sign."""
    return (fmt % x).replace("-", "\u2212")


# ---- the run ----------------------------------------------------------------------------------------------------
class Run:
    def __init__(self, name, quiet=False):
        self.name = name
        self.folder = SIM / "ue" / "renders" / "closed_loop" / name
        self.frames = [json.loads(l) for l in open(self.folder / "frames.jsonl") if l.strip()]
        # the log that belongs to these frames is the folder's own run.json; the one in sim/data is the same file
        # unless the folder is left from an earlier run of the same name (then its times do not fit the frames)
        own, data = self.folder / "run.json", SIM / "data" / "closed_loop" / (name + ".json")
        logf = own if own.exists() else data
        self.log = json.loads(logf.read_text())
        if not quiet and own.exists() and data.exists():
            other = json.loads(data.read_text())["result"]
            if abs(float(other["time"]) - float(self.log["result"]["time"])) > 1e-6:
                print("note: %s ends at %.1f s but the frames here are of a run that ends at %.1f s (%s): using that one"
                      % (data, other["time"], self.log["result"]["time"], own), flush=True)
        self.res, self.cond = self.log["result"], self.log["conditions"]
        if not quiet and abs(self.frames[-1]["t"] - float(self.res["time"])) > 1.0:
            print("warning: the log ends at %.1f s and the last frame is at %.1f s" % (self.res["time"], self.frames[-1]["t"]), flush=True)
        self.looks = sorted(self.log["looks"], key=lambda e: e["t"])
        self.plans = sorted(self.log["plans"], key=lambda e: e["t"])
        self.lt = [l["t"] for l in self.looks]
        self.ft = [f["t"] for f in self.frames]
        self.pt = [p["t"] for p in self.plans]
        self.t_end = float(self.res["time"])
        self.target = self.res.get("target")
        # tracks: first appearance of every id
        self.birth, life = {}, {}
        for f in self.frames:
            for tr in f["tracks"]:
                self.birth.setdefault(tr[0], f["t"])
                life[tr[0]] = life.get(tr[0], 0) + 1
        # the caption announces a track only if it lasts: one that is dropped within four frames is a detector blip
        self.births = sorted((t, i) for i, t in self.birth.items() if life[i] >= 4)
        self.bt = [t for t, _ in self.births]
        self.declared_track = None
        dec = self.res.get("declared")
        if dec not in (None, "absent"):
            for tr in self.frames[-1]["tracks"]:
                if tr[4] == dec:
                    self.declared_track = tr[0]
            if self.declared_track is None:
                for lk in reversed(self.looks):
                    if lk.get("person") == dec:
                        self.declared_track = lk["track"]
                        break
        # walking speeds, for the face cone (the crowd file lies beside the frames; without it 1.35 m/s)
        self.speed = {}
        cf = self.folder / "crowd.json"
        if cf.exists():
            try:
                self.speed = {int(q["id"]): float(q["speed"]) for q in json.loads(cf.read_text())["people"]}
            except (KeyError, ValueError, TypeError):
                self.speed = {}

    # which look is shown at search time ts (the latest one at or before it)
    def look_index(self, ts):
        return bisect.bisect_right(self.lt, ts + 1e-6) - 1

    def frame_index(self, ts):
        return max(0, min(len(self.frames) - 1, bisect.bisect_right(self.ft, ts + 1e-6) - 1))

    def plan_at(self, ts):
        k = bisect.bisect_right(self.pt, ts + 1e-6) - 1
        return self.plans[k] if k >= 0 else None

    def belief_at(self, ts, after=True):
        """(pi0, unseen, {track: w}). The frame recorded at the time of a look holds the belief before it and the
        next frame the belief after it; with after=False the belief before the look is returned. For the last look
        (no later frame) the update is rebuilt from the look's own weights: the other entries are scaled by
        (1 - w_after) / (1 - w_before), which is how a one-track update renormalises."""
        i = self.frame_index(ts)
        f = self.frames[i]
        k = self.look_index(ts)
        lk = self.looks[k] if k >= 0 else None
        if after and lk is not None and abs(lk["t"] - f["t"]) < 1e-6:
            if i + 1 < len(self.frames):
                g = self.frames[i + 1]
                return g["pi0"], g["unseen"], {t[0]: t[3] for t in g["tracks"]}
            fac = (1 - lk["weight_after"]) / max(1 - lk["weight_before"], 1e-9)
            w = {t[0]: t[3] * fac for t in f["tracks"]}
            w[lk["track"]] = lk["weight_after"]
            pi0 = self.res["pi0"] if abs(self.t_end - f["t"]) < 1e-6 else f["pi0"] * fac
            return pi0, f["unseen"] * fac, w
        return f["pi0"], f["unseen"], {t[0]: t[3] for t in f["tracks"]}

    def people_at(self, i, ts):
        """{person: (x, y, heading)}: the truth of frame i, moved on towards frame i + 1 for a time between them."""
        f = self.frames[i]
        out = {q[0]: (q[1], q[2], q[3]) for q in f.get("people", [])}
        if i + 1 < len(self.frames) and ts > f["t"]:
            g = self.frames[i + 1]
            a = min(1.0, (ts - f["t"]) / max(g["t"] - f["t"], 1e-6))
            for q in g.get("people", []):
                if q[0] in out:
                    x, y, h = out[q[0]]
                    out[q[0]] = (x + a * (q[1] - x), y + a * (q[2] - y), h)
        return out


def verdict(lk):
    """What a look did: nohead, noface, up, out (lowered to under 1 %), down."""
    if not lk.get("head_in_view") or lk.get("file") is None:
        return "nohead"
    if lk.get("z") is None:
        return "noface"
    if lk["weight_after"] > lk["weight_before"]:
        return "up"
    return "out" if lk["weight_after"] < 0.01 else "down"


def conditions_line(run):
    c = run.cond
    return "Light: %s;  wind: %g m/s;  visibility: %s" % (c.get("light", "?"), c.get("wind", 0), metres(c.get("visibility", 0)))


MODES = {"info": "information-gain planner", "nopredict": "information-gain planner without motion prediction",
         "nearest": "nearest-person planner", "route": "fixed lawnmower route"}


# ---- the timeline: video frame -> what to show -------------------------------------------------------------------
def build_timeline(run, speed, t0, t1, hold, cards):
    """List of segments (kind, n_frames, ts_a, ts_b, look_k). kind: title, run, hold, endhold, close."""
    seg = []
    if cards and cards[0]:
        seg.append(("title", int(round(T_TITLE * FPS)), t0, t0, -1))
    cur = t0
    for k, lk in enumerate(run.looks):
        if lk["t"] < t0 or lk["t"] > t1:
            continue
        n = int(round((lk["t"] - cur) / speed * FPS))
        if n > 0:
            seg.append(("run", n, cur, lk["t"], -1))
        seg.append(("hold", int(round(hold * FPS)), lk["t"], lk["t"], k))
        cur = lk["t"]
    n = int(round((t1 - cur) / speed * FPS))
    if n > 0:
        seg.append(("run", n, cur, t1, -1))
    if cards and cards[1]:
        seg.append(("endhold", int(round(T_ENDHOLD * FPS)), t1, t1, -1))
        seg.append(("close", int(round(T_CLOSE * FPS)), t1, t1, -1))
    return seg


# ---- map ---------------------------------------------------------------------------------------------------------
def to_px(x, y):
    """local (x, y) metres -> panel pixels; north (+x) is up, +y (towards Manhattan) is left."""
    return (MAP["x0"] + (Y_LEFT - y) * SCALE, MAP["y0"] + (X_TOP - x) * SCALE)


def ipx(x, y):
    c = to_px(x, y)
    return int(round(c[0])), int(round(c[1]))


def pts_px(xy):
    xy = np.asarray(xy, float)
    return np.column_stack([MAP["x0"] + (Y_LEFT - xy[:, 1]) * SCALE, MAP["y0"] + (X_TOP - xy[:, 0]) * SCALE])


def poly(img, xy, color, fill=True, thick=1):
    p = np.round(pts_px(xy) * 16).astype(np.int32)
    if fill:
        cv2.fillPoly(img, [p], color, cv2.LINE_AA, 4)
    else:
        cv2.polylines(img, [p], False, color, thick, cv2.LINE_AA, 4)


def dashed(img, a, b, color, thick=2, dash=10, gap=7):
    a, b = np.array(a, float), np.array(b, float)
    L = float(np.linalg.norm(b - a))
    if L < 1:
        return
    u = (b - a) / L
    s = 0.0
    while s < L:
        e = min(s + dash, L)
        cv2.line(img, tuple(np.round(a + u * s).astype(int)), tuple(np.round(a + u * e).astype(int)), color, thick, cv2.LINE_AA)
        s += dash + gap


def draw_base_map(img, world):
    x0, y0, x1, y1 = MAP["x0"], MAP["y0"], MAP["x1"], MAP["y1"]
    cv2.rectangle(img, (x0, y0), (x1, y1), (250, 250, 250), -1)
    sub = img[y0:y1 + 1, x0:x1 + 1]
    layer = img.copy()
    poly(layer, world.island, (236, 236, 230))
    poly(layer, world.island, (150, 150, 150), fill=False, thick=2)
    for b in world.buildings:
        xy = b["xy"]
        if not (b["on_island"] or b.get("bridge")) or xy[:, 0].max() < X_BOT or xy[:, 0].min() > X_TOP + 60:
            continue
        poly(layer, xy, (170, 170, 175) if b.get("bridge") else (140, 140, 140))
    for w in list(world.roads) + list(world.walkways):
        poly(layer, w, (170, 170, 170), fill=False, thick=1)
    sub[:] = layer[y0:y1 + 1, x0:x1 + 1]
    cv2.rectangle(img, (x0, y0), (x1, y1), (120, 120, 120), 1)
    # search-area limit (x = 150 m)
    a, b = to_px(150.0, Y_LEFT), to_px(150.0, Y_RIGHT)
    dashed(img, a, b, (140, 140, 140), 1, 6, 6)


def mark_truth(img, c, missing=False):
    """A person's true position: a small ring; the missing person: a red reticle."""
    if missing:
        cv2.circle(img, c, 14, WHITE, 5, cv2.LINE_AA)
        cv2.circle(img, c, 14, ACCENT, 2, cv2.LINE_AA)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            cv2.line(img, (c[0] + 10 * dx, c[1] + 10 * dy), (c[0] + 20 * dx, c[1] + 20 * dy), ACCENT, 2, cv2.LINE_AA)
    else:
        cv2.circle(img, c, 5, WHITE, -1, cv2.LINE_AA)
        cv2.circle(img, c, 5, TRUTH, 2, cv2.LINE_AA)


def footprint(frame, lam):
    """Ground footprint of the wide frame as a polygon [(x, y)], by casting the image corners (and edge midpoints)
    to the ground plane under the drone; a ray that does not come down within 200 m stops at 200 m."""
    import frames_contract as fc
    nx, ny, _ = WIDE_PX
    c = frame["pos"]
    try:
        psi, phi = fc.aim_at(c, frame["look_at"])
    except ValueError:
        return None
    out = []
    edge = [(0, 0), (0, nx / 2), (0, nx), (ny / 2, nx), (ny, nx), (ny, nx / 2), (ny, 0), (ny / 2, 0)]
    for r, col in edge:
        d = fc.pixel_ray(psi, phi, r, col, lam, nx, ny)
        if d[2] < -0.03:
            s = min(-c[2] / d[2], FP_RANGE / max(math.hypot(d[0], d[1]), 1e-6))
        else:
            s = FP_RANGE / max(math.hypot(d[0], d[1]), 1e-6)
        out.append((c[0] + d[0] * s, c[1] + d[1] * s))
    return out


def _hit(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


# ---- the renderer ------------------------------------------------------------------------------------------------
class Renderer:
    def __init__(self, run, speed, t0, t1, hold, cards):
        import frames_contract as fc
        import sensors
        import world as WM
        from params import Conditions, Params
        self.run, self.speed, self.t0, self.t1, self.hold, self.cards = run, speed, t0, t1, hold, cards
        self.lam = fc.lambda_px_from_hfov(WIDE_PX[0], WIDE_PX[2])
        self.P = Params()
        self.S = sensors
        c = run.cond
        self.condition = Conditions(light=c.get("light", "midday"), visibility=float(c.get("visibility", 10000.0)), wind=float(c.get("wind", 0.0)))
        self.decide = self.P.decide
        self.world = WM.World.search(res=4.0)
        self.launch = WM.LAUNCH
        self.north = WM.north_dir()
        self.seg = build_timeline(run, speed, t0, t1, hold, cards)
        self.starts = np.cumsum([0] + [s[1] for s in self.seg])
        self.total = int(self.starts[-1])
        self.ref = self._img(run.folder / "reference.png")
        self.cache, self.full_cache, self.cone_cache = {}, {}, {}
        self.base = self._base()
        self.fp_cache = {}
        self.path = np.array([f["pos"][:2] for f in run.frames])

    # --- images
    def _img(self, p):
        return cv2.imread(str(p), cv2.IMREAD_COLOR) if pathlib.Path(p).exists() else None

    def _fit(self, im, w, h):
        """Resize to fit a w x h box (letterboxed on white) and return an RGB array."""
        out = np.full((h, w, 3), 255, np.uint8)
        if im is None:
            return out
        s = min(w / im.shape[1], h / im.shape[0])
        r = cv2.resize(im, (max(1, int(im.shape[1] * s)), max(1, int(im.shape[0] * s))), interpolation=cv2.INTER_AREA)
        oy, ox = (h - r.shape[0]) // 2, (w - r.shape[1]) // 2
        out[oy:oy + r.shape[0], ox:ox + r.shape[1]] = r[:, :, ::-1]
        return out

    def cached(self, key, fn):
        if key not in self.cache:
            if len(self.cache) > 60:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = fn()
        return self.cache[key]

    def wide_img(self, f):
        x, y, w, h = WIDE_BOX
        return self.cached(("w", f["file"]), lambda: self._fit(self._img(self.run.folder / "wide" / f["file"]), w, h))

    def wide_full(self, f):
        """The wide frame at full size (BGR), for the cut-out; a few are kept."""
        key = f["file"]
        if key not in self.full_cache:
            if len(self.full_cache) > 8:
                self.full_cache.pop(next(iter(self.full_cache)))
            self.full_cache[key] = self._img(self.run.folder / "wide" / f["file"])
        return self.full_cache[key]

    def zoom_img(self, lk):
        x, y, w, h = ZOOM_BOX
        fn = lk.get("file")
        return self.cached(("z", fn), lambda: self._fit(self._img(self.run.folder / "zoom" / fn) if fn else None, w, h))

    def _fit_ref(self):
        x, y, w, h = REF_BOX
        return self.cached(("ref",), lambda: self._fit(self.ref, w, h))

    # --- static layer
    def key_rows(self):
        n = self.run.res.get("n")
        return (["Drone and the path it has flown", "What the wide camera sees now", "Track (bigger = more likely)",
                 "Most likely track", "Planned flight and its target", "Face cone: a look works from here", "Launch point"],
                ["Where each person really is", "The missing person" if self.run.target is not None else "Missing person: not on the island"],
                "Track numbers run past the %s people: someone who leaves view and is found again gets a new track."
                % ("%d" % n if n else "real"))

    def _base(self):
        img = np.full((H_, W_, 3), 255, np.uint8)
        draw_base_map(img, self.world)
        cv2.drawMarker(img, ipx(*self.launch), INK, cv2.MARKER_CROSS, 16, 2, cv2.LINE_AA)
        cv2.line(img, (0, CAP_Y - 3), (W_, CAP_Y - 3), (150, 150, 150), 1, cv2.LINE_AA)
        cv2.line(img, (788, 62), (788, CAP_Y - 3), (210, 210, 210), 1, cv2.LINE_AA)
        # scale bar, 100 m
        sb = MAP["y1"] - 12
        x_a = MAP["x1"] - 12 - 100 * SCALE
        cv2.line(img, (int(x_a), sb), (int(MAP["x1"] - 12), sb), INK, 2, cv2.LINE_AA)
        # north arrow, drawn on the water at the right of the map
        c = np.array([MAP["x1"] - 36.0, MAP["y0"] + 200.0])
        n = self.north
        v = np.array([-n[1], -n[0]])        # screen direction of north (right = -y, down = -x)
        a, b = c - 40 * v, c + 40 * v
        cv2.arrowedLine(img, tuple(np.round(a).astype(int)), tuple(np.round(b).astype(int)), INK, 2, cv2.LINE_AA, 0, 0.3)
        T = Texts()
        T.put((MAP["x0"], 14), "Search area", 26, True)
        T.put((MAP["x1"] - 12 - 50 * SCALE, sb - 9), "100 m", 22, anchor="ms")
        T.put((b[0], b[1] - 6), "N", 24, True, anchor="ms")
        T.put((MAP["x0"] + 6, MAP["y1"] - 11), "South tip", 22, anchor="ls")
        T.put((STRIP_X, 68), "The drone\u2019s belief:", 24, True)
        T.put((STRIP_X, 98), "who is the missing person?", 24, True)
        T.put((ZOOM_BOX[0], ZOOM_BOX[1] - 10), "Zoom look", 22, False, GREY, anchor="ls")
        T.put((REF_BOX[0], REF_BOX[1] - 10), "Reference photo", 22, False, GREY, anchor="ls")
        # wide camera: name and what the marks mean
        T.put((SIDE_X, 70), "Wide camera", 26, True)
        cv2.rectangle(img, (SIDE_X + 2, 116), (SIDE_X + 20, 138), (40, 40, 40), 4)
        cv2.rectangle(img, (SIDE_X + 2, 116), (SIDE_X + 20, 138), BOXC, 2)
        T.put((SIDE_X + 34, 127), "Found by the person detector", 22, anchor="lm")
        cv2.circle(img, (SIDE_X + 11, 161), 11, TARGET, 3, cv2.LINE_AA)
        T.put((SIDE_X + 34, 161), "Person the drone is going to", 22, anchor="lm")
        # map key
        k1, k2, note = self.key_rows()
        ky = 452
        T.put((STRIP_X, ky), "Map key", 24, True)
        y_rows = [ky + 50 + i * 31 for i in range(len(k1))]
        for yy, r in zip(y_rows, k1):
            T.put((STRIP_X + 38, yy), r, 22, anchor="lm")
        for i, cy in enumerate(y_rows):
            cx = STRIP_X + 14
            if i == 0:
                cv2.line(img, (cx - 12, cy), (cx + 12, cy), DRONE, 3, cv2.LINE_AA)
                cv2.circle(img, (cx, cy), 7, DRONE, -1, cv2.LINE_AA)
            elif i == 1:
                cv2.rectangle(img, (cx - 12, cy - 8), (cx + 12, cy + 8), (214, 226, 246), -1)
                cv2.rectangle(img, (cx - 12, cy - 8), (cx + 12, cy + 8), DRONE, 1, cv2.LINE_AA)
            elif i == 2:
                cv2.circle(img, (cx, cy), 8, (70, 70, 70), -1, cv2.LINE_AA)
            elif i == 3:
                cv2.circle(img, (cx, cy), 8, ACCENT, -1, cv2.LINE_AA)
            elif i == 4:
                dashed(img, (cx - 14, cy), (cx + 14, cy), DRONE, 2, 6, 4)
            elif i == 5:
                tri = np.array([[cx - 12, cy], [cx + 12, cy - 9], [cx + 12, cy + 9]], np.int32)
                cv2.fillPoly(img, [tri], (248, 214, 160), cv2.LINE_AA)
                cv2.polylines(img, [tri], True, CONE, 2, cv2.LINE_AA)
            else:
                cv2.drawMarker(img, (cx, cy), INK, cv2.MARKER_CROSS, 16, 2, cv2.LINE_AA)
        ty = y_rows[-1] + 42
        T.put((STRIP_X, ty), "Truth, hidden from the drone", 22, True, anchor="lm")
        for j, r in enumerate(k2):
            cy = ty + 34 + j * 31
            if j == 0:
                mark_truth(img, (STRIP_X + 14, cy))
            elif self.run.target is not None:
                cv2.circle(img, (STRIP_X + 14, cy), 9, ACCENT, 2, cv2.LINE_AA)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    cv2.line(img, (STRIP_X + 14 + 6 * dx, cy + 6 * dy), (STRIP_X + 14 + 13 * dx, cy + 13 * dy), ACCENT, 2, cv2.LINE_AA)
            T.put((STRIP_X + 38, cy), r, 22, anchor="lm")
        T.para(STRIP_X, ty + 34 + 31 + 30, note, 20, 425, fill=GREY, lead=1.3)
        # progress bar: what the ticks mean
        lx = PB[1] + 22
        cyb = (PB[2] + PB[3]) // 2
        T.put((lx, cyb), "Looks:", 20, anchor="lm")
        lx += int(width("Looks:", 20)) + 12
        for name, kind in (("more likely", "up"), ("less likely", "down"), ("no score", "noface")):
            self._tick(img, lx + 4, kind)
            T.put((lx + 14, cyb), name, 20, anchor="lm")
            lx += 14 + int(width(name, 20)) + 16
        return T.flush(img)

    def _tick(self, img, x, kind):
        y0, y1 = PB[2] - 8, PB[3] + 8
        if kind in ("noface", "nohead"):
            cv2.rectangle(img, (x - 3, y0), (x + 3, y1), WHITE, -1)
            cv2.rectangle(img, (x - 3, y0), (x + 3, y1), (90, 90, 90), 1)
        else:
            cv2.rectangle(img, (x - 3, y0), (x + 3, y1), ACCENT if kind == "up" else (70, 70, 70), -1)
            cv2.rectangle(img, (x - 4, y0 - 1), (x + 4, y1 + 1), WHITE, 1)

    # --- one frame
    def frame_for(self, vi):
        k = int(np.searchsorted(self.starts, vi, side="right") - 1)
        kind, n, a, b, lk = self.seg[k]
        u = (vi - self.starts[k]) / max(n, 1)
        if kind == "title":
            return self.card_title()
        if kind == "close":
            return self.card_close()
        ts = a + (b - a) * u
        mode = {"run": "run", "endhold": "end"}.get(kind) or ("look" if u < LOOK_SHARE else "update")
        return self.operator(ts, mode)

    # --- sentences
    def caption(self, ts, mode, plan_look):
        run, sp = self.run, self.speed
        if mode == "end":
            return self.end_sentence()
        k = run.look_index(ts)
        if k >= 0 and (mode in ("look", "update") or ts - run.looks[k]["t"] < 2.0 * sp):
            return self.look_sentence(run.looks[k], mode)
        j = bisect.bisect_right(run.bt, ts + 1e-6) - 1
        if j >= 0 and ts - run.bt[j] < 2.0 * sp:
            ids = [i for t, i in run.births if abs(t - run.bt[j]) < 1e-6]
            if len(ids) == 1:
                return "The detector reports a new person (track %d). Who they are is not known yet." % ids[0]
            return "The detector reports %d new people (tracks %s). Who they are is not known yet." % (
                len(ids), ", ".join(str(i) for i in ids))
        if run.plan_at(ts) is None:
            return "The drone takes off with a map and one photo. It does not know where anybody is."
        if plan_look is not None:
            return "Flying round to the front of track %d: the face network can only read a face from in front." % plan_look
        return "Searching: the wide camera sweeps the paths for people the drone has not seen yet."

    def look_sentence(self, lk, mode):
        tr, v = lk["track"], verdict(lk)
        wb, wa = pct(lk["weight_before"]), pct(lk["weight_after"])
        if v == "nohead":
            return "Zoom look at track %d: the zoom view missed the head. No score, so the belief stays where it was (%s)." % (tr, wb)
        rng = "from %.0f m" % lk["range_m"] if lk.get("range_m") is not None else ""
        if mode == "look":
            if v == "noface":
                return "Zoom look at track %d %s: the face network finds no face in this image." % (tr, rng)
            return "Zoom look at track %d %s: the face network scores this face %s against the photo." % (tr, rng, minus(lk["z"]))
        if v == "noface":
            return "No face found on track %d (hidden or turned away). No score, so the belief stays where it was (%s)." % (tr, wb)
        z, d = minus(lk["z"]), "%.1f" % lk["d_model"]
        if v == "up":
            return "Track %d scored %s; strangers score about 0. More likely the missing person: %s to %s." % (tr, z, wb, wa)
        if v == "out":
            return "Track %d scored %s; a match would score about %s from here. Ruled out: %s to %s." % (tr, z, d, wb, wa)
        return "Track %d scored %s; a match would score about %s from here. Less likely now: %s to %s." % (tr, z, d, wb, wa)

    def end_sentence(self):
        res, lev = self.run.res, "%d%%" % round(100 * self.decide)
        oc, dec = res["outcome"], res.get("declared")
        if oc == "undecided" or dec is None:
            return "The time limit of %s passed with nothing above %s: the search ends without an answer." % (clock(res["time"]), lev)
        if dec == "absent":
            tail = "Correct." if oc == "right" else "Wrong: the person was on the island."
            return "\u201cNot on the island\u201d passed %s, so the drone says the person is not here. %s" % (lev, tail)
        tr = self.run.declared_track
        who = "Track %d" % tr if tr is not None else "Person %s" % dec
        tail = "Correct." if oc == "right" else "Wrong: this is not the missing person."
        return "%s passed %s, so the drone names this person. %s" % (who, lev, tail)

    # --- the face cone on the map
    def cone_mask(self, x, y, heading, z_level, speed):
        """Pixels of the map panel from which a look at the person at (x, y), facing `heading`, has a separation of
        d0 or more, for a camera at height z_level. Returns (x0, y0, mask) in image pixels, or None."""
        P, S = self.P, self.S
        cx, cy = to_px(x, y)
        R = int(P.look_range * SCALE) + 2
        x0, x1 = max(MAP["x0"], int(cx) - R), min(MAP["x1"], int(cx) + R)
        y0, y1 = max(MAP["y0"], int(cy) - R), min(MAP["y1"], int(cy) + R)
        if x1 <= x0 or y1 <= y0:
            return None
        px, py = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
        mx = X_TOP - (py - MAP["y0"]) / SCALE
        my = Y_LEFT - (px - MAP["x0"]) / SCALE
        cam = np.stack([mx, my, np.full(mx.shape, float(z_level))], axis=-1)
        r, alpha, elev, g = S.look_geometry(cam, np.array([x, y], float), heading, P)
        d = S.d_prime(r, alpha, elev, speed, self.condition, P)[0]
        mask = (d >= P.d0) & (g >= P.keep_out) & (g <= P.look_range)
        return (x0, y0, mask.astype(np.uint8)) if mask.any() else None

    def draw_cone(self, img, person, people, z_level):
        if person not in people:
            return
        x, y, h = people[person]
        key = (person, round(x), round(y), round(h, 1), round(z_level))
        if key not in self.cone_cache:
            if len(self.cone_cache) > 40:
                self.cone_cache.pop(next(iter(self.cone_cache)))
            self.cone_cache[key] = self.cone_mask(x, y, h, z_level, self.run.speed.get(person, 1.35))
        c = self.cone_cache[key]
        if c is None:
            return
        x0, y0, m = c
        sub = img[y0:y0 + m.shape[0], x0:x0 + m.shape[1]]
        tint = np.empty_like(sub)
        tint[:] = CONE
        mixed = cv2.addWeighted(sub, 0.68, tint, 0.32, 0)
        sub[m > 0] = mixed[m > 0]
        cnt, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(sub, cnt, -1, CONE, 2, cv2.LINE_AA)

    # --- labels on the map that do not sit on each other
    def place_labels(self, labels, avoid):
        placed, out = list(avoid), []
        for c, r, s, col in labels:
            wd, h = width(s, 22, True), 26
            R = max(r, 12) + 5
            cands = [(c[0] + R, c[1] - h / 2), (c[0] - R - wd, c[1] - h / 2), (c[0] - wd / 2, c[1] - R - h), (c[0] - wd / 2, c[1] + R),
                     (c[0] + 0.7 * R, c[1] - R - 0.7 * h), (c[0] + 0.7 * R, c[1] + R - 0.3 * h),
                     (c[0] - 0.7 * R - wd, c[1] - R - 0.7 * h), (c[0] - 0.7 * R - wd, c[1] + R - 0.3 * h)]
            for x, y in cands:
                box = (x - 2, y - 1, x + wd + 2, y + h + 1)
                if box[0] < MAP["x0"] + 2 or box[2] > MAP["x1"] - 2 or box[1] < MAP["y0"] + 2 or box[3] > MAP["y1"] - 2:
                    continue
                if any(_hit(box, q) for q in placed):
                    continue
                placed.append(box)
                out.append(((x, y + h / 2), s, 22, True, col, "lm", 3))
                break
        return out

    # --- the score axis of the look panel
    def draw_axis(self, img, T, lk, show_marker):
        x0, y0, w, h = AXIS
        zmin, zmax = Z_AXIS
        base = y0 + 118
        top = 62.0 / 0.3989

        def px(z):
            return x0 + 10 + (z - zmin) / (zmax - zmin) * (w - 20)

        zz = np.linspace(zmin, zmax, 240)

        def curve(mu, fill, edge):
            yy = base - top * np.exp(-0.5 * (zz - mu) ** 2) / math.sqrt(2 * math.pi)
            pts = np.column_stack([px(zz), yy])
            closed = np.vstack([[px(zmin), base], pts, [px(zmax), base]])
            ov = img.copy()
            cv2.fillPoly(ov, [np.round(closed * 16).astype(np.int32)], fill, cv2.LINE_AA, 4)
            cv2.addWeighted(ov, 0.75, img, 0.25, 0, img)
            cv2.polylines(img, [np.round(pts * 16).astype(np.int32)], False, edge, 2, cv2.LINE_AA, 4)

        d = float(lk["d_model"])
        curve(min(d, zmax), (246, 208, 203), ACCENT)
        curve(0.0, (212, 212, 212), (95, 95, 95))
        cv2.line(img, (int(px(zmin)), base), (int(px(zmax)), base), INK, 1, cv2.LINE_AA)
        for t in (0, 4, 8, 12):
            cv2.line(img, (int(px(t)), base), (int(px(t)), base + 5), INK, 1, cv2.LINE_AA)
            T.put((px(t), base + 7), "%d" % t, 20, anchor="ma")
        T.put((px(zmin) - 8, base + 7), "score", 20, fill=GREY, anchor="la")
        T.put((px(0.0) + 20, y0 + 1), "strangers", 20, fill=(70, 70, 70), anchor="ra")
        lab = "a match, from here"
        half = 0.5 * width(lab, 20)
        T.put((min(max(px(min(d, zmax)), px(0.0) + 34 + half), x0 + w - half), y0 + 1), lab, 20, fill=ACCENT, anchor="ma")
        if show_marker and lk.get("z") is not None:
            z = float(lk["z"])
            xm = int(round(px(min(max(z, zmin), zmax))))
            cv2.line(img, (xm, y0 + 28), (xm, base), WHITE, 6, cv2.LINE_AA)
            cv2.line(img, (xm, y0 + 28), (xm, base), INK, 3, cv2.LINE_AA)
            tri = np.array([[xm - 9, base + 1], [xm + 9, base + 1], [xm, base - 13]], np.int32)
            cv2.fillPoly(img, [tri], INK, cv2.LINE_AA)
            s = "this look: %s" % minus(z)
            right = xm + 10 + width(s, 22, True) < x0 + w
            T.put((xm + 10 if right else xm - 10, y0 + 39), s, 22, True, INK, "lm" if right else "rm", 4)

    def look_panel(self, img, T, lk, k, mode):
        zx, zy, zw, zh = ZOOM_BOX
        v = verdict(lk) if lk is not None else None
        showing = mode in ("look", "update")
        if lk is not None:
            img[zy:zy + zh, zx:zx + zw] = self.zoom_img(lk)
        else:
            img[zy:zy + zh, zx:zx + zw] = 246
        cv2.rectangle(img, (zx, zy), (zx + zw, zy + zh), ACCENT if showing else (120, 120, 120), 3 if showing else 1)
        rx, ry, rw, rh = REF_BOX
        img[ry:ry + rh, rx:rx + rw] = self._fit_ref()
        cv2.rectangle(img, (rx, ry), (rx + rw, ry + rh), (120, 120, 120), 1)
        x, y, wmax = LOOK_X, ZOOM_BOX[1] - 32, W_ - LOOK_X - 12
        if lk is None:
            T.put((x, y), "No zoom look yet", 26, True)
            T.para(x, y + 44, "A look is one zoom frame of one person, scored by the face network against the reference photo.", 22, wmax, fill=GREY)
            return
        if v == "nohead":
            T.put((zx + zw // 2, zy + zh // 2 - 16), "No zoom image:", 24, anchor="mm")
            T.put((zx + zw // 2, zy + zh // 2 + 16), "the head is not in view", 24, anchor="mm")
        T.put((x, y), "Look %d: track %d, at %.0f s" % (k + 1, lk["track"], lk["t"]), 26, True)
        before = mode == "look"
        words = {"nohead": ("Missed the head: no score", INK), "noface": ("No face found: no score", INK),
                 "up": ("Looks like a match" if lk["weight_after"] < self.decide else "Belief passes %d%%" % round(100 * self.decide), ACCENT),
                 "out": ("Low score: ruled out", INK), "down": ("Weak score: less likely", INK)}[v]
        if before and v in ("up", "out", "down"):
            T.put((x, y + 36), "Scored against the photo", 26, True, GREY)
        else:
            T.put((x, y + 36), words[0], 26, True, words[1])
        if v != "nohead":
            self.draw_axis(img, T, lk, True)
        yy = AXIS[1] + AXIS[3] + 2
        if v == "nohead":
            T.para(x, y + 84, "The camera was aimed where the track put the person and the head was outside the zoom view.", 22, wmax, fill=GREY)
            return
        if lk.get("range_m") is not None and lk.get("face_off_deg") is not None:
            elev = math.degrees(math.asin(max(-1.0, min(1.0, (lk["pos"][2] - self.P.face_z) / max(lk["range_m"], 1e-6)))))
            yy = T.para(x, yy, "From %.0f m: %.0f\u00b0 to the side of the face and %.0f\u00b0 above it" % (lk["range_m"], lk["face_off_deg"], elev), 22, wmax)
        if v == "noface":
            T.para(x, yy, "This track: unchanged, %s" % pct(lk["weight_before"]), 22, wmax)
        elif before:
            T.para(x, yy, "This track before the look: %s" % pct(lk["weight_before"]), 22, wmax)
        else:
            T.para(x, yy, "This track: %s to %s" % (pct(lk["weight_before"]), pct(lk["weight_after"])), 22, wmax, bold=True,
                   fill=words[1])

    def phase_strip(self, img, T, phase, note):
        x = STRIP_X
        y0, y1 = PHASE_Y
        for i, name in enumerate(PHASES):
            s = "%d   %s" % (i + 1, name)
            w = int(width(s, 22, True)) + 34
            on = i == phase
            cv2.rectangle(img, (x, y0), (x + w, y1), INK if on else (242, 242, 242), -1)
            cv2.rectangle(img, (x, y0), (x + w, y1), INK if on else (190, 190, 190), 1)
            T.put((x + w // 2, (y0 + y1) // 2), s, 22, True, WHITE if on else (140, 140, 140), "mm")
            x += w
            if i < len(PHASES) - 1:
                cy = (y0 + y1) // 2
                cv2.arrowedLine(img, (x + 5, cy), (x + 23, cy), (150, 150, 150), 2, cv2.LINE_AA, 0, 0.45)
                x += 28
        T.put((W_ - 15, (y0 + y1) // 2), note, 22, False, GREY, "rm")

    def wide_panel(self, img, T, f, i, target_person, mode):
        """The wide frame with the detector's boxes; the person the drone is going to is ringed and cut out."""
        x, y, ww, hh = WIDE_BOX
        wi = self.wide_img(f).copy()
        s = ww / WIDE_PX[0]
        tbox = None
        for b in f["boxes"]:
            bx0, by0, bx1, by1 = [v * s for v in b["box"]]
            cx, cy = 0.5 * (bx0 + bx1), 0.5 * (by0 + by1)
            hw, hh2 = max(0.5 * (bx1 - bx0) + 4, 7), max(0.5 * (by1 - by0) + 4, 9)
            p0, p1 = (int(round(cx - hw)), int(round(cy - hh2))), (int(round(cx + hw)), int(round(cy + hh2)))
            cv2.rectangle(wi, p0, p1, (25, 25, 25), 4)
            cv2.rectangle(wi, p0, p1, BOXC, 2)
            if target_person is not None and b.get("person") == target_person and (tbox is None or b["score"] > tbox["score"]):
                tbox = b
        if tbox is not None:
            bx0, by0, bx1, by1 = [v * s for v in tbox["box"]]
            c = (int(round(0.5 * (bx0 + bx1))), int(round(0.5 * (by0 + by1))))
            r = int(round(max(24, 0.9 * (by1 - by0))))
            cv2.circle(wi, c, r, (25, 25, 25), 6, cv2.LINE_AA)
            cv2.circle(wi, c, r, TARGET, 3, cv2.LINE_AA)
        img[y:y + hh, x:x + ww] = wi
        cv2.rectangle(img, (x, y), (x + ww, y + hh), (120, 120, 120), 1)
        n = len(f["boxes"])
        yy = T.para(SIDE_X, 190, "%s boxed in this frame" % ("1 person" if n == 1 else "%d people" % n if n else "Nobody"), 22, W_ - SIDE_X - 10)
        T.para(SIDE_X, yy + 2, "Drone %.0f m up, camera %.0f\u00b0 down" % (f["pos"][2], f["tilt"]), 22, W_ - SIDE_X - 10)
        # the cut-out: from this frame, or from the latest of the last few frames in which the detector had the person
        ix, iy, iw, ih = INSET
        src, sbox = (f, tbox), None
        if target_person is not None and tbox is None:
            for j in range(i - 1, max(i - 7, -1), -1):
                g = self.run.frames[j]
                cand = [b for b in g["boxes"] if b.get("person") == target_person]
                if cand:
                    src = (g, max(cand, key=lambda b: b["score"]))
                    break
        g, sbox = src
        if sbox is None:
            cv2.rectangle(img, (ix, iy), (ix + iw, iy + ih), (246, 246, 246), -1)
            cv2.rectangle(img, (ix, iy), (ix + iw, iy + ih), (200, 200, 200), 1)
            words = ["No person is being", "approached"] if target_person is None else ["The detector does not", "have this person now"]
            for j, ln in enumerate(words):
                T.put((ix + iw // 2, iy + ih // 2 - 14 + 30 * j), ln, 22, False, GREY, "mm")
            T.put((SIDE_X, iy - 13), "Magnified from the wide frame", 22, False, GREY, "ls")
            return
        full = self.wide_full(g)
        bx0, by0, bx1, by1 = sbox["box"]
        side = int(min(max(3.2 * (by1 - by0), 110), 420))
        cx, cy = 0.5 * (bx0 + bx1), 0.5 * (by0 + by1)
        ax, ay = int(round(cx - side / 2)), int(round(cy - side / 2))
        crop = np.full((side, side, 3), 255, np.uint8)
        if full is not None:
            sx0, sy0 = max(ax, 0), max(ay, 0)
            sx1, sy1 = min(ax + side, full.shape[1]), min(ay + side, full.shape[0])
            if sx1 > sx0 and sy1 > sy0:
                crop[sy0 - ay:sy1 - ay, sx0 - ax:sx1 - ax] = full[sy0:sy1, sx0:sx1, ::-1]
        img[iy:iy + ih, ix:ix + iw] = cv2.resize(crop, (iw, ih), interpolation=cv2.INTER_CUBIC)
        cv2.rectangle(img, (ix, iy), (ix + iw, iy + ih), TARGET, 3)
        mag = (iw / side) / s
        if g is f:
            T.put((SIDE_X, iy - 13), "The ringed person, %.0f\u00d7 larger" % mag, 22, False, GREY, "ls")
        else:
            T.put((SIDE_X, iy - 13), "Same person %.1f s earlier, %.0f\u00d7" % (f["t"] - g["t"], mag), 22, False, GREY, "ls")

    def operator(self, ts, mode):
        run = self.run
        i = run.frame_index(ts)
        f = run.frames[i]
        k = run.look_index(ts)
        lk = run.looks[k] if k >= 0 else None
        pi0, unseen, w = run.belief_at(ts, after=(mode != "look"))
        img = self.base.copy()
        T = Texts()
        # ---- drone position (interpolated between frames)
        if i + 1 < len(run.frames) and ts > f["t"]:
            g = run.frames[i + 1]
            a = min(1.0, (ts - f["t"]) / max(g["t"] - f["t"], 1e-6))
            pos = np.array(f["pos"], float) * (1 - a) + np.array(g["pos"], float) * a
        else:
            pos = np.array(f["pos"], float)
        people = run.people_at(i, ts)
        tr_xy = {t[0]: (t[1], t[2]) for t in f["tracks"]}
        tr_truth = {t[0]: t[4] for t in f["tracks"]}
        plan = run.plan_at(ts)
        # ---- whom the drone is going to (a track, and through the log's truth id the person in the frames)
        holding = mode in ("look", "update")
        plan_look = None
        if not holding and mode != "end" and plan is not None and plan["look"] is not None and plan["look"] in tr_xy:
            plan_look = plan["look"]
        if holding and lk is not None:
            target_track = lk["track"]
            target_person = lk.get("person") if lk.get("person") is not None else tr_truth.get(lk["track"])
            z_look = lk["pos"][2]
        else:
            target_track = plan_look
            target_person = tr_truth.get(plan_look) if plan_look is not None else None
            z_look = plan["waypoints"][-1][2] if plan_look is not None and plan["waypoints"] else pos[2]
        phase = {"look": 2, "update": 3, "end": -1}.get(mode, 1 if plan_look is not None else 0)
        # ---- map: path so far, footprint, cone, truth, plan, tracks, drone (drawn on a copy, only the panel is kept)
        full = img
        img = full.copy()
        trail = np.vstack([self.path[:i + 1], pos[None, :2]])
        poly(img, trail, DRONE, fill=False, thick=2)
        fp = self.fp_cache.get(i)
        if fp is None:
            fp = footprint(f, self.lam) or []
            self.fp_cache[i] = fp
        if fp:
            arr = np.array(fp) + (pos[:2] - np.array(f["pos"][:2]))
            ov = img.copy()
            poly(ov, arr, (214, 226, 246))
            cv2.addWeighted(ov, 0.7, img, 0.3, 0, img)
            poly(img, np.vstack([arr, arr[:1]]), DRONE, fill=False, thick=1)
        if target_person is not None and mode != "end":
            self.draw_cone(img, target_person, people, z_look)
        for pid, (x, y, _) in people.items():
            if pid != run.target:
                mark_truth(img, ipx(x, y))
        if plan is not None and mode != "end":
            wp = [np.array(q[:2]) for q in plan["waypoints"] if math.hypot(q[0] - pos[0], q[1] - pos[1]) > 8.0]
            prev = pos[:2]
            for q in wp:
                dashed(img, to_px(*prev), to_px(*q), DRONE, 2)
                prev = q
            if wp:
                c = ipx(*wp[-1])
                cv2.rectangle(img, (c[0] - 6, c[1] - 6), (c[0] + 6, c[1] + 6), DRONE, 2, cv2.LINE_AA)
        order = sorted(w.items(), key=lambda kv: -kv[1])
        lead = order[0][0] if order and order[0][1] >= 0.05 else None
        listed = [t for t, _ in order[:5]]        # the tracks the belief bars name
        labels, avoid = [], []
        for tid, (x, y) in tr_xy.items():
            p = w.get(tid, 0.0)
            c = ipx(x, y)
            r = int(round(5 + 26 * math.sqrt(max(p, 0.0))))
            col = ACCENT if tid == lead else (70, 70, 70)
            cv2.circle(img, c, r + 1, WHITE, -1, cv2.LINE_AA)
            cv2.circle(img, c, r, col, -1, cv2.LINE_AA)
            avoid.append((c[0] - r, c[1] - r, c[0] + r, c[1] + r))
            if tid == target_track:
                cv2.circle(img, c, r + 7, INK, 2, cv2.LINE_AA)
            if tid == lead or tid == target_track or tid in listed:
                labels.append((0 if tid == lead else 1 if tid == target_track else 2, c, r + (7 if tid == target_track else 0),
                               ("%d: %s" % (tid, pct(p))) if tid == lead else "%d" % tid, col))
        if run.target is not None and run.target in people:
            c = ipx(*people[run.target][:2])
            mark_truth(img, c, missing=True)
            avoid.append((c[0] - 12, c[1] - 12, c[0] + 12, c[1] + 12))
        dc = ipx(*pos[:2])
        cv2.circle(img, dc, 11, WHITE, -1, cv2.LINE_AA)
        cv2.circle(img, dc, 8, DRONE, -1, cv2.LINE_AA)
        avoid.append((dc[0] - 11, dc[1] - 11, dc[0] + 11, dc[1] + 11))
        full[MAP["y0"]:MAP["y1"] + 1, MAP["x0"]:MAP["x1"] + 1] = img[MAP["y0"]:MAP["y1"] + 1, MAP["x0"]:MAP["x1"] + 1]
        img = full
        T.put((MAP["x0"] + 6, MAP["y0"] + 4), "Queensboro Bridge", 22, anchor="la", halo=4)
        avoid.append((MAP["x0"], MAP["y0"], MAP["x0"] + 12 + width("Queensboro Bridge", 22), MAP["y0"] + 32))
        lx, ly = to_px(*self.launch)
        T.put((lx + 12, ly - 14), "Launch", 22, fill=INK, anchor="lm", halo=3)
        avoid.append((lx + 10, ly - 27, lx + 14 + width("Launch", 22), ly - 1))
        T.ops += self.place_labels([l[1:] for l in sorted(labels, key=lambda l: l[0])], avoid)
        # ---- steps, wide frame, look
        if mode == "end":
            note = "Search over"
        elif holding:
            note = "Paused on this look"
        else:
            note = "Playing at %s\u00d7 real time" % ("%.0f" % self.speed if abs(self.speed - round(self.speed)) < 0.05 else "%.1f" % self.speed)
        self.phase_strip(img, T, phase, note)
        self.wide_panel(img, T, f, i, target_person, mode)
        self.look_panel(img, T, lk, k, mode)
        # ---- belief bars
        rows = [("Not on the island", pi0, (85, 85, 85)), ("Not seen yet", unseen, (150, 150, 150))]
        for tid, p in order[:5]:
            rows.append(("Track %d" % tid, p, ACCENT if tid == lead else (70, 70, 70)))
        bx, bw, ry0, rh_ = STRIP_X + 200, 125, 134, 42
        for j, (lab, p, col) in enumerate(rows):
            yy = ry0 + j * rh_
            cv2.rectangle(img, (bx, yy + 6), (bx + bw, yy + 34), (238, 238, 238), -1)
            cv2.rectangle(img, (bx, yy + 6), (bx + max(1, int(round(bw * min(p, 1.0)))), yy + 34), col, -1)
            cv2.rectangle(img, (bx, yy + 6), (bx + bw, yy + 34), (150, 150, 150), 1)
            T.put((STRIP_X, yy + 20), lab, 24, anchor="lm")
            T.put((bx + bw + 10, yy + 20), pct(p), 24, True, col if col != (150, 150, 150) else GREY, "lm")
        if mode == "update" and lk is not None and verdict(lk) in ("up", "out", "down"):
            for j, (tid, p) in enumerate(order[:5]):
                if tid == lk["track"]:
                    yy = ry0 + (j + 2) * rh_
                    cv2.rectangle(img, (STRIP_X - 6, yy + 1), (STRIP_X + 437, yy + 39), ACCENT if verdict(lk) == "up" else INK, 2)
        # ---- caption and progress
        T.put((20, CAP_Y + 28), "Search time %d s" % int(ts + 1e-6), 28, True, anchor="lm")
        cap = self.caption(ts, mode, plan_look)
        size = 28
        while width(cap, size) > W_ - STRIP_X - 20 and size > 21:
            size -= 1
        T.put((STRIP_X, CAP_Y + 28), cap, size, anchor="lm")
        x0, x1, y0, y1 = PB
        cv2.rectangle(img, (x0, y0), (x1, y1), (236, 236, 236), -1)
        frac = min(1.0, max(0.0, ts / max(run.t_end, 1e-6)))
        cv2.rectangle(img, (x0, y0), (x0 + int(round((x1 - x0) * frac)), y1), (140, 150, 170), -1)
        cv2.rectangle(img, (x0, y0), (x1, y1), (150, 150, 150), 1)
        shown = k + 1 if (mode != "look") else k            # the tick of a look appears with its verdict
        for q in run.looks[:max(shown, 0)]:
            self._tick(img, x0 + int(round((x1 - x0) * q["t"] / max(run.t_end, 1e-6))), verdict(q))
        T.put((20, (y0 + y1) // 2), "of %d s; looks: %d" % (round(run.t_end), max(shown, 0)), 22, False, GREY, "lm")
        return T.flush(img)

    # --- cards
    def card_title(self):
        run, res = self.run, self.run.res
        im = Image.new("RGB", (W_, H_), WHITE)
        d = ImageDraw.Draw(im)
        text(d, (110, 80), "Finding One Face in a Crowd", 76, True)
        task = ("A simulated drone searches the south of Roosevelt Island for one missing person. A wide camera finds "
                "people. The drone flies round to the front of each one and takes a zoom look, which a face network "
                "scores against one reference photo. The belief is updated until one person, or \u201cnot on the "
                "island\u201d, passes %d%%." % round(100 * self.decide))
        y = para(d, 110, 200, task, 34, 1090)
        y += 26
        present = "the missing person is among them" if res.get("target") is not None else "the missing person is not among them"
        lines = ["%d people walk the paths; %s" % (res.get("n", 0), present), conditions_line(run),
                 "Planner: %s;  random seed %s" % (MODES.get(run.cond.get("mode"), run.cond.get("mode")), res.get("seed"))]
        for s_ in lines:
            y = para(d, 110, y, s_, 30, 1090, fill=INK) + 8
        y = max(y + 26, 640)
        d.line([(110, y - 16), (1200, y - 16)], fill=(170, 170, 170), width=1)
        text(d, (110, y), "What is real in this video", 30, True)
        y += 48
        for s_ in ["Every image is a render that the two networks processed in this search, and every number comes from the run\u2019s log.",
                   "The drone is a simulated quadrotor and is not drawn: the renderer supplies only what its cameras see.",
                   "Marks labelled \u201ctruth\u201d on the map show where people really are. The drone never sees them."]:
            y = para(d, 110, y, s_, 26, 1090, fill=INK) + 10
        text(d, (110, 1030), "Run %s" % run.name, 22, fill=GREY, anchor="lm")
        text(d, (1460, 252), "Reference photo", 28, anchor="ms")
        arr = np.asarray(im).copy()
        arr[270:270 + 400, 1260:1260 + 400] = self._fit(self.ref, 400, 400)
        cv2.rectangle(arr, (1260, 270), (1660, 670), (120, 120, 120), 1)
        im = Image.fromarray(arr)
        d = ImageDraw.Draw(im)
        text(d, (1460, 700), "the one photo the drone carries", 24, fill=GREY, anchor="mm")
        if run.log.get("reference"):
            text(d, (1460, 736), "(synthetic person \u201c%s\u201d)" % run.log["reference"], 24, fill=GREY, anchor="mm")
        return np.asarray(im)

    def card_close(self):
        run, res = self.run, self.run.res
        im = Image.new("RGB", (W_, H_), WHITE)
        d = ImageDraw.Draw(im)
        oc = res["outcome"]
        head = {"right": "Result: correct", "wrong_person": "Result: wrong person named",
                "wrong_absent": "Result: wrongly said \u201cnot on the island\u201d", "undecided": "Result: no answer in time"}.get(oc, "Result: %s" % oc)
        text(d, (110, 90), head, 70, True, ACCENT if oc not in ("right",) else INK)
        dec = res.get("declared")
        tgt = res.get("target")
        lines = []
        if oc == "undecided" or dec is None:
            lines.append("Nothing passed %d%% before the time limit" % round(100 * self.decide))
        elif dec == "absent":
            lines.append("The drone said: the missing person is not on the island")
        else:
            lines.append("The drone named person %s%s" % (dec, " (track %d)" % run.declared_track if run.declared_track is not None else ""))
        lines.append("Truth: %s" % ("the missing person was not on the island" if tgt is None else "the missing person was person %s" % tgt))
        lines.append("Search time: %s" % (clock(res["time"]) if res["time"] < 60 else "%s (%d s)" % (clock(res["time"]), round(res["time"]))))
        nf = res.get("no_face", 0)
        lines.append("Zoom looks: %d%s" % (res["looks"], " (%d gave no score)" % nf if nf else ""))
        if "people_looked" in res:
            lines.append("People looked at: %d of %d" % (res["people_looked"], res.get("n", 0)))
        if res.get("looks_target"):
            lines.append("Looks at the missing person that found their face: %d" % res["looks_target"])
        if "path_m" in res:
            lines.append("Distance flown: %.0f m" % res["path_m"])
        lines.append("Probability of \u201cnot on the island\u201d at the end: %s" % pct(res["pi0"]))
        y = 230
        for s_ in lines:
            y = para(d, 110, y, s_, 34, 1000) + 12
        text(d, (110, 1000), conditions_line(run), 26, fill=GREY, anchor="lm")
        text(d, (110, 1036), "Run %s" % run.name, 22, fill=GREY, anchor="lm")
        arr = np.asarray(im).copy()
        lastz = next((l for l in reversed(run.looks) if l.get("file")), None)
        if lastz is not None:
            arr[290:290 + 300, 1160:1160 + 300] = self._fit(self._img(run.folder / "zoom" / lastz["file"]), 300, 300)
            cv2.rectangle(arr, (1160, 290), (1460, 590), (120, 120, 120), 1)
        arr[290:290 + 300, 1490:1490 + 300] = self._fit(self.ref, 300, 300)
        cv2.rectangle(arr, (1490, 290), (1790, 590), (120, 120, 120), 1)
        im = Image.fromarray(arr)
        d = ImageDraw.Draw(im)
        if lastz is not None:
            text(d, (1160, 276), "Last zoom look", 24, anchor="ls")
        text(d, (1490, 276), "Reference photo", 24, anchor="ls")
        return np.asarray(im)


# ---- driving -----------------------------------------------------------------------------------------------------
_R = None


def _init(args):
    global _R
    name, rest = args[0], args[1:]
    _R = Renderer(Run(name, quiet=True), *rest)


def _chunk(rng):
    a, b = rng
    return a, [np.ascontiguousarray(_R.frame_for(i)).tobytes() for i in range(a, b)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True)
    ap.add_argument("--speed", type=float, default=None, help="search seconds per video second (default: about --target s in total)")
    ap.add_argument("--target", type=float, default=150.0, help="video length the default speed aims at for the whole run [s]")
    ap.add_argument("--start", type=float, default=None)
    ap.add_argument("--end", type=float, default=None)
    ap.add_argument("--hold", type=float, default=2.4, help="video seconds each look is held (default 2.4)")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--out", default=None)
    ap.add_argument("--stills", default=None, metavar="FOLDER", help="write no video: one PNG per --at time into this folder")
    ap.add_argument("--at", default="", help="with --stills: video seconds, comma separated (default: 12 spread over the video)")
    a = ap.parse_args()

    run = Run(a.run)
    full0, full1 = run.ft[0] - 0.5, run.t_end
    t0 = full0 if a.start is None else a.start
    t1 = full1 if a.end is None else min(a.end, full1)
    cards = (a.start is None or t0 <= full0 + 1e-6, a.end is None or t1 >= full1 - 1e-6)
    speed = a.speed
    if speed is None:
        nl = len(run.looks)
        fixed = T_TITLE + T_ENDHOLD + T_CLOSE + a.hold * nl
        speed = max(1.0, min(8.0, (full1 - full0) / max(a.target - fixed, 20.0)))
    out = pathlib.Path(a.out) if a.out else SIM / "ue" / "renders" / "video" / (a.run + ".mp4")
    out.parent.mkdir(parents=True, exist_ok=True)

    args = (run, speed, t0, t1, a.hold, cards)
    t_start = time.time()
    R = Renderer(*args)
    print("%s: %.1f s of search at %.2f search s per video s, %d looks, %d video frames = %.1f s" % (
        a.run, t1 - t0, speed, sum(1 for s in R.seg if s[0] == "hold"), R.total, R.total / FPS), flush=True)
    if a.stills:
        folder = pathlib.Path(a.stills)
        folder.mkdir(parents=True, exist_ok=True)
        times = [float(v) for v in a.at.split(",") if v.strip()] or list(np.linspace(1.0, R.total / FPS - 1.0, 12))
        for tv in times:
            vi = max(0, min(R.total - 1, int(round(tv * FPS))))
            dst = folder / ("%s_%07.2fs.png" % (a.run, vi / FPS))
            cv2.imwrite(str(dst), np.ascontiguousarray(R.frame_for(vi))[:, :, ::-1])
            print("  %s" % dst, flush=True)
        return 0
    cmd = [FFMPEG, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W_, H_), "-r", str(FPS),
           "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-threads", "1",
           "-movflags", "+faststart", str(out)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    step = 60
    chunks = [(i, min(i + step, R.total)) for i in range(0, R.total, step)]
    pool = None
    if a.workers > 1:
        pool = mp.Pool(a.workers, initializer=_init, initargs=((a.run, speed, t0, t1, a.hold, cards),))
        it = pool.imap(_chunk, chunks)
    else:
        global _R
        _R = R
        it = map(_chunk, chunks)
    for a0, frames in it:
        for fb in frames:
            ff.stdin.write(fb)
        if (a0 // step) % 10 == 0:
            print("  frame %d / %d (%.0f s)" % (a0, R.total, time.time() - t_start), flush=True)
    ff.stdin.close()
    ff.wait()
    if pool is not None:
        pool.close()
    print("wrote %s: %.1f s, %.1f MB, composed in %.0f s" % (out, R.total / FPS, out.stat().st_size / 1e6, time.time() - t_start))
    return 0


if __name__ == "__main__":
    sys.exit(main())
