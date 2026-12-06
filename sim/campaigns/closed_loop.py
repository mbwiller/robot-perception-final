"""One search with Unreal in the loop (task M-S3; the right-hand column of MODEL_SPEC.md section 9).

    python campaigns/closed_loop.py --seed 1 --n 16
    python campaigns/closed_loop.py --seed 7 --n 16 --present no --light dusk --wind 5 --visibility 1000

The search itself is model/search.py: the same quadrotor, belief and planner. Only the two sensors change. Every
half second of simulated time Unreal renders the wide frame from where the drone is, the person detector runs on
it, and each box becomes a detection on the ground. When the drone takes a look, Unreal renders the zoom crop, the
face network scores it against the reference photo, and that score goes to the belief. Line of sight, fog, light
and who is walking where are whatever the render shows.

Needs the editor open on L_Roosevelt and the face models (START_HERE_JP.md step 7). Writes
    sim/data/closed_loop/<run>.json              the result, every look, every plan (small: this is what gets pushed)
    sim/ue/renders/closed_loop/<run>/            every wide frame (jpg), every zoom crop (png), frames.jsonl
"""
import argparse
import json
import math
import pathlib
import sys
import time

import cv2
import numpy as np

import common as K
import camera as cam
import frames_contract as fc

sys.path.insert(0, str(K.SIM / "model"))
import crowd as C  # noqa: E402
import search as SR  # noqa: E402
import sensors as S  # noqa: E402
from params import Conditions, Params  # noqa: E402

NX, NY, HFOV = K.WIDE
LAM = fc.lambda_px_from_hfov(NX, HFOV)
DET_SCORE = 0.6                    # a box counts as a detection from this score (0.01 false per frame, campaign B)
BOX_Z = 0.85                       # the middle of a box is taken to be this far above the ground [m]


class UnrealSensors:
    """Answers the two cameras of model/search.py with rendered frames and the two networks."""

    def __init__(self, crowd, crowd_file, cond, P, out, folder, rng, settle=2.0, save_every=1, keep_exr=False):
        import campaign_a_faces as A
        import face_id
        import person_det
        self.crowd, self.cond, self.P, self.out, self.folder, self.rng = crowd, cond, P, out, folder, rng
        self.save_every, self.keep_exr = save_every, keep_exr
        (out / "wide").mkdir(parents=True, exist_ok=True)
        (out / "zoom").mkdir(parents=True, exist_ok=True)
        self.det = person_det.PersonDetector(score=DET_SCORE)
        self.fid = face_id.FaceID()
        K.editor_reload()
        info = K.ue(K.PRELUDE + "import ue_looks\nimportlib.reload(ue_looks)\nprint('META ' + json.dumps(ue_looks.setup(%r)))"
                    % str(crowd_file))
        if info["missing"] or info["reference_label"] is None:
            raise RuntimeError("not built on this machine: %s" % ", ".join(info["missing"] + [str(info["reference"])]))
        self.ids = info["ids"]
        for i, lab in enumerate(info["labels"]):                   # skin and hair only arrive for a view that sees them
            K.ue("import ue_people\nue_people.place(%r, %r, %r, 0.0)" % (lab, -150.0 + 2.0 * i, -40.0))
            K.focus(lab, settle)
        # the photo the drone carries: the reference render of campaign A (frontal, 3 m, midday)
        safe = info["reference_label"][4:]
        ref = A.OUT / ("%s_ref.exr" % safe)
        if not ref.exists():
            A.OUT.mkdir(parents=True, exist_ok=True)
            A.render_person(info["reference_label"], safe, [A.plan(False)[0]], settle)
        self.ref, face = self.fid.best_face(cam.develop(cam.load_lin(ref), meter="centre"))
        if self.ref is None:
            raise RuntimeError("no face found in the reference photo %s" % ref)
        cv2.imwrite(str(out / "reference.png"), cam.develop(cam.load_lin(ref), meter="centre"))
        K.ue("import ue_people\nue_people.park()")
        K.set_light(cond.light)
        K.ue("import ue_env\nue_env.set_visibility(%r)" % cond.visibility)
        K.ue("import ue_looks\nue_looks.move(%r)" % P.frame_dt)     # where everybody is in the first frame
        self.te = cam.EXPOSURE[cond.light]
        self.last, self.last_look = {}, {}
        self.sec = {"render": 0.0, "detect": 0.0, "zoom": 0.0, "frames": 0, "looks": 0}
        self.err = {"centre": [], "foot": []}
        self.t0 = time.time()

    def _load(self, fn, path, again):
        for attempt in range(6):                                    # the mask material may still be compiling
            try:
                return fn(path)
            except ValueError:
                if attempt == 5:
                    raise
                time.sleep(3.0)
                again()

    # ---- wide camera ---------------------------------------------------------------------------------------------
    def wide(self, cam_pos, yaw, tilt, k, p_cell, vel):
        P, t = self.P, k * self.P.frame_dt
        name = "w%05d" % k
        c = tuple(float(v) for v in cam_pos)
        code = ("import json, ue_looks\nprint('META ' + json.dumps(ue_looks.wide(%r, %r, %r, %r, %r, %r, free=False, then=%r)))"
                % (name, c, float(yaw), float(tilt), self.folder, t, t + P.frame_dt))
        t1 = time.time()
        r = K.ue(code)
        self.sec["render"] += time.time() - t1
        lin = cam.load_lin(self.out / (name + ".exr"))
        mask = self._load(cam.load_mask, self.out / (name + "_mask.exr"), lambda: K.ue(code.replace("then=%r" % (t + P.frame_dt), "then=None")))
        # the image smears during the exposure: shake of the line of sight, and the drone's own motion over the ground
        rng_c = max(c[2], 1.0) / max(math.sin(math.radians(max(tilt, 5.0))), 0.1)
        blur = math.hypot(K.shake_rate(self.cond.wind) * self.te, float(np.linalg.norm(vel)) * self.te / rng_c) / K.IOTA_WIDE
        t1 = time.time()
        img = cam.develop(lin, meter="frame", light=self.cond.light, blur_px=blur, rng=self.rng)
        boxes = self.det.detect(img)
        self.sec["detect"] += time.time() - t1
        self.sec["frames"] += 1
        psi, phi = fc.aim_at(c, r["look_at"])
        where = {q["stencil"]: q for q in r["people"]}
        dets, rec = [], []
        for b in boxes:
            x0, y0, x1, y1 = b["box"]
            hit = fc.ground_hit(c, fc.pixel_ray(psi, phi, 0.5 * (y0 + y1), 0.5 * (x0 + x1), LAM, NX, NY), BOX_Z)
            if hit is None:
                continue
            m = mask[max(int(y0), 0):max(int(math.ceil(y1)), 1), max(int(x0), 0):max(int(math.ceil(x1)), 1)]
            st, n = np.unique(m[m >= 100], return_counts=True)
            who = None
            if len(st) and n.max() >= 0.1 * max(m.size, 1):
                q = where.get(int(st[int(np.argmax(n))]))
                if q is not None:
                    who = int(q["id"])
                    self.err["centre"].append(math.hypot(hit[0] - q["xy"][0], hit[1] - q["xy"][1]))
                    foot = fc.ground_hit(c, fc.pixel_ray(psi, phi, y1, 0.5 * (x0 + x1), LAM, NX, NY), 0.0)
                    if foot is not None:
                        self.err["foot"].append(math.hypot(foot[0] - q["xy"][0], foot[1] - q["xy"][1]))
            dets.append((np.array(hit[:2]), who))
            rec.append({"box": [round(v, 1) for v in b["box"]], "score": round(b["score"], 3), "person": who})
        if self.save_every and k % self.save_every == 0:
            cv2.imwrite(str(self.out / "wide" / (name + ".jpg")), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
        if not self.keep_exr:
            for suffix in (".exr", "_mask.exr"):
                (self.out / (name + suffix)).unlink(missing_ok=True)
        self.last = {"file": name + ".jpg", "boxes": rec, "look_at": [round(v, 2) for v in r["look_at"]],
                     "people": [[q["id"], round(q["xy"][0], 2), round(q["xy"][1], 2), round(q["heading"], 3)] for q in r["people"]]}
        if k % 100 == 0:
            el = time.time() - self.t0
            print("        frame %d (%.0f s of the search) after %.0f min: %.2f s a frame" % (k, t, el / 60.0, el / k), flush=True)
        return dets

    # ---- zoom camera ---------------------------------------------------------------------------------------------
    def zoom(self, cam_pos, tr, xy, alpha, k, now):
        P, t = self.P, k * self.P.frame_dt
        name = "z%05d_t%d" % (k, tr.id)
        c = tuple(float(v) for v in cam_pos)
        t1 = time.time()
        K.ue("import ue_looks\nue_looks.move(%r)" % t)              # the wide frame before this left them at t + dt
        r = K.ue("import json, ue_looks\nprint('META ' + json.dumps(ue_looks.zoom(%r, %r, %r, %r, %r, then=%r)))"
                 % (name, c, (float(xy[0]), float(xy[1]), P.face_z), self.folder, t, t + P.frame_dt))
        self.sec["zoom"] += time.time() - t1
        self.sec["looks"] += 1
        self.last_look = {"file": None, "head_in_view": r["head_in_view"]}
        if not r["head_in_view"]:
            return None, 0.0, "no head in the zoom view"
        i = int(r["id"])
        tr.truth = i                                                 # who this look was really at
        speed = float(self.crowd["people"][i]["speed"])
        los = math.atan2(c[1] - r["head"][1], c[0] - r["head"][0])
        v_perp = speed * abs(math.sin(los - r["heading"]))
        blur = math.hypot(K.shake_rate(self.cond.wind) * self.te, v_perp * self.te / r["range_m"]) / r["pixel_rad"]
        lin = cam.load_lin(self.out / (name + ".exr"))
        img = cam.develop(lin, meter="centre", light=self.cond.light, blur_px=blur, blur_deg=float(self.rng.uniform(0.0, 180.0)), rng=self.rng)
        cv2.imwrite(str(self.out / "zoom" / (name + ".png")), img)
        if not self.keep_exr:
            for suffix in (".exr", "_mask.exr"):
                (self.out / (name + suffix)).unlink(missing_ok=True)
        rr, alpha_t, elev, _ = S.look_geometry(np.array(c), np.array(r["xy"]), r["heading"], P)
        d_true = float(S.d_prime(rr, alpha_t, elev, speed, self.cond, P)[0])
        emb, face = self.fid.best_face(img)
        self.last_look = {"file": name + ".png", "head_in_view": True, "person": i, "range_m": round(r["range_m"], 1),
                          "face_off_deg": round(float(alpha_t), 1), "px": r["px"], "d_model_true_geometry": round(d_true, 2)}
        if emb is None:
            return None, d_true, "person %d, %.0f m, face %.0f deg off: no face found" % (i, r["range_m"], alpha_t)
        s = float(emb @ self.ref)
        z = (s - P.mu0) / P.sigma0
        self.last_look.update(similarity=round(s, 4), eye_px=round(float(K_eye(face)), 1))
        return z, d_true, "person %d, %.0f m, face %.0f deg off (track said %.0f), similarity %.3f, eyes %.0f px" % (
            i, r["range_m"], alpha_t, alpha, s, K_eye(face))

    def close(self):
        K.ue("import ue_env, ue_people\nue_env.set_fog(0.0); ue_people.park()")
        K.set_light("midday")


def K_eye(face):
    import face_id
    return face_id.eye_distance_px(face)


def detection_table(name, world, P):
    """One row per person inside each wide frame of a run: what the Python world says of the view (share in sight,
    box height, slant range, elevation) and whether the detector found them. False detections are rows without a
    person. From the run's frames.jsonl to sim/data/closed_loop/<run>.detections.csv, which is small enough for git."""
    import csv
    rows = []
    with open(K.RENDERS / "closed_loop" / name / "frames.jsonl") as f:
        for line in f:
            fr = json.loads(line)
            cam = np.array(fr["pos"], float)
            ids = [q[0] for q in fr["people"]]
            xy = np.array([q[1:3] for q in fr["people"]], float)
            pts = np.column_stack([xy, np.full(len(xy), SR.BODY_Z)])
            best = {}
            for b in fr["boxes"]:
                if b["person"] is None:
                    rows.append({"t": fr["t"], "person": "", "detected": 1, "score": round(b["score"], 3)})
                else:
                    best[b["person"]] = max(best.get(b["person"], 0.0), b["score"])
            inv = np.nonzero(S.in_wide_view(cam, fr["yaw"], fr["tilt"], pts, P))[0]
            if not len(inv):
                continue
            nu = world.visible_fraction(cam[:2], cam[2], xy[inv])
            d = pts[inv] - cam
            g = np.hypot(d[:, 0], d[:, 1])
            slant, elev = np.hypot(g, d[:, 2]), np.arctan2(-d[:, 2], np.maximum(g, 1e-9))
            for i, a, r, e in zip(inv, nu, slant, elev):
                sc = best.get(ids[i])
                rows.append({"t": fr["t"], "person": ids[i], "nu": round(float(a), 3), "box_px": round(float(S.box_px(r, e, P)), 2),
                             "slant_m": round(float(r), 1), "elev_deg": round(math.degrees(float(e)), 1),
                             "detected": int(sc is not None), "score": "" if sc is None else round(sc, 3)})
    dst = K.DATA / "closed_loop" / (name + ".detections.csv")
    with open(dst, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["t", "person", "nu", "box_px", "slant_m", "elev_deg", "detected", "score"])
        w.writeheader()
        w.writerows(rows)
    return dst, len(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--table", default="", metavar="RUN", help="only rebuild the detection table of a finished run")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--n", type=int, default=16, help="people in the crowd (at most the number built, less one when absent)")
    ap.add_argument("--present", choices=("yes", "no", "draw"), default="yes", help="is the missing person on the island")
    ap.add_argument("--mode", default="info", choices=("info", "nopredict", "nearest", "route"))
    ap.add_argument("--light", default="midday", choices=("midday", "dusk"))
    ap.add_argument("--wind", type=float, default=0.0)
    ap.add_argument("--visibility", type=float, default=10000.0)
    ap.add_argument("--t-max", type=float, default=None, help="stop undecided after this many seconds of search")
    ap.add_argument("--name", default="")
    ap.add_argument("--settle", type=float, default=2.0, help="seconds to let each person's textures arrive")
    ap.add_argument("--save-every", type=int, default=1, help="keep every n-th wide frame as a jpg (0: none)")
    ap.add_argument("--keep-exr", action="store_true")
    a = ap.parse_args()

    cond = Conditions(a.light, a.visibility, a.wind)
    P = Params() if a.t_max is None else Params(t_max=a.t_max)
    world, net, _ = SR.context()
    if a.table:
        print("%s: %d rows" % detection_table(a.table, world, P))
        return 0
    crowd = C.make_crowd(net, a.seed, a.n, presets=K.built_presets(), present={"yes": True, "no": False, "draw": None}[a.present])
    n = len(crowd["people"])
    name = a.name or "n%02d_s%04d_%s_%s_w%g_v%g_%s" % (n, a.seed, "present" if crowd["target"] is not None else "absent",
                                                      a.light, a.wind, a.visibility, a.mode)
    folder = "closed_loop/" + name
    out = K.RENDERS / folder
    out.mkdir(parents=True, exist_ok=True)
    crowd_file = C.save(crowd, out / "crowd.json")
    print("%s: %d people, missing person %s, reference photo %s" % (
        name, n, "absent" if crowd["target"] is None else "#%d" % crowd["target"], crowd["reference"]), flush=True)

    sensors = UnrealSensors(crowd, crowd_file.resolve(), cond, P, out, folder, np.random.default_rng([a.seed, 11]),
                            settle=a.settle, save_every=a.save_every, keep_exr=a.keep_exr)
    events = []
    frames = open(out / "frames.jsonl", "w")

    def log(kind, d):
        if kind == "frame":
            frames.write(json.dumps(dict(d, **sensors.last)) + "\n")
            return
        if kind == "look":
            d = dict(d, **sensors.last_look)
        events.append(dict(d, kind=kind))

    t0 = time.time()
    try:
        res = SR.run(crowd, cond, P, a.seed, a.mode, trace=True, sensors=sensors, log=log)
    finally:
        frames.close()
        sensors.close()
    wall = time.time() - t0
    sec, err = sensors.sec, sensors.err
    looks = [e for e in events if e["kind"] == "look"]
    summary = {
        "run": name, "result": res, "conditions": {"light": a.light, "wind": a.wind, "visibility": a.visibility, "mode": a.mode}, "g_walk": P.g_walk,
        "reference": crowd["reference"], "wall_s": round(wall, 1),
        "seconds_per_wide_frame": {"render": round(sec["render"] / max(sec["frames"], 1), 3),
                                   "develop_and_detect": round(sec["detect"] / max(sec["frames"], 1), 3),
                                   "all": round(wall / max(sec["frames"], 1), 3)},
        "seconds_per_zoom_frame": round(sec["zoom"] / max(sec["looks"], 1), 3),
        "detection_position_error_m": {k: {"n": len(v), "median": round(float(np.median(v)), 2), "p90": round(float(np.percentile(v, 90)), 2)}
                                       for k, v in err.items() if v},
        "looks": looks, "plans": [e for e in events if e["kind"] == "plan"],
    }
    dst = K.DATA / "closed_loop"
    dst.mkdir(parents=True, exist_ok=True)
    (dst / (name + ".json")).write_text(json.dumps(summary, indent=1))
    (out / "run.json").write_text(json.dumps(summary, indent=1))
    detection_table(name, world, P)

    seen = [e for e in looks if e.get("similarity") is not None]
    tgt = [e for e in seen if e["person"] == crowd["target"]]
    oth = [e for e in seen if e["person"] != crowd["target"]]
    print("\n%s: declared %s, truth %s, after %.0f s of search and %d looks (%.0f min of computing)" % (
        res["outcome"], res["declared"], "absent" if res["target"] is None else res["target"], res["time"], res["looks"], wall / 60.0))
    print("looks: %d; head in the zoom view in %d; face found in %d" % (
        len(looks), sum(bool(e.get("head_in_view")) for e in looks), len(seen)))
    for label, es in (("the missing person", tgt), ("other people", oth)):
        if es:
            print("  looks at %s: %d, score z mean %.1f (the model expected %.1f), similarity %.2f to %.2f" % (
                label, len(es), np.mean([e["z"] for e in es]),
                np.mean([e["d_model_true_geometry"] for e in es]) if label == "the missing person" else 0.0,
                min(e["similarity"] for e in es), max(e["similarity"] for e in es)))
    for k2, v in summary["detection_position_error_m"].items():
        print("  detections placed on the ground from the box %s: %d, median error %.2f m, 90 %% within %.2f m" % (k2, v["n"], v["median"], v["p90"]))
    print("  %.2f s per wide frame (%.2f rendering, %.2f camera model and detector), %.2f s per zoom frame" % (
        summary["seconds_per_wide_frame"]["all"], summary["seconds_per_wide_frame"]["render"],
        summary["seconds_per_wide_frame"]["develop_and_detect"], summary["seconds_per_zoom_frame"]))
    print("wrote %s" % (dst / (name + ".json")))
    return 0 if res["outcome"] != "undecided" else 1


if __name__ == "__main__":
    sys.exit(main())
