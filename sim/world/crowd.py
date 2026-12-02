"""Crowds: who walks where in one run (MODEL_SPEC.md sections 2 and 6). Writes and reads crowd files.

    python world/crowd.py --seed 7 --n 29 --presets ue        # one file for an Unreal run: sim/data/crowds/
    python world/crowd.py --seed 0 --count 50 --n 16          # fifty Python-only crowds

    crowd = make_crowd(net, seed=7, n=16)                     # a dict in the crowd-file layout
    walk = Walk(crowd)                                        # fast playback
    xy, heading = walk.at(t)                                  # everybody at time t: (n, 2), (n,)

The missing person is present with probability 0.8 (a fifth of crowds have "target": null). In an Unreal crowd each
person is one of Epic's preset MetaHuman characters and nobody appears twice; when the missing person is absent the
reference photo is of a preset left out of the crowd.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

import numpy as np

SIM = pathlib.Path(__file__).resolve().parent.parent
for _d in ("world", "exchange"):
    if str(SIM / _d) not in sys.path:
        sys.path.insert(0, str(SIM / _d))
import crowd_io  # noqa: E402
from paths import SPEED_RANGE, PathNet  # noqa: E402
from world import World  # noqa: E402

CROWDS = SIM / "data" / "crowds"
P_PRESENT = 0.8
DURATION = 1860.0                      # the 30 min search limit plus a minute
# Epic's 29 preset characters (MetaHuman Creator Core Data, UE 5.8). The first 16 are built on the Mac.
PRESETS = ["Ada", "Aera", "Aoi", "Asha", "Bo", "Bruce", "Cameron", "Celeste", "Dominic", "Etta", "Grace", "Isaiah",
           "Jelena", "Jorge", "Kelvin", "Mikel", "Lani", "Lorenzo", "Mateo", "Omari", "Orlando", "Sook-ja", "Sunita",
           "Trey", "Tuya", "Victor", "Vivian", "Walter", "Zuri"]


def make_crowd(net: PathNet, seed, n, presets=None, present=None, duration=DURATION):
    """A crowd of n walkers. presets: names to draw the faces from (Unreal), or None for a Python-only crowd.
    present: True / False to force it, None to draw it with probability 0.8."""
    rng = np.random.default_rng([int(seed), int(n), 20261207])
    if present is None:
        present = bool(rng.random() < P_PRESENT)
    faces = None
    if presets is not None:
        faces = [str(p) for p in rng.permutation(list(presets))]
        n = min(n, len(faces) if present else len(faces) - 1)      # absent: one face is kept out for the photo
    people, starts = [], []
    for i in range(n):
        speed = float(rng.uniform(*SPEED_RANGE))
        route = net.sample_route(rng, speed * duration + 5.0, taken=starts)
        starts.append(route[0])
        people.append({"id": i, "preset": faces[i] if faces else "P%02d" % i, "speed": round(speed, 3),
                       "route": [[round(float(x), 2), round(float(y), 2)] for x, y in route]})
    target = int(rng.integers(n)) if present else None
    if present:
        reference = people[target]["preset"]
    else:
        reference = faces[n] if faces else "absent"
    return {"version": 1, "seed": int(seed), "duration_s": duration, "target": target, "reference": reference,
            "people": people}


def path_for(seed, n, tag=""):
    return CROWDS / ("crowd_n%02d_s%04d%s.json" % (n, seed, tag))


def save(crowd, path):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = dict(crowd, people=[{k: v for k, v in p.items() if not k.startswith("_")} for p in crowd["people"]])
    path.write_text(json.dumps(clean, separators=(",", ":")))
    return path


class Walk:
    """Playback of a crowd: everybody's position and heading at any time, vectorised over people."""

    def __init__(self, crowd):
        self.crowd = crowd
        self.n = len(crowd["people"])
        self.target = crowd["target"]
        self.speed = np.array([p["speed"] for p in crowd["people"]])
        self._routes, self._s, self._hd = [], [], []
        for p in crowd["people"]:
            r = np.asarray(p["route"], float)
            seg = np.diff(r, axis=0)
            self._routes.append(r)
            self._s.append(np.concatenate([[0.0], np.cumsum(np.hypot(seg[:, 0], seg[:, 1]))]))
            self._hd.append(np.arctan2(seg[:, 1], seg[:, 0]))

    def one(self, i, t):
        """Person i at time(s) t: xy (..., 2), heading (...)."""
        r, s = self._routes[i], self._s[i]
        d = np.clip(np.asarray(t, float) * self.speed[i], 0.0, s[-1] - 1e-9)
        k = np.clip(np.searchsorted(s, d, side="right") - 1, 0, len(r) - 2)
        f = (d - s[k]) / np.maximum(s[k + 1] - s[k], 1e-12)
        return r[k] + f[..., None] * (r[k + 1] - r[k]), self._hd[i][k]

    def at(self, t):
        """Everybody at time t: xy (n, 2), heading (n,)."""
        xy, hd = np.empty((self.n, 2)), np.empty(self.n)
        for i in range(self.n):
            xy[i], hd[i] = self.one(i, t)
        return xy, hd

    def table(self, times):
        """Everybody at many times: xy (len(times), n, 2), heading (len(times), n)."""
        times = np.asarray(times, float)
        xy, hd = np.empty((len(times), self.n, 2)), np.empty((len(times), self.n))
        for i in range(self.n):
            xy[:, i], hd[:, i] = self.one(i, times)
        return xy, hd


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--count", type=int, default=1, help="number of crowds, seeds seed .. seed + count - 1")
    ap.add_argument("--n", type=int, default=16)
    ap.add_argument("--presets", choices=("none", "mac", "ue"), default="none",
                    help="faces: none (Python only), mac (the 16 built on the Mac), ue (all 29)")
    ap.add_argument("--present", choices=("yes", "no", "draw"), default="draw")
    a = ap.parse_args()
    net = PathNet(World.search())
    presets = {"none": None, "mac": PRESETS[:16], "ue": PRESETS}[a.presets]
    present = {"yes": True, "no": False, "draw": None}[a.present]
    for seed in range(a.seed, a.seed + a.count):
        c = make_crowd(net, seed, a.n, presets, present)
        tag = "" if a.presets == "none" else "_" + a.presets
        p = save(c, path_for(seed, len(c["people"]), tag))
        print("%s  %d people, missing person %s, reference %s, %.0f KB"
              % (p.relative_to(SIM), len(c["people"]),
                 "absent" if c["target"] is None else "#%d" % c["target"], c["reference"], p.stat().st_size / 1e3))
    return 0


if __name__ == "__main__":
    sys.exit(main())
