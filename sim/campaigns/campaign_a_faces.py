"""Campaign A (task J2): the face network measured as a sensor. Grid of MODEL_SPEC.md section 5.3.

Each built person stands on the launch lawn and is photographed by the zoom camera over the grid; every photo goes
through the camera model (sensor/camera.py) and is scored by the face network against everybody's reference photo.

    python campaigns/campaign_a_faces.py                    render and score every built person
    python campaigns/campaign_a_faces.py --people Ada,Bo    only these
    python campaigns/campaign_a_faces.py --score-only       score the renders that are already there
    python campaigns/campaign_a_faces.py --render-only      render without scoring (for a run in several sittings)
    python campaigns/campaign_a_faces.py --delete-renders   delete the EXR renders after scoring (about 0.2 GB a person)

Needs the editor open on L_Roosevelt and the face models in sensor/models/buffalo_l. Safe to stop and start again:
renders that exist are not made twice, and they are kept, so the scoring can be repeated without the editor.
About 35 s of rendering and 40 s of scoring per person on the Mac.

Renders per person (74, or 77 once the walking animation exists; 562 or 565 rows of the table):
    ref      1   frontal, eye level, 3 m: the missing-person photo
    pose    45   yaw 0, 30, 60, 75, 90, 105, 120, 135, 150 deg x camera elevation 10, 20, 30, 45, 60 deg, at 20 m;
                 each then reduced to 48, 24, 16, 12, 8, 6, 4, 3 pixels between the eyes of a face-on head
    spot     3   true ranges 30, 60, 120 m at full zoom, face-on, 20 deg: is it eye pixels or range that matters?
    fog     18   yaw 0, 30 deg x true range 40, 80, 160 m x visibility 10 km, 1 km, 300 m
    dusk     3   yaw 0, 30, 60 deg at 40 m in dusk light; exposure blur for wind 0, 5, 10 m/s (standing and
                 walking), noise, and ranges 40, 80, 160 m are applied to the render afterwards
    sunside  4   yaw 0, 30 deg with the face turned to the sun and away from it (the grid has the sun to one side)
    walk     3   yaw 0, 30, 60 deg in mid-stride (only when the walking animation of task J1 exists)
Two more blocks of the table come from renders above with smear applied afterwards, no renders of their own:
    speed        the drone moving across the line of sight during the exposure: 0, 2, 4, 8, 16 m/s on the clear
                 fog renders (midday), 0.5, 1, 2, 4, 8 m/s on the dusk renders
    wind         camera shake in 5 and 10 m/s wind on the clear fog renders (midday)

Writes sim/data/face_scores.csv (one row per scored image) and sim/data/face_scores_full.npz (the score of every
image against every reference). Columns of the CSV:
    person, block, yaw_deg, elev_deg, light, visibility_m, wind_m_s, walking
    v_perp_m_s       speed of the drone across the line of sight (speed block; 0 elsewhere)
    range_m         the range the image stands for at full zoom (true range, or the range a reduced image stands for)
    pixel_urad       angle of one sensor pixel of the image as scored
    blur_urad        smear of the line of sight during the exposure
    n_e0             pixels between the eyes of a face-on head: b_e / (pixel angle x true range)
    c_rel            contrast the fog leaves at the true range (1 without fog)
    face_found       1 when the face detector found a face
    eye_px           pixels between the detected eyes, in pixels of the image as scored at its sensor resolution
    s_genuine        cosine similarity with the person's own reference
    s_imp_mean, s_imp_sd, s_imp_max, n_imp      the same against everybody else's reference
    rank1            1 when the own reference scores highest
"""
import argparse
import csv
import math
import sys
import time

import numpy as np

import common as K
import camera as cam
import cv2

FOLDER = "campaign_a"
OUT = K.RENDERS / FOLDER
STAGE = (-150.0, -40.0)            # the launch lawn
HEADING = 180.0                    # the person faces -x (towards the south tip); the midday sun is 65 deg to one side
SUN_AZIMUTH_MODEL = 90.0 - (150.0 + 55.07)     # model-frame direction of the midday sun: -115 deg
POSE_R = 20.0                      # slant range of the pose renders [m]
POSE_FOV, POSE_PX = 1.5, 1024      # their field of view [deg] and size
YAWS = (0, 30, 60, 75, 90, 105, 120, 135, 150)    # past profile too: the face network still knows people at 105
ELEVS = (10, 20, 30, 45, 60)
LEVELS = (48, 24, 16, 12, 8, 6, 4, 3)
SPOT_R = (30.0, 60.0, 120.0)
FOG_R = (40.0, 80.0, 160.0)
DUSK_R = 40.0
# Speed of the camera across the line of sight during a look [m/s]: extra rows (block "speed") made by the camera
# model from the dusk renders and the clear-air fog renders, for MODEL_SPEC.md section 10 (robot velocity). The same
# midday renders with the shake of 5 and 10 m/s wind are block "wind".
SPEEDS = {"midday": (0.0, 2.0, 4.0, 8.0, 16.0), "dusk": (0.5, 1.0, 2.0, 4.0, 8.0)}
DUSK_K = (1, 2, 4)                 # the dusk render stands for 40, 80, 160 m
WALK_SPEED = 1.4
MID_STRIDE = 0.25                  # time into the walk cycle of the "walk" renders [s]: one foot passing the other


def camera_at(head, heading_deg, yaw_deg, elev_deg, slant):
    a, e = math.radians(heading_deg + yaw_deg), math.radians(elev_deg)
    return (head[0] + slant * math.cos(e) * math.cos(a), head[1] + slant * math.cos(e) * math.sin(a),
            head[2] + slant * math.sin(e))


def zoom_shot(r):
    """Field of view [deg] and size [px] of the zoom crop round a head at true range r, and its pixel angle [rad]."""
    px = int(min(K.ZOOM_CROP, round(K.HEAD_WINDOW / (r * K.IOTA_ZOOM))))
    return math.degrees(K.HEAD_WINDOW / r), px, K.HEAD_WINDOW / r / px


def plan(walk):
    """The renders of one person: [(name, block, light, visibility, heading, yaw, elev, slant, fov, px, pixel angle)]."""
    out = [("ref", "ref", "midday", None, HEADING, 0, 0, 3.0, 12.0, 800, math.radians(12.0) / 800)]
    pose_iota = math.radians(POSE_FOV) / POSE_PX
    for y in YAWS:
        for e in ELEVS:
            out.append(("pose_y%03d_e%02d" % (y, e), "pose", "midday", None, HEADING, y, e, POSE_R, POSE_FOV, POSE_PX, pose_iota))
    for r in SPOT_R:
        f, px, io = zoom_shot(r)
        out.append(("spot_r%03d" % r, "spot", "midday", None, HEADING, 0, 20, r, f, px, io))
    for hd, tag in ((SUN_AZIMUTH_MODEL, "to"), (SUN_AZIMUTH_MODEL + 180.0, "away")):
        for y in (0, 30):
            out.append(("sun_%s_y%03d" % (tag, y), "sun_" + tag, "midday", None, hd, y, 20, POSE_R, POSE_FOV, POSE_PX, pose_iota))
    if walk:
        for y in (0, 30, 60):
            out.append(("walk_y%03d" % y, "walk", "midday", None, HEADING, y, 20, POSE_R, POSE_FOV, POSE_PX, pose_iota))
    for V in K.VISIBILITY:
        for y in (0, 30):
            for r in FOG_R:
                f, px, io = zoom_shot(r)
                out.append(("fog_v%05d_y%03d_r%03d" % (V, y, r), "fog", "midday", V, HEADING, y, 20, r, f, px, io))
    f, px, io = zoom_shot(DUSK_R)
    for y in (0, 30, 60):
        out.append(("dusk_y%03d" % y, "dusk", "dusk", None, HEADING, y, 20, DUSK_R, f, px, io))
    return out


def check_views(shots):
    """Every camera must see the head in the Python world too (no tree or building in the way)."""
    import world as W
    w = W.World.search()
    head = (STAGE[0], STAGE[1], 1.6)
    bad = []
    for s in shots:
        c = camera_at(head, s[4], s[5], s[6], s[7])
        if not bool(w.los(np.array(c[:2]), c[2], np.array(head[:2]), head[2])):
            bad.append(s[0])
    if bad:
        raise RuntimeError("these views are blocked in the Python world; move STAGE: %s" % ", ".join(bad))


def render_person(label, safe, shots, settle):
    """Stand the person on the stage and take every render that is not on disk yet."""
    todo = [s for s in shots if not (OUT / ("%s_%s.exr" % (safe, s[0]))).exists()]
    if not todo:
        return 0
    # The person stands in the default pose for every block but "walk". Those renders come last, after the walk
    # cycle has been set in an editor call of its own: a pose, like a move, only shows at the editor's next tick.
    groups = [(False, hd) for hd in sorted({s[4] for s in todo if s[1] != "walk"}, key=lambda h: h != HEADING)]
    groups += [(True, hd) for hd in sorted({s[4] for s in todo if s[1] == "walk"})]
    for walking, hd in groups:
        part = [s for s in todo if s[4] == hd and (s[1] == "walk") == walking]
        K.ue("import ue_people\nue_people.park(); a = ue_people.place(%r, %r, %r, %r)\nif %r:\n    ue_people.pose(a, %r)"
             % (label, STAGE[0], STAGE[1], hd, walking, MID_STRIDE))
        K.focus(label, settle)
        for light, vis in sorted({(s[2], s[3]) for s in part}, key=lambda c: (c[0] != "midday", -(c[1] or 1e9))):
            batch = [s for s in part if (s[2], s[3]) == (light, vis)]
            K.set_light(light)
            code = K.PRELUDE + """
c = ue_env.set_visibility(%(vis)r)
a = ue_people.find(%(label)r)
h = ue_people.head_position_m(a)
ue_capture._flush(ue_capture.capture_actor().capture_component2d)
for name, hd, yaw, elev, slant, fov, px in %(batch)r:
    b, e = math.radians(hd + yaw), math.radians(elev)
    cam = (h[0] + slant * math.cos(e) * math.cos(b), h[1] + slant * math.cos(e) * math.sin(b), h[2] + slant * math.sin(e))
    ue_shots.shot(%(safe)r + '_' + name, cam, h, fov, (px, px), channel='lin', folder=%(folder)r)
ue_env.set_fog(0.0)
print('META ' + json.dumps({'head': h, 'cond': c}))
""" % {"vis": vis, "label": label, "safe": safe, "folder": FOLDER, "batch": [(s[0], s[4], s[5], s[6], s[7], s[8], s[9]) for s in batch]}
            K.ue(code)
    K.set_light("midday")
    return len(todo)


def variants(s):
    """What is scored from one render: [(tags, develop arguments)]. tags: range_m, pixel angle, wind, walking, blur."""
    name, block, light, vis, hd, yaw, elev, slant, fov, px, iota = s
    base = {"wind": 0.0, "walking": 0, "blur_urad": 0.0, "range_m": slant * iota / K.IOTA_ZOOM, "pixel_urad": 1e6 * iota}
    if block == "pose":
        n_full = K.B_E / (iota * slant)
        out = [(dict(base), {})]
        for lv in LEVELS:
            f = n_full / lv
            out.append((dict(base, range_m=K.B_E / (lv * K.IOTA_ZOOM), pixel_urad=1e6 * iota * f), {"factor": f}))
        return out
    if block == "dusk":
        out = []
        te = cam.EXPOSURE["dusk"]
        for k in DUSK_K:
            r = slant * k
            f = max(1.0, k * K.IOTA_ZOOM / iota)
            tags = dict(base, range_m=r, pixel_urad=1e6 * max(iota, k * K.IOTA_ZOOM) / k)
            out.append((dict(tags, wind=-1.0), {"factor": f}))                     # dusk light alone, no blur
            for w in K.WIND:
                for walking in ((0, 1) if k == 1 else (0,)):
                    v_perp = WALK_SPEED * abs(math.sin(math.radians(yaw))) * walking
                    blur = math.hypot(K.shake_rate(w) * te, v_perp * te / r)        # [rad] at the true range r
                    out.append((dict(tags, wind=w, walking=walking, blur_urad=1e6 * blur),
                                {"factor": f, "blur_px": blur * k / iota}))
            for v in SPEEDS["dusk"]:               # the drone moving across the line of sight during the exposure
                blur = math.hypot(K.shake_rate(0.0) * te, v * te / r)
                out.append((dict(tags, block="speed", v_perp=v, blur_urad=1e6 * blur), {"factor": f, "blur_px": blur * k / iota}))
        return out
    if block in ("spot", "fog"):
        base["range_m"] = slant
        out = [(base, {})]
        if block == "fog" and vis == max(K.VISIBILITY):
            te = cam.EXPOSURE["midday"]
            for v in SPEEDS["midday"]:
                blur = math.hypot(K.shake_rate(0.0) * te, v * te / slant)
                out.append((dict(base, block="speed", v_perp=v, blur_urad=1e6 * blur), {"blur_px": blur / iota}))
            for w in K.WIND:                       # midday shake in wind (in calm air it is the speed 0 row above)
                if w > 0.0:
                    blur = K.shake_rate(w) * te
                    out.append((dict(base, block="wind", wind=w, blur_urad=1e6 * blur), {"blur_px": blur / iota}))
        return out
    return [(base, {})]


def score(people, shots, keep):
    import face_id
    fid = face_id.FaceID()
    refs, names = [], []
    for preset, label in people:
        safe = label[4:]
        p = OUT / ("%s_ref.exr" % safe)
        if not p.exists():
            continue
        emb, face = fid.best_face(cam.develop(cam.load_lin(p), meter="centre"))
        if emb is None:
            print("no face found in the reference photo of %s: left out" % preset)
            continue
        refs.append(emb)
        names.append(safe)
    R = np.stack(refs)
    off = (R @ R.T)[~np.eye(len(names), dtype=bool)]
    if len(off):
        print("%d references; similarity between different people: mean %.3f, sd %.3f, max %.3f"
              % (len(names), off.mean(), off.std(), off.max()))
    rows, full = [], []
    t0 = time.time()
    for i, safe in enumerate(names):
        for s in shots:
            name, block, light, vis, hd, yaw, elev, slant, fov, px, iota = s
            p = OUT / ("%s_%s.exr" % (safe, name))
            if block == "ref" or not p.exists():
                continue
            lin = cam.load_lin(p)
            for v, (tags, dev) in enumerate(variants(s)):
                rng = np.random.default_rng([i, abs(hash(name)) % (2 ** 31), v])
                img = cam.develop(lin, meter="centre", light=light, rng=rng, blur_deg=float(rng.uniform(0.0, 180.0)), **dev)
                emb, face = fid.best_face(img)
                true_r = slant if block != "pose" else slant                   # the head really is `slant` away
                row = {"person": safe, "block": tags.get("block", block), "yaw_deg": yaw, "elev_deg": elev, "light": light,
                       "visibility_m": vis or "", "wind_m_s": tags["wind"], "walking": tags["walking"],
                       "v_perp_m_s": tags.get("v_perp", 0.0),
                       "range_m": round(tags["range_m"], 2), "pixel_urad": round(tags["pixel_urad"], 3),
                       "blur_urad": round(tags["blur_urad"], 2),
                       "n_e0": round(K.B_E / (1e-6 * tags["pixel_urad"] * (tags["range_m"] if block == "dusk" else true_r)), 2),
                       "c_rel": round(K.c_rel(slant, vis), 4), "face_found": int(emb is not None)}
                if emb is not None:
                    sc = R @ emb
                    imp = np.delete(sc, i)
                    row.update(eye_px=round(face_id.eye_distance_px(face) / dev.get("factor", 1.0), 2),
                               s_genuine=round(float(sc[i]), 4), n_imp=len(imp), rank1=int(np.argmax(sc) == i))
                    if len(imp):
                        row.update(s_imp_mean=round(float(imp.mean()), 4), s_imp_sd=round(float(imp.std()), 4),
                                   s_imp_max=round(float(imp.max()), 4))
                    full.append(sc.astype(np.float32))
                else:
                    full.append(np.full(len(names), np.nan, np.float32))
                rows.append(row)
        K.progress(i + 1, len(names), t0, "scored %s" % safe)
    cols = ["person", "block", "yaw_deg", "elev_deg", "light", "visibility_m", "wind_m_s", "walking", "v_perp_m_s", "range_m",
            "pixel_urad", "blur_urad", "n_e0", "c_rel", "face_found", "eye_px", "s_genuine", "s_imp_mean", "s_imp_sd",
            "s_imp_max", "n_imp", "rank1"]
    K.DATA.mkdir(parents=True, exist_ok=True)
    with open(K.DATA / "face_scores.csv", "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=cols)
        wr.writeheader()
        wr.writerows(rows)
    np.savez_compressed(K.DATA / "face_scores_full.npz", scores=np.stack(full), references=np.array(names),
                        row_person=np.array([r["person"] for r in rows]))
    summary(rows, names)
    if not keep:
        for p in OUT.glob("*.exr"):
            p.unlink()
    return rows


def summary(rows, names):
    """The headline numbers, so a run can be judged from the terminal."""
    def dprime(sel):
        g = np.array([r["s_genuine"] for r in sel if r["face_found"]])
        im = np.array([r["s_imp_mean"] for r in sel if r["face_found"] and "s_imp_mean" in r])
        sd = np.array([r["s_imp_sd"] for r in sel if r["face_found"] and "s_imp_sd" in r])
        if len(g) < 2 or not len(im):
            return float("nan"), len(g)
        return (g.mean() - im.mean()) / math.sqrt(0.5 * (g.var() + np.mean(sd ** 2)) + 1e-12), len(g)
    print("\nface_scores.csv: %d rows, %d people" % (len(rows), len(names)))
    print("pose block, elevation 20 deg: separation d' (faces found / people) by yaw and eye pixels")
    levels = sorted({r["n_e0"] for r in rows if r["block"] == "pose" and r["yaw_deg"] == 0 and r["elev_deg"] == 20}, reverse=True)
    print("  yaw  " + "".join("%12s" % ("%.0f px" % lv) for lv in levels))
    for y in YAWS:
        cells = []
        for lv in levels:
            d, n = dprime([r for r in rows if r["block"] == "pose" and r["yaw_deg"] == y and r["elev_deg"] == 20 and r["n_e0"] == lv])
            cells.append("%6.1f (%2d)" % (d, n))
        print("  %3d  %s" % (y, "  ".join(cells)))
    for block in ("spot", "fog", "dusk", "sun_to", "sun_away", "walk", "speed", "wind"):
        sel = [r for r in rows if r["block"] == block]
        if sel:
            d, n = dprime(sel)
            print("%-8s %4d images, faces found %4d, d' over the block %.1f" % (block, len(sel), n, d))
    filled = len(rows) / max(1, len(names))
    print("rows per person %.0f; every cell filled: %s" % (filled, "yes" if filled == int(filled) else "NO"))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--people", default="", help="comma-separated preset names (default: every built preset)")
    ap.add_argument("--score-only", action="store_true")
    ap.add_argument("--render-only", action="store_true")
    ap.add_argument("--keep-renders", action="store_true", help="the default now; accepted so old command lines still run")
    ap.add_argument("--delete-renders", action="store_true")
    ap.add_argument("--settle", type=float, default=5.0, help="seconds to let a person's textures arrive")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if a.score_only:
        safes = sorted({p.name[:-8] for p in OUT.glob("*_ref.exr")})
        people = [(s, "Ped_" + s) for s in safes]
        walk = any(OUT.glob("*_walk_y000.exr"))
    else:
        K.editor_reload()
        names = [n for n in a.people.split(",") if n] or K.built_presets()
        people = K.spawn(names)
        walk = bool(K.ue(K.PRELUDE + "print('META ' + json.dumps(ue_people.has_walk()))"))
        if not walk:
            print("no walking animation yet (task J1): the 3 walking renders per person are left out")
    shots = plan(walk)
    if not a.score_only:
        check_views(shots)
        print("%d people, %d renders each" % (len(people), len(shots)))
        t0 = time.time()
        for i, (preset, label) in enumerate(people):
            n = render_person(label, label[4:], shots, a.settle)
            K.progress(i + 1, len(people), t0, "%s: %d renders" % (preset, n))
        K.ue("import ue_people\nue_people.park()")
    if not a.render_only:
        score(people, shots, not a.delete_renders)
    return 0


if __name__ == "__main__":
    sys.exit(main())
