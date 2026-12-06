"""Figures for the report (task M7): each sensor dependency of MODEL_SPEC.md section 10 as measured points with the
model's curve over them.

    sim/.venv/bin/python report/src/make_figures.py                         every figure, from the tables in sim/data/
    sim/.venv/bin/python report/src/make_figures.py --tables sim/data/mac_2dec
    sim/.venv/bin/python report/src/make_figures.py --only pose,fog

Points are campaign tables (means over people, bars: one standard error; for shares, the Wilson interval of one
standard error). Curves are the laws of sim/model/sensors.py with the numbers of sim/model/params.py, not a fit made
here. Writes report/figures/<name>.pdf and .png, and report/figures/numbers.json with what each figure shows in numbers.

Where each figure's points come from:
    resolution, pose, fog, smear     campaign A, face_scores.csv in the tables folder
    detection                        campaign B, detector_hits.csv; the searches with Unreal in the loop,
                                     sim/data/closed_loop/*.detections.csv
    pixel                            campaign B: where the model puts a person in the frame against their outline
    sight                            sim/data/los_pairs.csv, written by tests/verify_los.py
    wind                             the quadrotor of sim/model/quadrotor.py flown here (about a minute)
    cone                             no points: the face law around one walking person
    search, conditions               the experiments of sim/model/experiments.py, sim/data/experiments/*.jsonl; the
                                     bounds from report/figures/analysis.json and informed_time.json, which
                                     report/src/analysis_numbers.py writes (run it first)
"""
import argparse
import csv
import json
import math
import pathlib
import sys
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager

ROOT = pathlib.Path(__file__).resolve().parent.parent
SIM = ROOT.parent / "sim"
FIG = ROOT / "figures"
sys.path[:0] = [str(SIM / "model")]
import quadrotor as Q  # noqa: E402
import sensors as S  # noqa: E402
import fit_sensors as F  # noqa: E402
from params import Conditions, Params  # noqa: E402

P = Params()
TH = [getattr(P, k) for k in F.NAMES]              # the face law's numbers, in the order fit_sensors.d_model takes

_have = {f.name for f in font_manager.fontManager.ttflist}
SERIF = next((f for f in ("Palatino", "Palatino Linotype", "TeX Gyre Pagella", "DejaVu Serif") if f in _have), "serif")
plt.rcParams.update({
    "font.family": SERIF, "font.size": 8, "mathtext.fontset": "cm", "axes.linewidth": 0.6, "axes.spines.top": False,
    "axes.spines.right": False, "axes.labelsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7, "xtick.major.width": 0.6,
    "ytick.major.width": 0.6, "xtick.major.size": 2.5, "ytick.major.size": 2.5, "legend.fontsize": 7, "legend.frameon": False,
    "lines.linewidth": 1.2, "lines.markersize": 4.5, "pdf.fonttype": 42, "savefig.dpi": 300, "figure.dpi": 150})
INK, SUB = "#191919", "#666666"
SEQ = {2: ("#519ced", "#0e3d7e"), 3: ("#84b9f3", "#257de0", "#0e3d7e"), 4: ("#84b9f3", "#338ced", "#1b64be", "#0e3d7e"),
       5: ("#9dc8f7", "#519ced", "#257de0", "#1757ac", "#0e3d7e")}      # one hue, light to dark, for ordered series
CAT = ("#257de0", "#f47230", "#00b894")              # unordered series; validated for colour-blind separation
MARK = ("o", "s", "^", "D", "v")
ONE, TWO = (3.4, 2.5), (6.9, 2.6)                    # figure sizes [in]: one column, two panels across the page
numbers = {}


# ---- tables ----------------------------------------------------------------------------------------------------
def face_table(folder):
    rows = F.read(folder / "face_scores.csv")
    for r in rows:
        r["z"] = (float(r["s_genuine"]) - P.mu0) / P.sigma0 if r["face_found"] == "1" else float("nan")
    return rows


def cell(rows, **want):
    """Rows whose columns equal the wanted values (numbers compared as numbers)."""
    def ok(r):
        for k, v in want.items():
            x = r.get(k, "")
            if isinstance(v, (int, float)):
                if x == "" or abs(float(x) - v) > 1e-6 * max(1.0, abs(v)):
                    return False
            elif callable(v):
                if not v(x):
                    return False
            elif x != v:
                return False
        return True
    return [r for r in rows if ok(r)]


def stat(sel):
    """Mean score z over the rows where a face was found, its standard error, and the share with a face found."""
    z = np.array([r["z"] for r in sel])
    z = z[np.isfinite(z)]
    if len(z) < 2:
        return float("nan"), float("nan"), len(z) / max(len(sel), 1)
    return float(z.mean()), float(z.std(ddof=1) / math.sqrt(len(z))), len(z) / len(sel)


def law(n_e0, pix=12.0, blur=0.0, yaw=0.0, elev=20.0, c_rel=1.0, light=0):
    """The face law on table columns (see fit_sensors.d_model); light: 0 lit as the reference photo, 1 dusk, 2 sun elsewhere."""
    a = np.broadcast_arrays(*(np.asarray(x, float) for x in (n_e0, pix, blur, yaw, elev, c_rel, light)))
    return F.d_model(TH, *a, P)


def points(ax, x, st, color, marker, label=None, hollow=False):
    y, e = np.array([s[0] for s in st]), np.array([s[1] for s in st])
    ax.errorbar(x, y, yerr=e, fmt=marker, color=color, mfc="white" if hollow else color, mec=color if hollow or marker in "x+" else "white",
                mew=0.9 if hollow else 0.5, ecolor=color, elinewidth=0.7, capsize=0, label=label, zorder=4, linestyle="none")


def wilson(k, n, z=1.0):
    """A share k of n: the share, and how far its Wilson interval of z standard errors reaches below and above it."""
    if n == 0:
        return float("nan"), 0.0, 0.0
    p = k / n
    mid = (p + z * z / (2.0 * n)) / (1.0 + z * z / n)
    half = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / (1.0 + z * z / n)
    return p, max(p - (mid - half), 0.0), max(mid + half - p, 0.0)


def shares(ax, x, ws, color, marker, label=None, hollow=False, line=False):
    """Points for shares with their Wilson intervals; ws: [(share, below, above)]."""
    y = np.array([w[0] for w in ws])
    ax.errorbar(x, y, yerr=[[w[1] for w in ws], [w[2] for w in ws]], fmt=marker, color=color, mfc="white" if hollow else color,
                mec=color if hollow else "white", mew=0.9 if hollow else 0.5, ecolor=color, elinewidth=0.7, capsize=0,
                label=label, zorder=4, linestyle="-" if line else "none", lw=0.8)


def finish(fig, name, note):
    FIG.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG / (name + ".pdf"), bbox_inches="tight", pad_inches=0.02)
    fig.savefig(FIG / (name + ".png"), bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)
    numbers[name] = note
    print("%-16s %s" % (name, json.dumps(note)[:150]))


def agree(pairs):
    """Share of (measured, law) pairs with the law within 20 % of the measurement, where the measurement is d0 or more."""
    p = [(m, l) for m, l in pairs if np.isfinite(m) and m >= P.d0]
    return {"points_worth_a_look": len(p), "law_within_20pct": int(sum(abs(l - m) <= 0.2 * m for m, l in p))}


# ---- figures ---------------------------------------------------------------------------------------------------
def fig_resolution(rows):
    """Range: the face score against the eye spacing in pixels, which is what range sets."""
    pose = cell(rows, block="pose", elev_deg=20)
    levels = sorted({float(r["n_e0"]) for r in pose})
    fig, ax = plt.subplots(figsize=ONE)
    xs = np.geomspace(2.5, 140.0, 200)
    pairs = []
    for (yaw, col, mk) in zip((0, 60, 90), SEQ[3][::-1], MARK):
        st = [stat(cell(pose, yaw_deg=yaw, n_e0=lv)) for lv in levels]
        ax.plot(xs, law(xs, yaw=yaw), color=col, zorder=3)
        points(ax, levels, st, col, mk, label="%d° off the face" % yaw if yaw else "face-on")
        pairs += [(s[0], float(law(lv, yaw=yaw))) for s, lv in zip(st, levels)]
    spot = sorted(cell(rows, block="spot"), key=lambda r: float(r["range_m"]))
    for rg in sorted({float(r["range_m"]) for r in spot}):
        sel = cell(spot, range_m=rg)
        points(ax, [float(sel[0]["n_e0"])], [stat(sel)], INK, "x", label="at true range" if rg == 30.0 else None)
    ax.set_xscale("log")
    ax.set_xticks([3, 6, 12, 24, 48, 96], labels=["3", "6", "12", "24", "48", "96"])
    ax.minorticks_off()
    ax.set_xlabel("eye spacing in the frame, face-on $n_e$ (pixels)")
    ax.set_ylabel("score separation $d'$")
    ax.set_ylim(0, 14.5)
    ax.axhline(P.d0, color=SUB, lw=0.6, ls=(0, (4, 3)), zorder=1)
    ax.text(125, P.d0 + 0.25, "$d_0$", color=SUB, ha="right", va="bottom", fontsize=7)
    top = ax.secondary_xaxis("top", functions=(lambda n: F.B_E / (P.iota * np.maximum(n, 1e-9)), lambda r: F.B_E / (P.iota * np.maximum(r, 1e-9))))
    top.set_xticks([1600, 800, 400, 200, 100, 50], labels=["1600", "800", "400", "200", "100", "50"])
    top.minorticks_off()
    top.set_xlabel("range at full zoom, still air, midday (m)")
    ax.legend(loc="upper left", handletextpad=0.3, borderaxespad=0.2)
    finish(fig, "resolution", dict(agree(pairs), n50=P.n50, m=P.m_res, d_max=P.d_max))


def fig_pose(rows):
    """Angle to the face and head tilt: the score against yaw and against camera elevation."""
    pose = cell(rows, block="pose", n_e0=lambda x: float(x) >= 24.0)
    yaws = sorted({float(r["yaw_deg"]) for r in pose})
    elevs = sorted({float(r["elev_deg"]) for r in pose})
    fig, (a, b) = plt.subplots(1, 2, figsize=TWO, sharey=True)
    pairs = []
    xs = np.linspace(0.0, 155.0, 400)
    for e, col, mk in zip(elevs, SEQ[5][::-1], MARK):
        st = [stat(cell(pose, yaw_deg=y, elev_deg=e)) for y in yaws]
        a.plot(xs, law(48.0, yaw=xs, elev=e), color=col, zorder=3)
        points(a, yaws, st, col, mk, label="%d°" % e)
        pairs += [(s[0], float(law(48.0, yaw=y, elev=e))) for s, y in zip(st, yaws)]
    a.set_xlabel("yaw of the camera off the face $\\alpha$ (degrees)")
    a.set_ylabel("score separation $d'$")
    a.set_xticks(range(0, 151, 30))
    a.set_ylim(0, 14.5)
    a.legend(title="camera elevation $\\varepsilon$", title_fontsize=7, loc="upper right", ncols=2, columnspacing=1.0, handletextpad=0.2)
    a.text(0.0, 1.02, "(a)", transform=a.transAxes, fontsize=8, va="bottom")
    xe = np.linspace(5.0, 65.0, 200)
    sel_y = [y for y in (0.0, 60.0, 90.0, 105.0) if y in yaws]
    for y, col, mk in zip(sel_y, SEQ[4][::-1], MARK):
        st = [stat(cell(pose, yaw_deg=y, elev_deg=e)) for e in elevs]
        b.plot(xe, law(48.0, yaw=y, elev=xe), color=col, zorder=3)
        points(b, elevs, st, col, mk, label="%d°" % y)
    b.set_xlabel("elevation of the camera above the face $\\varepsilon$ (degrees)")
    b.set_xticks([10, 20, 30, 45, 60])
    b.legend(title="yaw $\\alpha$", title_fontsize=7, loc="upper right", ncols=2, columnspacing=1.0, handletextpad=0.2)
    b.text(0.0, 1.02, "(b)", transform=b.transAxes, fontsize=8, va="bottom")
    fig.subplots_adjust(wspace=0.08)
    finish(fig, "pose", dict(agree(pairs), sigma_alpha=P.sigma_alpha, eps0=P.eps0, sigma_eps=P.sigma_eps, alpha_max=P.alpha_max))


def native_pix(r):
    """Pixel angle [urad] of the crop campaign A renders at true range r: the camera's own, or 1024 px across 0.6 m."""
    return 1e6 * np.maximum(P.iota, 0.6 / np.asarray(r, float) / 1024.0)


def fig_fog(rows):
    """Visibility and light: the score against range in three fogs, and at midday against dusk."""
    fog = cell(rows, block="fog", yaw_deg=0)
    fig, (a, b) = plt.subplots(1, 2, figsize=TWO, sharey=True)
    rs = np.linspace(30.0, 200.0, 200)
    pairs = []
    for V, col, mk in zip((10000.0, 1000.0, 300.0), SEQ[3][::-1], MARK):
        rg = sorted({float(r["range_m"]) for r in cell(fog, visibility_m=V)})
        st = [stat(cell(fog, visibility_m=V, range_m=x)) for x in rg]
        pix = native_pix(rs)
        a.plot(rs, law(F.B_E / (1e-6 * pix * rs), pix, c_rel=S.c_rel(rs, V, P.K_s)), color=col, zorder=3)
        points(a, rg, st, col, mk, label="%s" % ("10 km" if V == 10000 else "1 km" if V == 1000 else "300 m"))
        pairs += [(s[0], float(law(F.B_E / (1e-6 * native_pix(x) * x), native_pix(x), c_rel=S.c_rel(x, V, P.K_s)))) for s, x in zip(st, rg)]
    a.set_xlabel("range (m)")
    a.set_ylabel("score separation $d'$")
    a.set_ylim(0, 14.5)
    a.legend(title="visibility", title_fontsize=7, loc="lower left", handletextpad=0.2)
    a.text(0.0, 1.02, "(a) midday, face-on", transform=a.transAxes, fontsize=8, va="bottom")
    dusk = cell(rows, block="dusk", wind_m_s=-1.0)                 # dusk light alone: no smear added
    for yaw, col, mk in zip((0, 30, 60), SEQ[3][::-1], MARK):
        rg = sorted({float(r["range_m"]) for r in cell(dusk, yaw_deg=yaw)})
        st = [stat(cell(dusk, yaw_deg=yaw, range_m=x)) for x in rg]
        pix = np.array([float(cell(dusk, yaw_deg=yaw, range_m=x)[0]["pixel_urad"]) for x in rg])
        pl = np.interp(rs, rg, pix)
        b.plot(rs, law(F.B_E / (1e-6 * pl * rs), pl, yaw=yaw, light=1), color=col, zorder=3)
        b.plot(rs, law(F.B_E / (1e-6 * pl * rs), pl, yaw=yaw, light=0), color=col, lw=0.8, ls=(0, (4, 3)), zorder=2)
        points(b, rg, st, col, mk, label="%d°" % yaw)
        pairs += [(s[0], float(law(F.B_E / (1e-6 * p_ * x), p_, yaw=yaw, light=1))) for s, x, p_ in zip(st, rg, pix)]
    b.set_xlabel("range (m)")
    b.legend(title="yaw $\\alpha$", title_fontsize=7, loc="lower left", handletextpad=0.2)
    b.text(0.0, 1.02, "(b) dusk, no smear; dashed: the law at midday", transform=b.transAxes, fontsize=8, va="bottom")
    fig.subplots_adjust(wspace=0.08)
    finish(fig, "fog_light", dict(agree(pairs), a_f=P.a_f, g_dusk=P.g_dusk, K_s=P.K_s))


def fig_smear(rows):
    """Robot velocity and wind: the score against the drone's speed across the line of sight, and against wind."""
    sp = cell(rows, block="speed", yaw_deg=0)
    if not sp:
        print("smear            skipped: the table has no speed rows (rerun campaign A)")
        return
    fig, (a, b) = plt.subplots(1, 2, figsize=TWO, sharey=True)
    pairs = []
    vs = np.linspace(0.0, 16.5, 300)
    for light, te, ls, hollow in (("midday", P.t_e("midday"), "-", False), ("dusk", P.t_e("dusk"), (0, (4, 2)), True)):
        for rg, col, mk in zip((40.0, 80.0, 160.0), SEQ[3][::-1], MARK):
            sel = cell(sp, light=light, range_m=rg)
            if light == "dusk":                                     # speed 0 at dusk is the calm-air row of the dusk block
                sel = sel + [dict(r, v_perp_m_s="0.0") for r in cell(rows, block="dusk", yaw_deg=0, wind_m_s=0.0, walking="0", range_m=rg)]
            v = sorted({float(r["v_perp_m_s"]) for r in sel})
            st = [stat(cell(sel, v_perp_m_s=x)) for x in v]
            pix, cr = float(sel[0]["pixel_urad"]), float(sel[0]["c_rel"])  # midday rows are seen through 10 km air, dusk rows through clear air
            blur = 1e6 * np.hypot(P.shake * te, vs * te / rg)
            a.plot(vs, law(F.B_E / (1e-6 * pix * rg), pix, blur, c_rel=cr, light=int(light == "dusk")), color=col, ls=ls, zorder=3)
            points(a, v, st, col, mk, hollow=hollow, label=("%d m" % rg) if light == "midday" else None)
            pairs += [(s[0], float(law(F.B_E / (1e-6 * pix * rg), pix, 1e6 * math.hypot(P.shake * te, x * te / rg), c_rel=cr, light=int(light == "dusk"))))
                      for s, x in zip(st, v)]
    a.set_xlabel("drone speed across the line of sight $v_\\perp$ (m/s)")
    a.set_ylabel("score separation $d'$")
    a.set_ylim(0, 14.5)
    first = a.legend(title="range", title_fontsize=7, loc="upper right", handletextpad=0.2)
    a.add_artist(first)
    key = [plt.Line2D([], [], color=INK, ls=ls, marker="o", ms=4.5, mfc="white" if hollow else INK, mec=INK if hollow else "white", mew=0.9 if hollow else 0.5,
                      label="%s, exposure %g ms" % (light, 1e3 * P.t_e(light)))
           for light, ls, hollow in (("midday", "-", False), ("dusk", (0, (4, 2)), True))]
    a.legend(handles=key, loc="center right", bbox_to_anchor=(1.0, 0.36), handlelength=2.6, handletextpad=0.4)
    a.set_xticks([0, 2, 4, 8, 12, 16])
    a.text(0.0, 1.02, "(a) drone flying past", transform=a.transAxes, fontsize=8, va="bottom")
    ws = np.linspace(0.0, 10.5, 200)
    for light, te, ls, hollow in (("midday", P.t_e("midday"), "-", False), ("dusk", P.t_e("dusk"), (0, (4, 2)), True)):
        for rg, col, mk in zip((40.0, 80.0, 160.0), SEQ[3][::-1], MARK):
            if light == "dusk":
                sel = cell(rows, block="dusk", yaw_deg=0, walking="0", range_m=rg, wind_m_s=lambda x: float(x) >= 0.0)
            else:
                sel = cell(rows, block="wind", yaw_deg=0, range_m=rg) + cell(sp, light="midday", range_m=rg, v_perp_m_s=0.0)
            if not sel:
                continue
            w = sorted({float(r["wind_m_s"]) for r in sel})
            st = [stat(cell(sel, wind_m_s=x)) for x in w]
            pix, cr = float(sel[0]["pixel_urad"]), float(sel[0]["c_rel"])
            blur = 1e6 * P.shake * (1.0 + ws / 5.0) * te
            b.plot(ws, law(F.B_E / (1e-6 * pix * rg), pix, blur, c_rel=cr, light=int(light == "dusk")), color=col, ls=ls, zorder=3)
            points(b, w, st, col, mk, hollow=hollow)
            pairs += [(s[0], float(law(F.B_E / (1e-6 * pix * rg), pix, 1e6 * P.shake * (1.0 + x / 5.0) * te, c_rel=cr, light=int(light == "dusk"))))
                      for s, x in zip(st, w)]
    b.set_xlabel("mean wind $w$ (m/s)")
    b.set_xticks([0, 5, 10])
    b.text(0.0, 1.02, "(b) drone hovering", transform=b.transAxes, fontsize=8, va="bottom")
    fig.subplots_adjust(wspace=0.08)
    finish(fig, "smear", dict(agree(pairs), k_blur=P.k_blur, shake_rad_s=P.shake))


def binned(h, det, lawp, edges, least):
    """Share detected in bins of box height, for bins with at least `least` rows:
    [(geometric mean height, wilson, rows, the law's mean over the same rows)]."""
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (h >= lo) & (h < hi)
        if m.sum() >= least:
            out.append((float(np.exp(np.log(h[m]).mean())), wilson(int(det[m].sum()), int(m.sum())), int(m.sum()), float(lawp[m].mean())))
    return out


def bins_note(bn):
    return {"bins_px_share_law_rows": [[round(x, 1), round(w[0], 3), round(lp, 3), n] for x, w, n, lp in bn],
            "bins_law_within_0.1": int(sum(abs(w[0] - lp) <= 0.1 for _, w, _, lp in bn))}


def fig_detection(rows):
    """Range, visibility and light for the wide camera: detection against the person's height in pixels and range."""
    hits = [r for r in F.read(TABLES / "detector_hits.csv") if r["in_frame"] == "1"] if (TABLES / "detector_hits.csv").exists() else []
    loop = []
    # rglob: also the searches in before_detector_fix/. The fix of 3 Dec removes a second box on a person and leaves
    # whether a person is detected as it was, so their tables stand for this figure.
    for f in sorted((SIM / "data" / "closed_loop").rglob("*_midday_*_v10000_*.detections.csv")):
        loop += [r for r in F.read(f) if r["person"] != ""]
    if not hits and not loop:
        print("detection        skipped: no detector table")
        return
    fig, (a, b, c) = plt.subplots(1, 3, figsize=(6.9, 2.35), sharey=True, gridspec_kw={"width_ratios": [1.25, 1, 1]})
    edges = np.array([4.0, 6.0, 9.0, 12.0, 16.0, 22.0, 30.0, 42.0, 60.0, 90.0])
    hs = np.geomspace(3.0, 90.0, 200)
    clear_air = Conditions("midday", 10000.0, 0.0)
    e10 = math.radians(10.0)                                         # a person h pixels tall in full view is this far away
    far = (P.H_T * math.cos(e10) + P.D_T * math.sin(e10)) / (P.iota_w * hs)
    a.plot(hs, S.p_detect(1.0, far, e10, clear_air, P), color=INK, zorder=3, label="law, in full view")
    note = {"h50": P.h50, "a_h": P.a_h, "a_C": P.a_C, "a_L": P.a_L}
    if loop:
        nu, det = F.num(loop, "nu"), F.num(loop, "detected")
        h = nu * F.num(loop, "box_px")
        lawp = S.p_detect(nu, F.num(loop, "slant_m"), np.radians(F.num(loop, "elev_deg")), clear_air, P)
        for sel, hollow, lab, key in ((nu >= 0.95, False, "search with Unreal", "search_full"),
                                      ((nu > 0.05) & (nu < 0.95), True, "same, partly hidden", "search_partial")):
            bn = binned(h[sel], det[sel], lawp[sel], edges, 30)
            shares(a, [x[0] for x in bn], [x[1] for x in bn], CAT[0], "o", label=lab, hollow=hollow)
            note[key] = dict(bins_note(bn), person_frames=int(sel.sum()))
    clear = [r for r in hits if r["light"] == "midday" and float(r["visibility_m"]) == 10000.0 and float(r["nu"]) >= 0.95]
    if clear:
        lawp = S.p_detect(F.num(clear, "nu"), F.num(clear, "slant_m"), np.radians(F.num(clear, "elev_deg")), clear_air, P)
        bn = binned(F.num(clear, "nu") * F.num(clear, "box_pred_px"), F.num(clear, "detected"), lawp, edges, 6)
        shares(a, [x[0] for x in bn], [x[1] for x in bn], CAT[1], "s", label="campaign B")
        note["campaign_full"] = dict(bins_note(bn), rows=len(clear))
    a.set_xscale("log")
    a.set_xticks([4, 8, 16, 32, 64], labels=["4", "8", "16", "32", "64"])
    a.minorticks_off()
    a.set_xlabel("visible height in the frame $\\nu h$ (pixels)")
    a.set_ylabel("share detected")
    a.set_ylim(-0.03, 1.03)
    a.legend(loc="lower right", bbox_to_anchor=(1.02, 0.0), handletextpad=0.3, borderaxespad=0.1, labelspacing=0.3)
    a.text(0.0, 1.02, "(a) midday, clear air", transform=a.transAxes, fontsize=8, va="bottom")
    arc = [r for r in hits if r["block"] == "arc"]
    gs = np.linspace(25.0, 210.0, 200)
    z = 30.0 - 0.9                                                   # curves: camera 30 m up, the person's middle 0.9 m up
    cells, good = 0, 0
    for ax, light, title in ((b, "midday", "(b) midday"), (c, "dusk", "(c) dusk")):
        for V, col, mk in zip((10000.0, 1000.0, 300.0), SEQ[3][::-1], MARK):
            sel = [r for r in arc if r["light"] == light and float(r["visibility_m"]) == V]
            rg = sorted({float(r["ground_range_m"]) for r in sel})
            ws = []
            for g in rg:
                q = [r for r in sel if float(r["ground_range_m"]) == g]
                w = wilson(int(F.num(q, "detected").sum()), len(q))
                lawp = float(np.mean(S.p_detect(F.num(q, "nu"), F.num(q, "slant_m"), np.radians(F.num(q, "elev_deg")), Conditions(light, V, 0.0), P)))
                cells, good = cells + 1, good + (abs(w[0] - lawp) <= 0.1)
                ws.append(w)
            ax.plot(gs, S.p_detect(1.0, np.hypot(gs, z), np.arctan2(z, gs), Conditions(light, V, 0.0), P), color=col, zorder=3)
            if rg:
                shares(ax, rg, ws, col, mk, label="10 km" if V == 10000 else "1 km" if V == 1000 else "300 m")
        ax.set_xlabel("range on the ground (m)")
        ax.set_xticks([30, 60, 100, 150, 200])
        ax.text(0.0, 1.02, title, transform=ax.transAxes, fontsize=8, va="bottom")
    if arc:
        b.legend(title="visibility", title_fontsize=7, loc="lower left", handletextpad=0.2, borderaxespad=0.1)
        note["range_points"] = cells
        note["range_points_law_within_0.1"] = int(good)
        note["people_per_range_point"] = len(arc) // max(cells, 1)
    fig.subplots_adjust(wspace=0.08)
    finish(fig, "detection", note)


def fig_pixel(rows):
    """Gimbal pan and tilt: where the camera model puts a person in the wide frame against where the render shows them."""
    f = TABLES / "detector_hits.csv"
    hits = [r for r in F.read(f) if r["in_frame"] == "1" and float(r["nu"]) >= 0.95 and r["row_seen"] != ""] if f.exists() else []
    if not hits:
        print("pixel            skipped: no detector table")
        return
    dx, dy = F.num(hits, "col_seen") - F.num(hits, "col_pred"), F.num(hits, "row_seen") - F.num(hits, "row_pred")
    e = np.hypot(dx, dy)
    fig, ax = plt.subplots(figsize=(2.9, 2.9))
    t = np.linspace(0.0, 2.0 * np.pi, 200)
    ax.plot(5.0 * np.cos(t), 5.0 * np.sin(t), color=SUB, lw=0.6, ls=(0, (4, 3)), zorder=1)
    ax.text(3.7, 3.7, "5 px", color=SUB, fontsize=7, ha="left", va="bottom")
    ax.axhline(0.0, color="#cccccc", lw=0.5, zorder=0)
    ax.axvline(0.0, color="#cccccc", lw=0.5, zorder=0)
    ax.plot(dx, dy, "o", ms=2.6, color=CAT[0], mec="white", mew=0.3, zorder=3)
    ax.set_xlim(-6.2, 6.2)
    ax.set_ylim(6.2, -6.2)                                           # image rows grow downward
    ax.set_aspect("equal")
    ax.set_xticks(range(-6, 7, 2))
    ax.set_yticks(range(-6, 7, 2))
    ax.set_xlabel("outline minus model, along the row (pixels)")
    ax.set_ylabel("outline minus model, down the frame (pixels)")
    finish(fig, "pixel", {"people_in_full_view": len(hits), "frames": len({r["frame"] for r in hits}), "median_px": round(float(np.median(e)), 2),
                          "p90_px": round(float(np.percentile(e, 90)), 2), "worst_px": round(float(e.max()), 2), "beyond_5_px": int((e > 5.0).sum()),
                          "mean_shift_px": [round(float(dx.mean()), 2), round(float(dy.mean()), 2)]})


def fig_sight(rows):
    """Obstacles: on how many sight lines the Python world and the render agree, against distance."""
    f = SIM / "data" / "los_pairs.csv"
    if not f.exists():
        print("sight            skipped: no sim/data/los_pairs.csv (tests/verify_los.py writes it)")
        return
    pr = F.read(f)
    g, zz = F.num(pr, "ground_m"), F.num(pr, "drone_z")
    py, ue = F.num(pr, "python_sees") == 1, F.num(pr, "unreal_sees") == 1
    same = py == ue
    edges = np.arange(30.0, 151.0, 30.0)
    fig, ax = plt.subplots(figsize=ONE)
    for z, col, mk in zip(sorted(set(zz)), SEQ[3], MARK):
        ws, xs = [], []
        for lo, hi in zip(edges[:-1], edges[1:]):
            m = (zz == z) & (g >= lo) & (g < hi + (hi == edges[-1]))
            ws.append(wilson(int(same[m].sum()), int(m.sum())))
            xs.append(0.5 * (lo + hi) + (z - 30.0) * 0.12)             # set a little apart so the bars do not hide each other
        shares(ax, xs, ws, col, mk, label="%d m" % z, line=True)
    ax.axhline(same.mean(), color=SUB, lw=0.6, ls=(0, (4, 3)), zorder=1)
    ax.text(152.0, same.mean(), "all pairs\n%.1f %%" % (100.0 * same.mean()), color=SUB, fontsize=7, ha="left", va="center", clip_on=False)
    ax.set_xlim(30.0, 150.0)
    ax.set_xticks(edges)
    ax.set_ylim(0.80, 1.0)
    ax.set_yticks([0.80, 0.85, 0.90, 0.95, 1.0], labels=["80 %", "85 %", "90 %", "95 %", "100 %"])
    ax.set_xlabel("drone to person, on the ground (m)")
    ax.set_ylabel("sight lines on which\nmodel and render agree")
    ax.legend(title="flight altitude", title_fontsize=7, loc="lower left", ncols=3, columnspacing=1.0, handletextpad=0.2)
    finish(fig, "sight", {"pairs": len(pr), "agree": round(float(same.mean()), 4), "render_sees": round(float(ue.mean()), 3),
                          "only_model_sees": int((py & ~ue).sum()), "only_render_sees": int((~py & ue).sum()),
                          "by_altitude": {"%d" % z: round(float(same[zz == z].mean()), 3) for z in sorted(set(zz))}})


QUAD_PATH = [(0.0, 0.0, 30.0), (200.0, 0.0, 30.0), (275.0, 129.9038, 30.0), (200.0, 259.8076, 30.0)]   # 500 m, two 60 degree turns


def fig_wind(rows):
    """Wind: the tilt that holds a hover and the time to fly a path, simulated quadrotor against the closed forms."""
    QP = Q.QuadParams()
    fig, (a, b) = plt.subplots(1, 2, figsize=TWO)
    ws = np.linspace(0.0, 12.0, 200)
    a.plot(ws, np.degrees(np.arctan(QP.rho * QP.CdS * ws ** 2 / (2.0 * QP.m * QP.g))), color=INK, zorder=3,
           label="$\\tan\\theta = \\rho C_D S\\,w^2 / (2 m g)$")
    wt, tilt = [2.5, 5.0, 7.5, 10.0, 12.0], []
    for w in wt:
        q = Q.Quadrotor((0.0, 0.0, 30.0), wind_xy=Q.wind_vector(w), P=QP)
        q.advance(40.0)
        tilt.append(math.degrees(q.tilt))
    a.plot(wt, tilt, "o", color=CAT[0], mec="white", mew=0.5, zorder=4, label="simulated hover")
    a.set_xlabel("steady wind $w$ (m/s)")
    a.set_ylabel("tilt that holds the hover $\\theta$ (degrees)")
    a.set_xlim(0.0, 12.5)
    a.set_ylim(0.0, 10.0)
    a.legend(loc="upper left", handletextpad=0.4)
    a.text(0.0, 1.02, "(a)", transform=a.transAxes, fontsize=8, va="bottom")
    wl = np.linspace(0.0, 12.0, 49)
    b.plot(wl, [Q.path_time(QUAD_PATH, Q.wind_vector(w), QP) for w in wl], color=INK, zorder=3, label="planner's flight-time model")
    flown = {}
    for w in (0.0, 2.5, 5.0, 7.5, 10.0, 12.0):
        flown[w] = []
        for seed in (1, 2, 3):
            q = Q.Quadrotor(QUAD_PATH[0], wind_xy=Q.wind_vector(w), P=QP, rng=np.random.default_rng(seed) if w > 0.0 else None)
            q.set_path(QUAD_PATH[1:])
            while q.t < 400.0 and not q.settled:
                q.advance(0.05)
            flown[w].append(q.t)
            if w == 0.0:
                break
    b.plot([w for w, ts in flown.items() for _ in ts], [t for ts in flown.values() for t in ts], "o", color=CAT[0], mec="white", mew=0.5,
           zorder=4, label="simulated, gusts of 20 %")
    b.set_xlabel("mean wind $w$ (m/s)")
    b.set_ylabel("time to fly the 500 m test path (s)")
    b.set_xlim(-0.3, 12.5)
    b.set_ylim(0.0, None)
    b.legend(loc="upper left", handletextpad=0.4)
    b.text(0.0, 1.02, "(b)", transform=b.transAxes, fontsize=8, va="bottom")
    fig.subplots_adjust(wspace=0.28)
    finish(fig, "wind", {"tilt_deg": {"%.1f" % w: [round(t, 2), round(math.degrees(math.atan(QP.rho * QP.CdS * w * w / (2.0 * QP.m * QP.g))), 2)] for w, t in zip(wt, tilt)},
                         "path_time_s": {"%.1f" % w: [[round(t, 1) for t in ts], round(Q.path_time(QUAD_PATH, Q.wind_vector(w), QP), 1)] for w, ts in flown.items()}})


def fig_cone(rows):
    """Target heading and speed: what one look is worth from every hover point round a walking person."""
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("blue", ["#ffffff", "#cfe3fb", "#519ced", "#0e3d7e"])
    info = S.Info(P)
    z, speed, pi = 20.0, 1.4, P.pi0
    x = np.arange(-165.0, 165.5, 1.0)
    X, Y = np.meshgrid(x, x)
    cam = np.stack([X, Y, np.full_like(X, z)], -1)
    r, al, el, g = S.look_geometry(cam, np.zeros(X.shape + (2,)), 0.0, P)
    fig, axes = plt.subplots(1, 2, figsize=(6.9, 3.25), sharey=True)
    note = {"altitude_m": z, "walking_m_s": speed, "pi": pi}
    for ax, cond, title, key in ((axes[0], Conditions(), "(a) midday, calm", "midday_calm"),
                                 (axes[1], Conditions("dusk", 10000.0, 10.0), "(b) dusk, wind 10 m/s", "dusk_wind_10")):
        d, pf = S.d_prime(r, al, el, speed, cond, P)
        legal = (g >= P.keep_out) & (g <= P.look_range)
        v = np.where(legal, info.look(pi, d, pf), np.nan)
        im = ax.pcolormesh(x, x, v, cmap=cmap, vmin=0.0, vmax=0.5, shading="nearest", rasterized=True)
        ax.contour(x, x, np.where(legal, d, np.nan), levels=[P.d0, 6.0], colors=[INK], linewidths=[1.1, 0.5])
        t = np.linspace(0.0, 2.0 * np.pi, 300)
        for rad in (P.keep_out, P.look_range):
            ax.plot(rad * np.cos(t), rad * np.sin(t), color=SUB, lw=0.6, ls=(0, (4, 3)), zorder=3)
        ax.annotate("", xy=(22.0, 0.0), xytext=(0.0, 0.0), arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.0, mutation_scale=7), zorder=5)
        ax.plot([0.0], [0.0], "o", ms=3.0, color=INK, zorder=6)
        ax.set_aspect("equal")
        ax.set_xlim(-165.0, 165.0)
        ax.set_ylim(-165.0, 165.0)
        ax.set_xticks(range(-150, 151, 50))
        ax.set_yticks(range(-150, 151, 50))
        ax.set_xlabel("ahead of the person (m)")
        ax.text(0.0, 1.02, title, transform=ax.transAxes, fontsize=8, va="bottom")
        ok = legal & (d >= P.d0)
        ahead = ok & (np.abs(Y) < 0.5) & (X > 0)
        note[key] = {"best_d": round(float(np.nanmax(np.where(legal, d, np.nan))), 2), "area_worth_a_look_m2": int(ok.sum()),
                     "reach_ahead_m": float(g[ahead].max()) if ahead.any() else 0.0}
    axes[0].set_ylabel("to the person's left (m)")
    from matplotlib.lines import Line2D
    key = [Line2D([], [], color=INK, lw=1.1, label="$d' = d_0$: a look is worth taking inside"), Line2D([], [], color=INK, lw=0.5, label="$d' = 6$"),
           Line2D([], [], color=SUB, lw=0.6, ls=(0, (4, 3)), label="no hover within 30 m; no look beyond 150 m"),
           Line2D([], [], color=INK, marker="o", ms=3.0, lw=1.0, label="the person, walking at %.1f m/s" % speed)]
    fig.subplots_adjust(wspace=0.06, right=0.9, bottom=0.2)
    fig.legend(handles=key, loc="lower center", bbox_to_anchor=(0.47, -0.01), ncols=4, columnspacing=1.4, handletextpad=0.5)
    cb = fig.colorbar(im, cax=fig.add_axes([0.915, 0.3, 0.014, 0.5]))
    cb.set_label("information of one look (nats)")
    cb.outline.set_linewidth(0.5)
    finish(fig, "cone", note)


def runs_of(name):
    f = SIM / "data" / "experiments" / (name + ".jsonl")
    return [json.loads(line) for line in f.read_text().splitlines() if line.strip()] if f.exists() else []


def named_by(ax, runs, color, ls, label, t_end):
    """Share of the runs with the person there in which the right person is named by time t: a step curve."""
    there = [r for r in runs if r["target"] is not None]
    t = np.sort([r["time"] for r in there if r["outcome"] == "right"])
    ax.step(np.concatenate([[0.0], t, [t_end]]), np.concatenate([[0.0], np.arange(1, len(t) + 1) / len(there), [len(t) / len(there)]]),
            where="post", color=color, ls=ls, lw=1.2, label=label)
    return {"runs": len(there), "named": len(t), "median_s": float(np.median(t)) if len(t) else None}


def fig_search(rows):
    """Time to identify: the planner against the baselines, the bounds and the textbook's search law."""
    base = runs_of("size_16")
    an = FIG / "analysis.json"
    if not base or not an.exists():
        print("search           skipped: no experiment results, or report/src/analysis_numbers.py not run yet")
        return
    T = json.loads(an.read_text())["time"]
    fig, (a, b) = plt.subplots(1, 2, figsize=(6.9, 2.3))             # the report's main figure
    fig2, (c, d) = plt.subplots(1, 2, figsize=(6.9, 2.3))            # first sight and distance: the appendix
    note = {}
    # (a) the planner and the baselines
    t_end = P.t_max
    for name, col, ls, lab in (("size_16", CAT[0], "-", "information roadmap"), ("planner_nopredict", CAT[0], (0, (4, 2)), "same, no motion prediction"),
                               ("planner_nearest", CAT[1], "-", "nearest person first"), ("planner_route", CAT[2], "-", "fixed route")):
        rs = runs_of(name)
        if rs:
            note[name] = named_by(a, rs, col, ls, lab, t_end)
    a.set_xscale("log")
    a.set_xlim(20.0, t_end)
    a.set_xticks([30, 60, 120, 300, 600, 1800], labels=["30", "60", "120", "300", "600", "1800"])
    a.minorticks_off()
    a.set_ylim(0.0, 1.02)
    a.set_xlabel("time since launch (s)")
    a.set_ylabel("share of runs, right person named")
    a.legend(loc="upper left", handletextpad=0.4, handlelength=2.2, borderaxespad=0.1)
    a.text(0.0, 1.03, "(a) 16 people", transform=a.transAxes, fontsize=8, va="bottom")
    # (b) crowd size
    ns, med, lo, hi = [], [], [], []
    for n in (8, 16, 32, 64):
        t = [r["time"] for r in runs_of("size_%02d" % n) if r["target"] is not None and r["outcome"] == "right"]
        if t:
            q = np.percentile(t, [25, 50, 75])
            ns.append(n), med.append(q[1]), lo.append(q[1] - q[0]), hi.append(q[2] - q[1])
    b.errorbar(ns, med, yerr=[lo, hi], fmt="o", color=CAT[0], mec="white", mew=0.5, ecolor=CAT[0], elinewidth=0.7, zorder=4,
               label="planner, median and quartiles")
    nn = np.linspace(6.0, 80.0, 100)
    kmin = int(round(T["looking_bound_s"]["8"] / P.t_look - 3.5))
    b.plot(nn, P.t_look * ((nn - 1.0) / 2.0 + kmin), color=INK, zorder=3, label="bound: looks alone")
    if "informed" in T:
        b.axhline(T["informed"]["mean_tau"] + kmin * P.t_look, color=INK, lw=0.9, ls=(0, (4, 2)), zorder=2, label="bound: informed drone, 16 people")
    b.set_xscale("log")
    b.set_yscale("log")
    b.set_xticks([8, 16, 32, 64], labels=["8", "16", "32", "64"])
    b.set_yticks([10, 30, 100, 300, 1000], labels=["10", "30", "100", "300", "1000"])
    b.minorticks_off()
    b.set_xlim(6.5, 78.0)
    b.set_ylim(7.0, 12000.0)                                         # room above the points for the key
    b.set_xlabel("people on the island $N$")
    b.set_ylabel("time to name the person (s)")
    b.legend(loc="upper left", handletextpad=0.4, borderaxespad=0.1)
    b.text(0.0, 1.03, "(b)", transform=b.transAxes, fontsize=8, va="bottom")
    note["by_size"] = {str(n): [round(m - l), round(m), round(m + h)] for n, m, l, h in zip(ns, med, lo, hi)}
    # (c) first sight
    seen = np.sort([r["t_seen"] for r in base if r["target"] is not None and r.get("t_seen") is not None])
    there = sum(r["target"] is not None for r in base)
    ts = np.linspace(0.0, 400.0, 400)
    c.plot(ts, np.minimum(1.0, T["gamma"] * ts), color=INK, lw=0.9, ls=(0, (4, 2)), zorder=2, label="sweep without overlap")
    c.plot(ts, 1.0 - np.exp(-T["gamma"] * ts), color=INK, zorder=3, label="random search (13.12)")
    c.step(np.concatenate([[0.0], seen, [400.0]]), np.concatenate([[0.0], np.arange(1, len(seen) + 1) / there, [len(seen) / there]]),
           where="post", color=CAT[0], zorder=4, label="planner, 16 people")
    c.set_xlim(0.0, 400.0)
    c.set_ylim(0.0, 1.02)
    c.set_xlabel("time since launch (s)")
    c.set_ylabel("share of runs, missing person detected")
    c.legend(loc="lower right", handletextpad=0.4, borderaxespad=0.3)
    c.text(0.0, 1.03, "(a)", transform=c.transAxes, fontsize=8, va="bottom")
    note["first_sight"] = {"runs": there, "seen": len(seen), "median_s": float(np.median(seen)), "mean_s": float(seen.mean()),
                           "random_search_mean_s": 1.0 / T["gamma"]}
    # (d) how far away the person started
    inf = FIG / "informed_time.json"
    tau = json.loads(inf.read_text()) if inf.exists() else {}
    ok = [r for r in base if r["target"] is not None and r["outcome"] == "right"]
    d.plot([r["start_dist"] for r in ok], [r["time"] for r in ok], "o", ms=3.0, color=CAT[0], mec="white", mew=0.3, zorder=4, label="planner")
    kn = [r for r in ok if str(r["seed"]) in tau]
    if kn:
        d.plot([r["start_dist"] for r in kn], [tau[str(r["seed"])] + kmin * P.t_look for r in kn], "x", ms=3.0, color=INK, mew=0.7, zorder=3,
               label="bound: informed drone")
    d.set_yscale("log")
    d.set_yticks([3, 10, 30, 100, 300, 1000], labels=["3", "10", "30", "100", "300", "1000"])
    d.minorticks_off()
    d.set_xlim(0.0, None)
    d.set_xlabel("person's distance from launch at the start (m)")
    d.set_ylabel("time to name the person (s)")
    d.legend(loc="lower right", handletextpad=0.2, borderaxespad=0.3)
    d.text(0.0, 1.03, "(b) 16 people, one mark per run", transform=d.transAxes, fontsize=8, va="bottom")
    fig.subplots_adjust(wspace=0.3)
    fig2.subplots_adjust(wspace=0.3)
    finish(fig, "search", note)
    finish(fig2, "search_more", {"runs": note["first_sight"]["runs"]})


def fig_conditions(rows):
    """Wind, visibility and light in the search itself: time to name the person, and to say they are not there."""
    conds = (("size_16", "midday, calm, clear"), ("wind_05", "wind 5 m/s"), ("wind_10", "wind 10 m/s"), ("visibility_01000", "visibility 1 km"),
             ("visibility_00300", "visibility 300 m"), ("dusk", "dusk"), ("dusk_wind_10", "dusk, wind 10 m/s"))
    have = [(k, lab, runs_of(k)) for k, lab in conds]
    have = [h for h in have if h[2]]
    if len(have) < 2:
        print("conditions       skipped: fewer than two conditions run")
        return
    fig, (a, b) = plt.subplots(1, 2, figsize=(6.9, 2.3), sharey=True)
    note = {}
    top = max([np.percentile([r["time"] for r in rs if r["target"] is not None and r["outcome"] == "right"] or [0.0], 75) for _, _, rs in have])
    a.set_xlim(0.0, max(800.0, 100.0 * math.ceil(1.18 * top / 100.0)))    # room for the slowest condition and its label
    b.set_xlim(0.0, 2000.0)
    for i, (k, lab, rs) in enumerate(have):
        y = len(have) - 1 - i
        note[k] = {"runs": len(rs), "right": round(sum(r["outcome"] == "right" for r in rs) / len(rs), 3)}
        for ax, sel, col, key in ((a, [r["time"] for r in rs if r["target"] is not None and r["outcome"] == "right"], CAT[0], "there"),
                                  (b, [r["time"] for r in rs if r["target"] is None and r["outcome"] == "right"], CAT[1], "not_there")):
            if not sel:
                ax.text(0.03 * ax.get_xlim()[1], y, "never within %.0f s" % P.t_max, va="center", ha="left", fontsize=7, color=INK)
            if sel:
                q = np.percentile(sel, [25, 50, 75])
                ax.plot([q[0], q[2]], [y, y], color=col, lw=1.6, solid_capstyle="round", zorder=3)
                ax.plot([q[1]], [y], "o", ms=5.0, color=col, mec="white", mew=0.6, zorder=4)
                ax.text(q[2] + 0.02 * ax.get_xlim()[1], y, "%.0f s" % q[1], va="center", ha="left", fontsize=7, color=INK)
                note[k][key] = [round(float(v)) for v in q] + [len(sel)]
    a.set_yticks(range(len(have)), labels=[h[1] for h in have][::-1])
    a.tick_params(axis="y", length=0)
    b.tick_params(axis="y", length=0)
    a.set_ylim(-0.6, len(have) - 0.4)
    a.set_xlabel("time to name the person (s)")
    b.set_xlabel("time to say ``not on the island'' (s)".replace("``", "“").replace("''", "”"))
    a.text(0.0, 1.03, "(a) the person is there", transform=a.transAxes, fontsize=8, va="bottom")
    b.text(0.0, 1.03, "(b) the person is not there", transform=b.transAxes, fontsize=8, va="bottom")
    fig.subplots_adjust(wspace=0.08)
    finish(fig, "conditions", note)


FIGURES = {"resolution": fig_resolution, "pose": fig_pose, "fog": fig_fog, "smear": fig_smear, "detection": fig_detection,
           "pixel": fig_pixel, "sight": fig_sight, "wind": fig_wind, "cone": fig_cone, "search": fig_search, "conditions": fig_conditions}
TABLES = SIM / "data"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tables", default=None, help="folder with the campaign tables (default: sim/data, else sim/data/mac_2dec)")
    ap.add_argument("--only", default="", help="comma-separated figure names: " + ", ".join(FIGURES))
    a = ap.parse_args()
    global TABLES
    folder = pathlib.Path(a.tables) if a.tables else (SIM / "data" if (SIM / "data" / "face_scores.csv").exists() else SIM / "data" / "mac_2dec")
    TABLES = folder
    rows = face_table(folder)
    print("tables: %s (%d face rows, %d people)" % (folder, len(rows), len({r["person"] for r in rows})))
    for name, f in FIGURES.items():
        if not a.only or name in a.only.split(","):
            f(rows)
    old = json.loads((FIG / "numbers.json").read_text()) if (FIG / "numbers.json").exists() else {}
    old.update(numbers)
    try:                                                             # relative to the repository, so the file reads the same on any machine
        old["tables"] = folder.resolve().relative_to(ROOT.parent.resolve()).as_posix()
    except ValueError:
        old["tables"] = folder.name
    (FIG / "numbers.json").write_text(json.dumps(old, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
