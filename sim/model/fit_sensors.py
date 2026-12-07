"""Fit the two sensor laws to the campaign tables (task M3; MODEL_SPEC.md sections 4.2 and 5.2 to 5.4).

    python model/fit_sensors.py                      the tables in sim/data/ (the full campaigns)
    python model/fit_sensors.py --tables data/mac_2dec

Reads face_scores.csv (campaign A) and detector_hits.csv, detector_frames.csv (campaign B). Prints the fitted
numbers next to the ones in model/params.py, and the two acceptance checks of the task: the fitted score separation
within 20 % of the measured one in at least 90 % of the grid cells where a look is worth taking (separation d0 or
more: a relative error means little where the separation is near zero), and the fitted detection probability within
0.1 of the measured share in at least 90 % of cells. Then the looks at the missing person in the searches with Unreal
in the loop against the face law, which is where the factor for a walking person comes from. Writes sensor_fit.json
next to the tables. It changes nothing else: the numbers go into params.py and MODEL_SPEC.md by hand.
"""
import argparse
import csv
import json
import math
import pathlib
import sys
from collections import defaultdict

import numpy as np
from scipy.optimize import least_squares, minimize
from scipy.special import ndtr

SIM = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SIM / "model"))
import sensors as S  # noqa: E402
from params import Params  # noqa: E402

B_E = 0.063
DET_SCORE = 0.6                    # a box counts as a detection from this score


def read(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def num(rows, key, default=np.nan):
    return np.array([float(r[key]) if r.get(key, "") not in ("", None) else default for r in rows])


# ---- detection law -------------------------------------------------------------------------------------------
def p_detect(theta, h, c_rel, dusk):
    ln_h50, a_h, a_C, a_L = theta
    return ndtr(a_h * (np.log(h) - ln_h50) + a_C * np.log(c_rel) - a_L * dusk)


def fit_detector(hits, frames, P):
    rows = [r for r in hits if r["in_frame"] == "1" and float(r["nu"]) > 0.0]
    h = num(rows, "nu") * num(rows, "box_pred_px")
    c = np.clip(num(rows, "c_rel"), 1e-9, 1.0)
    dusk = np.array([r["light"] == "dusk" for r in rows], float)
    y = (np.array([r["detected"] == "1" for r in rows]) & (num(rows, "det_score", 0.0) >= DET_SCORE)).astype(float)

    def nll(theta):
        p = np.clip(p_detect(theta, h, c, dusk), 1e-9, 1.0 - 1e-9)
        return -np.sum(y * np.log(p) + (1.0 - y) * np.log(1.0 - p))

    best = None
    for h0 in (6.0, 10.0, 16.0, 25.0):                              # the likelihood has flat places: several starts
        r = minimize(nll, [math.log(h0), 3.0, 1.0, 1.0], method="Nelder-Mead", options={"xatol": 1e-4, "fatol": 1e-6, "maxiter": 4000})
        if best is None or r.fun < best.fun:
            best = r
    th = best.x
    null = -np.sum(y * math.log(max(y.mean(), 1e-9)) + (1.0 - y) * math.log(max(1.0 - y.mean(), 1e-9)))
    # cells: the arc grid as rendered, and the walking frames by share in view
    cells = defaultdict(list)
    for i, r in enumerate(rows):
        if r["block"] == "arc":
            cells[("arc", r["altitude_m"], r["ground_range_m"], r["light"], r["visibility_m"])].append(i)
        else:
            nu = float(r["nu"])
            cells[(r["block"], "nu %.1f-%.1f" % (math.floor(nu * 5 - 1e-9) / 5, math.floor(nu * 5 - 1e-9) / 5 + 0.2))].append(i)
    pm = p_detect(th, h, c, dusk)
    table = [(k, len(ix), float(y[ix].mean()), float(pm[ix].mean())) for k, ix in sorted(cells.items())]
    arc = [t for t in table if t[0][0] == "arc"]
    ok = [abs(t[2] - t[3]) <= 0.1 for t in arc]
    false = []
    for r in frames:
        false += [float(s) for s in r["false_scores"].split()]
    n_false = sum(s >= DET_SCORE for s in false)
    out = {"h50": math.exp(th[0]), "a_h": th[1], "a_C": th[2], "a_L": th[3], "false_rate": n_false / max(len(frames), 1),
           "rows": len(rows), "people": len({r["person"] for r in rows}), "frames": len(frames),
           "deviance_explained": 1.0 - best.fun / null, "arc_cells": len(arc), "arc_cells_within_0.1": int(sum(ok)),
           "people_per_arc_cell": float(np.mean([t[1] for t in arc])) if arc else 0.0}
    sure = [t for t in arc if t[3] < 0.1 or t[3] > 0.9]             # cells where the law is nearly certain, and the rest
    mid = [t for t in arc if 0.1 <= t[3] <= 0.9]
    out.update({"arc_sure": len(sure), "arc_sure_within_0.1": int(sum(abs(t[2] - t[3]) <= 0.1 for t in sure)), "arc_mid": len(mid),
                "arc_mid_within_0.1": int(sum(abs(t[2] - t[3]) <= 0.1 for t in mid)),
                "arc_mid_law": float(np.mean([t[3] for t in mid])) if mid else 0.0,
                "arc_mid_detected": float(np.mean([t[2] for t in mid])) if mid else 0.0})
    print("\nDetection law (4.2): %d rows, %d people, %d frames; a box counts from score %.1f" % (out["rows"], out["people"], len(frames), DET_SCORE))
    print("                    fitted   in params.py")
    for k in ("h50", "a_h", "a_C", "a_L", "false_rate"):
        print("  %-16s %8.3f   %8.3f" % (k, out[k], getattr(P, k)))
    print("  the law accounts for %.0f %% of the deviance" % (100.0 * out["deviance_explained"]))
    if arc:
        print("  arc cells: fitted probability within 0.1 of the detected share in %d of %d (%.0f %%; %.0f people per cell)"
              % (sum(ok), len(arc), 100.0 * np.mean(ok), out["people_per_arc_cell"]))
        worst = sorted(arc, key=lambda t: -abs(t[2] - t[3]))[:5]
        for k, n, m, f in worst:
            print("    furthest off: altitude %s m, range %s m, %s, visibility %s m: detected %.2f, law %.2f" % (k[1], k[2], k[3], k[4], m, f))
    for k, n, m, f in table:
        if k[0] != "arc":
            print("  %s frames, %s of the person in view: detected %.2f, law %.2f (%d)" % (k[0], k[1], m, f, n))
    out["accept"] = bool(arc) and float(np.mean(ok)) >= 0.9
    return out


# ---- face score law ------------------------------------------------------------------------------------------
NAMES = ("d_max", "n50", "m_res", "sigma_alpha", "eps0", "sigma_eps", "a_f", "g_dusk", "k_blur", "g_sun")


def d_model(theta, n_e0, pix, blur, yaw, elev, c_rel, dusk, P):
    """The law of model/sensors.py, d_prime, on table columns. n_e0: face-on eye pixels of the frame as sampled;
    pix, blur: its pixel angle and the smear during the exposure (same units). dusk: 1 at dusk, 0 for a midday
    render lit as the reference photo is (the person stands on the same spot facing the same way), 2 for a midday
    render with the sun on another side of the face, which is what a search meets."""
    d_max, n50, m, s_a, e0, s_e, a_f, g_dusk, k_b, g_sun = theta
    n_e = n_e0 * pix / np.hypot(pix, k_b * blur)
    g_res = 1.0 / (1.0 + (n50 / np.maximum(n_e, 1e-9)) ** m)
    g_pose = np.exp(-yaw ** 2 / (2.0 * s_a ** 2) - (elev - e0) ** 2 / (2.0 * s_e ** 2)) * (yaw < S.alpha_limit(elev, P))
    return d_max * g_res * g_pose * c_rel ** a_f * np.where(dusk == 1, g_dusk, np.where(dusk == 2, g_sun, 1.0))


def p_face(P, n_e, yaw):
    return (np.clip((n_e - P.pf_n[0]) / (P.pf_n[1] - P.pf_n[0]), 0.0, 1.0)
            * np.clip((P.pf_alpha[1] - yaw) / (P.pf_alpha[1] - P.pf_alpha[0]), 0.0, 1.0))


def likelihood_ratio(z, d, P, sigma0):
    q = sigma0 / 2.0
    phi = lambda x: np.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)
    return ((1.0 - P.eps_out) * phi(z - d) + P.eps_out * q) / ((1.0 - P.eps_out) * phi(z) + P.eps_out * q)


def fit_faces(rows, P, full=None):
    found = num(rows, "face_found") == 1
    yaw, elev = num(rows, "yaw_deg"), num(rows, "elev_deg")
    pix, blur, n_e0 = num(rows, "pixel_urad"), num(rows, "blur_urad", 0.0), num(rows, "n_e0")
    c = np.clip(num(rows, "c_rel", 1.0), 1e-9, 1.0)
    dusk = np.array([1.0 if r["light"] == "dusk" else 2.0 if r["block"].startswith("sun_") else 0.0 for r in rows])
    s = num(rows, "s_genuine")
    # strangers: every found face scored against everybody else's reference photo
    w = num(rows, "n_imp", 0.0) * found
    mu0 = float(np.nansum(w * num(rows, "s_imp_mean")) / w.sum())
    sigma0 = float(math.sqrt(np.nansum(w * (num(rows, "s_imp_sd") ** 2 + (num(rows, "s_imp_mean") - mu0) ** 2)) / w.sum()))
    z = (s - mu0) / sigma0

    cells = defaultdict(list)
    for i, r in enumerate(rows):
        cells[(r["block"], r["yaw_deg"], r["elev_deg"], r["light"], r["visibility_m"], r["wind_m_s"], r["walking"],
               "%.0f" % float(r["n_e0"]), "%.0f" % float(r["range_m"]), r.get("v_perp_m_s", ""))].append(i)
    keys = sorted(cells)
    ix = [np.array(cells[k]) for k in keys]
    mean = lambda a: np.array([a[i].mean() for i in ix])
    c_ne, c_pix, c_blur, c_yaw, c_elev, c_c, c_dusk = (mean(a) for a in (n_e0, pix, blur, yaw, elev, c, dusk))
    c_found = mean(found.astype(float))
    c_z = np.array([np.nanmean(z[i][found[i]]) if found[i].any() else np.nan for i in ix])
    use = (c_found >= 0.5) & np.isfinite(c_z)                       # cells where the face is usually found
    args = lambda sel: (c_ne[sel], c_pix[sel], c_blur[sel], c_yaw[sel], c_elev[sel], c_c[sel], c_dusk[sel], P)

    th0 = [getattr(P, k) for k in NAMES]
    lo = [1.0, 1.0, 0.5, 10.0, -30.0, 10.0, 0.0, 0.1, 0.0, 0.1]
    hi = [40.0, 40.0, 8.0, 300.0, 40.0, 300.0, 5.0, 1.5, 2.0, 1.5]
    res = least_squares(lambda th: d_model(th, *args(use)) - c_z[use], np.clip(th0, lo, hi), bounds=(lo, hi), loss="soft_l1")
    th = res.x
    fit = d_model(th, *args(slice(None)))
    now = d_model(th0, *args(slice(None)))
    err = np.abs(fit - c_z)[use]
    strict = err <= 0.2 * np.abs(c_z[use])
    worth = c_z[use] >= P.d0                                         # cells a look would be taken in
    err_now = np.abs(now - c_z)[use]

    dm = d_model(th, n_e0, pix, blur, yaw, elev, c, dusk, P)
    inside = found & np.isfinite(z)
    resid = (z - dm)[inside]
    out = {"mu0": mu0, "sigma0": sigma0, **{k: float(v) for k, v in zip(NAMES, th)},
           "eps_out": float(np.mean(np.abs(resid) > 4.0)),
           "rows": len(rows), "people": len({r["person"] for r in rows}), "cells": int(use.sum()), "cells_all": len(keys),
           "cells_within_20pct": int(strict.sum()), "cells_worth_a_look": int(worth.sum()),
           "cells_worth_a_look_within_20pct": int(strict[worth].sum()),
           "scatter_sd": float(np.std(resid)), "scatter_sd_core": float(1.4826 * np.median(np.abs(resid - np.median(resid))))}
    print("\nFace score law (5.3): %d rows, %d people, %d cells (%d where a face is found at least half the time)"
          % (out["rows"], out["people"], len(keys), use.sum()))
    print("                    fitted   in params.py")
    for k in ("mu0", "sigma0") + NAMES + ("eps_out",):
        print("  %-16s %8.3f   %8.3f" % (k, out[k], getattr(P, k)))
    print("  fitted separation within 20 %% of measured: %d of %d cells (%.0f %%); of the %d cells with separation %.0f or more, where"
          " a look is worth taking: %.0f %%" % (strict.sum(), use.sum(), 100.0 * strict.mean(), worth.sum(), P.d0, 100.0 * strict[worth].mean()))
    print("  the numbers now in params.py: %.0f %% of all cells, %.0f %% of those worth a look"
          % (100.0 * np.mean(err_now <= 0.2 * np.abs(c_z[use])), 100.0 * np.mean((err_now <= 0.2 * np.abs(c_z[use]))[worth])))
    print("  single looks about the law: sd %.2f in units of the strangers' sd (the model takes 1); middle of the spread %.2f; %.1f %% beyond 4"
          % (out["scatter_sd"], out["scatter_sd_core"], 100.0 * out["eps_out"]))
    ku = [k for k, u in zip(keys, use) if u]
    for j in np.argsort(-err)[:6]:
        k = ku[j]
        print("    furthest off: %s, yaw %s, elevation %s, %s%s%s, %s eye px: measured %.1f, law %.1f"
              % (k[0], k[1], k[2], k[3], "" if not k[4] else ", visibility %s m" % k[4],
                 "" if float(k[5]) <= 0 else ", wind %s m/s" % k[5], k[7], c_z[use][j], fit[use][j]))
    pf = p_face(P, c_ne * c_pix / np.hypot(c_pix, th[8] * c_blur), c_yaw)
    print("  by yaw at 20 deg elevation, midday, clear, 24 eye pixels and more: separation measured / law; face found / law in sensors.py")
    for a in sorted({float(k[1]) for k in keys}):
        sel = np.array([k[0] == "pose" and float(k[1]) == a and float(k[2]) == 20.0 and float(k[7]) >= 24.0 for k in keys])
        if sel.any():
            meas = np.nanmean(c_z[sel]) if np.isfinite(c_z[sel]).any() else float("nan")     # no face found at all
            print("    yaw %3.0f: %5.1f / %5.1f     %.2f / %.2f" % (a, meas, fit[sel].mean(), c_found[sel].mean(), pf[sel].mean()))
    print("  by face-on eye pixels, yaw 0, 20 deg elevation:")
    for lv in sorted({float(k[7]) for k in keys if k[0] == "pose"}):
        sel = np.array([k[0] == "pose" and float(k[1]) == 0.0 and float(k[2]) == 20.0 and float(k[7]) == lv for k in keys])
        if sel.any():
            print("    %4.0f px: %5.1f / %5.1f     %.2f / %.2f" % (lv, np.nanmean(c_z[sel]), fit[sel].mean(), c_found[sel].mean(), pf[sel].mean()))
    print("  by camera elevation, yaw 0 and 60, 48 eye pixels:")
    for e in sorted({float(k[2]) for k in keys if k[0] == "pose"}):
        row = []
        for a in (0.0, 60.0):
            sel = np.array([k[0] == "pose" and float(k[1]) == a and float(k[2]) == e and float(k[7]) == 48.0 for k in keys])
            row.append("%5.1f / %5.1f" % (np.nanmean(c_z[sel]), fit[sel].mean()) if sel.any() else "")
        print("    %3.0f deg: %s     %s" % (e, row[0], row[1]))
    wl = np.isfinite(c_z) & (c_z >= P.d0)
    print("  face found within 0.1 of the law in sensors.py in %.0f %% of the cells worth a look (%.0f %% of all %d cells)"
          % (100.0 * np.mean(np.abs(pf - c_found)[wl] <= 0.1), 100.0 * np.mean(np.abs(pf - c_found) <= 0.1), len(keys)))

    if full is not None:
        # what one look does to the odds, with the fitted law: every found face against every reference photo
        S, who = full["scores"], full["row_person"]
        names = [str(n) for n in full["references"]]
        col = np.array([names.index(str(w_)) if str(w_) in names else -1 for w_ in who])
        ok = inside & (dm >= P.d0) & (col >= 0)
        Z = (S - mu0) / sigma0
        own = np.zeros_like(S, bool)
        own[np.arange(len(col)), np.maximum(col, 0)] = True
        Pf = Params(**{k: float(v) for k, v in zip(NAMES, th)}, mu0=mu0, sigma0=sigma0)
        L = likelihood_ratio(Z, dm[:, None], Pf, sigma0)
        g, st = L[ok][own[ok]], L[ok][~own[ok]]
        print("  one look where the law says %.0f or more (%d looks at the right person, %d at strangers), odds multiplied by:" % (P.d0, len(g), len(st)))
        print("    the right person: more than 100 in %.1f %%, less than 1 in %.1f %%, less than 0.01 in %.2f %%"
              % (100.0 * np.mean(g > 100.0), 100.0 * np.mean(g < 1.0), 100.0 * np.mean(g < 0.01)))
        print("    a stranger:       less than 0.01 in %.1f %%, more than 1 in %.2f %%, more than 100 in %.3f %%"
              % (100.0 * np.mean(st < 0.01), 100.0 * np.mean(st > 1.0), 100.0 * np.mean(st > 100.0)))
        out["one_look"] = {"right_gt_100": float(np.mean(g > 100.0)), "right_lt_1": float(np.mean(g < 1.0)),
                           "stranger_gt_1": float(np.mean(st > 1.0)), "stranger_gt_100": float(np.mean(st > 100.0))}
    out["accept"] = float(strict[worth].mean()) >= 0.9
    return out


def loop_looks(P):
    """The looks at the missing person in the searches with Unreal in the loop (sim/data/closed_loop/*.json): the
    score against the face law for a standing person, which is what campaign A fits. The factor is the one that
    brings the law onto the scores (least squares). This is where params.py's g_walk comes from."""
    out = {}
    for group in ("walking", "in the standing pose"):
        zs, ds, lines, each = [], [], [], []
        for f in sorted((SIM / "data" / "closed_loop").glob("*.json")):
            log = json.loads(f.read_text())
            walking = "g_walk" in log or log["run"].endswith("_walk")     # logs from before 6 Dec do not say
            if walking != (group == "walking"):
                continue
            g = float(log.get("g_walk", 1.0))                             # the factor that run's law already had
            lk = [(k["z"], k["d_model_true_geometry"] / g) for k in log["looks"]
                  if k.get("person") == log["result"].get("target") and k.get("z") is not None and k.get("d_model_true_geometry", 0.0) > 0.0]
            if lk:
                z, d = np.array(lk).T
                zs += list(z)
                ds += list(d)
                each.append(float(z.mean() / d.mean()))
                lines.append("    %-52s %-9s %2d looks, score %.1f, law %.1f" % (log["run"], log.get("reference", ""), len(z), z.mean(), d.mean()))
        if zs:
            zs, ds = np.array(zs), np.array(ds)
            out[group] = {"looks": len(zs), "runs": len(lines), "factor": float(zs @ ds / (ds @ ds)),
                          "lowest": min(each), "highest": max(each)}
            print("  people %s: %d looks at the missing person in %d searches, score %.2f of the law for a standing person"
                  % (group, len(zs), len(lines), out[group]["factor"]))
            print("\n".join(lines))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tables", default="data", help="folder with the three CSV files, relative to sim/")
    a = ap.parse_args()
    d = (SIM / a.tables).resolve()
    P = Params()
    out = {"tables": str(pathlib.Path(a.tables))}
    if (d / "face_scores.csv").exists():
        full = np.load(d / "face_scores_full.npz", allow_pickle=True) if (d / "face_scores_full.npz").exists() else None
        out["faces"] = fit_faces(read(d / "face_scores.csv"), P, full)
    else:
        print("no face_scores.csv in %s" % d)
    if (d / "detector_hits.csv").exists():
        out["detector"] = fit_detector(read(d / "detector_hits.csv"), read(d / "detector_frames.csv"), P)
    else:
        print("no detector_hits.csv in %s" % d)
    if (SIM / "data" / "closed_loop").exists():
        print("\nSearches with Unreal in the loop: the face score against the law (g_walk in params.py is %.2f)" % P.g_walk)
        out["loop"] = loop_looks(P)
    (d / "sensor_fit.json").write_text(json.dumps(out, indent=1, default=float))
    ok = all(out.get(k, {}).get("accept", False) for k in ("faces", "detector"))
    print("\n%s" % ("ACCEPT" if ok else "FAIL (each law within tolerance in at least 90 % of its cells)"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
