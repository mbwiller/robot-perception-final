"""The Python experiments (task M6): many searches per condition, one factor changed at a time.

    python model/experiments.py --runs 300                 every condition below, 300 crowds each
    python model/experiments.py --runs 300 --only size     only the conditions whose name starts with "size"
    python model/experiments.py --summary                  the table of what has been run so far

The base condition is 16 people, midday, calm, clear, our planner. Each other condition changes one thing. The same
crowd seeds are used in every condition of the same crowd size, so differences between conditions are paired.
Every run is one line in sim/data/experiments/<condition>.jsonl; a stopped run picks up where it left off.
"""
import argparse
import json
import pathlib
import sys
import time

import numpy as np

SIM = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SIM / "model"))
import search as SR  # noqa: E402
from params import Conditions, Params  # noqa: E402

OUT = SIM / "data" / "experiments"
BASE = {"n": 16, "light": "midday", "wind": 0.0, "visibility": 10000.0, "mode": "info"}


def conditions():
    out = {}
    for n in (8, 16, 32, 64):
        out["size_%02d" % n] = dict(BASE, n=n)
    for w in (5.0, 10.0):
        out["wind_%02d" % w] = dict(BASE, wind=w)
    for v in (1000.0, 300.0):
        out["visibility_%05d" % v] = dict(BASE, visibility=v)
    out["dusk"] = dict(BASE, light="dusk")
    out["dusk_wind_10"] = dict(BASE, light="dusk", wind=10.0)          # the hard corner of MODEL_SPEC.md section 5.2
    for m in ("nopredict", "nearest", "route"):
        out["planner_%s" % m] = dict(BASE, mode=m)
        out["planner_%s_32" % m] = dict(BASE, mode=m, n=32)
    return out


def _one(args):
    name, c, seed = args
    import crowd as C
    world, net, _ = SR.context()
    t = time.time()
    r = SR.run(C.make_crowd(net, seed, c["n"]), Conditions(c["light"], c["visibility"], c["wind"]), Params(), seed, c["mode"])
    r["cpu_s"] = round(time.time() - t, 1)
    r["condition"] = name
    return r


def read(name):
    p = OUT / (name + ".jsonl")
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()] if p.exists() else []


def run(names, runs, workers):
    import multiprocessing as mp
    OUT.mkdir(parents=True, exist_ok=True)
    conds = conditions()
    SR.context()                                                     # builds the visibility table once
    with mp.get_context("spawn").Pool(workers) as pool:
        for name in names:
            done = {r["seed"] for r in read(name)}
            todo = [(name, conds[name], s) for s in range(1, runs + 1) if s not in done]
            if not todo:
                continue
            t0 = time.time()
            with open(OUT / (name + ".jsonl"), "a") as f:
                for k, r in enumerate(pool.imap_unordered(_one, todo, chunksize=1)):
                    f.write(json.dumps(r, default=float) + "\n")
                    f.flush()
                    if (k + 1) % 25 == 0 or k + 1 == len(todo):
                        el = time.time() - t0
                        print("  %-22s %4d of %d, %.0f min elapsed, about %.0f min left"
                              % (name, k + 1, len(todo), el / 60.0, el / (k + 1) * (len(todo) - k - 1) / 60.0), flush=True)


def quart(x):
    return "%4.0f (%4.0f-%4.0f)" % tuple(np.percentile(x, [50, 25, 75])) if len(x) else "       -       "


def summary(names):
    print("%-22s %5s  %6s %6s %6s %6s   %-18s %-18s %6s" % (
        "condition", "runs", "right", "wrong", "wr.abs", "undec", "time, there [s]", "time, not there [s]", "looks"))
    for name in names:
        res = read(name)
        if not res:
            continue
        n = len(res)
        share = lambda k: 100.0 * sum(r["outcome"] == k for r in res) / n
        there = [r["time"] for r in res if r["target"] is not None and r["outcome"] == "right"]
        absent = [r["time"] for r in res if r["target"] is None and r["outcome"] == "right"]
        print("%-22s %5d  %5.1f%% %5.1f%% %5.1f%% %5.1f%%   %-18s %-18s %6.1f" % (
            name, n, share("right"), share("wrong_person"), share("wrong_absent"), share("undecided"),
            quart(there), quart(absent), np.mean([r["looks"] for r in res])))
    print("times: median (quartiles) over the runs that ended right; wrong = a wrong person named; wr.abs = said 'not here' wrongly")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", type=int, default=0)
    ap.add_argument("--only", default="", help="comma-separated beginnings of condition names")
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args()
    names = [k for k in conditions() if not a.only or any(k.startswith(p) for p in a.only.split(","))]
    if a.runs:
        run(names, a.runs, a.workers)
    summary(names)
    return 0


if __name__ == "__main__":
    sys.exit(main())
