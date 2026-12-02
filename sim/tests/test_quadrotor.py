"""Acceptance tests for sim/model/quadrotor.py. Run as a script; exits non-zero on failure."""
import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from model.quadrotor import (Quadrotor, QuadParams, wind_vector, ground_speed,  # noqa: E402
                             leg_time, path_time)

P = QuadParams()
FAILS = []


def check(name, ok, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        FAILS.append(name)


def closed_tilt(w):
    return math.atan(P.rho * P.CdS * w * w / (2 * P.m * P.g))


def test1():
    print("Test 1: steady hover tilt in steady wind (no gusts)")
    for w in (5.0, 10.0):
        q = Quadrotor((0, 0, 30), wind_xy=wind_vector(w), P=P)
        q.advance(40.0)
        tilt = math.degrees(q.tilt)
        ref = math.degrees(closed_tilt(w))
        check(f"wind {w:.0f} m/s", abs(tilt - ref) < 1.0,
              f"tilt {tilt:.2f} deg, closed form {ref:.2f} deg, pos err "
              f"{math.dist(q.pos, (0, 0, 30)):.3f} m")


def test2():
    print("Test 2: top airspeed at 30 deg tilt (closed form from parameters)")
    va = math.sqrt(2 * P.m * P.g * math.tan(P.max_tilt) / (P.rho * P.CdS))
    check("top speed", abs(va - 23.0) < 0.2, f"{va:.2f} m/s (target 23 +- 0.2)")


PATH = [(0.0, 0.0, 30.0), (200.0, 0.0, 30.0),
        (275.0, 129.9038, 30.0), (200.0, 259.8076, 30.0)]


def fly(path, wind_speed, seed=1, gusts=True, tmax=400.0):
    rng = np.random.default_rng(seed) if gusts else None
    W = wind_vector(wind_speed)
    q = Quadrotor(path[0], wind_xy=W, P=P, rng=rng)
    q.set_path(path[1:])
    ct = []
    t_settle = None
    while q.t < tmax:
        q.advance(0.05)
        ct.append(q.cross_track)
        if q.settled:
            t_settle = q.t
            break
    ct = np.array(ct)
    return q, ct, t_settle, path_time(path, W, P)


def test3():
    L = sum(math.dist(PATH[i], PATH[i + 1]) for i in range(3))
    print(f"Test 3: 500 m path ({L:.1f} m), 3 legs, 60 deg turns, 30 m altitude")
    for ws, gusts in ((0.0, False), (5.0, True), (10.0, True)):
        q, ct, ts, tp = fly(PATH, ws, gusts=gusts)
        mx = ct.max()
        rms = math.sqrt(float(np.mean(ct ** 2)))
        ok_t = ts is not None and abs(ts - tp) <= 0.10 * tp
        print(f"  wind {ws:4.1f} m/s gusts={gusts}: max cross-track {mx:.2f} m, RMS {rms:.2f} m, "
              f"flown {ts if ts is None else round(ts, 1)} s, predicted {tp:.1f} s, "
              f"max tilt-free check")
        if ws == 10.0:
            check("10 m/s max cross-track < 2 m", mx < 2.0, f"({mx:.2f})")
        check(f"{ws:.0f} m/s flown time within 10% of predicted", ok_t,
              f"({ts} vs {tp:.1f})")


def test4():
    print("Test 4: hover-to-hover time, single legs, calm air")
    for D in (20.0, 60.0, 150.0, 400.0):
        path = [(0, 0, 30), (D, 0, 30)]
        q, ct, ts, tp = fly(path, 0.0, gusts=False)
        ok = ts is not None and (abs(ts - tp) <= 0.10 * tp or abs(ts - tp) <= 1.0)
        check(f"D = {D:.0f} m", ok, f"flown {ts} s, formula {tp:.2f} s")


def test5():
    print("Test 5: hover hold in 10 m/s gusty wind, 60 s")
    q = Quadrotor((0, 0, 30), wind_xy=wind_vector(10.0), P=P, rng=np.random.default_rng(7))
    n = 1200
    sv = 0.0
    se = 0.0
    for _ in range(n):
        q.advance(0.05)
        sv += q.speed ** 2
        se += (q.pos[0]) ** 2 + (q.pos[1]) ** 2
    print(f"  RMS horizontal speed {math.sqrt(sv / n):.3f} m/s, RMS horizontal position error "
          f"{math.sqrt(se / n):.3f} m")


def test6():
    print("Test 6: timing")
    q = Quadrotor((0, 0, 30), wind_xy=wind_vector(10.0), P=P, rng=np.random.default_rng(3))
    q.set_path(PATH[1:])
    q.advance(1.0)
    n = 40000
    t0 = time.perf_counter()
    q.advance(n * P.dt)
    us = (time.perf_counter() - t0) / n * 1e6
    check("under 15 us per step", us < 15.0, f"{us:.2f} us/step")


if __name__ == "__main__":
    test1(); test2(); test3(); test4(); test5(); test6()
    print("FAILED: " + ", ".join(FAILS) if FAILS else "ALL PASS")
    sys.exit(1 if FAILS else 0)
