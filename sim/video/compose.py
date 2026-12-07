"""Operator-screen video of one closed-loop run (task M9).

Run from sim/:

    python video/compose.py --run n16_s0001_present_midday_w0_v10000_info_walk
    python video/compose.py --run <run> --start 30 --end 65 --out ue/renders/video/test_clip_<run>.mp4
    python video/compose.py --run <run> --speed 2.0 --workers 2

Reads only what the driver (campaigns/closed_loop.py) wrote and renders nothing new:
    sim/data/closed_loop/<run>.json            result, conditions, every look and plan
    sim/ue/renders/closed_loop/<run>/          wide/, zoom/, frames.jsonl, reference.png (crowd.json is not needed)
plus the Python world (sim/world/world.py) for the map. Writes 1920x1080, 30 fps, H.264 yuv420p to
sim/ue/renders/video/<run>.mp4 (or --out).

Options
    --speed S         search seconds per video second. Default: chosen so the whole run comes to about
                      --target seconds of video (150) with the title card, closing card and the look holds.
    --start T0 --end T1   only this stretch of search time (no title or closing card unless it reaches the
                      start or the end of the run). Speed stays the one the full run would use.
    --hold H          video seconds each look stays on screen with the search paused (1.5)
    --workers N       processes drawing frames (default 1; ffmpeg is one more)

Every number on screen comes from the log or frames.jsonl. Nothing is shown that was not recorded: the belief over
path cells is not logged (only its total, "unseen"), so the map does not shade paths.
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

INK = (30, 30, 30)
GREY = (110, 110, 110)
LIGHT = (225, 225, 225)
DRONE = (31, 78, 156)              # drone: blue
ACCENT = (178, 34, 24)             # missing person / declared / highest-probability track: red
WHITE = (255, 255, 255)

# ---- layout (pixels) --------------------------------------------------------------------------------------------
MAP = dict(x0=15, y0=60, x1=321, y1=968)          # map panel
X_TOP, X_BOT, Y_LEFT, Y_RIGHT = 180.0, -830.0, 140.0, -200.0   # metres: north (up) = +x, Manhattan (left) = +y
SCALE = (MAP["y1"] - MAP["y0"]) / (X_TOP - X_BOT)
STRIP_X = 345
WIDE_BOX = (800, 12, 747, 560)                     # x, y, w, h of the wide frame
ZOOM_BOX = (800, 612, 360, 360)
REF_BOX = (1180, 612, 360, 360)
CAP_Y = 990                                        # the caption bar starts here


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
    return "%d s" % s if s < 60 else "%d min %02d s" % (s // 60, s % 60)


# ---- the run ----------------------------------------------------------------------------------------------------
class Run:
    def __init__(self, name):
        self.name = name
        logf = SIM / "data" / "closed_loop" / (name + ".json")
        self.folder = SIM / "ue" / "renders" / "closed_loop" / name
        if not logf.exists():
            logf = self.folder / "run.json"
        self.log = json.loads(logf.read_text())
        self.res, self.cond = self.log["result"], self.log["conditions"]
        self.looks = sorted(self.log["looks"], key=lambda e: e["t"])
        self.plans = sorted(self.log["plans"], key=lambda e: e["t"])
        self.frames = [json.loads(l) for l in open(self.folder / "frames.jsonl") if l.strip()]
        self.ft = [f["t"] for f in self.frames]
        self.pt = [p["t"] for p in self.plans]
        self.t_end = float(self.res["time"])
        self.fi_of_t = {t: i for i, t in enumerate(self.ft)}
        # tracks: first appearance of every id
        self.birth, seen = {}, set()
        for f in self.frames:
            for tr in f["tracks"]:
                if tr[0] not in seen:
                    seen.add(tr[0])
                    self.birth[tr[0]] = f["t"]
        self.births = sorted((t, i) for i, t in self.birth.items())
        self.bt = [t for t, _ in self.births]
        self.declared_track = None
        last = self.frames[-1]
        for tr in last["tracks"]:
            if self.res.get("declared") is not None and tr[4] == self.res["declared"]:
                self.declared_track = tr[0]
        if self.declared_track is None and self.looks:
            for lk in reversed(self.looks):
                if lk.get("person") == self.res.get("declared"):
                    self.declared_track = lk["track"]
                    break

    # which look is shown at search time ts (the latest one at or before it)
    def look_index(self, ts):
        k = bisect.bisect_right([l["t"] for l in self.looks], ts + 1e-6) - 1
        return k

    def frame_index(self, ts):
        return max(0, min(len(self.frames) - 1, bisect.bisect_right(self.ft, ts + 1e-6) - 1))

    def plan_at(self, ts):
        k = bisect.bisect_right(self.pt, ts + 1e-6) - 1
        return self.plans[k] if k >= 0 else None

    def belief_at(self, ts):
        """(pi0, unseen, {track: w}, frame record used). After a look the next recorded frame holds the updated
        belief; for the last look (no later frame) the update is rebuilt from the look's own weights: the other
        entries are scaled by (1 - w_after) / (1 - w_before), which is how a one-track update renormalises."""
        i = self.frame_index(ts)
        f = self.frames[i]
        k = self.look_index(ts)
        lk = self.looks[k] if k >= 0 else None
        if lk is not None and abs(lk["t"] - f["t"]) < 1e-6:
            if i + 1 < len(self.frames):
                g = self.frames[i + 1]
                return g["pi0"], g["unseen"], {t[0]: t[3] for t in g["tracks"]}, f, True
            fac = (1 - lk["weight_after"]) / max(1 - lk["weight_before"], 1e-9)
            w = {t[0]: t[3] * fac for t in f["tracks"]}
            w[lk["track"]] = lk["weight_after"]
            pi0 = self.res["pi0"] if abs(self.t_end - f["t"]) < 1e-6 else f["pi0"] * fac
            return pi0, f["unseen"] * fac, w, f, True
        return f["pi0"], f["unseen"], {t[0]: t[3] for t in f["tracks"]}, f, False


def conditions_line(run):
    c = run.cond
    return "Light: %s;  wind: %g m/s;  visibility: %g m" % (c.get("light", "?"), c.get("wind", 0), c.get("visibility", 0))


MODES = {"info": "information-gain planner", "nopredict": "information-gain planner without motion prediction",
         "nearest": "nearest-person planner", "route": "fixed lawnmower route"}


# ---- the timeline: video frame -> what to show -------------------------------------------------------------------
def build_timeline(run, speed, t0, t1, hold, cards, end_hold=2.0):
    """List of segments (kind, n_frames, ts_a, ts_b, look_k). kind: title, run, hold, endhold, close."""
    seg = []
    if cards and cards[0]:
        seg.append(("title", int(round(3.0 * FPS)), t0, t0, -1))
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
        seg.append(("endhold", int(round(end_hold * FPS)), t1, t1, -1))
        seg.append(("close", int(round(4.0 * FPS)), t1, t1, -1))
    return seg


# ---- map ---------------------------------------------------------------------------------------------------------
def to_px(x, y):
    """local (x, y) metres -> panel pixels; north (+x) is up, +y (towards Manhattan) is left."""
    return (MAP["x0"] + (Y_LEFT - y) * SCALE, MAP["y0"] + (X_TOP - x) * SCALE)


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
    shift = lambda xy: None  # noqa: E731  (drawing happens on the full image; the panel is clipped below)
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


def draw_marker_launch(img, xy):
    c = tuple(int(round(v)) for v in to_px(*xy))
    cv2.drawMarker(img, c, INK, cv2.MARKER_CROSS, 16, 2, cv2.LINE_AA)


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


# ---- the renderer ------------------------------------------------------------------------------------------------
class Renderer:
    def __init__(self, run, speed, t0, t1, hold, cards):
        import frames_contract as fc
        import world as WM
        from params import Params
        self.run, self.speed, self.t0, self.t1, self.hold, self.cards = run, speed, t0, t1, hold, cards
        self.lam = fc.lambda_px_from_hfov(WIDE_PX[0], WIDE_PX[2])
        self.decide = Params().decide
        self.world = WM.World.search(res=4.0)
        self.launch = WM.LAUNCH
        self.north = WM.north_dir()
        self.seg = build_timeline(run, speed, t0, t1, hold, cards)
        self.starts = np.cumsum([0] + [s[1] for s in self.seg])
        self.total = int(self.starts[-1])
        self.ref = self._img(run.folder / "reference.png")
        self.cache = {}
        self.base = self._base()
        self.nlooks_total = len(run.looks)
        self.fp_cache = {}
        self.path = np.array([f["pos"][:2] for f in run.frames])

    # --- images
    def _img(self, p):
        im = cv2.imread(str(p), cv2.IMREAD_COLOR) if pathlib.Path(p).exists() else None
        return im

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

    def zoom_img(self, lk):
        x, y, w, h = ZOOM_BOX
        fn = lk.get("file")
        return self.cached(("z", fn), lambda: self._fit(self._img(self.run.folder / "zoom" / fn) if fn else None, w, h))

    # --- static layer
    def _base(self):
        img = np.full((H_, W_, 3), 255, np.uint8)
        draw_base_map(img, self.world)
        draw_marker_launch(img, self.launch)
        cv2.line(img, (0, CAP_Y - 4), (W_, CAP_Y - 4), (150, 150, 150), 1, cv2.LINE_AA)
        cv2.line(img, (790, 0), (790, CAP_Y - 4), (200, 200, 200), 1, cv2.LINE_AA)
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
        self.north_tip = b
        im = Image.fromarray(img)
        d = ImageDraw.Draw(im)
        text(d, (MAP["x0"], 14), "Search area", 26, True)
        text(d, (MAP["x1"] - 12 - 100 * SCALE + 50 * SCALE, sb - 6), "100 m", 22, anchor="mb")
        text(d, (b[0], b[1] - 4), "N", 24, True, anchor="mb")
        ax, ay = to_px(Y_LEFT * 0 + 175.0, 0)[0], to_px(175.0, 0)[1]
        text(d, (MAP["x0"] + 6, MAP["y1"] - 6), "South tip", 22, anchor="lb")
        # strip title
        text(d, (STRIP_X, 14), "Probability of being", 24, True)
        text(d, (STRIP_X, 44), "the missing person", 24, True)
        # panel names
        text(d, (ZOOM_BOX[0], ZOOM_BOX[1] - 4), "Zoom look", 22, False, GREY, anchor="lb")
        text(d, (REF_BOX[0], REF_BOX[1] - 4), "Reference photo", 22, False, GREY, anchor="lb")
        # legend
        ly0 = 500
        text(d, (STRIP_X, ly0 - 50), "Map key", 24, True)
        rows = ["Drone and path flown", "Wide footprint (to 200 m)", "Track (size: probability)", "Highest-probability track",
                "Planned flight, look target", "Launch point"]
        for i, r in enumerate(rows):
            text(d, (STRIP_X + 38, ly0 + i * 34), r, 22, anchor="lm")
        arr = np.asarray(im).copy()
        for i in range(len(rows)):
            cy, cx = ly0 + i * 34, STRIP_X + 14
            if i == 0:
                cv2.line(arr, (cx - 12, cy), (cx + 12, cy), DRONE, 3, cv2.LINE_AA)
                cv2.circle(arr, (cx, cy), 7, DRONE, -1, cv2.LINE_AA)
            elif i == 1:
                cv2.rectangle(arr, (cx - 12, cy - 8), (cx + 12, cy + 8), (214, 226, 246), -1)
                cv2.rectangle(arr, (cx - 12, cy - 8), (cx + 12, cy + 8), DRONE, 1, cv2.LINE_AA)
            elif i == 2:
                cv2.circle(arr, (cx, cy), 8, (70, 70, 70), -1, cv2.LINE_AA)
            elif i == 3:
                cv2.circle(arr, (cx, cy), 8, ACCENT, -1, cv2.LINE_AA)
            elif i == 4:
                dashed(arr, (cx - 14, cy), (cx + 14, cy), DRONE, 2, 6, 4)
            else:
                cv2.drawMarker(arr, (cx, cy), INK, cv2.MARKER_CROSS, 16, 2, cv2.LINE_AA)
        return arr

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
        return self.operator(ts, hold=(kind == "hold"), end=(kind == "endhold"))

    def caption(self, ts, hold, end):
        run, sp = self.run, self.speed
        res = run.res
        if end:
            return self.end_sentence()
        k = run.look_index(ts)
        if k >= 0 and (hold or ts - run.looks[k]["t"] < 2.0 * sp):
            return self.look_sentence(run.looks[k])
        j = bisect.bisect_right(run.bt, ts + 1e-6) - 1
        if j >= 0 and ts - run.bt[j] < 2.0 * sp:
            ids = [i for t, i in run.births if abs(t - run.bt[j]) < 1e-6]
            return "Detected a new person (track %d)" % ids[0] if len(ids) == 1 else "Detected %d new people (tracks %s)" % (
                len(ids), ", ".join(str(i) for i in ids))
        p = run.plan_at(ts)
        if p is None:
            return "Search starts at the launch point"
        if p["look"] is not None:
            return "Flying to look at track %d" % p["look"]
        return "Flying to a new viewpoint (no look planned)"

    def look_sentence(self, lk):
        tr = lk["track"]
        wb, wa = lk["weight_before"], lk["weight_after"]
        if not lk.get("head_in_view") or lk.get("file") is None:
            return "Look at track %d: head not in the zoom view, no score (probability stays %s)" % (tr, pct(wb))
        if lk.get("z") is None:
            return "Look at track %d: no face found in the zoom crop, no score (probability stays %s)" % (tr, pct(wb))
        if wa < 0.01:
            verdict = "ruled out"
        elif wa > wb:
            verdict = "raised"
        else:
            verdict = "lowered"
        return "Look at track %d: score %.1f, %s (%s to %s)" % (tr, lk["z"], verdict, pct(wb), pct(wa))

    def end_sentence(self):
        res = self.run.res
        oc, dec = res["outcome"], res.get("declared")
        verdict = {"right": "correct", "wrong_person": "wrong", "wrong_absent": "wrong"}.get(oc)
        if oc == "undecided" or dec is None and oc not in ("right", "wrong_absent", "wrong_person"):
            return "Time limit reached with no decision after %s" % clock(res["time"])
        tr = self.run.declared_track
        if dec is None or (oc in ("right", "wrong_absent") and dec in ("absent",)):
            who = "Declared: not on the island"
        else:
            who = "Named person%s" % (" (track %d)" % tr if tr is not None else " %s" % dec)
        return "%s: %s" % (who, verdict or oc)

    def operator(self, ts, hold, end):
        run = self.run
        i = run.frame_index(ts)
        f = run.frames[i]
        pi0, unseen, w, _, _ = run.belief_at(ts)
        k = run.look_index(ts)
        lk = run.looks[k] if k >= 0 else None
        img = self.base.copy()
        # ---- drone position (interpolated between frames)
        if i + 1 < len(run.frames) and ts > f["t"]:
            g = run.frames[i + 1]
            a = min(1.0, (ts - f["t"]) / max(g["t"] - f["t"], 1e-6))
            pos = np.array(f["pos"], float) * (1 - a) + np.array(g["pos"], float) * a
        else:
            pos = np.array(f["pos"], float)
        # ---- map: path so far, footprint, plan, tracks, drone (drawn on a copy, only the panel is kept)
        full = img
        img = full.copy()
        trail = np.vstack([self.path[:i + 1], pos[None, :2]])
        poly(img, trail, DRONE, fill=False, thick=2)
        fp = self.fp_cache.get(i)
        if fp is None:
            fp = footprint(f, self.lam) or []
            self.fp_cache[i] = fp
        if fp:
            shift = pos[:2] - np.array(f["pos"][:2])
            arr = np.array(fp) + shift
            ov = img.copy()
            poly(ov, arr, (214, 226, 246))
            cv2.addWeighted(ov, 0.7, img, 0.3, 0, img)
            poly(img, np.vstack([arr, arr[:1]]), DRONE, fill=False, thick=1)
        tr_xy = {t[0]: (t[1], t[2]) for t in f["tracks"]}
        plan = run.plan_at(ts)
        if plan is not None and not end:
            wp = [np.array(q[:2]) for q in plan["waypoints"] if math.hypot(q[0] - pos[0], q[1] - pos[1]) > 8.0]
            prev = pos[:2]
            for q in wp:
                dashed(img, to_px(*prev), to_px(*q), DRONE, 2)
                prev = q
            if wp:
                c = tuple(int(round(v)) for v in to_px(*wp[-1]))
                cv2.rectangle(img, (c[0] - 6, c[1] - 6), (c[0] + 6, c[1] + 6), DRONE, 2, cv2.LINE_AA)
            if plan["look"] in tr_xy:
                c = tuple(int(round(v)) for v in to_px(*tr_xy[plan["look"]]))
                cv2.circle(img, c, 17, INK, 2, cv2.LINE_AA)
        order = sorted(w.items(), key=lambda kv: -kv[1])
        lead = order[0][0] if order and order[0][1] >= 0.05 else None
        top3 = [t for t, _ in order[:3]]
        labels = []
        for tid, (x, y) in tr_xy.items():
            p = w.get(tid, 0.0)
            c = to_px(x, y)
            r = int(round(5 + 26 * math.sqrt(max(p, 0.0))))
            col = ACCENT if tid == lead else (70, 70, 70)
            cv2.circle(img, (int(round(c[0])), int(round(c[1]))), r + 1, WHITE, -1, cv2.LINE_AA)
            cv2.circle(img, (int(round(c[0])), int(round(c[1]))), r, col, -1, cv2.LINE_AA)
            if tid in top3 and p >= 0.03:
                labels.append((c, r, ("%d: %s" % (tid, pct(p))) if tid == lead else "%d" % tid, col))
        dc = tuple(int(round(v)) for v in to_px(*pos[:2]))
        cv2.circle(img, dc, 11, WHITE, -1, cv2.LINE_AA)
        cv2.circle(img, dc, 8, DRONE, -1, cv2.LINE_AA)
        full[MAP["y0"]:MAP["y1"] + 1, MAP["x0"]:MAP["x1"] + 1] = img[MAP["y0"]:MAP["y1"] + 1, MAP["x0"]:MAP["x1"] + 1]
        img = full
        # ---- wide frame
        x, y, ww, hh = WIDE_BOX
        wi = self.wide_img(f).copy()
        s = ww / WIDE_PX[0]
        for b in f["boxes"]:
            x0, y0, x1, y1 = [v * s for v in b["box"]]
            x0, y0, x1, y1 = [int(round(v)) for v in (x0 - 5, y0 - 5, x1 + 5, y1 + 5)]
            cv2.rectangle(wi, (x0 - 1, y0 - 1), (x1 + 1, y1 + 1), WHITE, 1)
            cv2.rectangle(wi, (x0, y0), (x1, y1), (10, 10, 10), 2)
        img[y:y + hh, x:x + ww] = wi
        cv2.rectangle(img, (x, y), (x + ww, y + hh), (120, 120, 120), 1)
        # ---- zoom and reference
        zx, zy, zw, zh = ZOOM_BOX
        if lk is not None:
            img[zy:zy + zh, zx:zx + zw] = self.zoom_img(lk)
        else:
            img[zy:zy + zh, zx:zx + zw] = 248
        cv2.rectangle(img, (zx, zy), (zx + zw, zy + zh), ACCENT if hold else (120, 120, 120), 3 if hold else 1)
        rx, ry, rw, rh = REF_BOX
        img[ry:ry + rh, rx:rx + rw] = self._fit_ref()
        cv2.rectangle(img, (rx, ry), (rx + rw, ry + rh), (120, 120, 120), 1)
        # ---- strip bars (drawn before text)
        rows = [("Not on island", pi0, (85, 85, 85)), ("Not yet seen", unseen, (150, 150, 150))]
        for tid, p in order[:5]:
            rows.append(("Track %d" % tid, p, ACCENT if tid == lead else (70, 70, 70)))
        while len(rows) < 7:
            rows.append(("", None, None))
        bx, bw, ry0, rh_ = STRIP_X + 160, 170, 96, 46
        for j, (lab, p, col) in enumerate(rows):
            if p is None:
                continue
            yy = ry0 + j * rh_
            cv2.rectangle(img, (bx, yy + 6), (bx + bw, yy + 34), (238, 238, 238), -1)
            cv2.rectangle(img, (bx, yy + 6), (bx + max(1, int(round(bw * min(p, 1.0)))), yy + 34), col, -1)
            cv2.rectangle(img, (bx, yy + 6), (bx + bw, yy + 34), (150, 150, 150), 1)
        # ---- text
        im = Image.fromarray(img)
        d = ImageDraw.Draw(im)
        text(d, (MAP["x0"] + 6, MAP["y0"] + 4), "Queensboro Bridge", 22, anchor="la", halo=4)
        if lk is not None and (not lk.get("head_in_view") or lk.get("file") is None):
            text(d, (ZOOM_BOX[0] + ZOOM_BOX[2] // 2, ZOOM_BOX[1] + ZOOM_BOX[3] // 2), "No zoom image:", 26, anchor="mm")
            text(d, (ZOOM_BOX[0] + ZOOM_BOX[2] // 2, ZOOM_BOX[1] + ZOOM_BOX[3] // 2 + 34), "head not in the view", 26, anchor="mm")
        lx, ly = to_px(*self.launch)
        text(d, (lx + 12, ly - 14), "Launch", 22, fill=INK, anchor="lm", halo=3)
        for c, r, s_, col in labels:
            tx = c[0] + max(r, 17) + 4
            anchor = "lm"
            if tx + width(s_, 22) > MAP["x1"] - 2:
                tx, anchor = c[0] - max(r, 17) - 4, "rm"
            text(d, (tx, c[1]), s_, 22, True, col, anchor, halo=3)
        for j, (lab, p, col) in enumerate(rows):
            if p is None:
                continue
            yy = ry0 + j * rh_
            text(d, (STRIP_X, yy + 20), lab, 24, anchor="lm")
            text(d, (bx + bw + 10, yy + 20), pct(p), 24, True, col if col != (150, 150, 150) else GREY, "lm")
        # wide panel side text
        tx0 = WIDE_BOX[0] + WIDE_BOX[2] + 18
        yy = 20
        text(d, (tx0, yy), "Wide camera", 26, True)
        yy += 42
        for s_ in ["Boxes in this frame: %d" % len(f["boxes"]),
                   "Tracks held by the belief: %d" % len(f["tracks"]),
                   "Tracks created so far: %d" % bisect.bisect_right(run.bt, ts + 1e-6),
                   "Drone altitude: %.0f m" % f["pos"][2],
                   "Gimbal tilt: %.0f deg below horizon" % f["tilt"],
                   "Frame at search time %.1f s" % f["t"]]:
            yy = para(d, tx0, yy, s_, 24, W_ - tx0 - 10)
            yy += 8
        # look panel side text
        tx1 = REF_BOX[0] + REF_BOX[2] + 18
        yy = ZOOM_BOX[1] - 2
        if lk is None:
            text(d, (tx1, yy), "No look yet", 26, True)
        else:
            n_done = k + 1
            text(d, (tx1, yy), "Look %d (at %.1f s)" % (n_done, lk["t"]), 26, True)
            yy += 44
            ps = ["Track %d" % lk["track"]]
            if not lk.get("head_in_view") or lk.get("file") is None:
                ps += ["No zoom image: head not in view"]
            else:
                if lk.get("range_m") is not None:
                    ps += ["Range %.0f m" % lk["range_m"]]
                if lk.get("face_off_deg") is not None:
                    ps += ["Face %.0f deg off frontal" % lk["face_off_deg"]]
                ps += ["Score z = %s" % ("none (no face)" if lk.get("z") is None else "%.2f" % lk["z"]),
                       "Expected if a match: %.1f" % lk["d_model"],
                       "Likelihood ratio %.3g" % lk["ratio"],
                       "Probability of this track:",
                       ("unchanged, %s" % pct(lk["weight_before"])) if lk.get("z") is None else "%s to %s" % (pct(lk["weight_before"]), pct(lk["weight_after"]))]
            for s_ in ps:
                yy = para(d, tx1, yy, s_, 24, W_ - tx1 - 8)
                yy += 6
        # caption
        text(d, (20, CAP_Y + 48), "Search time %d s" % int(ts + 1e-6), 30, True, anchor="lm")
        cap = self.caption(ts, hold, end)
        size = 30
        while width(cap, size) > W_ - 340 - 20 and size > 24:
            size -= 1
        text(d, (330, CAP_Y + 48), cap, size, anchor="lm")
        return np.asarray(im)

    def _fit_ref(self):
        x, y, w, h = REF_BOX
        return self.cached(("ref",), lambda: self._fit(self.ref, w, h))

    # --- cards
    def card_title(self):
        run, res = self.run, self.run.res
        im = Image.new("RGB", (W_, H_), WHITE)
        d = ImageDraw.Draw(im)
        text(d, (110, 110), "Finding One Face in a Crowd", 76, True)
        task = ("A simulated drone searches Roosevelt Island for one missing person. A wide camera finds people, the drone "
                "flies in front of them and takes zoom looks that a face network scores against a reference photo, and "
                "the belief is updated until one person (or \"not on the island\") passes %d%%." % round(100 * self.decide))
        y = para(d, 110, 240, task, 36, 1100)
        y += 40
        present = "the missing person is on the island" if res.get("target") is not None else "the missing person is not on the island"
        lines = ["%d people on the island; %s" % (res.get("n", 0), present), conditions_line(run),
                 "Planner: %s" % MODES.get(run.cond.get("mode"), run.cond.get("mode")), "Random seed %s" % res.get("seed")]
        for s_ in lines:
            y = para(d, 110, y, s_, 32, 1100, fill=INK) + 10
        text(d, (110, 960), "Run %s" % run.name, 24, fill=GREY)
        text(d, (1440, 640), "Reference photo", 26, anchor="mb")
        arr = np.asarray(im).copy()
        arr[660:660 + 340, 1280:1280 + 340] = self._fit(self.ref, 340, 340)
        cv2.rectangle(arr, (1280, 660), (1620, 1000), (120, 120, 120), 1)
        im = Image.fromarray(arr)
        d = ImageDraw.Draw(im)
        text(d, (1450, 1030), str(run.log.get("reference", "")), 24, fill=GREY, anchor="mm")
        return np.asarray(im)

    def card_close(self):
        run, res = self.run, self.run.res
        im = Image.new("RGB", (W_, H_), WHITE)
        d = ImageDraw.Draw(im)
        oc = res["outcome"]
        head = {"right": "Result: correct", "wrong_person": "Result: wrong person named",
                "wrong_absent": "Result: wrongly declared not on the island", "undecided": "Result: undecided"}.get(oc, "Result: %s" % oc)
        text(d, (110, 110), head, 70, True, ACCENT if oc not in ("right",) else INK)
        dec = res.get("declared")
        tgt = res.get("target")
        lines = []
        if oc == "undecided":
            lines.append("No person and not \"not on the island\" reached %d%% before the time limit" % round(100 * self.decide))
        elif dec in (None, "absent"):
            lines.append("Declared: the missing person is not on the island")
        else:
            lines.append("Declared: person %s%s" % (dec, " (track %d)" % run.declared_track if run.declared_track is not None else ""))
        lines.append("Truth: %s" % ("missing person not on the island" if tgt is None else "the missing person is person %s" % tgt))
        lines.append("Search time: %s (%d s)" % (clock(res["time"]), round(res["time"])))
        lines.append("Looks: %d (%d without a score)" % (res["looks"], res.get("no_face", 0)))
        if "people_looked" in res:
            lines.append("People looked at: %d of %d" % (res["people_looked"], res.get("n", 0)))
        if "path_m" in res:
            lines.append("Distance flown: %.0f m" % res["path_m"])
        lines.append("Tracks created: %d" % res.get("tracks", 0))
        lines.append("Probability of not on island at the end: %s" % pct(res["pi0"]))
        lk = run.looks[-1] if run.looks else None
        if lk is not None and dec not in (None, "absent"):
            lines.append("Probability of track %d after its last look: %s" % (lk["track"], pct(lk["weight_after"])))
        y = 250
        for s_ in lines:
            y = para(d, 110, y, s_, 34, 1050) + 12
        text(d, (110, 960), conditions_line(run), 26, fill=GREY)
        arr = np.asarray(im).copy()
        lastz = next((l for l in reversed(run.looks) if l.get("file")), None)
        if lastz is not None:
            arr[290:290 + 280, 1180:1180 + 280] = self._fit(self._img(run.folder / "zoom" / lastz["file"]), 280, 280)
        arr[290:290 + 280, 1500:1500 + 280] = self._fit(self.ref, 280, 280)
        im = Image.fromarray(arr)
        d = ImageDraw.Draw(im)
        text(d, (1180, 280), "Last zoom look", 24, anchor="lb")
        text(d, (1500, 280), "Reference photo", 24, anchor="lb")
        arr = np.asarray(im)
        return arr


# ---- driving -----------------------------------------------------------------------------------------------------
_R = None


def _init(args):
    global _R
    _R = Renderer(*args)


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
    ap.add_argument("--hold", type=float, default=1.5)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    run = Run(a.run)
    full0, full1 = run.ft[0] - 0.5, run.t_end
    t0 = full0 if a.start is None else a.start
    t1 = full1 if a.end is None else min(a.end, full1)
    cards = (a.start is None or t0 <= full0 + 1e-6, a.end is None or t1 >= full1 - 1e-6)
    speed = a.speed
    if speed is None:
        nl = len(run.looks)
        fixed = 3.0 + 4.0 + 2.0 + a.hold * nl
        speed = max(1.0, min(8.0, (full1 - full0) / max(a.target - fixed, 20.0)))
    out = pathlib.Path(a.out) if a.out else SIM / "ue" / "renders" / "video" / (a.run + ".mp4")
    out.parent.mkdir(parents=True, exist_ok=True)

    args = (run, speed, t0, t1, a.hold, cards)
    t_start = time.time()
    R = Renderer(*args)
    print("%s: %.1f s of search at %.2f search s per video s, %d looks, %d video frames = %.1f s" % (
        a.run, t1 - t0, speed, sum(1 for s in R.seg if s[0] == "hold"), R.total, R.total / FPS), flush=True)
    cmd = [FFMPEG, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W_, H_), "-r", str(FPS),
           "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-threads", "1",
           "-movflags", "+faststart", str(out)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    step = 60
    chunks = [(i, min(i + step, R.total)) for i in range(0, R.total, step)]
    if a.workers > 1:
        pool = mp.Pool(a.workers, initializer=_init, initargs=(args,))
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
    if a.workers > 1:
        pool.close()
    print("wrote %s: %.1f s, %.1f MB, composed in %.0f s" % (out, R.total / FPS, out.stat().st_size / 1e6, time.time() - t_start))
    return 0


if __name__ == "__main__":
    sys.exit(main())
