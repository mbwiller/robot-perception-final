"""The drone's two cameras, editor side (task M-S2). Import inside the editor; driven by campaigns/looks.py and
campaigns/closed_loop.py.

    ue_looks.setup(crowd_file)                      spawn the crowd's people (person i of the file gets stencil 100 + i)
    ue_looks.move(t)                                everybody to where they are at time t   <- an editor call of its own
    ue_looks.wide(name, cam, yaw, tilt, folder, t)  one wide frame: picture, mask, and mask with the island hidden
    ue_looks.zoom(name, cam, aim, folder, t)        one look: the zoom view aimed at `aim`, and the crop round a head

Moving people and taking the picture must be two editor calls: parts of a MetaHuman only follow the actor at the
editor's next tick. Both cameras take `then`: a time to move everybody to once the picture is taken, so that a
sequence of frames needs one editor call each. Lighting and fog are set by the caller before the first frame.
"""
import math
import os
import sys

import unreal

import ue_capture
import ue_people
import ue_shots

_EX = os.path.join(ue_shots.SIM, "exchange")
if _EX not in sys.path:
    sys.path.insert(0, _EX)
import crowd_io  # noqa: E402

WIDE = (2028, 1520, 70.49)                   # wide camera as processed: px, px, horizontal field of view [deg]
IOTA = 1.435e-6 / 119.94e-3                  # zoom camera pixel angle at full zoom [rad]
ZOOM_VIEW = (5184 * IOTA, 3888 * IOTA)       # the whole zoom frame [rad]: 3.55 x 2.66 deg
ZOOM_CROP = 1024                             # largest crop rendered [px]
HEAD_WINDOW = 0.6                            # side of the square the crop keeps round a head [m], as in campaign A
_s = {"people": [], "labels": [], "actors": []}


def setup(crowd_file):
    """Spawn the people of a crowd file, and the person on the reference photo if they are not in the crowd (parked
    out of sight). Returns labels, presets and file ids, in stencil order."""
    c = crowd_io.load(crowd_file)
    people = [p for p in c["people"] if ue_people.is_built(p["preset"])]
    names = [p["preset"] for p in people]
    ref = c.get("reference")
    ref_built = bool(ref) and ue_people.is_built(ref)
    labels = ue_people.spawn_set(names + ([ref] if ref_built and ref not in names else []))
    _s["people"], _s["labels"] = people, labels[:len(people)]
    _s["actors"] = [ue_people.find(lab) for lab in _s["labels"]]
    return {"labels": labels, "presets": names, "ids": [p["id"] for p in people],
            "missing": [p["preset"] for p in c["people"] if not ue_people.is_built(p["preset"])],
            "reference": ref, "reference_label": ue_people.label(ref) if ref_built else None}


def move(t):
    """Everybody to their place and pose at time t."""
    for a, p in zip(_s["actors"], _s["people"]):
        x, y, hd, _ = crowd_io.state(p, t)
        ue_people.place(a, x, y, math.degrees(hd))
        ue_people.pose(a, t, p["speed"])
    return len(_s["actors"])


def _people_now(t):
    """What the result carries for each person: where the file puts them, and where their head really is."""
    out = []
    for i, (a, p) in enumerate(zip(_s["actors"], _s["people"])):
        x, y, hd, _ = crowd_io.state(p, t)
        out.append({"id": p["id"], "stencil": ue_people.STENCIL0 + i, "xy": [x, y], "heading": hd,
                    "head": list(ue_people.head_position_m(a))})
    return out


def _island():
    return [a for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
            if a.get_actor_label().startswith("RI_")]


def wide(name, cam, yaw, tilt_deg, folder, t, free=True, then=None):
    """One wide frame from cam, panned to yaw [rad] and tilted tilt_deg below the horizon. Files <name>.exr (linear
    light), <name>_mask.exr (stencils) and, with free, <name>_free.exr (stencils with the island hidden: everybody's
    whole outline)."""
    tl = math.radians(tilt_deg)
    look = (cam[0] + 100.0 * math.cos(yaw) * math.cos(tl), cam[1] + 100.0 * math.sin(yaw) * math.cos(tl),
            cam[2] - 100.0 * math.sin(tl))
    size = (WIDE[0], WIDE[1])
    ue_shots.shot(name, cam, look, WIDE[2], size, channel="lin", folder=folder)
    ue_shots.shot(name + "_mask", cam, look, WIDE[2], size, channel="mask", folder=folder)
    if free:
        rot, _, _ = ue_shots.look_rotation(cam, look)
        ue_capture.capture("mask", unreal.Vector(*ue_shots.fc.model_to_ue_pos(*cam)), rot, WIDE[2], size[0], size[1],
                           os.path.join(ue_shots.RENDERS, folder, name + "_free"), hidden=_island())
    out = {"look_at": look, "people": _people_now(t)}
    if then is not None:
        move(then)
    return out


def zoom(name, cam, aim, folder, t, then=None):
    """One look. The zoom camera is aimed at the point `aim`. If a head lies inside its view, the crop round the head
    nearest the aim is rendered (<name>.exr, <name>_mask.exr): a window of HEAD_WINDOW at the camera's own pixel
    angle, or at 1024 px across when that would be more (nearer than 49 m), exactly as campaign A renders a face.
    Stands for the two steps of MODEL_SPEC.md section 5.1: a small frame of the whole view to find the head, then
    the crop."""
    people = _people_now(t)
    ax = [aim[k] - cam[k] for k in range(3)]
    yaw0, el0 = math.atan2(ax[1], ax[0]), math.atan2(ax[2], math.hypot(ax[0], ax[1]))
    best = None
    for q in people:
        d = [q["head"][k] - cam[k] for k in range(3)]
        dyaw = (math.atan2(d[1], d[0]) - yaw0 + math.pi) % (2.0 * math.pi) - math.pi
        off = (dyaw * math.cos(el0), math.atan2(d[2], math.hypot(d[0], d[1])) - el0)
        if abs(off[0]) <= ZOOM_VIEW[0] / 2.0 and abs(off[1]) <= ZOOM_VIEW[1] / 2.0:
            a = math.hypot(*off)
            if best is None or a < best[0]:
                best = (a, q)
    out = {"head_in_view": best is not None}
    if best is not None:
        q = best[1]
        r = math.sqrt(sum((q["head"][k] - cam[k]) ** 2 for k in range(3)))
        px = int(min(ZOOM_CROP, round(HEAD_WINDOW / (r * IOTA))))
        fov = math.degrees(HEAD_WINDOW / r)
        ue_shots.shot(name, cam, q["head"], fov, (px, px), channel="lin", folder=folder)
        ue_shots.shot(name + "_mask", cam, q["head"], fov, (px, px), channel="mask", folder=folder)
        out.update(id=q["id"], stencil=q["stencil"], head=q["head"], heading=q["heading"], xy=q["xy"], range_m=r,
                   px=px, pixel_rad=HEAD_WINDOW / r / px, off_aim_rad=best[0])
    if then is not None:
        move(then)
    return out
