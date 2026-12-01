"""Figures for the proposal one-pager (vector PDF) and the slide (PNG), in one light paper style.

    python3 make_figures.py find            list candidate snapshots of the prototype search
    python3 make_figures.py all [seed step] render everything (defaults to SNAPSHOT below)

Map data (c) OpenStreetMap contributors. All sensor parameters are placeholders (see facecone.py).
"""
from __future__ import annotations

import json
import math
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager
from matplotlib.colors import LinearSegmentedColormap, to_rgba
from matplotlib.patches import Circle, FancyArrowPatch, Polygon, Rectangle

from facecone import FreeSpace, Params, Search, dprime, sample_crowd
from world import World, north_dir

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIG = ROOT / "figures"
SIM_WINDOW = dict(xlim=(-420.0, 440.0), ylim=(-200.0, 200.0))
VIEW = ((-335.0, 335.0), (-203.0, 173.0))          # 16:9 crop around the Cornell Tech campus
SLIDE_VIEW = ((-335.0, 335.0), (-178.0, 162.0))    # slightly shallower crop for the slide figure
SNAPSHOT = (74, 7)                                   # (scenario seed, step) chosen from `find`

# The slide is set in Palatino Linotype (ships with Office); the one-pager in Palatino (mathpazo).
for f in pathlib.Path("/Applications/Microsoft PowerPoint.app/Contents/Resources/DFonts").glob("pala*.ttf"):
    font_manager.fontManager.addfont(str(f))
_have = {f.name for f in font_manager.fontManager.ttflist}
SERIF = "Palatino" if "Palatino" in _have else "DejaVu Serif"
SLIDE_SERIF = "Palatino Linotype" if "Palatino Linotype" in _have else SERIF

LIGHT = dict(name="light", font=SERIF, water="#dbe7f3", land="#f6f4ee", park="#e3eed9", road="#e6e2d6",
             walk="#c3beb0", b_lo="#c9cfd8", b_hi="#7c8797", b_edge="#5d6776", text="#1f2937", sub="#4b5563",
             ped="#1f2937", out="#a3aab5", target="#c1121f", trail="#1f2937", plan="#0b6fb3",
             field=["#ffffff00", "#ffd08a77", "#ff9d2ecc", "#e8590cee", "#b02a00ff"], halo="#ffffff")
SLIDE = dict(LIGHT, font=SLIDE_SERIF)

RIVERS = ("East River  \u00b7  west channel (Manhattan side)", "East River  \u00b7  east channel (Queens side)")

# Annotations for the slide figure, in map metres: (text, point, text position, alignment).
SLIDE_CALLOUTS = (
    ("missing person", (-4.0, -99.0), (62.0, -150.0), "center"),
    ("planned path", (-73.0, -62.0), (-196.0, -18.0), "center"),
    ("region of\nuseful looks", (-178.0, -96.0), (-270.0, -58.0), "center"),
    ("ruled out", (-205.0, 57.0), (-282.0, 34.0), "center"),
    ("flown path", (-224.0, 104.0), (-150.0, 130.0), "center"),
    ("view blocked\nby a building", (112.0, 47.0), (196.0, 124.0), "center"),
)


# ---------------------------------------------------------------------------------------------
def build(seed):
    P = Params()
    w = World(**SIM_WINDOW)
    fs = FreeSpace(w, P.z_d)
    rng = np.random.default_rng(seed)
    peds = sample_crowd(w, rng)
    tgt = int(rng.integers(len(peds)))
    return P, w, fs, Search(w, fs, peds, tgt, P, np.random.default_rng(10_000 + seed))


def find(seeds=range(0, 80)):
    """Snapshots where the next planned look is the first look at the true target."""
    (x0, x1), (y0, y1) = VIEW
    inside = lambda p, m=25.0: x0 + m < p[0] < x1 - m and y0 + m < p[1] < y1 - m
    rows = []
    for seed in seeds:
        P, w, fs, s = build(seed)
        for step in range(1, 14):
            s.step_info()
            if s.pi.max() >= P.stop:
                break
            (rate, j, k), dist, pred = s.plan_info()
            if j != s.target or any(l["j"] == s.target for l in s.looks):
                continue
            seen = {l["j"] for l in s.looks}
            ruled = sum(s.pi[i + 1] < 0.2 / len(s.peds) for i in seen)
            leg, vp = dist[k], fs.cells[k]
            pts = [s.x, vp] + [l["x"] for l in s.looks] + [s.peds[s.target].state(s.t)[0]]
            if len(seen) >= 3 and ruled >= 2 and 60 < leg < 260 and all(inside(p) for p in pts):
                rows.append((seed, step, len(seen), ruled, round(float(leg)), round(s.t, 1)))
    for r in rows:
        print("seed %3d step %2d  examined %d  ruled out %d  next leg %3d m  t=%5.1f s" % r)
    return rows


# ---------------------------------------------------------------------------------------------
def draw_drone(ax, xy, size, color, edge, z=30, lw=1.0):
    a = size
    for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
        ax.plot([xy[0], xy[0] + sx * a], [xy[1], xy[1] + sy * a], color=color, lw=1.6 * lw, zorder=z,
                solid_capstyle="round")
        ax.add_patch(Circle((xy[0] + sx * a, xy[1] + sy * a), 0.52 * a, fc="none", ec=color, lw=1.3 * lw, zorder=z))
    ax.add_patch(Circle(xy, 0.42 * a, fc=color, ec=edge, lw=0.8 * lw, zorder=z + 1))


def draw_map(ax, w, T, labels=True, fs_scale=1.0, label_fs=6.6, view=VIEW, rivers=RIVERS):
    (x0, x1), (y0, y1) = view
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc=T["water"], ec="none", zorder=0))
    ax.add_patch(Polygon(w.island, closed=True, fc=T["land"], ec="none", zorder=1))
    for pk in w.parks:
        ax.add_patch(Polygon(pk, closed=True, fc=T["park"], ec="none", zorder=1.2))
    for r in w.roads:
        ax.plot(r[:, 0], r[:, 1], color=T["road"], lw=2.2 * fs_scale, zorder=1.4, solid_capstyle="round")
    for wk in w.walkways:
        ax.plot(wk[:, 0], wk[:, 1], color=T["walk"], lw=0.55 * fs_scale, zorder=1.6)
    cmap = LinearSegmentedColormap.from_list("b", [T["b_lo"], T["b_hi"]])
    for b in w.buildings:
        c = b["xy"].mean(axis=0)
        if b["on_island"] and x0 - 80 < c[0] < x1 + 80:
            ax.add_patch(Polygon(b["xy"], closed=True, fc=cmap(min(b["h"], 85.0) / 85.0), ec=T["b_edge"],
                                 lw=0.45 * fs_scale, zorder=6))
    if labels:
        kw = dict(color=T["text"], fontsize=label_fs * fs_scale, ha="center", va="center", zorder=7, alpha=0.92,
                  fontfamily=T["font"], linespacing=0.95)
        ax.text(-22, 16, "Bloomberg\nCenter", **kw)
        ax.text(-15, -70, "Tata Innovation\nCenter", **kw)
        ax.text(66, -72, "The\nHouse", **kw)
        kw.update(color=T["sub"], fontsize=1.12 * label_fs * fs_scale, fontstyle="italic", alpha=0.85)
        ax.text(x0 + 0.5 * (x1 - x0), y1 - 13, rivers[0], **kw)
        ax.text(x0 + 0.37 * (x1 - x0), y0 + 9, rivers[1], **kw)


def field_image(s, w, P, cell=2.0):
    fs2 = FreeSpace(w, P.z_d, cell=cell)
    keep, s.fs = s.fs, fs2
    F = s.field(weighted=True)
    s.fs = keep
    return F


def draw_snapshot(ax, s, w, P, T, plan, fs_scale=1.0, callouts=None, big=True, label_fs=6.6, view=VIEW,
                  rivers=RIVERS, bar=None, north=None):
    (x0, x1), (y0, y1) = view
    (rate, j_next, k_next), dist, pred = plan
    draw_map(ax, w, T, fs_scale=fs_scale, label_fs=label_fs, view=view, rivers=rivers)
    # information field: expected entropy reduction of one look from each point, at the current time
    F = field_image(s, w, P)
    vmax = 1.08 * np.nanmax(F) if np.any(F > 0) else 1.0
    cmap = LinearSegmentedColormap.from_list("f", [to_rgba(c) for c in T["field"]])
    ax.imshow(np.nan_to_num(F), extent=(*w.xlim, *w.ylim), origin="lower", cmap=cmap, vmin=0.0, vmax=vmax,
              interpolation="bicubic", zorder=3)
    n = len(s.peds)
    seen = {l["j"] for l in s.looks}
    # flown path and past looks
    tr = np.array(s.trail)
    ax.plot(tr[:, 0], tr[:, 1], color=T["trail"], lw=(1.5 if big else 1.1) * fs_scale, alpha=0.9, zorder=20, solid_capstyle="round",
            solid_joinstyle="round")
    for l in s.looks[:-1]:
        ax.plot([l["x"][0], l["ped"][0]], [l["x"][1], l["ped"][1]], color=T["trail"], lw=0.5 * fs_scale, alpha=0.35,
                zorder=19)
        ax.add_patch(Circle(l["x"], 2.6 if big else 2.0, fc=T["trail"], ec="none", zorder=21))
    # pedestrians
    R = 4.3 if big else 3.8
    for i, p in enumerate(s.peds):
        xy, hd = p.state(s.t)
        out = (i in seen) and s.pi[i + 1] < 0.2 / n and i != s.target
        col = T["target"] if i == s.target else (T["out"] if out else T["ped"])
        tip = xy + (24.0 if i == s.target else 15.0) * np.array([math.cos(hd), math.sin(hd)])
        ax.add_patch(FancyArrowPatch(xy, tip, arrowstyle="-|>", mutation_scale=7 * fs_scale, lw=1.0 * fs_scale,
                                     color=col, zorder=24, shrinkA=0, shrinkB=0))
        ax.add_patch(Circle(xy, R, fc=col, ec=T["halo"], lw=0.7 * fs_scale, zorder=25))
        if out:
            c = 0.52 * R
            for sgn in (1, -1):
                ax.plot([xy[0] - c, xy[0] + c], [xy[1] - sgn * c, xy[1] + sgn * c], color=T["halo"],
                        lw=1.0 * fs_scale, zorder=26, solid_capstyle="round")
        if i == s.target:
            ax.add_patch(Circle(xy, R + 5.0, fc="none", ec=col, lw=1.3 * fs_scale, zorder=25))
    # current look
    cur = s.looks[-1]
    ax.plot([s.x[0], cur["ped"][0]], [s.x[1], cur["ped"][1]], color=T["plan"], lw=1.5 * fs_scale, zorder=26)
    # next leg, to where the target's face cone WILL be
    path = s.fs.path(pred, k_next)
    ax.plot(path[:, 0], path[:, 1], color=T["plan"], lw=1.9 * fs_scale, ls=(0, (4, 2.4)), zorder=27)
    ax.add_patch(FancyArrowPatch(path[-2] if len(path) > 1 else s.x, path[-1], arrowstyle="-|>",
                                 mutation_scale=13 * fs_scale, color=T["plan"], lw=0, zorder=27, shrinkA=0, shrinkB=0))
    t_arr = s.t + dist[k_next] / P.v_d
    gxy, ghd = s.peds[j_next].state(t_arr)
    nxy, _ = s.peds[j_next].state(s.t)
    ax.plot([nxy[0], gxy[0]], [nxy[1], gxy[1]], color=T["target"], lw=1.0 * fs_scale, ls=":", zorder=23)
    if np.hypot(*(gxy - nxy)) > 2.5 * (R + 5.0):       # ghost of the predicted position, if it reads clearly
        ax.add_patch(Circle(gxy, R, fc="none", ec=T["target"], lw=1.2 * fs_scale, ls=(0, (2, 1.4)), zorder=25))
    ax.plot([path[-1][0], gxy[0]], [path[-1][1], gxy[1]], color=T["plan"], lw=0.9 * fs_scale, ls=":", zorder=26)
    draw_drone(ax, s.x, 7.5 if big else 5.0, T["text"], T["halo"], lw=1.0 if big else 0.55)
    info = dict(t=s.t, t_arr=t_arr, target_now=nxy, target_then=gxy, vp=path[-1], cur_ped=cur["ped"],
                looks=len(s.looks), ruled=sum((i in seen) and s.pi[i + 1] < 0.2 / n for i in range(n)))
    # scale bar and north arrow
    bx, by = bar or (x1 - 128, y0 + 24)
    ax.plot([bx, bx + 100], [by, by], color=T["text"], lw=1.6 * fs_scale, zorder=40, solid_capstyle="butt")
    ax.text(bx + 50, by + 5, "100 m", color=T["text"], fontsize=6.6 * fs_scale, ha="center", va="bottom", zorder=40,
            fontfamily=T["font"])
    nd = north_dir()
    a0 = np.array(north or (bx - 50.0, by - 11.0))
    ax.add_patch(FancyArrowPatch(a0, a0 + 24 * nd, arrowstyle="-|>", mutation_scale=9 * fs_scale, color=T["text"],
                                 lw=1.1 * fs_scale, zorder=40, shrinkA=0, shrinkB=0))
    ax.text(*(a0 + 31 * nd), "N", color=T["text"], fontsize=6.6 * fs_scale, ha="center", va="center", zorder=40,
            fontfamily=T["font"])
    ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.set_aspect("equal"); ax.axis("off")
    for text, xy, xytext, ha in (callouts or ()):
        ann = ax.annotate(text, xy=xy, xytext=xytext, ha=ha, va="center", color=T["text"], zorder=60,
                          fontsize=7.4 * fs_scale, fontfamily=T["font"], linespacing=1.05,
                          arrowprops=dict(arrowstyle="-", color=T["text"], lw=0.6 * fs_scale, shrinkA=2, shrinkB=3))
        ann.set_path_effects([pe.withStroke(linewidth=2.4 * fs_scale, foreground=T["halo"])])
    return info


# ---------------------------------------------------------------------------------------------
def draw_cone(ax, P, T, fs_scale=1.0, long_labels=True, far_y=31.5):
    """Side view of one face cone: d' in the vertical plane straight ahead of the face."""
    rho = np.linspace(0.5, 190, 620)
    z = np.linspace(0.2, 60, 300)
    Rr, Zz = np.meshgrid(rho, z)

    def dfield(p):
        out = np.zeros_like(Rr)
        for i, zz in enumerate(z):
            out[i] = dprime(p, np.stack([rho, np.zeros_like(rho)], -1), np.zeros(2), 0.0, z_d=float(zz))
        return out

    D = dfield(P)
    cmap = LinearSegmentedColormap.from_list("f", [to_rgba(c) for c in T["field"]])
    ax.set_facecolor("#ffffff")
    ax.imshow(0.5 * D * D, extent=(rho[0], rho[-1], z[0], z[-1]), origin="lower", aspect="auto", cmap=cmap,
              vmin=0, vmax=0.5 * P.dprime_max ** 2 * 0.62, interpolation="bilinear", zorder=1)
    # edge of a useful look (d' = 2) under three conditions: line-of-sight jitter per exposure
    ax.contour(Rr, Zz, dfield(Params(jitter=25e-6)), levels=[2.0], colors=[T["plan"]],
               linewidths=0.9 * fs_scale, linestyles=[(0, (4, 2))], zorder=3)
    ax.contour(Rr, Zz, D, levels=[2.0], colors=[T["text"]], linewidths=1.15 * fs_scale, zorder=3)
    ax.contour(Rr, Zz, dfield(Params(jitter=100e-6)), levels=[2.0], colors=[T["target"]],
               linewidths=1.0 * fs_scale, linestyles=[(0, (1.2, 1.2))], zorder=3)
    ax.axvspan(0, P.keepout, color=T["sub"], alpha=0.22, lw=0, zorder=2)
    ax.axhspan(0, P.z_min, color=T["sub"], alpha=0.22, lw=0, zorder=2)        # below the minimum altitude
    ax.plot([0, 0], [0, 1.45], color=T["target"], lw=2.2 * fs_scale, zorder=6, solid_capstyle="round")
    ax.plot([0.0], [P.head_h], marker="o", ms=4.0 * fs_scale, color=T["target"], zorder=7, clip_on=False)
    Dok = np.where((Zz >= P.z_min) & (Rr >= P.keepout), D, -1.0)              # best look the drone may take
    best = np.unravel_index(np.argmax(Dok), D.shape)
    bx, bz = Rr[best], Zz[best]
    ax.plot([0, bx], [P.head_h, bz], color=T["text"], lw=0.7 * fs_scale, ls=":", zorder=5)
    ax.plot([bx], [bz], marker="X", ms=5.0 * fs_scale, color=T["text"], zorder=8, mec=T["halo"], mew=0.5)
    kw = dict(color=T["text"], fontsize=6.3 * fs_scale, zorder=9, fontfamily=T["font"], linespacing=1.05)
    if long_labels:
        ax.text(15, 53.0, "too steep:\nface foreshortened", ha="left", va="center", **kw)
        ax.text(187, 50.5, "too far:\ntoo few pixels", ha="right", va="center", **kw)
        ax.annotate("best look", xy=(bx, bz), xytext=(bx + 33, bz + 16.5), ha="left", va="center", **kw,
                    arrowprops=dict(arrowstyle="-", color=T["text"], lw=0.7 * fs_scale, shrinkA=1, shrinkB=3))
    else:
        ax.text(15, 54.0, "too steep", ha="left", va="center", **kw)
        ax.text(187, far_y, "too far", ha="right", va="center", **kw)
    ax.text(P.keepout / 2, 30, "keep-out", rotation=90, ha="center", va="center", **kw)
    ax.set_xlim(0, 190); ax.set_ylim(0, 60)
    ax.set_xticks([0, 50, 100, 150]); ax.set_yticks([0, 20, 40, 60])
    ax.set_xlabel("distance ahead of the face (m)", color=T["text"], fontsize=6.6 * fs_scale, labelpad=1.5,
                  fontfamily=T["font"])
    ax.set_ylabel("camera height (m)", color=T["text"], fontsize=6.6 * fs_scale, labelpad=1.5, fontfamily=T["font"])
    ax.tick_params(colors=T["sub"], labelsize=5.8 * fs_scale, length=2, width=0.5, pad=1.5)
    for lab in ax.get_xticklabels() + ax.get_yticklabels():
        lab.set_fontfamily(T["font"])
    for sp in ax.spines.values():
        sp.set_color(T["sub"]); sp.set_linewidth(0.5)
    hs = [plt.Line2D([], [], color=T["plan"], lw=0.9 * fs_scale, ls=(0, (4, 2)), label="calm, bright"),
          plt.Line2D([], [], color=T["text"], lw=1.15 * fs_scale, label="nominal"),
          plt.Line2D([], [], color=T["target"], lw=1.0 * fs_scale, ls=(0, (1.2, 1.2)), label="gusty or dim")]
    lg = ax.legend(handles=hs, loc="upper right", bbox_to_anchor=(0.735 if long_labels else 0.995, 0.995),
                   frameon=False, handlelength=1.9,
                   labelspacing=0.22, borderpad=0.15, handletextpad=0.5,
                   title="edge of a useful look" if long_labels else None,
                   prop={"family": T["font"], "size": 5.7 * fs_scale})
    if long_labels:
        lg.get_title().set_color(T["text"]); lg.get_title().set_fontfamily(T["font"])
        lg.get_title().set_fontsize(5.7 * fs_scale)
    lg._legend_box.align = "left"
    for t in lg.get_texts():
        t.set_color(T["text"])


def mc_stats():
    res = json.loads((ROOT / "data" / "prototype_mc.json").read_text())
    out = {"n": len(res)}
    for key in ("info", "nearest", "patrol"):
        t = np.array([r[key]["time"] if r[key]["correct"] else np.inf for r in res])
        out[key] = {"median": float(np.median(np.where(np.isfinite(t), t, 900.0))),
                    "found": float(np.isfinite(t).mean()),
                    "wrong": float(np.mean([r[key]["declared"] and not r[key]["correct"] for r in res])),
                    "times": t}
    return out


def draw_cdf(ax, T, fs_scale=1.0, short=False):
    st = mc_stats()
    names = (("ours", 0.865), ("nearest first", 0.675), ("fixed route", 0.30)) if short else \
            (("information-driven (ours)", 0.875), ("nearest person first", 0.70), ("pre-assigned route", 0.25))
    styles = (("info", T["target"], "-", 1.6), ("nearest", T["plan"], (0, (4, 2)), 1.1),
              ("patrol", T["sub"], (0, (1.2, 1.2)), 1.1))
    tt = np.linspace(0, 900, 451)
    for (key, col, ls, lw), (lab, ylab) in zip(styles, names):
        t = st[key]["times"]
        ax.plot(tt, [(t <= x).mean() for x in tt], color=col, ls=ls, lw=lw * fs_scale)
        ax.text(885, ylab, lab, color=col, fontsize=5.7 * fs_scale, ha="right", va="center", fontfamily=T["font"])
    ax.set_xlim(0, 900); ax.set_ylim(0, 1.0)
    ax.set_xticks([0, 300, 600, 900]); ax.set_yticks([0, 0.5, 1.0])
    ax.set_xlabel("time (s)", color=T["text"], fontsize=6.6 * fs_scale, labelpad=1.5, fontfamily=T["font"])
    ax.set_ylabel("fraction identified", color=T["text"], fontsize=6.6 * fs_scale, labelpad=1.5, fontfamily=T["font"])
    ax.tick_params(colors=T["sub"], labelsize=5.8 * fs_scale, length=2, width=0.5, pad=1.5)
    for lab in ax.get_xticklabels() + ax.get_yticklabels():
        lab.set_fontfamily(T["font"])
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color(T["sub"]); ax.spines[sp].set_linewidth(0.5)
    return st["n"]


# ---------------------------------------------------------------------------------------------
def snapshot_state(seed, step):
    P, w, fs, s = build(seed)
    for _ in range(step):
        s.step_info()
    return P, w, fs, s, s.plan_info()


SLIDE_FIG_W = 5.60            # inches; make_slide.py places the figure at this width


def render_slide_figure(P, w, s, plan, callouts=None):
    """Fig. 1 of the slide: (a) map snapshot, (b) region of useful looks, (c) time to identify."""
    T = SLIDE
    (x0, x1), (y0, y1) = SLIDE_VIEW
    W = SLIDE_FIG_W
    h_map = W * (y1 - y0) / (x1 - x0)
    h_low, gap = 1.60, 0.11                        # lower panels (title strip, axes, tick labels), gap
    H = h_map + gap + h_low
    fig = plt.figure(figsize=(W, H))
    ax = fig.add_axes([0.0, (h_low + gap) / H, 1.0, h_map / H])
    info = draw_snapshot(ax, s, w, P, T, plan, fs_scale=1.10, callouts=callouts, view=SLIDE_VIEW,
                         rivers=("East River", "East River"), bar=(x0 + 20.0, y0 + 15.0),
                         north=(x0 + 142.0, y0 + 9.0))
    lab = dict(fontsize=10.0, fontweight="bold", color=T["text"], fontfamily=T["font"], va="top")
    ax.text(0.010, 0.975, "(a)", transform=ax.transAxes, zorder=70, **lab).set_path_effects(
        [pe.withStroke(linewidth=2.5, foreground=T["halo"])])
    pw = (W - 0.26) / 2.0                          # width of each lower panel, with a 0.26 in gutter
    ml, mr, mb, mt = 0.50, 0.13, 0.35, 0.25        # margins inside a lower panel, inches
    titles = ("Region of useful looks (side view)", "Time to identify, 300 random crowds")
    for k, (px, title) in enumerate(zip((0.0, pw + 0.26), titles)):
        a2 = fig.add_axes([(px + ml) / W, mb / H, (pw - ml - mr) / W, (h_low - mb - mt) / H])
        if k == 0:
            draw_cone(a2, P, T, fs_scale=1.30, long_labels=False, far_y=26.0)
        else:
            draw_cdf(a2, T, fs_scale=1.30, short=True)
        fig.text(px / W, (h_low - 0.02) / H, "(%s)" % "bc"[k], **lab)
        fig.text((px + 0.27) / W, (h_low - 0.035) / H, title, fontsize=8.8, color=T["text"], fontfamily=T["font"],
                 va="top")
    fig.savefig(FIG / "fig_slide.png", dpi=400, facecolor="#ffffff")
    plt.close(fig)
    return info


def render_all(seed, step):
    FIG.mkdir(exist_ok=True)
    P, w, fs, s, plan = snapshot_state(seed, step)

    info = render_slide_figure(P, w, s, plan, callouts=SLIDE_CALLOUTS if (seed, step) == (74, 7) else None)

    # --- one-pager figure (light, vector) --------------------------------------------------------
    W, H = 7.5, 1.72
    fig = plt.figure(figsize=(W, H))
    hw = (H * (VIEW[0][1] - VIEW[0][0]) / (VIEW[1][1] - VIEW[1][0])) / W      # map panel keeps the 16:9 crop
    ax = fig.add_axes([0.0, 0.0, hw, 1.0])
    draw_snapshot(ax, s, w, P, LIGHT, plan, fs_scale=0.92, big=False, label_fs=4.9)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.text(0.008, 0.985, "(a)", transform=ax.transAxes, fontsize=7.5, fontweight="bold", va="top",
            color=LIGHT["text"], fontfamily=SERIF, zorder=50)
    x2 = hw + 0.052
    ax2 = fig.add_axes([x2, 0.205, 0.262, 0.755])
    draw_cone(ax2, P, LIGHT, fs_scale=0.90, long_labels=False)
    fig.text(x2 - 0.046, 0.985, "(b)", fontsize=7.5, fontweight="bold", va="top", color=LIGHT["text"], fontfamily=SERIF)
    x3 = x2 + 0.262 + 0.058
    ax3 = fig.add_axes([x3, 0.205, 0.975 - x3, 0.755])
    n_mc = draw_cdf(ax3, LIGHT, fs_scale=0.90)
    fig.text(x3 - 0.050, 0.985, "(c)", fontsize=7.5, fontweight="bold", va="top", color=LIGHT["text"], fontfamily=SERIF)
    fig.savefig(FIG / "fig_overview.pdf")
    fig.savefig(FIG / "fig_overview_preview.png", dpi=220)
    plt.close(fig)

    st = mc_stats()
    for k in ("info", "nearest", "patrol"):
        st[k].pop("times")
    meta = dict(seed=seed, step=step, n_mc=n_mc, n_peds=len(s.peds), mc=st,
                **{k: (v.tolist() if isinstance(v, np.ndarray) else float(v)) for k, v in info.items()})
    (FIG / "snapshot_meta.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "find":
        find()
    else:
        seed, step = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 else SNAPSHOT
        render_all(seed, step)
