"""Task M2: the crowd file. Checks that a crowd of 29 loads through both readers (the numpy playback and the
standard-library reader Unreal uses), that the two agree, and that nobody leaves the search area in 15 minutes.

Usage:  .venv/bin/python tests/test_crowd.py
"""
import math
import pathlib
import sys
import tempfile

import numpy as np

SIM = pathlib.Path(__file__).resolve().parent.parent
for d in ("world", "exchange"):
    sys.path.insert(0, str(SIM / d))
import crowd as C  # noqa: E402
import crowd_io  # noqa: E402
from paths import START_GAP, PathNet  # noqa: E402
from world import SEARCH_X_MAX, World  # noqa: E402


def main():
    w = World.search()
    net = PathNet(w)
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok &= bool(cond)
        print("%s  %s%s" % ("PASS" if cond else "FAIL", name, "  (" + detail + ")" if detail else ""))

    times = np.arange(0.0, 1800.01, 0.5)
    present, sizes = 0, (8, 16, 29, 32, 64)
    with tempfile.TemporaryDirectory() as tmp:
        for seed in range(20):
            for n in sizes:
                presets = C.PRESETS if n == 29 else None
                crowd = C.make_crowd(net, seed, n, presets)
                path = C.save(crowd, pathlib.Path(tmp) / "c.json")
                walk = C.Walk(crowd_io.load(path))
                xy, hd = walk.table(times)
                iy, ix = w._cell(xy[..., 0], xy[..., 1])
                inside = w.search_area[iy, ix] & (xy[..., 0] <= SEARCH_X_MAX)
                d_net = net._tree.query(xy.reshape(-1, 2))[0]
                start = xy[0]
                gap = min(np.hypot(*(start[i] - start[j])) for i in range(len(start)) for j in range(i)) if len(start) > 1 else 99
                moved = np.hypot(*np.diff(xy, axis=0).T).T / 0.5            # speed between frames
                if seed == 0 or not (inside.all() and d_net.max() < 4.0):
                    check("seed %d, %2d people: everybody inside the search area for 1800 s" % (seed, len(crowd["people"])),
                          inside.all(), "furthest from a path cell centre %.1f m, closest start pair %.0f m" % (d_net.max(), gap))
                ok &= bool(inside.all()) and gap >= START_GAP - 1e-6
                ok &= bool(np.all(moved <= walk.speed[None, :] + 1e-6)) and bool(np.all(moved.mean(axis=0) > 0.9 * walk.speed))
                if n == 29:
                    names = [p["preset"] for p in crowd["people"]]
                    ok &= len(set(names)) == len(names) and set(names) <= set(C.PRESETS)
                    if crowd["target"] is None:
                        ok &= crowd["reference"] not in names and len(names) == 28
                    else:
                        ok &= crowd["reference"] == names[crowd["target"]] and len(names) == 29
                present += crowd["target"] is not None
        # the two readers agree
        crowd = C.make_crowd(net, 3, 29, C.PRESETS)
        path = C.save(crowd, pathlib.Path(tmp) / "c.json")
        loaded = crowd_io.load(path)
        walk = C.Walk(loaded)
        worst = 0.0
        for t in (0.0, 12.3, 333.3, 899.9):
            xy, hd = walk.at(t)
            for i, p in enumerate(loaded["people"]):
                x, y, h, _ = crowd_io.state(p, t)
                worst = max(worst, math.hypot(x - xy[i, 0], y - xy[i, 1]), abs(math.remainder(h - hd[i], 2 * math.pi)))
        check("numpy playback and the standard-library reader agree", worst < 1e-6, "largest difference %.2e" % worst)
        check("file size", path.stat().st_size < 400e3, "%.0f KB for 29 people" % (path.stat().st_size / 1e3))
    check("unique faces, reference rules, start gap and walking speeds in all %d crowds" % (20 * len(sizes)), ok)
    check("missing person present in about 80%% of crowds", 0.65 < present / (20 * len(sizes)) < 0.92,
          "%d of %d" % (present, 20 * len(sizes)))
    print("ACCEPT" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
