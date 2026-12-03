"""The camera rig and look renderer (task M-S2): wide frames and zoom looks from a request file.

    python campaigns/looks.py --make-test 20        write a test request: 20 wide frames and 20 looks at a crowd of 16
    python campaigns/looks.py REQUEST.json          render it; results go next to it as REQUEST.results.json

Needs the editor open on L_Roosevelt. Frames go to sim/ue/renders/looks/<request name>/.

Request file:
    {"crowd": "data/crowds/crowd_n16_s0001_mac.json",        crowd file, relative to sim/
     "light": "midday" | "dusk", "visibility_m": 10000,
     "looks": [{"name": "w000", "kind": "wide", "t": 12.5, "cam": [x, y, z], "yaw": rad, "tilt_deg": 35},
               {"name": "z000", "kind": "zoom", "t": 12.5, "cam": [x, y, z], "aim": [x, y, z]}]}

Result, per look: the files, each person's stencil number, place and heading from the crowd file and head position
from Unreal; for a look, whose head the crop is round (or that no head was in the zoom view). The check at the end
compares, in every wide frame, where the model puts each fully visible person with the centre of their outline.
"""
import argparse
import json
import math
import pathlib
import sys
import time

import numpy as np

import common as K
import camera as cam
import frames_contract as fc

NX, NY, HFOV = K.WIDE
LAM = fc.lambda_px_from_hfov(NX, HFOV)


def render(req_file, settle=2.0, pause=0.25):
    req_file = pathlib.Path(req_file).resolve()
    req = json.loads(req_file.read_text())
    folder = "looks/" + req_file.stem
    out = K.RENDERS / folder
    out.mkdir(parents=True, exist_ok=True)
    K.editor_reload()
    K.set_light(req.get("light", "midday"))
    info = K.ue(K.PRELUDE + "import ue_looks\nimportlib.reload(ue_looks)\nprint('META ' + json.dumps(ue_looks.setup(%r)))"
                % str((K.SIM / req["crowd"]).resolve()))
    if info["missing"]:
        print("not built here, left out:", ", ".join(info["missing"]))
    for i, lab in enumerate(info["labels"]):                       # skin and hair only arrive for a view that sees them
        K.ue("import ue_people\nue_people.place(%r, %r, %r, 0.0)" % (lab, -150.0 + 2.0 * i, -40.0))
        K.focus(lab, settle)
    K.ue("import ue_env\nue_env.set_visibility(%r)" % req.get("visibility_m"))
    results, t0 = [], time.time()
    for k, lk in enumerate(req["looks"]):
        K.ue("import ue_looks\nue_looks.move(%r)" % lk["t"])       # the move, then (next call, after a tick) the picture
        time.sleep(pause)
        t1 = time.time()
        if lk["kind"] == "wide":
            r = K.ue("import json, ue_looks\nprint('META ' + json.dumps(ue_looks.wide(%r, %r, %r, %r, %r, %r)))"
                     % (lk["name"], tuple(lk["cam"]), lk["yaw"], lk.get("tilt_deg", 35.0), folder, lk["t"]))
        else:
            r = K.ue("import json, ue_looks\nprint('META ' + json.dumps(ue_looks.zoom(%r, %r, %r, %r, %r)))"
                     % (lk["name"], tuple(lk["cam"]), tuple(lk["aim"]), folder, lk["t"]))
        r.update(name=lk["name"], kind=lk["kind"], t=lk["t"], cam=lk["cam"], seconds=round(time.time() - t1, 3))
        results.append(r)
        if (k + 1) % 10 == 0 or k + 1 == len(req["looks"]):
            K.progress(k + 1, len(req["looks"]), t0, lk["name"])
    K.ue("import ue_env, ue_people\nue_env.set_fog(0.0); ue_people.park()")
    res_file = req_file.with_suffix(".results.json")
    res_file.write_text(json.dumps({"request": req_file.name, "folder": str(out), "people": info, "looks": results}))
    return req, results, out


def check(req, results, out):
    """Predicted pixel of each fully visible person against their outline in the wide frames; faces in the looks."""
    err, n_wide, n_zoom, found, secs = [], 0, 0, 0, {"wide": [], "zoom": []}
    try:
        import face_id
        fid = face_id.FaceID()
    except Exception as e:                                           # the face models are not on this machine
        fid = None
        print("faces not scored:", e)
    rows = []
    for lk, r in zip(req["looks"], results):
        secs[r["kind"]].append(r["seconds"])
        if r["kind"] == "wide":
            n_wide += 1
            mask, free = cam.load_mask(out / (r["name"] + "_mask.exr")), cam.load_mask(out / (r["name"] + "_free.exr"))
            psi, phi = fc.aim_at(r["cam"], r["look_at"])
            for q in r["people"]:
                ys, xs = np.nonzero(free == q["stencil"])
                if len(ys) < 12 or xs.min() < 3 or ys.min() < 3 or xs.max() > NX - 4 or ys.max() > NY - 4:
                    continue
                if (mask == q["stencil"]).sum() < 0.95 * len(ys):
                    continue
                row, col, _, _ = fc.project(r["cam"], psi, phi, (q["xy"][0], q["xy"][1], 0.9), LAM, NX, NY)
                err.append(math.hypot(row - ys.mean(), col - xs.mean()))
        else:
            n_zoom += 1
            if not r["head_in_view"]:
                rows.append("  %s: no head in the zoom view" % r["name"])
                continue
            m = cam.load_mask(out / (r["name"] + "_mask.exr"))
            h = r["px"] // 16
            c = m[r["px"] // 2 - h:r["px"] // 2 + h, r["px"] // 2 - h:r["px"] // 2 + h]
            line = "  %s: person %d at %.0f m, %d px crop, centre %.0f %% theirs" % (
                r["name"], r["id"], r["range_m"], r["px"], 100.0 * np.mean(c == r["stencil"]))
            if fid is not None:
                img = cam.develop(cam.load_lin(out / (r["name"] + ".exr")), meter="centre", light=req.get("light", "midday"),
                                  rng=np.random.default_rng(n_zoom))
                emb, face = fid.best_face(img)
                if face is not None:
                    found += 1
                    cam_yaw = math.atan2(r["cam"][1] - r["head"][1], r["cam"][0] - r["head"][0])
                    alpha = abs((cam_yaw - r["heading"] + math.pi) % (2.0 * math.pi) - math.pi)
                    line += ", face found, eyes %.0f px apart (model %.0f, camera %.0f deg off the face)" % (
                        face_id.eye_distance_px(face), K.B_E * max(math.cos(alpha), 0.0) / (r["pixel_rad"] * r["range_m"]), math.degrees(alpha))
                else:
                    cam_yaw = math.atan2(r["cam"][1] - r["head"][1], r["cam"][0] - r["head"][0])
                    alpha = abs((cam_yaw - r["heading"] + math.pi) % (2.0 * math.pi) - math.pi)
                    line += ", no face found (camera %.0f deg off the face)" % math.degrees(alpha)
            rows.append(line)
    print("\n".join(rows))
    err = np.array(err)
    print("%d wide frames (%.2f s each to render), %d looks (%.2f s each), faces found in %d"
          % (n_wide, np.mean(secs["wide"] or [0]), n_zoom, np.mean(secs["zoom"] or [0]), found))
    ok = len(err) > 0 and float(err.max()) <= 5.0
    if len(err):
        print("fully visible people in the wide frames: %d; predicted pixel against the outline's centre: median %.1f px, "
              "worst %.1f px, %d beyond 5 px" % (len(err), np.median(err), err.max(), int((err > 5.0).sum())))
    print("ACCEPT" if ok else "FAIL (every fully visible person within 5 px)")
    return ok


def make_test(n_looks, n_people=16, seed=1):
    """A request with n_looks wide frames of a walking crowd and, from each, a look at the person best placed."""
    import campaign_b_detector as B
    import crowd as C
    import world as W
    from paths import PathNet
    w = W.World.search()
    net = PathNet(w)
    presets = K.built_presets()[:n_people]
    crowd = C.make_crowd(net, seed, len(presets), presets=presets, present=True)
    f = C.path_for(seed, len(crowd["people"]), "_mac")
    C.save(crowd, f)
    walk = C.Walk(crowd)
    rng = np.random.default_rng(seed)
    looks = []
    for k, v in enumerate(B.walk_views(w, walk, n_looks, rng)):
        c, look, t = v["cam"], v["look"], round(v["t"], 1)
        yaw = math.atan2(look[1] - c[1], look[0] - c[0])
        looks.append({"name": "w%03d" % k, "kind": "wide", "t": t, "cam": list(c), "yaw": yaw, "tilt_deg": B.CRUISE_TILT})
        xy, hd = walk.at(t)
        g = np.hypot(xy[:, 0] - c[0], xy[:, 1] - c[1])
        toward = np.cos(np.arctan2(c[1] - xy[:, 1], c[0] - xy[:, 0]) - hd)          # 1: walking straight at the camera
        ok = (g > 30.0) & (g < 120.0) & w.los(np.array(c[:2]), c[2], xy, 1.55)
        if ok.any():
            i = int(np.argmax(np.where(ok, toward, -2.0)))
            looks.append({"name": "z%03d" % k, "kind": "zoom", "t": t, "cam": list(c), "aim": [float(xy[i, 0]), float(xy[i, 1]), 1.62]})
    req = {"crowd": str(pathlib.Path(f).resolve().relative_to(K.SIM)), "light": "midday", "visibility_m": 10000.0, "looks": looks}
    out = K.DATA / "looks"
    out.mkdir(parents=True, exist_ok=True)
    p = out / ("test_%d.json" % n_looks)
    p.write_text(json.dumps(req, indent=1))
    print("wrote %s: %d wide frames, %d looks, %d people" % (p, n_looks, len(looks) - n_looks, len(crowd["people"])))
    return p


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("request", nargs="?")
    ap.add_argument("--make-test", type=int, default=0, metavar="N")
    ap.add_argument("--settle", type=float, default=2.0, help="seconds to let each person's textures arrive")
    ap.add_argument("--pause", type=float, default=0.25, help="seconds between moving people and the picture")
    a = ap.parse_args()
    req_file = make_test(a.make_test) if a.make_test else a.request
    if not req_file:
        ap.error("give a request file or --make-test N")
    req, results, out = render(req_file, a.settle, a.pause)
    return 0 if check(req, results, out) else 1


if __name__ == "__main__":
    sys.exit(main())
