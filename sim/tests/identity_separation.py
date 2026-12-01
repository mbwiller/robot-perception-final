"""First experiment of the proposal: does a pretrained face CNN separate MetaHuman identities at drone geometry?

Every built MetaHuman stands in a row on the campus paving. For each one Unreal renders
    a reference    frontal, eye level, 3 m (the "missing person photo")
    probes         zoom camera at 10 m altitude, 20 m horizontal range, at yaw 0 / 30 / 60 deg off the face normal
Probes are then degraded to a set of eye-to-eye pixel counts n_e (area downsampling, then upsampling back), which
stands in for range and zoom. Each probe is scored against every reference with ArcFace cosine similarity.

Reports, per (yaw, n_e): detection rate, genuine and impostor score statistics, the separation
d' = (mean_g - mean_i) / sqrt((var_g + var_i) / 2), and rank-1 identification rate.

Usage (editor open on L_Roosevelt, people built with ue_people.build):  .venv/bin/python tests/identity_separation.py
"""
import json
import math
import pathlib
import sys
import time

import cv2
import numpy as np

SIM = pathlib.Path(__file__).resolve().parent.parent
for d in ("sensor", "ue/scripts"):
    sys.path.insert(0, str(SIM / d))
import ue_exec  # noqa: E402
from face_id import FaceID, eye_distance_px  # noqa: E402

OUT = SIM / "ue" / "renders" / "identity"
YAWS = (0, 30, 60)
N_E = (64, 32, 24, 16, 12, 8, 6)
ALT, RANGE = 10.0, 20.0
ROW_X0, ROW_Y, SPACING = -160.0, -40.0, 2.5      # on the open lawn south of the campus


def _run(code):
    res = ue_exec.run(code)
    if not res.get("success"):
        raise RuntimeError(res.get("result"))
    for line in res["output"]:
        if line["output"].startswith("META "):
            return json.loads(line["output"][5:])
    return None


def render(settle_s=5.0):
    """Spawn the row, then for each person: aim the editor viewport at the face, let the editor run so skin
    textures and hair arrive (see ue_people.focus), and capture the reference and the probes."""
    names = _run("""
import importlib, json, unreal, ue_people
importlib.reload(ue_people)
names = [n for n in ue_people.presets() if ue_people.is_built(n)]
sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
for a in [a for a in sub.get_all_level_actors() if a.get_actor_label().startswith('Ped_')]:
    sub.destroy_actor(a)
for i, n in enumerate(names):
    ue_people.spawn(n, 'Ped_' + ue_people.safe(n), %(x0)r + %(dx)r * i, %(y)r, heading_deg=-90.0, stencil=100 + i)
print('META ' + json.dumps([ue_people.safe(n) for n in names]))
""" % {"x0": ROW_X0, "dx": SPACING, "y": ROW_Y})
    time.sleep(settle_s)
    meta = []
    for s in names:
        _run("import ue_people\nue_people.focus('Ped_%s')" % s)
        time.sleep(settle_s)
        h = _run("""
import importlib, json, math, ue_people, ue_capture, ue_shots
s = %(s)r
h = ue_people.head_position_m(ue_people.find('Ped_' + s))
ue_capture._flush(ue_capture.capture_actor().capture_component2d)
ue_shots.shot(s + '_ref', (h[0], h[1] - 3.0, h[2]), h, 12.0, (800, 800), channel='rgb', folder='identity')
for yaw in %(yaws)r:
    b = math.radians(yaw)
    cam = (h[0] + %(rng)r * math.sin(b), h[1] - %(rng)r * math.cos(b), %(alt)r)
    ue_shots.shot('%%s_yaw%%02d' %% (s, yaw), cam, h, 1.2, (800, 800), channel='rgb', folder='identity')
print('META ' + json.dumps(h))
""" % {"s": s, "yaws": YAWS, "rng": RANGE, "alt": ALT})
        meta.append({"name": s, "head_m": h})
    return meta


def degrade(img, eye_px, target):
    """Reduce the image so the eyes are `target` pixels apart, then scale back up (what a coarser sensor delivers)."""
    f = eye_px / float(target)
    if f <= 1.0:
        return img
    h, w = img.shape[:2]
    small = cv2.resize(img, (max(8, int(round(w / f))), max(8, int(round(h / f)))), interpolation=cv2.INTER_AREA)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)


def main():
    meta = render() if "--no-render" not in sys.argv else json.loads((OUT / "meta.json").read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "meta.json").write_text(json.dumps(meta))
    names = [m["name"] for m in meta]
    fid = FaceID()
    refs = {}
    for n in names:
        emb, face = fid.best_face(cv2.imread(str(OUT / (n + "_ref.png"))))
        if emb is None:
            print("no face found in the reference of %s; dropped" % n)
            continue
        refs[n] = emb
    ids = list(refs)
    R = np.stack([refs[n] for n in ids])
    ref_sim = R @ R.T
    off = ref_sim[~np.eye(len(ids), dtype=bool)]
    print("%d identities: %s" % (len(ids), ", ".join(ids)))
    print("reference-to-reference similarity between different people: mean %.3f, max %.3f" % (off.mean(), off.max()))

    rows = []
    print("\n yaw  n_e  detected   genuine mean (sd)   impostor mean (sd)     d'   rank-1")
    for yaw in YAWS:
        probes = {}
        for n in ids:
            img = cv2.imread(str(OUT / ("%s_yaw%02d.png" % (n, yaw))))
            _, face = fid.best_face(img)
            probes[n] = (img, eye_distance_px(face) if face else None)
        for ne in N_E:
            gen, imp, hit, det = [], [], 0, 0
            for k, n in enumerate(ids):
                img, eye = probes[n]
                if eye is None:
                    continue
                emb, face = fid.best_face(degrade(img, eye, ne))
                if emb is None:
                    continue
                det += 1
                s = R @ emb
                gen.append(float(s[k]))
                imp.extend(np.delete(s, k).tolist())
                hit += int(np.argmax(s) == k)
            if det >= 2:
                g, i = np.array(gen), np.array(imp)
                dp = (g.mean() - i.mean()) / math.sqrt(0.5 * (g.var() + i.var()) + 1e-12)
                print(" %3d  %3d   %2d/%2d       %.3f (%.3f)       %.3f (%.3f)     %5.2f   %2d/%2d"
                      % (yaw, ne, det, len(ids), g.mean(), g.std(), i.mean(), i.std(), dp, hit, det))
                rows.append({"yaw_deg": yaw, "n_e": ne, "detected": det, "n": len(ids), "genuine_mean": g.mean(),
                             "genuine_sd": g.std(), "impostor_mean": i.mean(), "impostor_sd": i.std(), "dprime": dp,
                             "rank1": hit})
            else:
                print(" %3d  %3d   %2d/%2d       (too few detections)" % (yaw, ne, det, len(ids)))
                rows.append({"yaw_deg": yaw, "n_e": ne, "detected": det, "n": len(ids)})
        eyes = [e for _, e in probes.values() if e]
        if eyes:
            print("      (rendered eye distance at yaw %d: %.0f..%.0f px)" % (yaw, min(eyes), max(eyes)))
    (OUT / "identity_separation.json").write_text(json.dumps({"identities": ids, "altitude_m": ALT, "range_m": RANGE,
                                                               "rows": rows}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
