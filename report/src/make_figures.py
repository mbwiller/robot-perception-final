"""Figures for the report (task M7): each sensor dependency of MODEL_SPEC.md section 10 as measured points with the
model's curve over them.

    sim/.venv/bin/python report/src/make_figures.py                         every figure, from the tables in sim/data/
    sim/.venv/bin/python report/src/make_figures.py --tables sim/data/mac_2dec
    sim/.venv/bin/python report/src/make_figures.py --only pose,fog

Points are campaign tables (means over people, bars: one standard error). Curves are the laws of sim/model/sensors.py
with the numbers of sim/model/params.py, not a fit made here. Writes report/figures/<name>.pdf and .png, and
report/figures/numbers.json with what each figure shows in numbers.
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
        points(ax, [float(sel[0]["n_e0"])], [stat(sel)], INK, "x", label="rendered at 30, 60, 120 m" if rg == 30.0 else None)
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
            pix = float(sel[0]["pixel_urad"])
            blur = 1e6 * np.hypot(P.shake * te, vs * te / rg)
            a.plot(vs, law(F.B_E / (1e-6 * pix * rg), pix, blur, light=int(light == "dusk")), color=col, ls=ls, zorder=3)
            points(a, v, st, col, mk, hollow=hollow, label=("%d m" % rg) if light == "midday" else None)
            pairs += [(s[0], float(law(F.B_E / (1e-6 * pix * rg), pix, 1e6 * math.hypot(P.shake * te, x * te / rg), light=int(light == "dusk")))) for s, x in zip(st, v)]
    a.set_xlabel("drone speed across the line of sight $v_\\perp$ (m/s)")
    a.set_ylabel("score separation $d'$")
    a.set_ylim(0, 14.5)
    a.legend(title="range", title_fontsize=7, loc="upper right", handletextpad=0.2)
    a.text(0.0, 1.02, "(a) filled, solid: midday (1 ms); open, dashed: dusk (8 ms)", transform=a.transAxes, fontsize=8, va="bottom")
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
            pix = float(sel[0]["pixel_urad"])
            blur = 1e6 * P.shake * (1.0 + ws / 5.0) * te
            b.plot(ws, law(F.B_E / (1e-6 * pix * rg), pix, blur, light=int(light == "dusk")), color=col, ls=ls, zorder=3)
            points(b, w, st, col, mk, hollow=hollow)
            pairs += [(s[0], float(law(F.B_E / (1e-6 * pix * rg), pix, 1e6 * P.shake * (1.0 + x / 5.0) * te, light=int(light == "dusk")))) for s, x in zip(st, w)]
    b.set_xlabel("mean wind $w$ (m/s)")
    b.set_xticks([0, 5, 10])
    b.text(0.0, 1.02, "(b) hovering", transform=b.transAxes, fontsize=8, va="bottom")
    fig.subplots_adjust(wspace=0.08)
    finish(fig, "smear", dict(agree(pairs), k_blur=P.k_blur, shake_rad_s=P.shake))


FIGURES = {"resolution": fig_resolution, "pose": fig_pose, "fog": fig_fog, "smear": fig_smear}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tables", default=None, help="folder with the campaign tables (default: sim/data, else sim/data/mac_2dec)")
    ap.add_argument("--only", default="", help="comma-separated figure names: " + ", ".join(FIGURES))
    a = ap.parse_args()
    folder = pathlib.Path(a.tables) if a.tables else (SIM / "data" if (SIM / "data" / "face_scores.csv").exists() else SIM / "data" / "mac_2dec")
    rows = face_table(folder)
    print("tables: %s (%d face rows, %d people)" % (folder, len(rows), len({r["person"] for r in rows})))
    for name, f in FIGURES.items():
        if not a.only or name in a.only.split(","):
            f(rows)
    old = json.loads((FIG / "numbers.json").read_text()) if (FIG / "numbers.json").exists() else {}
    old.update(numbers)
    old["tables"] = str(folder)
    (FIG / "numbers.json").write_text(json.dumps(old, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
