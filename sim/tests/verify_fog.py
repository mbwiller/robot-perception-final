"""Does Unreal's fog give the visibility it is asked for? (The midterm's fog calibration, checked on this level.)

Looks straight down at the campus plaza from 50, 100 and 200 m, with no fog and with fog set to 1 km and 300 m
visibility. Fog multiplies every difference in radiance along a path of length r by tau = exp(-beta r) and adds the
same airlight to every pixel, so a foggy frame plotted against the clear one, pixel by pixel, is a line of slope tau. From tau the extinction
beta and the visibility V = 3.912 / beta follow; from the frame's mean, the brightness of the fog itself as a
multiple K_s of the fog-free ground (the model takes K_s = 6.7).

Usage (editor open on L_Roosevelt):  .venv/bin/python tests/verify_fog.py      prints ACCEPT when V is within 10 %
"""
import json
import math
import pathlib
import sys
import time

import numpy as np

SIM = pathlib.Path(__file__).resolve().parent.parent
for d in ("sensor", "ue/scripts"):
    sys.path.insert(0, str(SIM / d))
import camera as cam  # noqa: E402
import ue_exec  # noqa: E402

OUT = SIM / "ue" / "renders" / "verify_fog"
HEIGHTS = (50.0, 100.0, 200.0)
VIS = (None, 1000.0, 300.0)
SPOT = (-150.0, -40.0)            # the launch lawn: the ground whose radiance sets the fog's brightness


def main():
    ok = True
    for light in ("midday", "dusk"):
        # the lighting change goes in an editor call of its own: the sky light only follows at the editor's next tick
        res = ue_exec.run("import ue_env\nue_env.set_fog(0.0); ue_env.set_lighting_rig(ue_env.LIGHT[%r])" % light)
        if not res.get("success"):
            print(res.get("result"))
            return 1
        time.sleep(0.5)
        code = """
import importlib, ue_env, ue_shots
importlib.reload(ue_env); ue_env._state.update(rig=ue_env.LIGHT[%r], ev100=ue_env.RIGS[ue_env.LIGHT[%r]][7])
for V in %r:
    ue_env.set_visibility(V)
    for h in %r:
        ue_shots.shot('fog_%s_v%%s_h%%03d' %% (int(V) if V else 0, h), (%r, %r, h), (%r, %r - 1e-4, 0.0), 12.0, (256, 256), channel='lin', folder='verify_fog')
ue_env.set_fog(0.0)
""" % (light, light, VIS, HEIGHTS, light, SPOT[0], SPOT[1], SPOT[0], SPOT[1])
        res = ue_exec.run(code)
        if not res.get("success"):
            print(res.get("result"))
            return 1
        lum = {(V, h): cam.luminance(cam.load_lin(OUT / ("fog_%s_v%s_h%03d.exr" % (light, int(V) if V else 0, h))))
               for V in VIS for h in HEIGHTS}
        print("%s:" % light)
        for V in VIS[1:]:
            taus = []
            for h in HEIGHTS:                      # slope of the foggy frame against the clear one, pixel by pixel
                a, b = lum[(None, h)].ravel(), lum[(V, h)].ravel()
                taus.append(float(np.cov(a, b)[0, 1] / a.var(ddof=1)))
            beta = -sum(math.log(t) * h for t, h in zip(taus, HEIGHTS)) / sum(h * h for h in HEIGHTS)
            ks = [float((lum[(V, h)].mean() - t * lum[(None, h)].mean()) / (1.0 - t) / lum[(None, HEIGHTS[0])].mean())
                  for t, h in zip(taus, HEIGHTS)]
            v_meas = 3.912 / beta
            good = abs(v_meas / V - 1.0) < 0.10
            ok &= good
            print("  asked %5.0f m: transmission at 50/100/200 m %.3f %.3f %.3f (model %.3f %.3f %.3f); visibility %.0f m (%+.1f %%); K_s %.2f"
                  % ((V,) + tuple(taus) + tuple(math.exp(-3.912 / V * h) for h in HEIGHTS)
                     + (v_meas, 100 * (v_meas / V - 1.0), float(np.mean(ks)))))
    ue_exec.run("import ue_env\nue_env.set_fog(0.0); ue_env.set_lighting_rig('sun')")
    print("ACCEPT" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
