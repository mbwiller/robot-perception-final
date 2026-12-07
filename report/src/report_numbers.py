"""Numbers of the report that are not in numbers.tex: the sensor fits and the searches with Unreal in the loop
(tasks M3 and M8). Writes report/numbers_report.tex, report/loop_table.tex and report/figures/loop.pdf.

    sim/.venv/bin/python report/src/report_numbers.py               everything; Python-tier draws are cached
    sim/.venv/bin/python report/src/report_numbers.py --workers 12  more processes for the draws
    sim/.venv/bin/python report/src/report_numbers.py --draws 31    draws of the Python tier per Unreal search

Where the numbers come from:
    sensor fits          sim/data/sensor_fit.json, written by sim/model/fit_sensors.py (run that first after new tables
                         or new run logs)
    Unreal in the loop   sim/data/closed_loop/*.json, one log per search (the folder before_detector_fix and files
                         called trial_* are left out)
    the Python tier      for each Unreal search, the same crowd and conditions searched again with the sensors drawn
                         from their laws, `--draws` times; cached in report/figures/loop_python.json. The cache is
                         keyed by the model's parameters, so a change in sim/model/params.py runs the draws again.

A search counts as one of the ten runs of task J5 when its name has no suffix after the planner's name (the Mac's
earlier searches are called ..._onebox, people standing, and ..._walk). Those are listed in the table and are not
counted in the agreement figure.
"""
import argparse
import csv
import hashlib
import json
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
SIM = ROOT.parent / "sim"
sys.path[:0] = [str(SIM / "model"), str(SIM / "world"), str(ROOT / "src")]

LOOPS = SIM / "data" / "closed_loop"
CACHE = ROOT / "figures" / "loop_python.json"
MACHINE_PEOPLE = (29, 16)              # people built on the Windows machine and on the Mac: the crowd depends on it

tex = {}


def macro(name, value, fmt="%s"):
    tex[name] = (fmt % value) if not isinstance(value, str) else value


def thousands(n):
    return ("%d" % n) if n < 10000 else "{:,}".format(int(n)).replace(",", "\\,")


# ---- sensor fits ---------------------------------------------------------------------------------------------------
def fits():
    f = json.loads((SIM / "data" / "sensor_fit.json").read_text())
    a, d = f["faces"], f["detector"]
    macro("fitpeople", a["people"], "%d")
    macro("fitrows", thousands(a["rows"]))
    macro("fitfacecells", a["cells_worth_a_look"], "%d")
    macro("fitfacecellsok", a["cells_worth_a_look_within_20pct"], "%d")
    macro("fitfacecellspct", 100.0 * a["cells_worth_a_look_within_20pct"] / a["cells_worth_a_look"], "%.0f")
    macro("fitfaceallcells", a["cells"], "%d")
    macro("fitfaceallcellsok", a["cells_within_20pct"], "%d")
    macro("fitscatter", a["scatter_sd"], "%.2f")
    macro("fitrightstrong", 100.0 * a["one_look"]["right_gt_100"], "%.0f")
    macro("fitrightagainst", 100.0 * a["one_look"]["right_lt_1"], "%.1f")
    macro("fitstrangerfor", 100.0 * a["one_look"]["stranger_gt_1"], "%.1f")
    macro("fitmuzero", a["mu0"], "%.3f")
    macro("fitsigmazero", a["sigma0"], "%.3f")
    macro("fitdetframes", d["frames"], "%d")
    macro("fitdetrows", thousands(d["rows"]))
    macro("fitdetcells", d["arc_cells"], "%d")
    macro("fitdetcellsok", d["arc_cells_within_0.1"], "%d")
    if "arc_sure" in d:
        macro("fitdetsure", d["arc_sure"], "%d")
        macro("fitdetsureok", d["arc_sure_within_0.1"], "%d")
        macro("fitdetmid", d["arc_mid"], "%d")
        macro("fitdetmidlaw", d["arc_mid_law"], "%.2f")
        macro("fitdetmiddetected", d["arc_mid_detected"], "%.2f")
    macro("fitdetcellspct", 100.0 * d["arc_cells_within_0.1"] / d["arc_cells"], "%.0f")
    macro("fitfalserate", d["false_rate"], "%.3f")
    loop = f.get("loop", {})
    w = loop.get("walking")
    if w:
        macro("fitwalkfactor", w["factor"], "%.2f")
        macro("fitwalklooks", w["looks"], "%d")
        macro("fitwalkruns", w["runs"], "%d")
        if "lowest" in w:
            macro("fitwalklow", w["lowest"], "%.1f")
            macro("fitwalkhigh", w["highest"], "%.1f")
    s = loop.get("in the standing pose")
    if s:
        macro("fitstandfactor", s["factor"], "%.2f")
        macro("fitstandlooks", s["looks"], "%d")
    # the world (MODEL_SPEC.md section 2; counted from the survey data by sim/world/world.py)
    macro("worldbuildings", 49, "%d")
    macro("worldtrees", 569, "%d")


# ---- what the figures show, in numbers ---------------------------------------------------------------------------------
def figs():
    """From report/figures/numbers.json, which src/make_figures.py writes: the wide camera's law against the searches'
    own frames, the camera model against the rendered outlines, the line of sight against the render."""
    f = ROOT / "figures" / "numbers.json"
    if not f.exists():
        return
    d = json.loads(f.read_text())
    det = d.get("detection", {})
    fog = d.get("fog_light")
    if fog:
        macro("fogpoints", fog["points_worth_a_look"], "%d")
        macro("fogpointsok", fog["law_within_20pct"], "%d")
    full = det.get("search_full")
    if full:
        bins = full["bins_px_share_law_rows"]                          # [height px, detected share, law, person-frames]
        macro("detsearchframes", thousands(full["person_frames"]))
        macro("detsearchbins", len(bins), "%d")
        macro("detsearchbinsok", full["bins_law_within_0.1"], "%d")
        for name, px in (("ten", 10.0), ("fourteen", 14.0), ("nineteen", 19.0)):
            b = min(bins, key=lambda r: abs(r[0] - px))
            macro("detsearch" + name, b[1], "%.2f")
            macro("detlaw" + name, b[2], "%.2f")
        big = [r for r in bins if r[0] >= 22.0]
        macro("detceiling", sum(r[1] * r[3] for r in big) / sum(r[3] for r in big), "%.2f")
    part = det.get("search_partial")
    if part:
        bins = [r for r in part["bins_px_share_law_rows"] if r[0] >= 9.0]   # where the law says people should be found
        n = sum(r[3] for r in bins)
        macro("detpartialframes", thousands(part["person_frames"]))
        macro("detpartial", sum(r[1] * r[3] for r in bins) / n, "%.2f")
        macro("detpartiallaw", sum(r[2] * r[3] for r in bins) / n, "%.2f")
    px = d.get("pixel")
    if px:
        macro("pixpeople", thousands(px["people_in_full_view"]))
        macro("pixmedian", px["median_px"], "%.1f")
        macro("pixninety", px["p90_px"], "%.1f")
        macro("pixworst", px["worst_px"], "%.1f")
        macro("pixbeyond", px["beyond_5_px"], "%d")
    si = d.get("sight")
    if si:
        macro("sightpairs", si["pairs"], "%d")
        macro("sightagree", 100.0 * si["agree"], "%.1f")
        macro("sightblocked", 100.0 * (1.0 - si["render_sees"]), "%.0f")
    w = d.get("wind")
    if w:
        t = w["path_time_s"]
        macro("windtimeerr", max(abs(float(np.mean(v[0])) - v[1]) for k, v in t.items() if float(k) <= 10.0), "%.1f")


# ---- the searches with Unreal in the loop -----------------------------------------------------------------------------
def logs():
    out = []
    for f in sorted(LOOPS.glob("*.json")):
        if f.name.startswith("trial_"):
            continue
        d = json.loads(f.read_text())
        if "result" not in d:
            continue
        d["_file"] = f.name
        d["_j5"] = f.stem.endswith("_" + d["conditions"].get("mode", "info"))
        out.append(d)
    return out


def params_key():
    from params import Params
    return hashlib.sha1(repr(Params()).encode()).hexdigest()[:10]


def _draw(args):
    """One search of the Python tier on the crowd of an Unreal search. Returns (outcome, time, looks, target, start_dist)."""
    seed, n_log, present, built, cond, mode, k = args
    import crowd as C
    import search as SR
    from params import Conditions, Params
    _, net, _ = SR.context()
    crowd = C.make_crowd(net, seed, n_log, presets=["p%02d" % i for i in range(built)], present=present)
    r = SR.run(crowd, Conditions(**cond), Params(), k, mode)
    return r["outcome"], r["time"], r["looks"], r["target"], r.get("start_dist"), len(crowd["people"])


def python_tier(runs, draws, workers):
    """For each Unreal search the Python tier's results on the same crowd. The crowd of a seed depends on how many
    people the machine had built (the faces are shuffled before the routes are drawn), so both counts are tried and
    the one that gives the log's missing person and starting distance is kept."""
    import multiprocessing as mp
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    key = params_key()
    jobs = []
    for d in runs:
        name = d["run"]
        have = cache.get(name, {})
        if have.get("params") == key and len(have.get("draws", [])) >= draws:
            continue
        r, c = d["result"], d["conditions"]
        cond = {"light": c["light"], "wind": c["wind"], "visibility": c["visibility"]}
        jobs.append((name, r, cond, c.get("mode", "info")))
    if jobs:
        with mp.get_context("spawn").Pool(workers) as pool:
            for name, r, cond, mode in jobs:
                present = r["target"] is not None
                built = None
                for b in MACHINE_PEOPLE:                              # which machine's crowd is it
                    o = pool.map(_draw, [(r["seed"], r["n"], present, b, cond, mode, 1000)])[0]
                    same = o[5] == r["n"] and o[3] == r["target"] and (not present or abs((o[4] or 0) - r["start_dist"]) < 0.11)
                    if same:
                        built = b
                        break
                if built is None:
                    print("  %s: no crowd on this machine matches the log (missing person %s, start %s m); left out"
                          % (name, r["target"], r.get("start_dist")))
                    cache[name] = {"params": key, "draws": [], "built": None}
                    continue
                res = pool.map(_draw, [(r["seed"], r["n"], present, built, cond, mode, 1000 + k) for k in range(draws)], chunksize=1)
                cache[name] = {"params": key, "built": built, "draws": [[o[0], o[1], o[2]] for o in res]}
                CACHE.write_text(json.dumps(cache, indent=0))
                print("  %s: %d draws of the Python tier (crowd as with %d people built)" % (name, draws, built), flush=True)
    return {d["run"]: cache.get(d["run"], {"draws": []}) for d in runs}


def place(d, py):
    """Where the Unreal search falls among the Python tier's draws on its crowd."""
    r = d["result"]
    same = [t for o, t, _ in py["draws"] if o == r["outcome"]]
    out = {"n": len(py["draws"]), "same": len(same)}
    if same and r["outcome"] == "right":                              # a wrong answer is not timed against the model
        t = np.array(same)
        out.update(median=float(np.median(t)), lo=float(np.percentile(t, 10)), hi=float(np.percentile(t, 90)),
                   pct=float(np.mean(t <= r["time"])))
        out["inside"] = bool(out["lo"] <= r["time"] <= out["hi"])
    return out


def condition_words(c):
    w = ["dusk" if c["light"] == "dusk" else "midday"]
    if c["visibility"] < 5000:
        w.append("visibility %g m" % c["visibility"] if c["visibility"] < 1000 else "visibility %g km" % (c["visibility"] / 1000))
    if c["wind"] > 0:
        w.append("wind %g m/s" % c["wind"])
    return ", ".join(w)


OUTCOME = {"right": "right", "wrong_person": "wrong person", "wrong_absent": "wrong ``not here''", "undecided": "undecided"}


def loops(draws, workers):
    runs = logs()
    if not runs:
        return
    py = python_tier(runs, draws, workers)
    rows, placed = [], []
    for d in sorted(runs, key=lambda d: (not d["_j5"], d["result"]["seed"], d["run"])):
        r, c = d["result"], d["conditions"]
        p = place(d, py[d["run"]])
        looks = [k for k in d["looks"] if k.get("kind", "look") == "look"]
        mine = [k for k in looks if r["target"] is not None and k.get("person") == r["target"] and k.get("z") is not None]
        others = [k for k in looks if k.get("person") != r["target"] and k.get("z") is not None]
        placed.append((d, p, mine, others, looks))
        who = "planned" if d["_j5"] else ("earlier, standing" if "onebox" in d["run"] else "earlier, walking")
        answer = OUTCOME[r["outcome"]] if r["target"] is not None or r["outcome"] != "right" else "right (``not here'')"
        py_txt = "%.0f (%.0f--%.0f)" % (p["median"], p["lo"], p["hi"]) if "median" in p else "--"
        pos = ("%.0f\\,\\%%" % (100 * p["pct"])) if "pct" in p else "--"
        rows.append("%s & %d & %s & %s & %.0f & %d & %d & %s & %s \\\\" % (
            who, r["seed"], condition_words(c).replace("midday, visibility", "visibility"), answer, r["time"], r["looks"], r.get("people_looked", 0), py_txt, pos))
    (ROOT / "loop_table.tex").write_text("\n".join(rows) + "\n")

    j5 = [x for x in placed if x[0]["_j5"]]
    use = j5 if j5 else placed
    macro("loopruns", len(use), "%d")
    macro("loopjfive", len(j5), "%d")
    macro("loopright", sum(x[0]["result"]["outcome"] == "right" for x in use), "%d")
    macro("loopwrongperson", sum(x[0]["result"]["outcome"] == "wrong_person" for x in use), "%d")
    macro("loopundecided", sum(x[0]["result"]["outcome"] == "undecided" for x in use), "%d")
    comparable = [x for x in use if "inside" in x[1]]
    macro("loopplaced", len(comparable), "%d")
    macro("loopinside", sum(x[1]["inside"] for x in comparable), "%d")
    macro("loopdraws", draws, "%d")
    macro("loopwrongabsent", sum(x[0]["result"]["outcome"] == "wrong_absent" for x in use), "%d")
    macro("loopslower", sum(x[0]["result"]["time"] > x[1]["hi"] for x in comparable), "%d")
    macro("loopfaster", sum(x[0]["result"]["time"] < x[1]["lo"] for x in comparable), "%d")
    macro("loopabovemedian", sum(x[0]["result"]["time"] > x[1]["median"] for x in comparable), "%d")
    if comparable:
        macro("looptimeratio", float(np.median([x[0]["result"]["time"] / x[1]["median"] for x in comparable])), "%.1f")
    macro("looppresent", sum(x[0]["result"]["target"] is not None for x in use), "%d")
    macro("loopabsent", sum(x[0]["result"]["target"] is None for x in use), "%d")
    macro("loophours", sum(x[0].get("wall_s", 0.0) for x in use) / 3600.0, "%.1f")
    wall = [x[0]["wall_s"] / 60.0 for x in use if "wall_s" in x[0]]
    if wall:
        macro("loopwallmin", min(wall), "%.0f")
        macro("loopwallmax", max(wall), "%.0f")
    # the detector in these searches against the law, and the search that ended wrong
    sys.path.insert(0, str(SIM / "model"))
    import sensors as SN
    from params import Conditions, Params
    PP = Params()

    def frames(d, only_target=False):
        f = LOOPS / (d["run"] + ".detections.csv")
        if not f.exists():
            return None
        c = d["conditions"]
        cond = Conditions(light=c["light"], wind=c["wind"], visibility=c["visibility"])
        rows = [q for q in csv.DictReader(open(f)) if q["person"] != ""]
        if only_target:
            rows = [q for q in rows if q["person"] == str(d["result"]["target"])]
        if not rows:
            return 0, 0, 0.0
        pd = SN.p_detect(np.array([float(q["nu"]) for q in rows]), np.array([float(q["slant_m"]) for q in rows]),
                         np.radians([float(q["elev_deg"]) for q in rows]), cond, PP)
        return len(rows), sum(q["detected"] == "1" for q in rows), float(np.sum(pd))
    al = [frames(x[0]) for x in use]
    al = [q for q in al if q]
    if al:
        macro("loopdetframes", thousands(sum(q[0] for q in al)))
        macro("loopdetshare", 100.0 * sum(q[1] for q in al) / sum(q[2] for q in al), "%.0f")
    for x in use:
        r = x[0]["result"]
        if r["outcome"] == "wrong_absent":
            q = frames(x[0], only_target=True)
            dr = py[x[0]["run"]]["draws"]
            macro("loopwrongseed", r["seed"], "%d")
            macro("loopwrongtime", r["time"], "%.0f")
            macro("loopwronglooked", r.get("people_looked", 0), "%d")
            macro("loopwrongsame", sum(o == "wrong_absent" for o, _, _ in dr), "%d")
            macro("loopwrongpyright", sum(o == "right" for o, _, _ in dr), "%d")
            if q:
                macro("loopwrongframes", q[0], "%d")
                macro("loopwrongdetected", q[1], "%d")
                macro("loopwronglaw", q[2], "%.0f")
    mine = [k for x in use for k in x[2]]
    others = [k for x in use for k in x[3]]
    looks = [k for x in use for k in x[4]]
    if mine:
        macro("looptargetlooks", len(mine), "%d")
        macro("looptargetz", float(np.mean([k["z"] for k in mine])), "%.1f")
        macro("looptargetmodel", float(np.mean([k["d_model"] for k in mine])), "%.1f")
        macro("looptargetratio", float(np.mean([k["z"] for k in mine]) / np.mean([k["d_model"] for k in mine])), "%.2f")
    if others:
        macro("loopstrangerlooks", len(others), "%d")
        macro("loopstrangerz", float(np.mean([k["z"] for k in others])), "%.1f")
        macro("loopstrangersd", float(np.std([k["z"] for k in others])), "%.1f")
    if looks:
        macro("looplooks", len(looks), "%d")
        macro("loopfaces", sum(k.get("z") is not None for k in looks), "%d")
        macro("loopheads", sum(bool(k.get("head_in_view")) for k in looks), "%d")
    err = [x[0]["detection_position_error_m"]["centre"] for x in use if "detection_position_error_m" in x[0]]
    if err:
        macro("loopposmedian", float(np.median([e["median"] for e in err])), "%.2f")
        macro("loopposninety", float(np.median([e["p90"] for e in err])), "%.1f")
    wide = [x[0]["seconds_per_wide_frame"]["all"] for x in use if "seconds_per_wide_frame" in x[0]]
    if wide:
        macro("loopwideseconds", float(np.median(wide)), "%.1f")

    # the sentence for the abstract and the conclusions, from what has been run
    n, right, ins, npl = len(use), int(tex["loopright"]), int(tex["loopinside"]), int(tex["loopplaced"])
    what = "searches" if j5 else "earlier searches"
    s = ("In %d %s with the renderer and both networks in the loop the drone gives the right answer in %d" % (n, what, right))
    if npl:
        s += ("; its time lies inside the middle 80\\,\\%% of the model's own times on the same crowd in %d of the %d searches that "
              "end right." % (ins, npl))
    else:
        s += "."
    macro("loopsentence", s)
    figure(placed)
    print("Unreal in the loop: %d searches (%d of task J5); right %s; inside the Python tier's middle 80 %%: %s of %s"
          % (len(placed), len(j5), tex["loopright"], tex["loopinside"], tex["loopplaced"]))


def figure(placed):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import make_figures as MF                                          # the report's plot style
    rows = [x for x in placed if x[1]["n"]]
    if any(x[0]["_j5"] for x in rows):                                 # the ten runs of task J5; the Mac's earlier ones are in the table
        rows = [x for x in rows if x[0]["_j5"]]
    if not rows:
        return
    fig, ax = plt.subplots(figsize=(6.3, 1.0 + 0.15 * len(rows)))
    for i, (d, p, *_ ) in enumerate(rows):
        y = len(rows) - 1 - i
        r, c = d["result"], d["conditions"]
        if "median" in p:
            ax.plot([p["lo"], p["hi"]], [y, y], color=MF.SEQ[2][0], lw=5, solid_capstyle="butt", zorder=1)
            ax.plot([p["median"]] * 2, [y - 0.28, y + 0.28], color=MF.SEQ[2][1], lw=1.4, zorder=2)
        ok = r["outcome"] == "right"
        ax.plot(r["time"], y, "o", ms=5, mfc=MF.CAT[1] if ok else "white", mec=MF.CAT[1], mew=1.2, zorder=3)
        who = "" if d["_j5"] else (" (earlier, standing)" if "onebox" in d["run"] else " (earlier)")
        lab = "crowd %d, %s%s%s" % (r["seed"], condition_words(c), "" if r["target"] is not None else ", person absent", who)
        ax.text(-0.01, y, lab, transform=ax.get_yaxis_transform(), ha="right", va="center", fontsize=7, color=MF.INK)
    ax.set_yticks([])
    ax.set_ylim(-0.7, len(rows) - 0.3)
    ax.set_xlim(0, None)
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("time to the answer (s)")
    ax.plot([], [], "o", ms=5, mfc=MF.CAT[1], mec=MF.CAT[1], label="renderer and networks in the loop")
    ax.plot([], [], color=MF.SEQ[2][0], lw=5, label="Python tier, same crowd")
    ax.legend(loc="lower left", bbox_to_anchor=(-0.02, 1.0), ncol=2, fontsize=7, borderaxespad=0.2)
    fig.subplots_adjust(left=0.40, right=0.985, top=1.0 - 0.24 / (1.0 + 0.15 * len(rows)), bottom=0.42 / (1.0 + 0.15 * len(rows)))
    fig.savefig(ROOT / "figures" / "loop.pdf")
    fig.savefig(ROOT / "figures" / "loop.png")
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--draws", type=int, default=31)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    fits()
    figs()
    loops(a.draws, a.workers)
    for k in ("loopsentence",):
        tex.setdefault(k, "")
    lines = ["% Written by src/report_numbers.py. Do not edit."]
    lines += ["\\newcommand{\\num%s}{%s}" % (k, v) for k, v in sorted(tex.items())]
    (ROOT / "numbers_report.tex").write_text("\n".join(lines) + "\n")
    print("wrote numbers_report.tex (%d numbers)" % len(tex))


if __name__ == "__main__":
    main()
