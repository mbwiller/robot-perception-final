"""Numbers, one table and the simulation pictures added in the final pass of the report (7 Dec).

    sim/.venv/bin/python report/src/extra_numbers.py

Like analysis_numbers.py it computes each number from the model's own code and parameters, checks every new closed
form of Appendix A against the code it describes, and exits non-zero if one disagrees. It writes

    report/numbers_extra.tex     one LaTeX macro per number (names start with \\numx)
    report/walk_table.tex        the 17 looks of the rendered trial search, with the belief update of each
    report/figures/sim/*.jpg     renders of the island and frames of the rendered searches, reduced for the PDF

It does not touch numbers.tex or numbers_report.tex.
"""
import json
import math
import pathlib
import sys

import numpy as np
from scipy.optimize import brentq
from scipy.special import ndtri

ROOT = pathlib.Path(__file__).resolve().parent.parent
SIM = ROOT.parent / "sim"
sys.path[:0] = [str(SIM / "model"), str(SIM / "world")]
import quadrotor as Q  # noqa: E402
import sensors as S  # noqa: E402
from params import Conditions, Params  # noqa: E402

P = Params()
QP = Q.QuadParams()
tex, bad = {}, []
START_ALT = 30.0                                       # search.START_ALT: the level the drone starts at [m]
CLEAR = 1e13                                           # visibility that stands for perfectly clear air [m]


def check(name, ok, detail=""):
    print("  [%s] %s %s" % ("ok" if ok else "DISAGREE", name, detail))
    if not ok:
        bad.append(name)


def macro(name, value, fmt="%.1f"):
    tex[name] = fmt % value if not isinstance(value, str) else value


# ---- the detection law: where P_D is one half, and what fog and dusk do to it ---------------------------------------
def detection():
    print("Detection law")
    z = START_ALT - 0.9                                # camera above the middle of a person
    k = P.iota_w * P.h50

    def g_half(cond):
        return brentq(lambda g: float(S.p_detect(1.0, math.hypot(g, z), math.atan2(z, g), cond, P)) - 0.5, 20.0, 900.0)

    closed = (P.H_T + math.sqrt(P.H_T ** 2 + 4.0 * k * (P.D_T * z - k * z * z))) / (2.0 * k)
    code = g_half(Conditions(visibility=CLEAR))
    check("clear air: ground range at which P_D = 1/2, closed form against the code", abs(closed - code) < 0.05,
          "(%.2f m, %.2f m)" % (closed, code))
    macro("detclear", closed, "%.0f")
    for name, cond in (("detmidday", Conditions()), ("dethaze", Conditions(visibility=1000.0)),
                       ("detfog", Conditions(visibility=300.0)), ("detdusk", Conditions(light="dusk")),
                       ("detduskfog", Conditions(light="dusk", visibility=300.0))):
        macro(name, g_half(cond), "%.0f")
    # the general statement: P_D = p on the surface nu h = h50 exp(Phi^-1(p) / a_h) C_rel^(-a_C / a_h) exp(a_L dusk / a_h)
    rng = np.random.default_rng(0)
    worst = 0.0
    for _ in range(2000):
        p = rng.uniform(0.02, 0.98)
        g = rng.uniform(30.0, 400.0)
        zz = rng.choice([20.0, 30.0, 40.0]) - 0.9
        cond = Conditions(light=rng.choice(["midday", "dusk"]), visibility=float(rng.choice([300.0, 1000.0, 10000.0])))
        r, el = math.hypot(g, zz), math.atan2(zz, g)
        need = (P.h50 * math.exp(ndtri(p) / P.a_h) * float(S.c_rel(r, cond.visibility, P.K_s)) ** (-P.a_C / P.a_h)
                * math.exp(P.a_L * (cond.light == "dusk") / P.a_h))
        nu = need / float(S.box_px(r, el, P))          # the share in view that puts the person on that surface
        if 0.0 < nu <= 1.0:
            worst = max(worst, abs(float(S.p_detect(nu, r, el, cond, P)) - p))
    check("the surface P_D = p in closed form, 2000 random cases", worst < 1e-9, "(largest error %.1e)" % worst)
    macro("dethninety", P.h50 * math.exp(ndtri(0.9) / P.a_h), "%.1f")
    macro("dethten", P.h50 * math.exp(ndtri(0.1) / P.a_h), "%.1f")
    macro("detband", math.exp((ndtri(0.9) - ndtri(0.1)) / P.a_h), "%.2f")
    macro("detduskmult", math.exp(P.a_L / P.a_h), "%.2f")
    macro("dethduskhalf", P.h50 * math.exp(P.a_L / P.a_h), "%.1f")
    macro("detfogmult", float(S.c_rel(100.0, 300.0, P.K_s)) ** (-P.a_C / P.a_h), "%.1f")
    macro("dethazemult", float(S.c_rel(100.0, 1000.0, P.K_s)) ** (-P.a_C / P.a_h), "%.2f")
    macro("detexp", P.a_C / P.a_h, "%.2f")
    print("  P_D = 1/2 at %s m (clear), %s (10 km), %s (1 km), %s (300 m), %s (dusk); dusk needs %s times the height"
          % tuple(tex[k] for k in ("detclear", "detmidday", "dethaze", "detfog", "detdusk", "detduskmult")))


# ---- looks: the mean evidence of one look and the mean number of looks ------------------------------------------------
def looks():
    print("Looks")
    lo, hi = S.z_range(P)
    z = np.linspace(lo, hi, 200001)
    dz = z[1] - z[0]
    q = P.sigma0 / 2.0
    f0 = (1.0 - P.eps_out) * S._phi(z) + P.eps_out * q

    def kl(d):
        f1 = (1.0 - P.eps_out) * S._phi(z - d) + P.eps_out * q
        return float(dz * np.sum(f1 * np.log(f1 / f0)))

    l_max = 1.0 + (1.0 - P.eps_out) / (P.eps_out * q * math.sqrt(2.0 * math.pi))
    odds0 = (1.0 - P.pi0) / P.n_bar / P.pi0
    need = P.decide / (1.0 - P.decide) / odds0
    L = math.log(need)
    grid = np.linspace(0.0, 8.0, 161)
    D = np.array([kl(d) for d in grid])
    check("mean evidence of a look rises with its separation, d' from 0 to 8", bool(np.all(np.diff(D) > 0)))
    check("and stays under ln l_max", bool(D.max() < math.log(l_max)), "(largest %.3f, ln l_max %.3f)" % (D.max(), math.log(l_max)))
    check("for a look without garbage it is d'^2 / 2", abs(float(dz * np.sum(S._phi(z - 2.0) * (2.0 * z - 2.0))) - 2.0) < 1e-6)
    macro("oddsneed", need, "%.0f")
    macro("logneed", L, "%.2f")
    macro("loglmax", math.log(l_max), "%.2f")
    for d, word in ((1.0, "one"), (2.0, "two"), (3.0, "three"), (4.0, "four"), (6.0, "six")):
        macro("kl" + word, kl(d), "%.2f")
        macro("wald" + word, L / kl(d), "%.1f")
    k_min = math.ceil(L / math.log(l_max))
    d_two = brentq(lambda d: L / kl(d) - k_min, 1.0, 8.0)
    macro("waldcross", d_two, "%.1f")
    print("  odds needed %.0f (ln %.2f); mean evidence at d' = 1, 2, 3, 6: %s; looks on average at least %s; "
          "the average needs no more than K_min = %d from d' = %.2f"
          % (need, L, [tex["kl" + w] for w in ("one", "two", "three", "six")],
             [tex["wald" + w] for w in ("one", "two", "three", "six")], k_min, d_two))
    # simulate looking at the missing person until named, to see the bound hold
    rng = np.random.default_rng(1)
    for d in (2.0, 3.0):
        n = []
        for _ in range(20000):
            s, k = 0.0, 0
            while s < L and k < 500:
                zz = rng.uniform(lo, hi) if rng.random() < P.eps_out else rng.normal(d, 1.0)
                s += math.log(float(S.likelihood_ratio(zz, d, P)))
                k += 1
            n.append(k)
        mean = float(np.mean(n))
        check("looks until named at d' = %.0f: simulated mean against the bound" % d, mean >= L / kl(d),
              "(%.2f against %.2f)" % (mean, L / kl(d)))
        macro("waldsim" + {2.0: "two", 3.0: "three"}[d], mean, "%.1f")


# ---- the belief update on a rendered search -------------------------------------------------------------------------
def pct(w):
    v = 100.0 * w
    return ("%.0f" if v >= 9.95 else "%.1f" if v >= 0.995 else "%.2f" if v >= 0.0095 else "%.3f") % v


def walk():
    print("The rendered trial search, look by look")
    f = SIM / "data" / "closed_loop" / "n16_s0001_present_midday_w0_v10000_info_walk.json"
    run = json.loads(f.read_text())
    res, rows, worst_w, drift = run["result"], [], 0.0, 0.0
    cond = Conditions(light=run["conditions"]["light"], visibility=run["conditions"]["visibility"], wind=run["conditions"]["wind"])
    now, n_target = [], 0
    for k, lk in enumerate(run["looks"], 1):
        target = lk.get("person") == res["target"]
        n_target += target
        who = "missing person" if target else "stranger"
        geom = "%.0f & %.0f" % (lk["range_m"], lk["face_off_deg"]) if lk.get("range_m") is not None else "-- & --"
        if lk["z"] is None:
            rows.append("%d & %.0f & %s & %s & %.1f & no face & 1 & %s & %s \\\\"
                        % (k, lk["t"], who, geom, lk["d_model"], pct(lk["weight_before"]), pct(lk["weight_after"])))
            continue
        l = lk["ratio"]                                 # as the search computed it, with the numbers it ran with
        w = lk["weight_before"] * l / (1.0 + lk["weight_before"] * (l - 1.0))
        worst_w = max(worst_w, abs(w - lk["weight_after"]) / max(lk["weight_after"], 1e-9))
        drift = max(drift, abs(float(S.likelihood_ratio(lk["z"], lk["d_model"], P)) / l - 1.0))
        ls = ("%.4f" if l < 0.01 else "%.3f" if l < 0.1 else "%.2f" if l < 10 else "%.0f") % l
        rows.append("%d & %.0f & %s & %s & %.1f & $%.1f$ & %s & %s & %s \\\\"
                    % (k, lk["t"], who, geom, lk["d_model"], lk["z"], ls, pct(lk["weight_before"]), pct(lk["weight_after"])))
        if target:
            # the same look read with the law as it is now: the scale of the 29-person fit and the walking factor
            elev = math.degrees(math.asin(min((lk["pos"][2] - P.face_z) / lk["range_m"], 1.0)))
            d_now = float(S.d_prime(lk["range_m"], lk["face_off_deg"], elev, 1.4, cond, P)[0])
            z_now = (lk["similarity"] - P.mu0) / P.sigma0
            now.append((d_now, z_now, float(S.likelihood_ratio(z_now, d_now, P)), lk["d_model"], lk["z"], l))
    check("the logged probability after each look follows from the closed-form update (A.4)", worst_w < 0.01,
          "(largest relative difference %.4f)" % worst_w)
    print("  the run used the first machine's fit: its ratios differ from (9) with today's numbers by up to %.0f %%" % (100 * drift))
    (ROOT / "walk_table.tex").write_text("\n".join(rows) + "\n")
    macro("walktime", res["time"], "%.0f")
    macro("walklooks", res["looks"], "%d")
    macro("walktargetlooks", n_target, "%d")
    macro("walkpeople", res["people_looked"], "%d")
    macro("walkseen", res["t_seen"], "%.0f")
    macro("walkfirstlook", res["t_look"], "%.0f")
    macro("walkdthen", np.mean([n[3] for n in now]), "%.1f")
    macro("walkzmean", np.mean([n[4] for n in now]), "%.1f")
    macro("walkdnow", np.mean([n[0] for n in now]), "%.1f")
    macro("walklthenlow", min(n[5] for n in now), "%.1f")
    macro("walklthenhigh", max(n[5] for n in now), "%.0f")
    macro("walklnowlow", min(n[2] for n in now), "%.0f")
    macro("walklnowhigh", max(n[2] for n in now), "%.0f")
    # how many of these looks the present law would have needed, starting from the same probability
    w0 = [lk for lk in run["looks"] if lk.get("person") == res["target"]][0]["weight_before"]
    odds, need = w0 / (1.0 - w0), None
    for k, n in enumerate(now, 1):
        odds *= n[2]
        if need is None and odds / (1.0 + odds) >= P.decide:
            need = k
    macro("walkneednow", need if need is not None else 0, "%d")
    print("  %d looks, %d at the missing person, named after %.0f s; mean score %.1f where the law then said %.1f and says %.1f now; "
          "ratios then %s, now %s; the present law names after %s of these looks"
          % (res["looks"], n_target, res["time"], np.mean([n[4] for n in now]), np.mean([n[3] for n in now]),
             np.mean([n[0] for n in now]), [round(n[5], 2) for n in now], [round(n[2]) for n in now], need))


# ---- the vehicle in a cross wind ------------------------------------------------------------------------------------
def vehicle():
    print("Vehicle")
    for w, word in ((5.0, "five"), (10.0, "ten")):
        macro("crab" + word, math.degrees(math.asin(w / QP.v_a)), "%.0f")
        macro("vgcross" + word, math.sqrt(QP.v_a ** 2 - w * w), "%.1f")
    v_top = math.sqrt(2.0 * QP.m * QP.g * math.tan(QP.max_tilt) / (QP.rho * QP.CdS))
    check("top airspeed from the tilt limit", abs(v_top - 23.0) < 0.1, "(%.2f m/s)" % v_top)
    macro("polepos", QP.pos_wn, "%.1f")
    macro("poleatt", QP.att_wn, "%.0f")
    macro("settle", 4.75 / QP.pos_wn, "%.1f")           # a critically damped second-order loop is within 5 % after 4.75 / wn


# ---- the level of the decision ----------------------------------------------------------------------------------------
def level():
    print("Level of the decision")
    import re
    from scipy.stats import binom
    have = dict(re.findall(r"\\newcommand\{\\num(\w+)\}\{([^}]*)\}", (ROOT / "numbers.tex").read_text()))
    said, wrong = int(have["expsaidabsentbase"]), int(have["expwrongabsentbase"])
    tail = float(binom.sf(wrong - 1, said, 1.0 - P.decide))
    print("  'not on the island' given %d times, wrong %d times: probability of that many or more at the level's 1 %%: %.1e"
          % (said, wrong, tail))
    e = math.floor(math.log10(tail))
    macro("absenttail", "%.0f\\times10^{%d}" % (tail / 10 ** e, e))
    check("that is far below any usual significance level", tail < 1e-3)


# ---- pictures ---------------------------------------------------------------------------------------------------------
def pictures():
    print("Pictures")
    from PIL import Image
    out = ROOT / "figures" / "sim"
    out.mkdir(parents=True, exist_ok=True)
    R = SIM / "ue" / "renders"
    G = ROOT / "deck" / "assets" / "gen"
    jobs = [(R / "refviews" / "aerial_south.png", "island_campus.jpg", 1500),
            (R / "refviews" / "island_south.png", "island_south.jpg", 900),
            (R / "refviews" / "southpoint.png", "island_southpoint.jpg", 1200),
            (R / "refviews" / "aerial_plaza.png", "island_plaza.jpg", 1200),
            (R / "refviews" / "bridge_from_queens.png", "island_bridge.jpg", 1200),
            (R / "refviews" / "drone_30m_techwalk.png", "island_drone30.jpg", 1200),
            (G / "wide.jpg", "wide.jpg", 1500), (G / "wide_person.png", "wide_person.jpg", 540),
            (G / "zoom_match.jpg", "zoom_match.jpg", 560), (G / "zoom_stranger.jpg", "zoom_stranger.jpg", 560),
            (G / "zoom_noface.jpg", "zoom_noface.jpg", 560), (G / "reference.jpg", "reference.jpg", 560)]
    jobs += [(G / ("yaw_%03d.jpg" % a), "yaw_%03d.jpg" % a, 560) for a in (0, 60, 105, 150)]
    jobs += [(R / "video" / "stills_v2" / (n + ".png"), "still_" + n[3:] + ".jpg", 1600)
             for n in ("03_approach_with_face_cone", "05_stranger_ruled_out", "06_no_face_look", "08_match_look")]
    for src, name, width in jobs:
        if not src.exists():
            check("picture " + name, False, "(missing %s)" % src)
            continue
        im = Image.open(src).convert("RGB")
        if im.width > width:
            im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
        im.save(out / name, quality=88, optimize=True)
    f = G / "data.json"
    if f.exists():
        d = json.loads(f.read_text())
        shown = {s["yaw"]: s for s in d["pose"]["shown"]}
        macro("yawzzero", shown[0]["z_this_person"], "%.1f")
        macro("yawzsixty", shown[60]["z_this_person"], "%.1f")
        macro("yawzonefive", shown[105]["z_this_person"], "%.1f")
        macro("yawdzero", shown[0]["d_all"], "%.1f")
        macro("yawdsixty", shown[60]["d_all"], "%.1f")
        macro("yawdonefive", shown[105]["d_all"], "%.1f")
        macro("yawfoundonefive", 100.0 * shown[105]["found"], "%.0f")
        macro("yawfoundonefifty", 100.0 * shown[150]["found"], "%.0f")
        macro("wideboxpx", d["wide"]["box_h_px"], "%.0f")
        macro("wideboxes", d["wide"]["boxes"], "%d")
        macro("zoomrange", d["looks"]["match"]["range_m"], "%.0f")
        macro("zoomz", d["looks"]["match"]["z"], "%.1f")
    print("  %d pictures in %s" % (len(jobs), out))


if __name__ == "__main__":
    detection()
    looks()
    walk()
    vehicle()
    level()
    pictures()
    lines = ["% Written by src/extra_numbers.py. Do not edit."]
    lines += ["\\newcommand{\\numx%s}{%s}" % (k, v) for k, v in sorted(tex.items())]
    (ROOT / "numbers_extra.tex").write_text("\n".join(lines) + "\n")
    print("wrote %d macros to numbers_extra.tex" % len(tex))
    if bad:
        print("DISAGREE: " + "; ".join(bad))
        sys.exit(1)
