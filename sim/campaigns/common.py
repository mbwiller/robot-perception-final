"""Shared by the measurement campaigns: paths, the link to the editor, and the numbers both sides must agree on."""
import json
import math
import pathlib
import sys
import time

SIM = pathlib.Path(__file__).resolve().parent.parent
for _d in ("world", "exchange", "sensor", "ue/scripts"):
    if str(SIM / _d) not in sys.path:
        sys.path.insert(0, str(SIM / _d))
import ue_exec  # noqa: E402

RENDERS = SIM / "ue" / "renders"
DATA = SIM / "data"

B_E = 0.063                       # distance between the eyes [m]
IOTA_ZOOM = 1.435e-6 / 119.94e-3  # zoom camera pixel angle at full zoom [rad]: 12.0 urad
HEAD_WINDOW = 0.6                 # side of the square the zoom crop keeps round a head [m]
ZOOM_CROP = 1024                  # largest crop the look renderer makes [px]
WIDE = (2028, 1520, 70.49)        # wide camera as processed: width, height [px], horizontal field of view [deg]
IOTA_WIDE = 697e-6
PERSON = (1.7, 0.3)               # height and depth of the person box [m]
WIND = (0.0, 5.0, 10.0)           # mean wind levels [m/s]
VISIBILITY = (10000.0, 1000.0, 300.0)
SHAKE = 0.011                     # line-of-sight shake rate in calm air [rad/s]; x (1 + wind / 5)
K_S = 6.7


def shake_rate(wind):
    return SHAKE * (1.0 + wind / 5.0)


def c_rel(r, V):
    """Contrast left after range r in visibility V (Koschmieder with sky-to-ground ratio K_S)."""
    if V is None:
        return 1.0
    return 1.0 / (1.0 + K_S * (math.exp(3.912 / V * r) - 1.0))


def box_height_px(slant, elev_rad):
    """Height of a person's box in the wide frame (MODEL_SPEC.md section 4.1)."""
    return (PERSON[0] * math.cos(elev_rad) + PERSON[1] * math.sin(elev_rad)) / (IOTA_WIDE * slant)


def ue(code, retries=0):
    """Run code in the editor. Returns the object of the last line the code printed as 'META <json>', or None."""
    res = ue_exec.run(code)
    if not res.get("success"):
        raise RuntimeError("editor: %s" % res.get("result"))
    meta = None
    for line in res.get("output", []):
        if line["output"].startswith("META "):
            meta = json.loads(line["output"][5:])
    return meta


PRELUDE = """
import importlib, json, math, unreal, ue_env, ue_people, ue_capture, ue_shots
"""


_light = {"now": None}


def set_light(light):
    """Switch the lighting rig ("midday" or "dusk") in an editor call of its own. The sky light, which is most of
    the light on anything in shade, only takes up a new rig when the editor next ticks: a frame captured in the same
    call as the change is lit by the old sky (dusk frames with a midday sky, or midday shade gone black)."""
    if _light["now"] != light:
        ue("import ue_env\nue_env.set_fog(0.0); ue_env.set_lighting_rig(ue_env.LIGHT[%r])" % light)
        time.sleep(0.5)
        _light["now"] = light


def editor_reload():
    ue(PRELUDE + "for m in (ue_env, ue_capture, ue_shots, ue_people):\n    importlib.reload(m)")
    _light["now"] = None
    set_light("midday")


def spawn(names):
    """Spawn these presets (those that are built), parked out of sight. Returns [(preset, label)], in stencil order."""
    out = ue(PRELUDE + "labs = ue_people.spawn_set(%r)\nprint('META ' + json.dumps(labs))" % (list(names),))
    by_label = {"Ped_" + "".join(c for c in n if c.isalnum()): n for n in names}
    return [(by_label[lab], lab) for lab in out]


def built_presets():
    return ue(PRELUDE + "print('META ' + json.dumps([n for n in ue_people.presets() if ue_people.is_built(n)]))")


def focus(label, wait=5.0):
    """Aim the editor viewport at a person and wait: skin textures and hair only arrive for a view that sees them."""
    ue("import ue_people\nue_people.focus(%r)" % label)
    time.sleep(wait)


def progress(i, n, t0, what):
    el = time.time() - t0
    eta = el / max(i, 1) * (n - i)
    print("[%3d/%d] %s   %.0f s elapsed, about %.0f min left" % (i, n, what, el, eta / 60.0), flush=True)
