"""Beauty / sensor captures from model-frame camera poses. Import inside the editor.

    ue_shots.shot("name", cam_m=(x, y, z), look_at_m=(x, y, z), hfov_deg=60, size=(1600, 900))

Poses are converted through exchange/frames_contract.py. Files go to sim/ue/renders/<folder>/<name>.png."""
import os
import sys

import unreal

PROJECT = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())
SIM = os.path.normpath(os.path.join(PROJECT, "..", ".."))
if os.path.join(SIM, "exchange") not in sys.path:
    sys.path.insert(0, os.path.join(SIM, "exchange"))
import math  # noqa: E402

import frames_contract as fc  # noqa: E402
import ue_capture  # noqa: E402

RENDERS = os.path.join(SIM, "ue", "renders")


def look_rotation(cam_m, look_at_m):
    """UE rotator that points a camera at cam_m towards look_at_m (model metres). Works above the horizon too."""
    dx, dy, dz = (look_at_m[i] - cam_m[i] for i in range(3))
    psi = math.degrees(math.atan2(dx, -dy)) % 360.0
    delta = math.degrees(math.atan2(-dz, math.hypot(dx, dy)))
    pitch, yaw, roll = fc.model_to_ue_rot(psi, 90.0 + delta)
    return unreal.Rotator(*fc.ue_rotator_args(pitch, yaw, roll)), psi, 90.0 + delta


def shot(name, cam_m, look_at_m, hfov_deg=60.0, size=(1600, 900), channel="beauty", folder="blockout", ev100=None, warmup=6):
    rot, psi, phi = look_rotation(cam_m, look_at_m)
    loc = unreal.Vector(*fc.model_to_ue_pos(*cam_m))
    path = ue_capture.capture(channel, loc, rot, hfov_deg, size[0], size[1], os.path.join(RENDERS, folder, name),
                              ev100=ev100, warmup=warmup if channel == "beauty" else 0)
    print("%s  cam %s  psi %.1f phi %.1f  -> %s" % (name, tuple(round(v, 1) for v in cam_m), psi, phi, path))
    return path
