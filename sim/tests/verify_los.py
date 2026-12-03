"""Task M1: does the Python world's line of sight agree with what Unreal renders?

Draws 2000 random pairs (four sets of 500) of a drone position (free space at one of the three flight altitudes) and
a person's face on the paths of the search area, 30 to 150 m apart on the ground. For each pair Unreal renders a small depth image
straight down the line from the drone to the face; the face is in view when more than half of that window shows
nothing nearer than the face. The Python world answers the same question with World.los. Reports the share of pairs
on which the two agree, for each set of 500 and for all of them: one set of 500 pins the share down to about
+-2 points only, which is why there are four.

Usage (editor open on L_Roosevelt):
    .venv/bin/python tests/verify_los.py           the test: prints ACCEPT at 95 % or better
    .venv/bin/python tests/verify_los.py --tune    2000 other pairs, agreement for a range of crown sizes: how
                                                   CROWN_SOLID in world/world.py was chosen
"""
import json
import pathlib
import sys

import numpy as np
import OpenEXR

SIM = pathlib.Path(__file__).resolve().parent.parent
for d in ("world", "exchange", "ue/scripts"):
    sys.path.insert(0, str(SIM / d))
import ue_exec  # noqa: E402
import world as W  # noqa: E402
from paths import PathNet  # noqa: E402

OUT = SIM / "ue" / "renders" / "verify_los"
N = 500
SEEDS = (11, 12, 13, 14)          # the test
TUNE_SEEDS = (21, 22, 23, 24)     # other pairs, for choosing the crown size
FACE = 1.55
PX, FOV = 9, 0.25                 # depth image size and field of view [deg]: a 0.2 to 0.65 m wide window at the face
TOL = 1.0                         # the line is blocked when the scene is more than this much nearer than the face [m]


def pairs(w, net, rng):
    out = []
    while len(out) < N:
        z = float(rng.choice(W.ALTITUDES))
        c = np.array([rng.uniform(*W.FLIGHT_X), rng.uniform(*W.FLIGHT_Y)])
        if not bool(w.free_at(c, z)):
            continue
        k = int(rng.integers(net.n_cells))
        p = net.cell_xy[k] + rng.uniform(-1.0, 1.0, 2)
        g = float(np.hypot(*(p - c)))
        iy, ix = w._cell(p[0], p[1])
        if not (30.0 <= g <= 150.0) or w.hmap[iy, ix] > 0 or not w.search_area[iy, ix]:
            continue
        out.append((float(c[0]), float(c[1]), z, float(p[0]), float(p[1])))
    return out


def unreal_sees(ps, tag, render=True):
    """For each pair, True when Unreal shows the face: renders the depth windows (100 per editor call) and reads them."""
    OUT.mkdir(parents=True, exist_ok=True)
    if render:
        for i0 in range(0, len(ps), 100):
            code = """
import ue_shots
for i, (cx, cy, cz, px, py) in enumerate(%r):
    ue_shots.shot('%s_%%04d' %% (%d + i), (cx, cy, cz), (px, py, %r), %r, (%d, %d), channel='depth', folder='verify_los')
""" % (ps[i0:i0 + 100], tag, i0, FACE, FOV, PX, PX)
            res = ue_exec.run(code)
            if not res.get("success"):
                raise RuntimeError(res.get("result"))
    depth = []
    for i in range(len(ps)):
        with OpenEXR.File(str(OUT / ("%s_%04d.exr" % (tag, i)))) as f:
            ch = f.channels()
            a = np.asarray(ch["RGBA"].pixels if "RGBA" in ch else ch["RGB"].pixels)[..., 0].astype(np.float64)
        depth.append(a / 100.0)                                    # metres, (PX, PX)
    cam, cz, tgt = split(ps)
    slant = np.sqrt(((tgt - cam) ** 2).sum(1) + (cz - FACE) ** 2)
    return np.mean(np.array(depth) >= (slant[:, None, None] - TOL), axis=(1, 2)) > 0.5


def split(ps):
    a = np.array(ps)
    return a[:, :2], a[:, 2], a[:, 3:5]


def row(name, py, seen, note=""):
    print("  %-10s  %6.1f %%   %6d   %10d   %14d   %16d%s"
          % (name, 100 * np.mean(py == seen), int((py & seen).sum()), int((~py & ~seen).sum()),
             int((py & ~seen).sum()), int((~py & seen).sum()), note))


HEAD = "  crowns      agree     both see   both blocked   only Python sees   only Unreal sees"


def main():
    render = "--no-render" not in sys.argv
    w = W.World.search()
    net = PathNet(w)
    if "--tune" in sys.argv:
        ps = []
        for seed in TUNE_SEEDS:
            ps += pairs(w, net, np.random.default_rng(seed))
        seen = unreal_sees(ps, "tune", render)
        cam, cz, tgt = split(ps)
        print("%d pairs; Unreal sees the face in %.1f %%" % (len(ps), 100 * seen.mean()))
        print(HEAD)
        row("no trees", w.los(cam, cz, tgt, FACE, trees=False), seen)
        for cs in (0.70, 0.80, 0.85, 0.90, 0.925, 0.95, 0.975, 1.00, 1.05, 1.10):
            ww = W.World(xlim=W.SEARCH_WINDOW[0], ylim=W.SEARCH_WINDOW[1], crown_solid=cs)
            row("%.3f" % cs, ww.los(cam, cz, tgt, FACE), seen, "   <- world/world.py" if cs == W.CROWN_SOLID else "")
        return 0
    ps = []
    for seed in SEEDS:
        ps += pairs(w, net, np.random.default_rng(seed))
    seen = unreal_sees(ps, "los", render)
    cam, cz, tgt = split(ps)
    py = w.los(cam, cz, tgt, FACE)
    same = py == seen
    agree = float(same.mean())
    half = 1.96 * float(np.sqrt(agree * (1.0 - agree) / len(ps)))
    print("%d pairs; Unreal sees the face in %.1f %%" % (len(ps), 100 * seen.mean()))
    print(HEAD)
    row("no trees", w.los(cam, cz, tgt, FACE, trees=False), seen)
    row("%.3f" % W.CROWN_SOLID, py, seen, "   <- world/world.py")
    sets = [float(same[k * N:(k + 1) * N].mean()) for k in range(len(SEEDS))]
    print("agreement: %.1f %% +- %.1f (95 %% interval); by set of %d: %s"
          % (100 * agree, 100 * half, N, ", ".join("%.1f" % (100 * v) for v in sets)))
    ok = agree >= 0.95
    with open(SIM / "data" / "los_pairs.csv", "w") as f:              # one row per pair, for the report's figure
        f.write("drone_x,drone_y,drone_z,person_x,person_y,ground_m,python_sees,unreal_sees\n")
        for (cx, cy, z, px, py_), a, b in zip(ps, py, seen):
            f.write("%.1f,%.1f,%.0f,%.1f,%.1f,%.1f,%d,%d\n" % (cx, cy, z, px, py_, np.hypot(px - cx, py_ - cy), a, b))
    (OUT / "verify_los.json").write_text(json.dumps({"pairs": len(ps), "agree": agree, "by_set": sets,
                                                     "unreal_visible": float(seen.mean()),
                                                     "crown_solid": W.CROWN_SOLID, "accept": bool(ok)}))
    print("ACCEPT" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
