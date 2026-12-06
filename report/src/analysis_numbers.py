"""Numbers for the analysis section of the report (task M7), each computed from the model's own code and parameters.

    sim/.venv/bin/python report/src/analysis_numbers.py

Checks every closed form of the section against the code it describes (sim/model/sensors.py, quadrotor.py), prints
what it found, and writes report/figures/analysis.json and report/numbers.tex (one LaTeX macro per number, so the
text holds no number typed by hand). Exits non-zero if a closed form and the code disagree.
"""
import json
import math
import pathlib
import sys

import numpy as np
from scipy.optimize import brentq
from scipy.special import lambertw

ROOT = pathlib.Path(__file__).resolve().parent.parent
SIM = ROOT.parent / "sim"
sys.path[:0] = [str(SIM / "model"), str(SIM / "world")]
import quadrotor as Q  # noqa: E402
import sensors as S  # noqa: E402
from params import Conditions, Params  # noqa: E402

P = Params()
QP = Q.QuadParams()
out, tex, bad = {}, {}, []
WALK = 1.4                                             # a walking person [m/s]
CLEAR = 1e13                                           # visibility that stands for perfectly clear air [m]
Z_LOW = 20.0                                           # the lowest flight level [m]


def check(name, ok, detail=""):
    print("  [%s] %s %s" % ("ok" if ok else "DISAGREE", name, detail))
    if not ok:
        bad.append(name)


def macro(name, value, fmt="%.1f"):
    v = fmt % value if not isinstance(value, str) else value
    if v.isdigit() and len(v) >= 5:                                  # 41500 is set as 41 500
        v = v[:-3] + "\\," + v[-3:]
    tex[name] = v


# ---- result 1: the face cone -------------------------------------------------------------------------------------
def light_gain(cond):
    """g_light times g_walk: everybody in a search walks."""
    return (P.g_dusk if cond.light == "dusk" else P.g_sun) * P.g_walk


def g_pose(alpha, elev):
    return math.exp(-alpha ** 2 / (2.0 * P.sigma_alpha ** 2) - (elev - P.eps0) ** 2 / (2.0 * P.sigma_eps ** 2))


def smear(cond, alpha, speed):
    """A and B of the text: n_e = b_e / sqrt(A^2 r^2 + B^2)."""
    te = P.t_e(cond.light)
    return (math.hypot(P.iota, P.k_blur * P.shake * (1.0 + cond.wind / 5.0) * te),
            P.k_blur * speed * abs(math.sin(math.radians(alpha))) * te)


def n_star(rho):
    """Eye pixels at which g_res equals rho."""
    return P.n50 * (rho / (1.0 - rho)) ** (1.0 / P.m_res)


def r_res(alpha, elev, cond, speed=WALK):
    """Reach of the cone in clear air (closed form); 0 when no range gives d' >= d0 in this direction."""
    rho = P.d0 / (P.d_max * light_gain(cond) * g_pose(alpha, elev))
    if rho >= 1.0 or abs(alpha) >= float(S.alpha_limit(elev, P)):
        return 0.0
    A, B = smear(cond, alpha, speed)
    x = (P.b_e / n_star(rho)) ** 2 - B ** 2
    return math.sqrt(x) / A if x > 0.0 else 0.0


def r_fog(alpha, elev, cond):
    """Reach if resolution were perfect and only the fog took contrast (closed form)."""
    rho = P.d0 / (P.d_max * light_gain(cond) * g_pose(alpha, elev))
    if rho >= 1.0:
        return 0.0
    return cond.visibility / 3.912 * math.log1p((rho ** (-1.0 / P.a_f) - 1.0) / P.K_s)


def r_lambert(alpha, elev, cond):
    """Upper bound on the reach from g_res <= (n_e/n50)^m and C_rel <= exp(-beta r), still air on the target's side."""
    D = P.d_max * light_gain(cond) * g_pose(alpha, elev)
    A, _ = smear(cond, alpha, 0.0)
    k = P.a_f * 3.912 / cond.visibility / P.m_res
    return float(np.real(lambertw(k * P.b_e / (P.n50 * A) * (D / P.d0) ** (1.0 / P.m_res)))) / k


def d_code(r, alpha, elev, cond, speed=WALK):
    return float(S.d_prime(r, alpha, elev, speed, cond, P)[0])


def r_exact(alpha, elev, cond, speed=WALK):
    """Reach from the code's own d' by root finding."""
    f = lambda r: d_code(r, alpha, elev, cond, speed) - P.d0
    if f(1.0) <= 0.0:
        return 0.0
    return brentq(f, 1.0, 1e5)


def cone_at(z, cond, speed=WALK, step=1.0):
    """The legal part of the cone at flight level z round a person at the origin walking along +x: d' on a grid."""
    x = np.arange(-P.look_range, P.look_range + step / 2, step)
    X, Y = np.meshgrid(x, x)
    cam = np.stack([X, Y, np.full_like(X, z)], -1)
    r, al, el, g = S.look_geometry(cam, np.zeros(X.shape + (2,)), 0.0, P)
    d, _ = S.d_prime(r, al, el, speed, cond, P)
    legal = (g >= P.keep_out) & (g <= P.look_range)
    return np.where(legal, d, 0.0), step * step


def w_no_look(light, elev_factor):
    """Wind above which g_res at the closest legal point is too small, given the best pose factor (closed form)."""
    cond = Conditions(light)
    rho = P.d0 / (P.d_max * light_gain(cond) * elev_factor)
    if rho >= 1.0:
        return 0.0
    r_min = math.hypot(P.keep_out, Z_LOW - P.face_z)
    x = (P.b_e / (n_star(rho) * r_min)) ** 2 - P.iota ** 2
    return 5.0 * (math.sqrt(x) / (P.k_blur * P.shake * P.t_e(light)) - 1.0) if x > 0 else 0.0


def result_1():
    print("Result 1: the face cone")
    conds = {"middaycalm": Conditions(), "middaywind": Conditions("midday", 10000.0, 10.0), "duskcalm": Conditions("dusk"),
             "duskwindfive": Conditions("dusk", 10000.0, 5.0), "duskwind": Conditions("dusk", 10000.0, 10.0),
             "haze": Conditions("midday", 1000.0, 0.0), "fog": Conditions("midday", 300.0, 0.0)}
    worst = 0.0
    for a in (0.0, 30.0, 60.0, 90.0, 105.0):
        for e in (6.0, 20.0, 31.6, 45.0):
            for c in (Conditions("midday", CLEAR), Conditions("dusk", CLEAR, 10.0), Conditions("midday", CLEAR, 5.0)):
                a_, b_ = r_res(a, e, c), r_exact(a, e, c)
                worst = max(worst, abs(a_ - b_) / max(b_, 1.0))
    check("clear-air reach, closed form against the code", worst < 1e-6, "(largest relative difference %.1e)" % worst)
    # monotone along every ray and in yaw, on a grid
    rs = np.geomspace(5.0, 3000.0, 400)
    al = np.linspace(0.0, P.alpha_max - 0.01, 221)
    ok_r, ok_a = True, True
    for c in conds.values():
        for e in (6.0, 20.0, 29.9):
            dr = np.array([[d_code(r, a, e, c) for r in rs[::8]] for a in al[::20]])
            ok_r &= bool(np.all(np.diff(dr, axis=1) < 1e-12))
            da = np.array([[d_code(r, a, e, c) for a in al] for r in (20.0, 35.0, 80.0, 150.0, 600.0)])
            ok_a &= bool(np.all(np.diff(da, axis=1) < 1e-12))
    check("d' falls along every ray from the face", ok_r)
    check("d' falls with yaw up to the limit", ok_a)
    lhs = P.m_res / abs(math.tan(math.radians(P.alpha_max)))
    rhs = math.radians(P.alpha_max) / math.radians(P.sigma_alpha) ** 2
    check("condition for that beyond 90 deg: m |cot a_max| < a_max / sigma_a^2", lhs < rhs, "(%.2f < %.2f)" % (lhs, rhs))
    macro("yawcondlhs", lhs, "%.2f")
    macro("yawcondrhs", rhs, "%.2f")
    res = {}
    for key, c in conds.items():
        ex, rr, rf = r_exact(0.0, P.eps0, c), r_res(0.0, P.eps0, c), r_fog(0.0, P.eps0, c)
        d, cell = cone_at(Z_LOW, c)
        res[key] = {"reach_exact_m": ex, "reach_resolution_m": rr, "reach_contrast_m": rf, "reach_lambert_m": r_lambert(0.0, P.eps0, c),
                    "best_legal_d": float(d.max()), "area_m2": float((d >= P.d0).sum() * cell)}
        check("%s: exact reach below both closed-form bounds" % key, ex <= min(rr, rf) * (1 + 1e-9),
              "(%.0f m; resolution alone %.0f m, contrast alone %.0f m; best legal d' %.1f; %.0f m2 at %d m)"
              % (ex, rr, rf, d.max(), res[key]["area_m2"], Z_LOW))
        macro("reach" + key, ex, "%.0f")
        macro("reachres" + key, rr, "%.0f")
        macro("reachfog" + key, rf, "%.0f")
        macro("reachW" + key, res[key]["reach_lambert_m"], "%.0f")
        macro("bestd" + key, d.max(), "%.1f")
        macro("area" + key, round(res[key]["area_m2"], -2), "%.0f")
    rho0 = P.d0 / (P.d_max * P.g_sun * P.g_walk)
    macro("rhomidday", rho0, "%.3f")
    macro("nstarmidday", n_star(rho0), "%.1f")
    macro("nstardusk", n_star(P.d0 / (P.d_max * P.g_dusk * P.g_walk)), "%.1f")
    r_min = math.hypot(P.keep_out, Z_LOW - P.face_z)
    e_min = math.degrees(math.atan2(Z_LOW - P.face_z, P.keep_out))
    macro("rmin", r_min, "%.1f")
    macro("epsclosest", e_min, "%.1f")
    e_far = math.degrees(math.atan2(Z_LOW - P.face_z, P.look_range))
    hi, lo = w_no_look("dusk", g_pose(0.0, e_far)), w_no_look("dusk", g_pose(0.0, e_min))
    # the wind at which the legal cone really vanishes at dusk, from the code: in perfectly clear air, where the two
    # closed forms must bracket it, and at the 10 km visibility of the experiments
    gone = lambda V: brentq(lambda w: cone_at(Z_LOW, Conditions("dusk", V, w), step=2.0)[0].max() - P.d0, 1.0, 200.0)
    w_clear, w_true = gone(CLEAR), gone(10000.0)
    check("dusk: wind at which no legal look is left lies between the two closed forms", lo - 0.05 <= w_clear <= hi,
          "(%.2f <= %.2f <= %.2f m/s in clear air: the closest legal point is the last to go; %.1f m/s at 10 km visibility)" % (lo, w_clear, hi, w_true))
    macro("wlook", lo, "%.1f")
    macro("wlookmidday", w_no_look("midday", g_pose(0.0, e_min)), "%.0f")
    macro("wnolook", hi, "%.1f")
    macro("wclear", w_clear, "%.1f")
    macro("wtrue", w_true, "%.1f")
    macro("crelclosest", float(S.c_rel(r_min, 10000.0, P.K_s)) ** P.a_f, "%.3f")
    macro("crelfar", float(S.c_rel(P.look_range, 10000.0, P.K_s)) ** P.a_f, "%.2f")
    res["dusk_wind_limits"] = {"look_certain_below": lo, "none_above": hi, "from_code_clear": w_clear, "from_code_10km": w_true}
    out["cone"] = res


# ---- result 2: the value of a look -------------------------------------------------------------------------------
def densities(d, n=200001):
    lo, hi = S.z_range(P)
    z = np.linspace(lo, hi, n)
    q = P.sigma0 / 2.0
    phi = lambda x: np.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)
    return z, (1.0 - P.eps_out) * phi(z) + P.eps_out * q, (1.0 - P.eps_out) * phi(z - d) + P.eps_out * q


def info(pi, d, eps=None):
    """I(X; z) in nats for one look in which a face is found, by integration."""
    lo, hi = S.z_range(P)
    z = np.linspace(lo - 10.0, hi + 10.0, 400001)
    e = P.eps_out if eps is None else eps
    q = np.where((z >= lo) & (z <= hi), P.sigma0 / 2.0, 0.0)
    phi = lambda x: np.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)
    f0, f1 = (1.0 - e) * phi(z) + e * q, (1.0 - e) * phi(z - d) + e * q
    m = pi * f1 + (1.0 - pi) * f0
    with np.errstate(divide="ignore", invalid="ignore"):
        t = pi * f1 * np.log(f1 / m) + (1.0 - pi) * f0 * np.log(f0 / m)
    return float(np.nansum(t) * (z[1] - z[0]))


def entropy(p):
    return -p * math.log(p) - (1.0 - p) * math.log(1.0 - p)


def result_2():
    print("Result 2: the value of a look")
    q = P.sigma0 / 2.0
    l_max = 1.0 + (1.0 - P.eps_out) / (P.eps_out * q * math.sqrt(2.0 * math.pi))
    zz = np.linspace(*S.z_range(P), 20001)
    sup = {d: float(S.likelihood_ratio(zz, d, P).max()) for d in (1.0, 2.0, 3.0, 4.0, 6.0, 9.0, 12.0)}
    inf = float(min(S.likelihood_ratio(zz, d, P).min() for d in np.linspace(0.0, 14.0, 57)))
    check("no score multiplies the odds by more than l_max", max(sup.values()) <= l_max, "(largest found %.1f, l_max %.1f)" % (max(sup.values()), l_max))
    check("or by less than 1 / l_max", inf >= 1.0 / l_max, "(smallest found %.5f, 1/l_max %.5f)" % (inf, 1.0 / l_max))
    macro("lmax", l_max, "%.0f")
    macro("lmin", 1.0 / l_max, "%.4f")
    odds0 = (1.0 - P.pi0) / P.n_bar / P.pi0                          # a new track against "absent"
    need = math.log(P.decide / (1.0 - P.decide) / odds0)
    kmin = {d: math.ceil(need / math.log(s)) for d, s in sup.items()}
    k_inf = math.ceil(need / math.log(l_max))
    macro("kmin", k_inf, "%d")
    macro("oddsnew", odds0, "%.3f")
    macro("pinew", odds0 / (1.0 + odds0), "%.2f")
    macro("pinewone", l_max * odds0 / (1.0 + l_max * odds0), "%.3f")
    macro("nbarone", l_max * (1.0 - P.pi0) / P.pi0 / (P.decide / (1.0 - P.decide)), "%.1f")
    for d in (1.0, 2.0, 3.0, 6.0):
        macro("lsup" + {1.0: "one", 2.0: "two", 3.0: "three", 6.0: "six"}[d], sup[d], "%.0f")
        macro("kmin" + {1.0: "one", 2.0: "two", 3.0: "three", 6.0: "six"}[d], kmin[d], "%d")
    print("  l_max %.1f; a new track holds %.3f against 'absent' %.1f, so odds %.3f; looks needed: %s; with any d': %d"
          % (l_max, (1 - P.pi0) / P.n_bar, P.pi0, odds0, {d: k for d, k in kmin.items()}, k_inf))
    # monotone in d', below (1 - eps) H(pi), and the weak-look form
    ds = np.linspace(0.0, 12.0, 49)
    ok_m, ok_b = True, True
    for pi in (0.01, 0.027, 0.2, 0.5, 0.9):
        v = np.array([info(pi, d) for d in ds])
        ok_m &= bool(np.all(np.diff(v) > -1e-9))
        ok_b &= bool(np.all(v <= (1.0 - P.eps_out) * entropy(pi) + 1e-9))
    check("information grows with d' (pi = 0.01 to 0.9, d' = 0 to 12)", ok_m)
    check("and stays below (1 - eps) H(pi)", ok_b)
    z, f0, _ = densities(0.0)
    phi = np.exp(-0.5 * z * z) / math.sqrt(2.0 * math.pi)
    kappa = (1.0 - P.eps_out) ** 2 * float(np.sum(z * z * phi * phi / f0) * (z[1] - z[0]))
    ratio = {d: info(0.2, d) / (0.5 * 0.2 * 0.8 * d * d) for d in (0.1, 0.25, 0.5, 1.0)}
    check("weak looks: I / (pi (1 - pi) d'^2 / 2) tends to kappa", abs(ratio[0.1] - kappa) < 0.01,
          "(kappa %.3f; ratio %s)" % (kappa, {d: round(v, 3) for d, v in ratio.items()}))
    macro("kappa", kappa, "%.2f")
    macro("weakhalf", ratio[0.5], "%.2f")
    macro("weakone", ratio[1.0], "%.2f")
    macro("infosat", info(0.2, 6.0), "%.2f")
    macro("infothree", info(0.2, 3.0), "%.2f")
    macro("entropyprior", entropy(0.2), "%.2f")
    out["look"] = {"l_max": l_max, "sup_l_by_d": sup, "k_min_by_d": kmin, "k_min": k_inf, "new_track_odds": odds0, "kappa": kappa,
                   "info_pi0.2": {"%.0f" % d: info(0.2, d) for d in (1, 2, 3, 4, 6, 9, 12)}}


# ---- result 3: time to identify ------------------------------------------------------------------------------------
def reach(t):
    """How far the drone can be from where it hovered, hovering again, t seconds later (inverse of section 3.3)."""
    v, a = QP.v_a, QP.a_lim
    return a * t * t / 4.0 if t <= 2.0 * v / a else v * (t - v / a)


def informed_time(world, walk, target, cond, dt=0.5, t_end=900.0):
    """The earliest time a drone that knows who and where the missing person is can hover at a legal point of their
    face cone [s]: straight flight from the launch point at the planner's speed and acceleration limits, obstacles on
    the way ignored. Hover points are tried on a grid round the person (2.5 m, 2.5 degrees, the three flight levels)."""
    import world as W
    x0 = np.array(W.LAUNCH)
    g, b = np.meshgrid(np.arange(P.keep_out, P.look_range + 0.1, 2.5), np.radians(np.arange(0.0, 360.0, 2.5)))
    for t in np.arange(0.0, t_end, dt):
        xy, hd = walk.at(t)
        p, h = xy[target], hd[target]
        pts = p + np.stack([g * np.cos(b), g * np.sin(b)], -1)
        near = np.hypot(pts[..., 0] - x0[0], pts[..., 1] - x0[1]) <= reach(t)
        if not near.any():
            continue
        q = pts[near]
        for z in W.ALTITUDES:
            cam = np.column_stack([q, np.full(len(q), z)])
            r, al, el, _ = S.look_geometry(cam, np.broadcast_to(p, q.shape), h, P)
            ok = S.d_prime(r, al, el, walk.speed[target], cond, P)[0] >= P.d0
            ok &= world.free_at(q, z)
            if ok.any() and world.los(q[ok], z, np.broadcast_to(p, q[ok].shape), P.face_z).any():
                return float(t)
    return float("nan")


def runs_of(name):
    f = SIM / "data" / "experiments" / (name + ".jsonl")
    return [json.loads(line) for line in f.read_text().splitlines() if line.strip()] if f.exists() else []


NAMES = {8: "eight", 16: "sixteen", 32: "thirtytwo", 64: "sixtyfour"}


def result_3():
    print("Result 3: time to identify")
    import crowd as C
    import search as SR
    world, net, _ = SR.context()
    area = float(world.search_area.sum() * world.res ** 2)
    clear = Conditions()
    z = SR.START_ALT - 0.9
    g50 = brentq(lambda g: float(S.p_detect(1.0, math.hypot(g, z), math.atan2(z, g), clear, P)) - 0.5, 20.0, 600.0)
    tilt = math.radians(P.cruise_tilt)
    width = 2.0 * (g50 * math.cos(tilt) + SR.START_ALT * math.sin(tilt)) * math.tan(math.radians(P.hfov) / 2.0)
    gamma = width * QP.v_a / area
    k_min = int(tex["kmin"])
    bound_b = {n: P.t_look * ((n - 1) / 2.0 + k_min) for n in NAMES}
    print("  search area %.0f m2, %.1f km of path; detection range %.0f m on the ground, sweep width %.0f m; search rate %.4f /s"
          % (area, net.total_length / 1000.0, g50, width, gamma))
    macro("searcharea", round(area, -2), "%.0f")
    macro("pathkm", net.total_length / 1000.0, "%.1f")
    macro("detrange", g50, "%.0f")
    macro("sweepwidth", width, "%.0f")
    macro("gamma", gamma, "%.3f")
    macro("meanrandom", 1.0 / gamma, "%.0f")
    macro("meansweep", 0.5 / gamma, "%.0f")
    macro("tlook", P.t_look, "%.0f")
    res = {"search_area_m2": area, "path_m": float(net.total_length), "detection_range_m": g50, "sweep_width_m": width, "gamma": gamma,
           "looking_bound_s": bound_b, "sizes": {}}
    for n, word in NAMES.items():
        rs = [r for r in runs_of("size_%02d" % n) if r["target"] is not None]
        found = [r for r in rs if r["outcome"] == "right" and r.get("t_look") is not None]
        if found:                                                    # the bound holds over the runs that name the person: p_s is their share
            bound_b[n] = P.t_look * ((len(found) / len(rs) * n - 1) / 2.0 + k_min)
        macro("lookbound" + word, bound_b[n], "%.0f")
        if not found:
            continue
        t = np.array([r["time"] for r in found])
        seen, first = np.array([r["t_seen"] for r in found]), np.array([r["t_look"] for r in found])
        people = np.array([r["people_looked"] for r in found])
        res["sizes"][n] = {"runs_present": len(rs), "found": len(found), "median_time": float(np.median(t)), "mean_time": float(t.mean()),
                           "median_seen": float(np.median(seen)), "mean_seen": float(seen.mean()),
                           "median_seen_to_look": float(np.median(first - seen)), "mean_seen_to_look": float((first - seen).mean()),
                           "median_look_to_end": float(np.median(t - first)), "mean_look_to_end": float((t - first).mean()),
                           "mean_people_looked": float(people.mean()), "mean_looks": float(np.mean([r["looks"] for r in found])),
                           "mean_looks_target": float(np.mean([r["looks_target"] for r in found])),
                           "least_people_expected": (len(found) / len(rs) * n + 1.0) / 2.0}
        v = res["sizes"][n]
        print("  %2d people: %d of %d found; time mean %.0f s (median %.0f): seen after %.0f, then %.0f to the first look with a face, then %.0f; "
              "%.1f people looked at (at least %.1f on average for any policy), %.1f looks, %.1f at the missing person; looking bound %.0f s"
              % (n, len(found), len(rs), v["mean_time"], v["median_time"], v["mean_seen"], v["mean_seen_to_look"], v["mean_look_to_end"],
                 v["mean_people_looked"], v["least_people_expected"], v["mean_looks"], v["mean_looks_target"], bound_b[n]))
        se = float(people.std(ddof=1) / math.sqrt(len(people))) if len(people) > 1 else float("inf")
        check("%d people: at least (p N + 1) / 2 people looked at on average" % n, v["mean_people_looked"] + 2.0 * se >= v["least_people_expected"],
              "(%.1f +- %.1f against %.1f)" % (v["mean_people_looked"], se, v["least_people_expected"]))
        for key, val in (("time", v["mean_time"]), ("mediantime", v["median_time"]), ("seen", v["mean_seen"]), ("seentolook", v["mean_seen_to_look"]),
                         ("looktoend", v["mean_look_to_end"]), ("people", v["mean_people_looked"]), ("leastpeople", v["least_people_expected"]),
                         ("looks", v["mean_looks"]), ("lookstarget", v["mean_looks_target"])):
            macro(key + word, val, "%.1f" if key in ("people", "leastpeople", "looks", "lookstarget") else "%.0f")
        macro("ratio" + word, v["mean_time"] / bound_b[n], "%.0f")
        macro("perperson" + word, v["mean_time"] / v["mean_people_looked"], "%.0f")
        macro("looktime" + word, v["mean_looks"] * P.t_look / v["mean_people_looked"], "%.0f")
        macro("present" + word, len(rs), "%d")
        macro("found" + word, len(found), "%d")
    if res["sizes"]:                                                 # how far above the bound on people examined, over the crowd sizes
        over = [100.0 * (v["mean_people_looked"] / v["least_people_expected"] - 1.0) for v in res["sizes"].values()]
        macro("peopleoverlow", min(over), "%.0f")
        macro("peopleoverhigh", max(over), "%.0f")
    if len(res["sizes"]) >= 2:                                       # how the planner's mean time grows with the crowd
        ns = sorted(res["sizes"])
        slope, const = np.polyfit(ns, [res["sizes"][n]["mean_time"] for n in ns], 1)
        macro("slope", slope, "%.1f")
        macro("slopeconst", const, "%.0f")
        res["time_per_person_s"] = float(slope)
        print("  mean time against crowd size: %.0f s + %.1f s per person" % (const, slope))
    # the informed drone, run by run, for the base condition
    base = [r for r in runs_of("size_16") if r["target"] is not None and r["outcome"] == "right"]
    if base:
        cache = ROOT / "figures" / "informed_time.json"
        old = json.loads(cache.read_text()) if cache.exists() else {}
        for r in base:
            if str(r["seed"]) not in old:
                crowd = C.make_crowd(net, r["seed"], 16)
                old[str(r["seed"])] = informed_time(world, C.Walk(crowd), crowd["target"], clear)
        cache.write_text(json.dumps(old))
        tau = np.array([old[str(r["seed"])] for r in base])
        t = np.array([r["time"] for r in base])
        first = np.array([r["t_look"] if r.get("t_look") is not None else np.nan for r in base])
        lower = tau + k_min * P.t_look
        check("no run beats the informed drone", bool(np.all(t >= lower - 1e-9)), "(smallest margin %.1f s)" % float((t - lower).min()))
        print("  informed drone, %d runs: in the cone after %.0f s on average (median %.0f); planner's time over the bound: median ratio %.1f, "
              "quartiles %.1f to %.1f; within twice the bound in %.0f %% of runs"
              % (len(base), tau.mean(), np.median(tau), np.median(t / lower), *np.percentile(t / lower, [25, 75]), 100.0 * np.mean(t <= 2.0 * lower)))
        macro("informedmean", float(tau.mean()), "%.0f")
        macro("informedmedian", float(np.median(tau)), "%.0f")
        macro("informedbound", float(np.mean(lower)), "%.0f")
        macro("informedratio", float(np.median(t / lower)), "%.1f")
        macro("informedratiolow", float(np.percentile(t / lower, 25)), "%.1f")
        macro("informedratiohigh", float(np.percentile(t / lower, 75)), "%.1f")
        macro("informedruns", len(base), "%d")
        res["informed"] = {"runs": len(base), "mean_tau": float(tau.mean()), "median_ratio": float(np.median(t / lower))}
    out["time"] = res


# ---- the experiments, condition by condition ---------------------------------------------------------------------
CONDITIONS = {"size_08": "eight", "size_16": "base", "size_32": "thirtytwo", "size_64": "sixtyfour", "wind_05": "windfive", "wind_10": "windten",
              "visibility_01000": "haze", "visibility_00300": "fog", "dusk": "dusk", "dusk_wind_10": "duskwind",
              "planner_nopredict": "nopredict", "planner_nearest": "nearest", "planner_route": "route",
              "planner_nopredict_32": "nopredictbig", "planner_nearest_32": "nearestbig", "planner_route_32": "routebig"}


def experiments():
    """Per condition: how often the search ends right, and how long it takes. Macros \\numexp<what><condition>."""
    print("The experiments")
    res = {}
    for name, word in CONDITIONS.items():
        rs = runs_of(name)
        if not rs:
            continue
        there = [r for r in rs if r["target"] is not None]
        away = [r for r in rs if r["target"] is None]
        t_there = [r["time"] for r in there if r["outcome"] == "right"]
        t_away = [r["time"] for r in away if r["outcome"] == "right"]
        v = {"runs": len(rs), "right": sum(r["outcome"] == "right" for r in rs) / len(rs),
             "named": len(t_there) / max(len(there), 1), "said_absent": len(t_away) / max(len(away), 1),
             "wrong_person": sum(r["outcome"] == "wrong_person" for r in rs), "wrong_absent": sum(r["outcome"] == "wrong_absent" for r in rs),
             "undecided": sum(r["outcome"] == "undecided" for r in rs) / len(rs),
             "median_there": float(np.median(t_there)) if t_there else None, "median_away": float(np.median(t_away)) if t_away else None,
             "mean_looks": float(np.mean([r["looks"] for r in rs]))}
        res[name] = v
        check("%s: every run has an outcome the table counts" % name,
              all(r["outcome"] in ("right", "wrong_person", "wrong_absent", "undecided") for r in rs))
        print("  %-22s %3d runs: right %5.1f %%; named when there %5.1f %% (median %s s); said absent when absent %5.1f %% (median %s s); "
              "wrong person %d, wrongly absent %d, undecided %4.1f %%" % (
                  name, v["runs"], 100 * v["right"], 100 * v["named"], "%.0f" % v["median_there"] if t_there else "-", 100 * v["said_absent"],
                  "%.0f" % v["median_away"] if t_away else "-", v["wrong_person"], v["wrong_absent"], 100 * v["undecided"]))
        macro("expruns" + word, v["runs"], "%d")
        macro("expright" + word, 100 * v["right"], "%.0f")
        macro("expnamed" + word, 100 * v["named"], "%.1f")
        macro("expabsent" + word, 100 * v["said_absent"], "%.0f")
        macro("expundecided" + word, 100 * v["undecided"], "%.0f")
        macro("expwrong" + word, v["wrong_person"], "%d")
        macro("expwrongabsent" + word, v["wrong_absent"], "%d")
        tex["expmedian" + word] = "%.0f" % v["median_there"] if t_there else "--"
        tex["expmedianabsent" + word] = "%.0f" % v["median_away"] if t_away else "--"
        macro("exppresent" + word, len(there), "%d")
        macro("expwrongabsentpct" + word, 100.0 * v["wrong_absent"] / max(len(there), 1), "%.1f")
        said = len(t_away) + v["wrong_absent"]                        # every time the search ends with "not on the island"
        macro("expsaidabsent" + word, said, "%d")
        macro("expsaidabsentwrongpct" + word, 100.0 * v["wrong_absent"] / max(said, 1), "%.0f")
        p_named = v["named"]
        macro("expnamedse" + word, 100.0 * math.sqrt(p_named * (1.0 - p_named) / max(len(there), 1)), "%.1f")
        if len(t_there) >= 20:                                        # 95 % interval of the median by bootstrap
            rng = np.random.default_rng(0)
            med = np.median(rng.choice(t_there, (2000, len(t_there))), axis=1)
            macro("expmedianlo" + word, float(np.percentile(med, 2.5)), "%.0f")
            macro("expmedianhi" + word, float(np.percentile(med, 97.5)), "%.0f")
    # the same crowds are used in every condition of one crowd size: compare each condition with its base, crowd by crowd
    from scipy.stats import binomtest
    pairs = {}
    for name, word in CONDITIONS.items():
        ref = "size_32" if name.endswith("_32") else "size_16"
        if name.startswith("size_") or name not in res or ref not in res:
            continue
        a_runs = {r["seed"]: r for r in runs_of(ref) if r["target"] is not None}
        b_runs = {r["seed"]: r for r in runs_of(name) if r["target"] is not None}
        both = [(a_runs[k], b_runs[k]) for k in a_runs if k in b_runs]
        if not both:
            continue
        only_a = sum(a["outcome"] == "right" and b["outcome"] != "right" for a, b in both)
        only_b = sum(a["outcome"] != "right" and b["outcome"] == "right" for a, b in both)
        diff = np.array([b["time"] - a["time"] for a, b in both if a["outcome"] == "right" and b["outcome"] == "right"])
        if len(diff) < 20:
            continue
        sooner, later = int((diff > 0).sum()), int((diff < 0).sum())      # the base condition sooner, or later
        pv = binomtest(sooner, sooner + later, 0.5).pvalue if sooner + later else 1.0
        rng = np.random.default_rng(0)
        med = np.median(rng.choice(diff, (2000, len(diff))), axis=1)
        pairs[name] = {"crowds": len(both), "both_named": len(diff), "base_sooner": sooner, "base_later": later, "sign_test_p": float(pv),
                       "median_extra_s": float(np.median(diff)), "ci95": [float(np.percentile(med, 2.5)), float(np.percentile(med, 97.5))],
                       "named_only_by_base": only_a, "named_only_by_this": only_b}
        print("  %-22s against %s, %d crowds with the person: both name them in %d; the base is sooner in %d and later in %d (sign test p = %.2g); "
              "median extra time %.0f s (95 %% %.0f to %.0f); named only by the base %d, only by this %d"
              % (name, ref, len(both), len(diff), sooner, later, pv, np.median(diff), pairs[name]["ci95"][0], pairs[name]["ci95"][1], only_a, only_b))
        macro("pairboth" + word, len(diff), "%d")
        macro("pairsooner" + word, sooner, "%d")
        macro("pairsoonerpct" + word, 100.0 * sooner / max(sooner + later, 1), "%.0f")
        macro("pairextra" + word, float(np.median(diff)), "%.0f")
        macro("pairextralo" + word, pairs[name]["ci95"][0], "%.0f")
        macro("pairextrahi" + word, pairs[name]["ci95"][1], "%.0f")
        macro("paironlybase" + word, only_a, "%d")
        macro("paironlythis" + word, only_b, "%d")
        tex["pairp" + word] = "$p < 0.001$" if pv < 0.001 else ("$p = %.3f$" % pv if pv < 0.01 else "$p = %.2f$" % pv)
    out["paired"] = pairs
    macro("expwrongtotal", sum(v["wrong_person"] for v in res.values()), "%d")
    macro("expwrongabsenttotal", sum(v["wrong_absent"] for v in res.values()), "%d")
    macro("exprunstotal", sum(v["runs"] for v in res.values()), "%d")
    macro("tmax", P.t_max, "%.0f")
    out["experiments"] = res


# ---- result 4: the quadrotor -------------------------------------------------------------------------------------
def result_4():
    print("Result 4: the quadrotor")
    tilt = lambda w: math.degrees(math.atan(QP.rho * QP.CdS * w * w / (2.0 * QP.m * QP.g)))
    sim = {}
    for w in (5.0, 10.0):
        q = Q.Quadrotor((0.0, 0.0, 30.0), wind_xy=Q.wind_vector(w), P=QP)
        q.advance(40.0)
        sim[w] = math.degrees(q.tilt)
        check("hover tilt in %.0f m/s wind" % w, abs(sim[w] - tilt(w)) < 0.05, "(simulated %.2f deg, closed form %.2f deg)" % (sim[w], tilt(w)))
    v_top = math.sqrt(2.0 * QP.m * QP.g * math.tan(QP.max_tilt) / (QP.rho * QP.CdS))
    a_tilt = math.degrees(math.atan(QP.a_lim / QP.g))
    v, a = QP.v_a, QP.a_lim
    for D in (20.0, 75.0, 300.0):
        closed = D / v + v / a if D >= v * v / a else 2.0 * math.sqrt(D / a)
        code = Q.leg_time((0.0, 0.0, 30.0), (D, 0.0, 30.0), (0.0, 0.0), QP)
        check("hover to hover over %.0f m" % D, abs(closed - code) < 0.02 * closed, "(closed form %.2f s, planner's model %.2f s)" % (closed, code))
    macro("tiltfive", tilt(5.0), "%.1f")
    macro("tiltten", tilt(10.0), "%.1f")
    macro("vtop", v_top, "%.1f")
    macro("atilt", a_tilt, "%.0f")
    macro("amax", QP.g * math.tan(QP.max_tilt), "%.1f")
    macro("dstop", v * v / (2.0 * a), "%.1f")
    macro("dcruise", v * v / a, "%.0f")
    macro("wnloop", QP.att_wn / QP.pos_wn, "%.0f")
    out["quadrotor"] = {"hover_tilt_deg": {"%.0f" % w: [sim[w], tilt(w)] for w in sim}, "top_airspeed": v_top, "tilt_for_a_lim_deg": a_tilt}


# ---- result 5: the pixel budget ----------------------------------------------------------------------------------
def result_5():
    print("Result 5: the pixel budget")
    npx = 5184 * 3888
    area = lambda n: npx * P.b_e ** 2 / n ** 2
    r200 = P.b_e / (P.iota_w * 200.0)
    h200 = float(S.box_px(math.hypot(200.0, 29.1), math.atan2(29.1, 200.0), P))
    print("  one 20 MP frame at 16 eye pixels covers %.0f m2, at n50 = %.1f px %.0f m2; the wide camera at 200 m: a person %.1f px tall, eyes %.2f px apart"
          % (area(16.0), P.n50, area(P.n50), h200, r200))
    macro("areasixteen", area(16.0), "%.0f")
    macro("areanfifty", round(area(P.n50), -1), "%.0f")
    macro("eyeswide", r200, "%.2f")
    macro("boxwide", h200, "%.0f")
    macro("megapixels", npx / 1e6, "%.1f")
    out["pixels"] = {"area_at_16_px": area(16.0), "area_at_n50": area(P.n50), "wide_eye_px_at_200_m": r200}


def main():
    result_1()
    result_2()
    result_3()
    experiments()
    result_4()
    result_5()
    for k, v in (("dzero", "%.0f" % P.d0), ("dmax", "%.1f" % P.d_max), ("nfifty", "%.1f" % P.n50), ("mres", "%.1f" % P.m_res),
                 ("sigmaalpha", "%.0f" % P.sigma_alpha), ("alphamax", "%.0f" % P.alpha_max), ("epszero", "%.0f" % P.eps0),
                 ("sigmaeps", "%.0f" % P.sigma_eps), ("af", "%.2f" % P.a_f), ("gdusk", "%.2f" % P.g_dusk), ("gsun", "%.2f" % P.g_sun), ("gwalk", "%.1f" % P.g_walk),
                 ("kblur", "%.1f" % P.k_blur), ("epsout", "%.2f" % P.eps_out), ("hfifty", "%.1f" % P.h50), ("ah", "%.1f" % P.a_h),
                 ("aC", "%.1f" % P.a_C), ("aL", "%.1f" % P.a_L), ("Ks", "%.1f" % P.K_s), ("nbar", "%.0f" % P.n_bar), ("pizero", "%.1f" % P.pi0)):
        tex[k] = v
    (ROOT / "figures").mkdir(exist_ok=True)
    (ROOT / "figures" / "analysis.json").write_text(json.dumps(out, indent=1, default=float))
    lines = ["% Written by report/src/analysis_numbers.py from sim/model/params.py. Do not edit by hand."]
    lines += ["\\newcommand{\\num%s}{%s}" % (k, v) for k, v in sorted(tex.items())]
    (ROOT / "numbers.tex").write_text("\n".join(lines) + "\n")
    print("%d numbers written to report/numbers.tex; %s" % (len(tex), "ALL AGREE" if not bad else "DISAGREE: " + ", ".join(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
