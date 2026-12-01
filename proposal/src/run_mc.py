"""Monte Carlo comparison of the three policies in the 2-D prototype.

Each scenario draws a new crowd (Markov walks on the real walkway graph) and a new target;
all policies see the same scenario, sensor model, Bayes update and stopping rule, and
differ only in where the drone flies.   python3 run_mc.py [n_scenarios]
"""
import json
import pathlib
import sys
from multiprocessing import Pool

import numpy as np

from facecone import FreeSpace, Params, Search, sample_crowd, shoreline_loop
from world import World

OUT = pathlib.Path(__file__).resolve().parent.parent / "data" / "prototype_mc.json"
WINDOW = dict(xlim=(-420.0, 440.0), ylim=(-200.0, 200.0))
POLICIES = ("info", "nearest", "patrol")
_ctx = {}


def _init():
    P = Params()
    w = World(**WINDOW)
    fs = FreeSpace(w, P.z_d)
    _ctx.update(P=P, w=w, fs=fs, loop=shoreline_loop(w, fs))


def _one(seed):
    P, w, fs, loop = _ctx["P"], _ctx["w"], _ctx["fs"], _ctx["loop"]
    out = {"seed": seed}
    for pol in POLICIES:
        rng = np.random.default_rng(seed)
        peds = sample_crowd(w, rng)
        tgt = int(rng.integers(len(peds)))
        s = Search(w, fs, peds, tgt, P, np.random.default_rng(10_000 + seed))
        r = s.run(pol, loop=loop, t_max=900.0)
        ent = [(float(t), float(-(pi[pi > 0] * np.log(pi[pi > 0])).sum())) for t, pi in s.hist]
        out[pol] = {"time": r["time"], "correct": bool(r["correct"]), "declared": r["declared"] is not None,
                    "looks": r["looks"], "mean_d": float(np.mean([l["d"] for l in s.looks])), "entropy": ent}
    return out


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    with Pool(processes=12, initializer=_init) as pool:
        res = pool.map(_one, range(n), chunksize=2)
    OUT.write_text(json.dumps(res))
    for pol in POLICIES:
        t = np.array([r[pol]["time"] for r in res])
        ok = np.array([r[pol]["correct"] for r in res])
        wrong = np.array([r[pol]["declared"] and not r[pol]["correct"] for r in res])
        tt = np.where(ok, t, np.inf)
        q = np.percentile(np.where(np.isfinite(tt), tt, 900.0), [25, 50, 75])
        print(f"{pol:8s} correct ID {ok.mean()*100:5.1f}%  wrong ID {wrong.mean()*100:4.1f}%  "
              f"time-to-ID median {q[1]:6.1f} s (IQR {q[0]:.0f}-{q[2]:.0f}, 900 = not found)  "
              f"looks {np.mean([r[pol]['looks'] for r in res]):6.1f}  mean d' {np.mean([r[pol]['mean_d'] for r in res]):.2f}")
    ti = np.array([r["info"]["time"] for r in res]); tn = np.array([r["nearest"]["time"] for r in res])
    both = np.isfinite(ti) & np.isfinite(tn)
    print(f"info faster than nearest in {np.mean(ti[both] < tn[both])*100:.0f}% of {both.sum()} paired runs; "
          f"median ratio nearest/info {np.median(tn[both]/ti[both]):.2f}")
