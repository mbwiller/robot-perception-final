"""Check that the Unreal level and the Python world are the same geometry.

Renders a nadir depth image and a class-ID mask over the campus, back-projects every pixel to a model-frame point
with exchange/frames_contract.py, and compares its height with World.hmap (the raster the planner's line of sight
uses). Reports agreement on roofs and ground, and the registration shift that best aligns the two.

Usage (editor open on L_Roosevelt):  .venv/bin/python tests/verify_geometry.py
"""
import json
import pathlib
import sys

import numpy as np
import OpenEXR

SIM = pathlib.Path(__file__).resolve().parent.parent
for d in ("world", "exchange", "ue/scripts"):
    sys.path.insert(0, str(SIM / d))
import frames_contract as fc  # noqa: E402
import ue_exec  # noqa: E402
import world as W  # noqa: E402

CAM = (0.0, -20.0, 300.0)
PSI, PHI, HFOV, NX, NY = 0.0, 180.0, 90.0, 1600, 900
OUT = SIM / "ue" / "renders" / "verify"


def read_r(path):
    with OpenEXR.File(str(path)) as f:
        ch = f.channels()
        return np.asarray(ch["RGBA"].pixels if "RGBA" in ch else ch["RGB"].pixels)[..., 0].astype(np.float64)


def main():
    code = """
import importlib, unreal, ue_capture, ue_shots
importlib.reload(ue_capture); importlib.reload(ue_shots)
for ch in ("depth", "mask"):
    ue_shots.shot("nadir_" + ch, %r, (%r, %r, 0.0), %r, (%d, %d), channel=ch, folder="verify")
""" % (CAM, CAM[0], CAM[1] - 1e-6, HFOV, NX, NY)
    res = ue_exec.run(code)
    if not res.get("success"):
        print(res.get("result"))
        return 1
    depth_m = read_r(OUT / "nadir_depth.exr") / 100.0
    mask = np.rint(read_r(OUT / "nadir_mask.exr")).astype(int)
    lam = fc.lambda_px_from_hfov(NX, HFOV)
    rows, cols = np.mgrid[0:NY, 0:NX] + 0.5
    xB, yB, zB = (np.array(a) for a in fc.camera_axes(PSI, PHI))
    k = depth_m / lam
    pts = np.array(CAM) + k[..., None] * ((NX / 2.0 - cols)[..., None] * xB + (NY / 2.0 - rows)[..., None] * yB + lam * zB)
    x, y, z = pts[..., 0], pts[..., 1], pts[..., 2]

    w = W.World(xlim=(-340.0, 340.0), ylim=(-220.0, 180.0), res=0.5)
    inside = (x > w.xlim[0] + 2) & (x < w.xlim[1] - 2) & (y > w.ylim[0] + 2) & (y < w.ylim[1] - 2)
    h = w.height_at(x, y)
    # keep pixels well inside a roof or well away from any building: the 3x3 m neighbourhood has one height
    # (to within the fall of the steepest sloped roof, about 0.4 m over 3 m)
    same = np.ones_like(inside)
    for dx in (-1.5, 1.5):
        for dy in (-1.5, 1.5):
            same &= np.abs(w.height_at(x + dx, y + dy) - h) < 0.5
    bld, grd, wat = mask == 2, mask == 1, mask == 4
    # Under the bridge the world has two levels (deck above, roofs below) and its height raster holds the deck;
    # the oblique edge of this view looks under the deck, so those pixels are counted apart.
    ixw = np.clip(((x - w.xlim[0]) / w.res).astype(int), 0, w.nx - 1)
    iyw = np.clip(((y - w.ylim[0]) / w.res).astype(int), 0, w.ny - 1)
    deck = w.under_bridge[iyw, ixw]
    print("building pixels under the bridge decks, left out: %d" % (inside & bld & deck).sum())
    inside &= ~deck
    roof = inside & same & bld & (h > 0)
    ground = inside & same & grd & (h == 0)
    err_r, err_g = z[roof] - h[roof], z[ground]
    print("camera %s nadir, %dx%d, hfov %.0f deg; depth range %.1f..%.1f m; mask classes %s"
          % (CAM, NX, NY, HFOV, depth_m.min(), depth_m.max(), sorted(np.unique(mask).tolist())))
    print("roof pixels   %7d: z - hmap   median %+.3f m, |err| < 0.5 m in %.2f %%, p99 |err| %.2f m"
          % (roof.sum(), np.median(err_r), 100 * np.mean(np.abs(err_r) < 0.5), np.percentile(np.abs(err_r), 99)))
    print("ground pixels %7d: z           median %+.3f m, |err| < 0.5 m in %.2f %%"
          % (ground.sum(), np.median(err_g), 100 * np.mean(np.abs(err_g) < 0.5)))
    print("water pixels  %7d: z           median %+.3f m (plane is at -3 m)" % (wat.sum(), np.median(z[wat])))
    # class agreement: rendered building pixels (roofs only, z near hmap) should lie on a footprint and vice versa
    top = bld & inside & (z > 2.0)
    print("building pixels above 2 m that lie on a world footprint: %.2f %% (walls seen obliquely fall outside)"
          % (100 * np.mean(h[top] > 0)))
    # registration: shift the rendered points and maximise roof agreement
    best = None
    for sx in np.arange(-2.0, 2.01, 0.5):
        for sy in np.arange(-2.0, 2.01, 0.5):
            hh = w.height_at(x[top] + sx, y[top] + sy)
            score = np.mean(np.abs(hh - z[top]) < 0.5)
            if best is None or score > best[0]:
                best = (score, sx, sy)
    print("best registration shift (x, y) = (%+.1f, %+.1f) m with %.2f %% of elevated pixels matching their roof height"
          % (best[1], best[2], 100 * best[0]))
    ok = abs(np.median(err_r)) < 0.3 and np.mean(np.abs(err_r) < 0.5) > 0.98 and abs(best[1]) <= 0.5 and abs(best[2]) <= 0.5
    print("ACCEPT" if ok else "FAIL")
    (OUT / "verify_geometry.json").write_text(json.dumps({
        "roof_median_err_m": float(np.median(err_r)), "roof_within_0p5_m": float(np.mean(np.abs(err_r) < 0.5)),
        "ground_median_z_m": float(np.median(err_g)), "shift_m": [float(best[1]), float(best[2])], "accept": bool(ok)}))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
