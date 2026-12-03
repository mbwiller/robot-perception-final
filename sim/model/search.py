"""One search, closed loop, in Python (the fast tier of MODEL_SPEC.md section 9): a crowd walks, the quadrotor of
model/quadrotor.py flies, the two sensors are drawn from their laws, the belief updates and the planner chooses.

    python model/search.py --runs 50 --n 16                  50 random crowds of 16, our planner, midday, calm, clear
    python model/search.py --runs 50 --n 32 --mode nearest --light dusk --wind 10 --visibility 300
    python model/search.py --seed 3 --n 16 --trace           one run, a line per event

Each run ends when the drone names a person, says "not on the island", or 30 minutes pass.
"""
import argparse
import math
import pathlib
import sys
import time

import numpy as np

SIM = pathlib.Path(__file__).resolve().parent.parent
for _d in ("world", "exchange", "model"):
    if str(SIM / _d) not in sys.path:
        sys.path.insert(0, str(SIM / _d))
import crowd as C  # noqa: E402
import sensors as S  # noqa: E402
import world as W  # noqa: E402
from belief import BODY_Z, Belief, VisTable  # noqa: E402
from params import Conditions, Params  # noqa: E402
from paths import PathNet  # noqa: E402
from planner import Planner  # noqa: E402
from quadrotor import QuadParams, Quadrotor, wind_vector  # noqa: E402

START_ALT = 30.0
_ctx = None


def context():
    """The world, the path network and the visibility table: built once per process."""
    global _ctx
    if _ctx is None:
        w = W.World.search()
        net = PathNet(w)
        _ctx = (w, net, VisTable(w, net))
    return _ctx


class ModelSensors:
    """The two sensors drawn from their laws (the Python tier). The Unreal tier, campaigns/closed_loop.py, has the
    same two methods and answers them with rendered frames and the two networks."""

    def __init__(self, world, net, walk, XY, HD, target, cond, P, rng):
        self.world, self.net, self.walk, self.XY, self.HD = world, net, walk, XY, HD
        self.target, self.cond, self.P, self.rng = target, cond, P, rng

    def wide(self, cam, yaw, tilt, k, p_cell, vel):
        """One wide frame at frame number k: [(ground position of a detection, who it really is or None)]."""
        P, rng, xy = self.P, self.rng, self.XY[k]
        pts = np.column_stack([xy, np.full(len(xy), BODY_Z)])
        inv = np.nonzero(S.in_wide_view(cam, yaw, tilt, pts, P))[0]
        dets = []
        if len(inv):
            nu = self.world.visible_fraction(cam[:2], cam[2], xy[inv])
            d = pts[inv] - cam
            g = np.hypot(d[:, 0], d[:, 1])
            slant = np.hypot(g, d[:, 2])
            pd = S.p_detect(nu, slant, np.arctan2(-d[:, 2], np.maximum(g, 1e-9)), self.cond, P)
            for i, p, r in zip(inv, pd, slant):
                if rng.random() < p:
                    dets.append((xy[i] + rng.normal(0.0, P.pos_noise[0] + P.pos_noise[1] * r, 2), int(i)))
        if rng.random() < P.false_rate:
            seen = np.nonzero(p_cell > 0.05)[0]
            if len(seen):
                dets.append((self.net.cell_xy[rng.choice(seen)] + rng.uniform(-15.0, 15.0, 2), None))
        return dets

    def zoom(self, cam, tr, xy, alpha, k, now):
        """One zoom frame aimed at track tr, which the belief puts at xy with the face alpha degrees off the camera.
        Returns (score z or None for "no face", the true separation, a few words for the trace)."""
        P, rng = self.P, self.rng
        z, d_true, why = None, 0.0, "not detected in the wide frames, so not aimed"
        if now - tr.t_seen <= 2.0 * P.frame_dt and tr.truth is not None:   # a wide frame of this look saw them: aimed
            i, why = tr.truth, "hidden"
            if self.world.los(cam[:2], cam[2], self.XY[k, i], P.face_z):
                facing = self.HD[k, i] + rng.normal(0.0, math.radians(P.head_yaw_sd))
                r, alpha_t, elev, _ = S.look_geometry(cam, self.XY[k, i], facing, P)
                d_true, pf = S.d_prime(r, alpha_t, elev, self.walk.speed[i], self.cond, P)
                z = S.sample_look(rng, i == self.target, float(d_true), float(pf), P)
                why = "face %.0f deg off (model %.0f), %.0f m from where the track put them" % (
                    alpha_t, alpha, float(np.hypot(*(self.XY[k, i] - xy))))
        return z, float(d_true), why


def run(crowd, cond=Conditions(), P=Params(), seed=0, mode="info", trace=False, sensors=None, log=None):
    """One search. Returns a dict: outcome ("right", "wrong_person", "wrong_absent", "undecided"), what was declared,
    time, looks taken and more. sensors: who answers the two cameras (default: ModelSensors). log: called as
    log(kind, dict) at every frame, plan, look and at the end, for the run logs of the Unreal tier."""
    world, net, vis = context()
    rng = np.random.default_rng([int(seed), 7])
    walk = C.Walk(crowd)
    n, target = walk.n, crowd["target"]
    XY, HD = walk.table(np.arange(0.0, P.t_max + 20.0, P.frame_dt))
    quad = Quadrotor((W.LAUNCH[0], W.LAUNCH[1], START_ALT), wind_xy=wind_vector(cond.wind), P=QuadParams(), rng=rng)
    belief = Belief(net, vis, P, cond)
    planner = Planner(world, net, P, cond, rng, mode)
    if sensors is None:
        sensors = ModelSensors(world, net, walk, XY, HD, target, cond, P, rng)
    st = {"k": 0, "looks": 0, "no_face": 0, "tracks": 0, "plans": 0, "path": 0.0,
          "t_seen": None, "t_look": None, "looks_target": 0, "looked": set()}     # the phases of the search, for the report

    def say(msg):
        if trace:
            print("%6.1f s  %s" % (st["k"] * P.frame_dt, msg), flush=True)

    def frame(yaw, tilt):
        """Half a second passes: the drone flies, people walk, one wide frame is taken and used."""
        p0 = np.array(quad.pos)
        quad.advance(P.frame_dt)
        st["k"] += 1
        now = st["k"] * P.frame_dt
        belief.predict(P.frame_dt)
        cam = np.array(quad.pos)
        st["path"] += float(np.linalg.norm(cam - p0))
        p_cell = belief.p_cells(cam, yaw, tilt)
        dets = sensors.wide(cam, yaw, tilt, st["k"], p_cell, np.array(quad.vel))
        if st["t_seen"] is None and target is not None and any(d[1] == target for d in dets):
            st["t_seen"] = now
        born = belief.wide_update(p_cell, dets, now)
        st["tracks"] += len(born)
        if log:
            tracks = []
            for t in belief.tracks:
                txy = belief.where(t)[0]
                tracks.append([t.id, round(float(txy[0]), 1), round(float(txy[1]), 1), float("%.3g" % t.w), t.truth])
            log("frame", {"t": now, "pos": [round(float(v), 2) for v in cam], "yaw": round(float(yaw), 4),
                          "tilt": round(float(tilt), 2), "dets": [[round(float(d[0][0]), 1), round(float(d[0][1]), 1), d[1]] for d in dets],
                          "tracks": tracks, "pi0": float("%.4g" % belief.pi0), "unseen": float("%.4g" % belief.u.sum())})
        return born, now

    def look(tid):
        """Hover, turn the gimbal to the person, take one zoom frame, score it."""
        now = st["k"] * P.frame_dt
        for _ in range(int(round(P.t_look / P.frame_dt))):
            tr = belief.get(tid)
            if tr is None:
                return
            xy = belief.where(tr)[0]
            yaw, tilt = S.aim(quad.pos, (xy[0], xy[1], P.face_z))
            _, now = frame(yaw, tilt)
        tr = belief.get(tid)
        if tr is None:
            return
        cam = np.array(quad.pos)
        xy, hd, _ = belief.where(tr)
        r, alpha, elev, _ = S.look_geometry(cam, xy, hd, P)
        d_model = float(S.d_prime(r, alpha, elev, tr.speed, cond, P)[0])
        if d_model < P.d0:                                           # they turned away while the drone was coming
            say("no look at track %d: from here the separation would be %.1f" % (tr.id, d_model))
            return
        if now - tr.t_seen <= 2.0 * P.frame_dt:                      # a wide frame of this look saw them: aim there,
            xy = tr.last_xy                                          # not at the middle of a 5 m path cell
        z, d_true, why = sensors.zoom(cam, tr, xy, alpha, st["k"], now)
        w0 = tr.w
        l = belief.look_update(tr, z, d_model)
        st["looks"] += 1
        st["no_face"] += z is None
        if tr.truth is not None:
            st["looked"].add(tr.truth)
        if tr.truth == target and target is not None and z is not None:
            st["looks_target"] += 1
            if st["t_look"] is None:
                st["t_look"] = now
        if log:
            log("look", {"t": now, "track": tr.id, "person": tr.truth, "pos": [round(float(v), 2) for v in cam],
                         "at": [round(float(xy[0]), 1), round(float(xy[1]), 1)], "d_model": round(d_model, 2),
                         "z": None if z is None else round(float(z), 2), "ratio": float("%.4g" % l),
                         "weight_before": float("%.4g" % w0), "weight_after": float("%.4g" % tr.w), "note": why})
        say("look at track %d (person %s%s): d' model %.1f true %.1f, z %s, x %.3g, weight %.4f -> %.4f"
            % (tr.id, tr.truth, " = the missing person" if tr.truth == target and target is not None else "", d_model,
               float(d_true), "none (%s)" % why if z is None else "%.1f" % z, l, w0, tr.w))

    plan, t_plan, new_person, yaw, now, dec = None, -1e9, False, 0.0, 0.0, None
    while now < P.t_max:
        if plan is not None and plan.look is not None and belief.get(plan.look) is None:
            plan = None                                              # the person it was going to look at is lost
        if plan is None or new_person or now - t_plan >= P.replan_every:
            new = planner.plan(belief, quad.pos, now, current=plan)
            st["plans"] += 1
            t_plan = now
            if new is not None:
                if plan is None or np.linalg.norm(new.dest - plan.dest) > 5.0:
                    quad.set_path(new.waypoints)
                    say("plan: %d leg(s) to (%.0f, %.0f, %.0f)%s, %.3f nats/s; pi0 %.3f, unseen %.3f, %d tracks"
                        % (len(new.waypoints), new.dest[0], new.dest[1], new.dest[2],
                           "" if new.look is None else ", then look at track %d" % new.look, new.value, belief.pi0,
                           float(belief.u.sum()), len(belief.tracks)))
                    if log:
                        log("plan", {"t": now, "waypoints": [[round(float(v), 1) for v in q] for q in new.waypoints],
                                     "look": new.look, "value": float("%.4g" % new.value)})
                plan = new
        v = quad.vel
        tilt = P.cruise_tilt
        if math.hypot(v[0], v[1]) > 1.0:
            yaw = math.atan2(v[1], v[0])
        tr = belief.get(plan.look) if plan.look is not None else None
        if tr is not None:                                           # on the way to a look the gimbal follows the person
            xy = belief.where(tr)[0]
            if math.hypot(xy[0] - quad.pos[0], xy[1] - quad.pos[1]) > 5.0:
                yaw, tilt = S.aim(quad.pos, (xy[0], xy[1], P.face_z))
        born, now = frame(yaw, tilt)
        new_person = bool(born)
        dec = belief.decision()
        if dec:
            break
        if quad.done and math.hypot(*quad.vel[:2]) < 1.0:
            if plan.look is not None and belief.get(plan.look) is not None:
                look(plan.look)
                now = st["k"] * P.frame_dt
                dec = belief.decision()
                if dec:
                    break
            plan = None
    if dec is None:
        outcome, said = "undecided", None
    elif dec[0] == "absent":
        outcome, said = ("right" if target is None else "wrong_absent"), "absent"
    else:
        said = dec[1].truth
        outcome = "right" if target is not None and said == target else "wrong_person"
    say("%s: declared %s, truth %s" % (outcome, said, "absent" if target is None else target))
    res = {"outcome": outcome, "declared": said, "target": target, "time": now, "looks": st["looks"],
           "no_face": st["no_face"], "tracks": st["tracks"], "plans": st["plans"], "path_m": st["path"],
           "pi0": float(belief.pi0), "n": n, "seed": int(crowd["seed"]),
           # when the missing person was first detected, when a look first found their face, how many looks did,
           # and how many different people were looked at
           "t_seen": st["t_seen"], "t_look": st["t_look"], "looks_target": st["looks_target"], "people_looked": len(st["looked"]),
           # how far from the launch point the missing person started, along the ground [m]
           "start_dist": None if target is None else round(float(np.hypot(XY[0, target, 0] - W.LAUNCH[0], XY[0, target, 1] - W.LAUNCH[1])), 1)}
    if log:
        log("end", res)
    return res


def _one(args):
    seed, n, cond, mode = args
    world, net, _ = context()
    t = time.time()
    r = run(C.make_crowd(net, seed, n), cond, Params(), seed, mode)
    r["cpu_s"] = time.time() - t
    return r


def evaluate(seeds, n, cond=Conditions(), mode="info", workers=None):
    """Run one search per seed, in parallel. Returns the list of result dicts."""
    import multiprocessing as mp
    context()                                                        # builds the visibility table once, before forking
    with mp.get_context("spawn").Pool(workers) as pool:
        return pool.map(_one, [(s, n, cond, mode) for s in seeds], chunksize=1)


def summary(res):
    n = len(res)
    share = lambda k: sum(r["outcome"] == k for r in res) / n
    done = [r["time"] for r in res if r["outcome"] == "right"]
    pres = [r for r in res if r["target"] is not None]
    return {"runs": n, "right": share("right"), "wrong_person": share("wrong_person"), "wrong_absent": share("wrong_absent"),
            "undecided": share("undecided"), "median_time_right": float(np.median(done)) if done else float("nan"),
            "median_time_present": float(np.median([r["time"] for r in pres if r["outcome"] == "right"] or [np.nan])),
            "median_time_absent": float(np.median([r["time"] for r in res if r["target"] is None and r["outcome"] == "right"] or [np.nan])),
            "looks": float(np.mean([r["looks"] for r in res])), "cpu_s": float(np.mean([r.get("cpu_s", 0.0) for r in res]))}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--seed", type=int, default=1, help="first crowd seed")
    ap.add_argument("--n", type=int, default=16, help="people in the crowd")
    ap.add_argument("--mode", default="info", choices=("info", "nopredict", "nearest", "route"))
    ap.add_argument("--light", default="midday", choices=("midday", "dusk"))
    ap.add_argument("--wind", type=float, default=0.0)
    ap.add_argument("--visibility", type=float, default=10000.0)
    ap.add_argument("--trace", action="store_true")
    ap.add_argument("--workers", type=int, default=None)
    a = ap.parse_args()
    cond = Conditions(a.light, a.visibility, a.wind)
    if a.runs == 1:
        world, net, _ = context()
        t = time.time()
        r = run(C.make_crowd(net, a.seed, a.n), cond, Params(), a.seed, a.mode, trace=a.trace)
        print(r, "\n%.1f s of computing" % (time.time() - t))
        return 0
    res = evaluate(range(a.seed, a.seed + a.runs), a.n, cond, a.mode, a.workers)
    for r in res:
        if r["outcome"] != "right":
            print("  seed %d: %s (declared %s, truth %s) at %.0f s after %d looks" % (r["seed"], r["outcome"], r["declared"],
                  "absent" if r["target"] is None else r["target"], r["time"], r["looks"]))
    s = summary(res)
    print("%d runs, %d people, %s, %s, wind %g m/s, visibility %g m" % (s["runs"], a.n, a.mode, a.light, a.wind, a.visibility))
    print("  right %.1f %%   wrong person %.1f %%   wrong 'not here' %.1f %%   undecided at 30 min %.1f %%"
          % (100 * s["right"], 100 * s["wrong_person"], 100 * s["wrong_absent"], 100 * s["undecided"]))
    print("  median time when right: %.0f s (present %.0f s, absent %.0f s); looks per run %.1f; computing %.1f s per run"
          % (s["median_time_right"], s["median_time_present"], s["median_time_absent"], s["looks"], s["cpu_s"]))
    ok = s["right"] >= 0.95 and s["wrong_person"] <= 0.01
    print("ACCEPT" if ok else "FAIL (needs right >= 95 % and wrong person <= 1 %)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
