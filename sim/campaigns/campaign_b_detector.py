"""Campaign B (task J3): the person detector measured on wide-camera frames. Grid of MODEL_SPEC.md section 4.2.

    python campaigns/campaign_b_detector.py                    render and score with every built person
    python campaigns/campaign_b_detector.py --people Ada,Bo    only these
    python campaigns/campaign_b_detector.py --score-only       run the detector on the frames already rendered
    python campaigns/campaign_b_detector.py --delete-renders   delete the frames at the end (kept by default, about 4 GB,
                                                               so that the scoring can be repeated without the editor)

Needs the editor open on L_Roosevelt. The detector model is fetched on first use (36 MB). Safe to stop and start
again: frames that exist are not rendered twice.

Frames (210), all 2028 x 1520 px at the wide camera's field of view:
    arc    90   altitude 20, 30, 40 m x ground range 30, 60, 100, 150, 200 m x midday, dusk x visibility 10 km, 1 km,
                300 m. Everybody stands in the open on an arc at that ground range from the camera, facing a random
                way. The place is searched for in the Python world so that nothing is in the way.
    walk  100   random moments of one crowd walking the paths, camera at a random flight point looking 35 deg below
                the horizon: people behind trees and building corners, at mixed ranges. Midday, clear.
    empty  20   the same kind of view with nobody there, half at dusk: false detections.

Every frame is rendered three ways: the picture, the per-person mask, and the mask with the island hidden (each
person's whole outline, for the share of them in view).

Writes sim/data/detector_hits.csv, one row per person per frame they could be in:
    frame, block, light, visibility_m, altitude_m, person
    ground_range_m, slant_m, elev_deg      camera to the person's middle
    facing_deg                             0 = the person faces the camera, 180 = walks away
    box_pred_px                            box height the model predicts (section 4.1)
    box_h_px, box_w_px, px_full            the whole outline as rendered
    px_visible, nu                         pixels in view, and their share of the outline
    nu_world                               the same share from the Python world's line of sight
    c_rel                                  contrast the fog leaves at that range
    row_pred, col_pred, row_seen, col_seen where the model puts the person in the frame, and the outline's centre
    detected, det_score                    1 when a detector box matches the person
and sim/data/detector_frames.csv, one row per frame: people in frame, detections, and the false detections (boxes
that touch nobody) with their scores and places.
"""
import argparse
import csv
import json
import math
import sys
import time

import numpy as np

import common as K
import camera as cam
import frames_contract as fc

FOLDER = "campaign_b"
OUT = K.RENDERS / FOLDER
ALTS = (20.0, 30.0, 40.0)
RANGES = (30.0, 60.0, 100.0, 150.0, 200.0)
LIGHTS = ("midday", "dusk")
SPACING = 2.0                 # between neighbours on the arc [m]
HALF_ARC = math.radians(28.0)  # the arc stays this far inside the 70.5 deg field of view
N_WALK, N_EMPTY = 100, 20
CRUISE_TILT = 35.0            # the wide camera looks this far below the horizon while cruising [deg]
NX, NY, HFOV = K.WIDE
LAM = fc.lambda_px_from_hfov(NX, HFOV)
SEED = 20261202


def arc_layout(w, z, R, n, rng):
    """A camera point at altitude z and n places on an arc of ground radius R round it, all on open ground of the
    search area with nothing between them and the camera. Returns (camera xyz, [(x, y)], facing angle of the arc)."""
    n_fit = int(min(n, math.floor(2.0 * R * HALF_ARC / SPACING) + 1))
    half = 0.5 * (n_fit - 1) * SPACING / R
    offs = np.linspace(-half, half, n_fit) if n_fit > 1 else np.zeros(1)
    xs = np.arange(-860.0, 140.0, 15.0)
    ys = np.arange(-190.0, 135.0, 15.0)
    cands = [(x, y, a) for x in xs for y in ys for a in np.radians(np.arange(0.0, 360.0, 15.0))]
    order = rng.permutation(len(cands))
    best = None
    for k in order:
        x, y, a = cands[k]
        if not bool(w.free_at(np.array([x, y]), z)):
            continue
        p = np.column_stack([x + R * np.cos(a + offs), y + R * np.sin(a + offs)])
        iy, ix = w._cell(p[:, 0], p[:, 1])
        if not (w.search_area[iy, ix].all() and w.in_window(p[:, 0], p[:, 1]).all()):
            continue
        clear = True
        for dx in (-2.0, 0.0, 2.0):                      # open ground: no roof, no crown, within 2 m
            for dy in (-2.0, 0.0, 2.0):
                jy, jx = w._cell(p[:, 0] + dx, p[:, 1] + dy)
                clear &= bool((w.hmap[jy, jx] == 0).all() and (w.tree_top[jy, jx] == 0).all() and w.search_area[jy, jx].all())
        if not clear:
            continue
        if not bool((w.visible_fraction(np.array([x, y]), z, p) == 1.0).all()):
            continue
        best = ((float(x), float(y), z), [(float(q[0]), float(q[1])) for q in p], float(a))
        break
    if best is None:
        raise RuntimeError("no open arc for altitude %.0f m, range %.0f m" % (z, R))
    return best


def look_dir(yaw_rad, tilt_deg):
    t = math.radians(tilt_deg)
    return (math.cos(yaw_rad) * math.cos(t), math.sin(yaw_rad) * math.cos(t), -math.sin(t))


def project(cam_xyz, look_xyz, pt):
    """(row, col) of a point in the wide frame, or None behind the camera."""
    psi, phi = fc.aim_at(cam_xyz, look_xyz)
    try:
        row, col, _, _ = fc.project(cam_xyz, psi, phi, pt, LAM, NX, NY)
    except ValueError:
        return None
    return row, col


def walk_views(w, walk, n, rng, min_people=3):
    """Random cruising views of the walking crowd with at least min_people in frame and tall enough to matter."""
    out = []
    for _ in range(200000):
        if len(out) == n:
            break
        z = float(rng.choice(ALTS))
        c = (float(rng.uniform(-840.0, 135.0)), float(rng.uniform(-150.0, 90.0)), z)
        if not bool(w.free_at(np.array(c[:2]), z)):
            continue
        yaw = float(rng.uniform(0.0, 2.0 * math.pi))
        d = look_dir(yaw, CRUISE_TILT)
        look = (c[0] + 100.0 * d[0], c[1] + 100.0 * d[1], c[2] + 100.0 * d[2])
        t = float(rng.uniform(0.0, 900.0))
        xy, hd = walk.at(t)
        seen = 0
        for i in range(walk.n):
            rc = project(c, look, (xy[i, 0], xy[i, 1], 0.9))
            slant = math.dist(c, (xy[i, 0], xy[i, 1], 0.9))
            if rc and 30 < rc[0] < NY - 30 and 30 < rc[1] < NX - 30 and slant < 160.0:
                seen += 1
        if seen >= min_people:
            out.append({"cam": c, "look": look, "t": t})
    if len(out) < n:
        raise RuntimeError("found only %d of %d crowd views" % (len(out), n))
    return out


def build_plan(people, rng):
    """Every frame of the campaign: name, block, light, visibility, camera, aim, and where each person stands."""
    import crowd as C
    import world as W
    from paths import PathNet
    w = W.World.search()
    n = len(people)
    frames = []
    layouts = {}
    for z in ALTS:
        for R in RANGES:
            c, pts, a = arc_layout(w, z, R, n, rng)
            who = rng.permutation(n)[:len(pts)]
            layouts[(z, R)] = (c, [(int(who[k]), pts[k][0], pts[k][1], float(rng.uniform(-180.0, 180.0))) for k in range(len(pts))], a)
    for light in LIGHTS:
        for z in ALTS:
            for R in RANGES:
                c, placed, a = layouts[(z, R)]
                look = (c[0] + R * math.cos(a), c[1] + R * math.sin(a), 0.9)
                for V in K.VISIBILITY:
                    frames.append({"name": "arc_%s_z%02d_r%03d_v%05d" % (light, z, R, V), "block": "arc", "light": light,
                                   "vis": V, "cam": c, "look": look, "placed": placed, "layout": "z%02d_r%03d" % (z, R),
                                   "stride": [(0.37 * q[0], None) for q in placed]})
    presets = [p for p, _ in people]
    crowd = C.make_crowd(PathNet(w), SEED, n, presets=presets, present=True)
    order = {p: i for i, p in enumerate(presets)}
    walk = C.Walk(crowd)
    views = walk_views(w, walk, N_WALK + N_EMPTY, rng, min_people=max(1, min(3, n // 2)))
    for k, v in enumerate(views[:N_WALK]):
        xy, hd = walk.at(v["t"])
        placed = [(order[crowd["people"][i]["preset"]], float(xy[i, 0]), float(xy[i, 1]), float(np.degrees(hd[i])))
                  for i in range(walk.n)]
        frames.append({"name": "walk_%03d" % k, "block": "walk", "light": "midday", "vis": K.VISIBILITY[0], "cam": v["cam"],
                       "look": v["look"], "placed": placed, "layout": "walk_%03d" % k, "t": v["t"],
                       "stride": [(v["t"], float(crowd["people"][i]["speed"])) for i in range(walk.n)]})
    for k, v in enumerate(views[N_WALK:]):
        frames.append({"name": "empty_%03d" % k, "block": "empty", "light": LIGHTS[k % 2], "vis": K.VISIBILITY[0],
                       "cam": v["cam"], "look": v["look"], "placed": [], "layout": "empty_%03d" % k})
    return frames, w


def render(frames, people):
    labels = [lab for _, lab in people]
    done_layout = set(p.name[:-9] for p in OUT.glob("*_mask.exr"))
    todo = [f for f in frames if not (OUT / (f["name"] + ".exr")).exists() or f["layout"] not in done_layout]
    t0 = time.time()
    last = None
    for i, f in enumerate(sorted(todo, key=lambda f: (f["light"] != "midday", f["layout"]))):
        K.set_light(f["light"])
        masks = f["layout"] not in done_layout
        if f["layout"] != last:
            # People are moved in an editor call of their own, before the one that takes the pictures: parts of a
            # MetaHuman only follow the actor at the editor's next tick, and a picture taken in the same call shows
            # them where the person stood before. Everybody is in a pose of the walk cycle (once task J1's animation
            # exists): in the crowd frames where their walk has them at that time, at their own speed; on the arcs
            # at a point of the cycle fixed for each person, so that a layout looks the same whenever it is rendered.
            K.ue(K.PRELUDE + """
labels = %r
ue_people.park()
for (i, x, y, hd), (t, v) in zip(%r, %r):
    ue_people.place(labels[i], x, y, hd, t=t, speed=v)
""" % (labels, f["placed"], f.get("stride") or [(None, None)] * len(f["placed"])))
            time.sleep(0.3)
        code = K.PRELUDE + """
c = ue_env.set_visibility(%(vis)r)
ue_shots.shot(%(name)r, %(cam)r, %(look)r, %(hfov)r, (%(nx)d, %(ny)d), channel='lin', folder=%(folder)r)
ue_env.set_fog(0.0)
if %(masks)r:
    ue_shots.shot(%(layout)r + '_mask', %(cam)r, %(look)r, %(hfov)r, (%(nx)d, %(ny)d), channel='mask', folder=%(folder)r)
    island = [a for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
              if a.get_actor_label().startswith('RI_')]
    loc = unreal.Vector(*ue_shots.fc.model_to_ue_pos(*%(cam)r))
    rot, _, _ = ue_shots.look_rotation(%(cam)r, %(look)r)
    import os
    ue_capture.capture('mask', loc, rot, %(hfov)r, %(nx)d, %(ny)d, os.path.join(ue_shots.RENDERS, %(folder)r, %(layout)r + '_free'), hidden=island)
print('META ' + json.dumps(c))
""" % {"vis": f["vis"], "name": f["name"], "cam": tuple(f["cam"]), "look": tuple(f["look"]), "hfov": HFOV, "nx": NX, "ny": NY,
            "folder": FOLDER, "masks": masks, "layout": f["layout"]}
        K.ue(code)
        if masks:
            for attempt in range(6):                     # the mask material may still be compiling on first use
                try:
                    cam.load_mask(OUT / (f["layout"] + "_mask.exr"))
                    cam.load_mask(OUT / (f["layout"] + "_free.exr"))
                    break
                except ValueError:
                    if attempt == 5:
                        raise
                    time.sleep(3.0)
                    K.ue(code)
            done_layout.add(f["layout"])
        last = f["layout"]
        if (i + 1) % 20 == 0 or i + 1 == len(todo):
            K.progress(i + 1, len(todo), t0, "rendered %s" % f["name"])
    K.set_light("midday")
    K.ue("import ue_people\nue_people.park()")


def score(frames, people, w, keep):
    import person_det
    det = person_det.PersonDetector()
    safes = [lab[4:] for _, lab in people]
    hits, per_frame = [], []
    t0 = time.time()
    for k, f in enumerate(frames):
        p = OUT / (f["name"] + ".exr")
        if not p.exists():
            continue
        rng = np.random.default_rng([SEED, k])
        img = cam.develop(cam.load_lin(p), meter="frame", light=f["light"], rng=rng)
        dets = det.detect(img)
        mask = cam.load_mask(OUT / (f["layout"] + "_mask.exr"))
        free = cam.load_mask(OUT / (f["layout"] + "_free.exr"))
        c, look = f["cam"], f["look"]
        truth, rows = {}, {}
        for i, x, y, hd in f["placed"]:
            sid = 100 + i
            ys, xs = np.nonzero(free == sid)
            if len(ys) < 12:
                continue                                              # not in the frame
            x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
            inside = x0 > 2 and y0 > 2 and x1 < NX - 2 and y1 < NY - 2
            vis = mask == sid
            n_vis = int(vis.sum())
            mid = (x, y, 0.9)
            ground = math.hypot(x - c[0], y - c[1])
            slant = math.dist(c, mid)
            elev = math.atan2(c[2] - 0.9, ground)
            rc = project(c, look, mid)
            bearing = math.degrees(math.atan2(c[1] - y, c[0] - x))
            row = {"frame": f["name"], "block": f["block"], "light": f["light"], "visibility_m": f["vis"],
                   "altitude_m": c[2], "person": safes[i], "ground_range_m": round(ground, 2), "slant_m": round(slant, 2),
                   "elev_deg": round(math.degrees(elev), 2),
                   "facing_deg": round(abs((hd - bearing + 180.0) % 360.0 - 180.0), 1),
                   "box_pred_px": round(K.box_height_px(slant, elev), 2), "box_h_px": int(y1 - y0), "box_w_px": int(x1 - x0),
                   "px_full": len(ys), "px_visible": n_vis, "nu": round(n_vis / len(ys), 3),
                   "nu_world": round(float(w.visible_fraction(np.array(c[:2]), c[2], np.array([x, y]))), 3),
                   "c_rel": round(K.c_rel(slant, f["vis"]), 4), "in_frame": int(inside),
                   "row_pred": round(rc[0], 1) if rc else "", "col_pred": round(rc[1], 1) if rc else "",
                   "row_seen": round(float(ys.mean()), 1), "col_seen": round(float(xs.mean()), 1), "detected": 0, "det_score": ""}
            rows[i] = row
            if n_vis >= 6:
                vy, vx = np.nonzero(vis)
                truth[i] = (vx.min(), vy.min(), vx.max() + 1, vy.max() + 1)
        hit, extra = person_det.match(dets, truth)
        for i, j in hit.items():
            rows[i]["detected"], rows[i]["det_score"] = 1, round(dets[j]["score"], 3)
        # a box on a person who is in the frame but was not matched (cut by the frame edge, mostly hidden) is not a
        # false detection: only boxes that touch nobody's outline count
        false = []
        any_person = free >= 100
        for j in extra:
            b = [int(round(v)) for v in dets[j]["box"]]
            if not any_person[max(b[1], 0):b[3] + 1, max(b[0], 0):b[2] + 1].any():
                false.append(dets[j])
        hits.extend(rows.values())
        per_frame.append({"frame": f["name"], "block": f["block"], "light": f["light"], "visibility_m": f["vis"],
                          "altitude_m": c[2], "people_in_frame": len(rows), "detections": len(dets), "matched": len(hit),
                          "false": len(false), "false_scores": " ".join("%.2f" % d["score"] for d in false),
                          "false_boxes": " ".join("%d,%d,%d,%d" % tuple(int(round(v)) for v in d["box"]) for d in false)})
        if (k + 1) % 30 == 0 or k + 1 == len(frames):
            K.progress(k + 1, len(frames), t0, "scored %s" % f["name"])
    K.DATA.mkdir(parents=True, exist_ok=True)
    for name, rows in (("detector_hits.csv", hits), ("detector_frames.csv", per_frame)):
        with open(K.DATA / name, "w", newline="") as fh:
            wr = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            wr.writeheader()
            wr.writerows(rows)
    summary(hits, per_frame)
    if not keep:
        for p in OUT.glob("*.exr"):
            p.unlink()


def summary(hits, per_frame):
    print("\ndetector_hits.csv: %d rows; detector_frames.csv: %d frames" % (len(hits), len(per_frame)))
    arc = [r for r in hits if r["block"] == "arc" and r["in_frame"]]
    print("arc block: detected share (people) by ground range; midday and dusk, visibility 10 km / 1 km / 300 m")
    print("  alt  range  box px " + "".join("%22s" % ("%s %g" % (lt, V)) for lt in LIGHTS for V in K.VISIBILITY))
    for z in ALTS:
        for R in RANGES:
            cells, box = [], []
            for lt in LIGHTS:
                for V in K.VISIBILITY:
                    sel = [r for r in arc if r["altitude_m"] == z and abs(r["ground_range_m"] - R) < 1.0
                           and r["light"] == lt and r["visibility_m"] == V]
                    box += [r["box_h_px"] for r in sel]
                    cells.append("%14.2f (%2d)   " % (np.mean([r["detected"] for r in sel]), len(sel)) if sel else "%22s" % "-")
            print("  %3.0f  %5.0f  %5.1f  %s" % (z, R, np.mean(box) if box else float("nan"), "".join(cells)))
    filled = sum(1 for z in ALTS for R in RANGES for lt in LIGHTS for V in K.VISIBILITY
                 if any(r["altitude_m"] == z and abs(r["ground_range_m"] - R) < 1.0 and r["light"] == lt and r["visibility_m"] == V for r in arc))
    print("arc cells filled: %d of %d" % (filled, len(ALTS) * len(RANGES) * len(LIGHTS) * len(K.VISIBILITY)))
    wk = [r for r in hits if r["block"] == "walk" and r["in_frame"]]
    if wk:
        print("walk block: %d people-in-frame; detected share by share in view:" % len(wk))
        for lo, hi in ((0.0, 0.05), (0.05, 0.5), (0.5, 0.9), (0.9, 1.01)):
            sel = [r for r in wk if lo <= r["nu"] < hi]
            if sel:
                print("   nu %.2f..%.2f: %5.2f (%d), mean box %.0f px" % (lo, min(hi, 1.0), np.mean([r["detected"] for r in sel]), len(sel), np.mean([r["box_h_px"] for r in sel])))
        both = np.array([(r["nu"] > 0.5, r["nu_world"] > 0.5) for r in wk])
        print("   Python world against the render, 'more than half in view': agree on %.1f %% of %d people"
              % (100.0 * np.mean(both[:, 0] == both[:, 1]), len(wk)))
    d = np.array([math.hypot(r["row_pred"] - r["row_seen"], r["col_pred"] - r["col_seen"]) for r in hits
                  if r["in_frame"] and r["nu"] > 0.95 and r["row_pred"] != ""])
    if len(d):
        print("predicted pixel position against the outline's centre (fully visible people): median %.1f px, 95%% within %.1f px"
              % (np.median(d), np.percentile(d, 95)))
    emp = [r for r in per_frame if r["block"] == "empty"]
    print("false detections: %d in %d empty frames; %d in the %d frames with people"
          % (sum(r["false"] for r in emp), len(emp), sum(r["false"] for r in per_frame if r["block"] != "empty"),
             len(per_frame) - len(emp)))
    fs = np.array([float(v) for r in per_frame for v in r["false_scores"].split()])
    clear = [r for r in arc if r["light"] == "midday" and r["visibility_m"] == K.VISIBILITY[0]]
    print("score needed to count as a detection, against what it costs (midday, clear, people on the arcs):")
    for th in (0.3, 0.4, 0.5, 0.6, 0.7):
        got = [r["detected"] and float(r["det_score"]) >= th for r in clear]
        print("   %.1f: %.2f false detections per frame, %.2f of people detected" % (th, (fs >= th).sum() / max(len(per_frame), 1), np.mean(got) if got else float("nan")))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--people", default="", help="comma-separated preset names (default: every built preset)")
    ap.add_argument("--score-only", action="store_true")
    ap.add_argument("--render-only", action="store_true")
    ap.add_argument("--keep-renders", action="store_true", help="the default now; accepted so old command lines still run")
    ap.add_argument("--delete-renders", action="store_true")
    ap.add_argument("--settle", type=float, default=2.0, help="seconds to let each person's textures arrive")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    plan_file = OUT / "plan.json"
    if a.score_only:
        saved = json.loads(plan_file.read_text())
        frames, people = saved["frames"], [tuple(p) for p in saved["people"]]
        import world as W
        w = W.World.search()
    else:
        K.editor_reload()
        names = [n for n in a.people.split(",") if n] or K.built_presets()
        people = K.spawn(names)
        frames, w = build_plan(people, np.random.default_rng(SEED))
        plan_file.write_text(json.dumps({"frames": frames, "people": people}))
        print("%d people, %d frames" % (len(people), len(frames)))
        if not K.ue(K.PRELUDE + "print('META ' + json.dumps(ue_people.has_walk()))"):
            print("no walking animation yet (task J1): people stand in the default pose in the walk frames")
        for i, (preset, label) in enumerate(people):
            K.ue("import ue_people\nue_people.place(%r, %r, %r, 0.0)" % (label, -150.0 + 2.0 * i, -40.0))
            K.focus(label, a.settle)
        render(frames, people)
    if not a.render_only:
        score(frames, people, w, not a.delete_renders)
    return 0


if __name__ == "__main__":
    sys.exit(main())
