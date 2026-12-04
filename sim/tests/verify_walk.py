"""Does the walk cycle keep the feet on the ground? (Task J1.)

Walks one person 10 s in a straight line over the launch lawn at 1.4 m/s, posed as every campaign poses people,
and reads where the feet and the head are at each step. The stride of the cycle grows with the legs it is played
on, so try a tall and a short person (--person Bruce, --person Grace).

    planted foot    a foot whose ball is within 1.5 cm of its lowest height. While planted it should stay where it
                    is on the ground; how far it moves between landing and lifting is the slide.
    head            the face is a mesh of its own that follows the body; the two head joints should coincide.

Usage (editor open on L_Roosevelt):
    .venv/bin/python tests/verify_walk.py             prints ACCEPT when no planted foot slides more than 4 cm
    .venv/bin/python tests/verify_walk.py --clip      also writes ue/renders/verify_walk/walk.mp4 (10 s, side view)
"""
import argparse
import pathlib
import sys
import time

import numpy as np

SIM = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SIM / "campaigns"))
import common as K  # noqa: E402

OUT = K.RENDERS / "verify_walk"
LABEL = "Ped_WalkCheck"
START, HEADING = (-165.0, -40.0), 0.0          # along +x over the launch lawn
SPEED, SECONDS, FPS = 1.4, 10.0, 15
SLIDE_MAX, HEAD_MAX = 0.04, 0.01               # [m]

STEP = K.PRELUDE + """
a = ue_people.find(%(label)r)
out = None
if %(read)r:
    out = {}
    for c in a.get_components_by_class(unreal.SkeletalMeshComponent):
        if c.get_name() == 'Body':
            for s in ('ball_l', 'ball_r', 'head'):
                p = c.get_socket_location(s)
                out[s] = [p.x / 100.0, -p.y / 100.0, p.z / 100.0]
        if c.get_name() == 'Face':
            p = c.get_socket_location('head')
            out['face_head'] = [p.x / 100.0, -p.y / 100.0, p.z / 100.0]
    if %(shot)r:
        x = out['head'][0]
        ue_shots.shot(%(shot)r, (x, %(y)r - 5.0, 1.1), (x, %(y)r, 0.9), 40.0, (640, 480), channel='beauty', folder='verify_walk', warmup=1)
if %(move)r is not None:
    x, t = %(move)r
    ue_people.place(a, x, %(y)r, %(heading)r)
    ue_people.pose(a, t, %(speed)r)
print('META ' + json.dumps(out))
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--person", default="", help="preset name (default: the first one built)")
    ap.add_argument("--clip", action="store_true", help="also render a side view of every step and write walk.mp4")
    ap.add_argument("--pause", type=float, default=0.25, help="seconds between posing and reading, as in campaigns/looks.py")
    a = ap.parse_args()
    K.editor_reload()
    if not K.ue(K.PRELUDE + "print('META ' + json.dumps(ue_people.has_walk()))"):
        print("no walking animation: git pull (Content/Roosevelt/Handmade/A_Walk.uasset), then open the editor again")
        return 1
    person = a.person or K.built_presets()[0]
    K.ue(K.PRELUDE + "ue_people.spawn(%r, %r, %r, %r, %r)" % (person, LABEL, START[0], START[1], HEADING))
    if a.clip:
        OUT.mkdir(parents=True, exist_ok=True)
        K.focus(LABEL, 5.0)
    times = np.arange(int(SECONDS * FPS) + 1) / FPS
    arg = {"label": LABEL, "y": START[1], "heading": HEADING, "speed": SPEED}
    rows = []
    try:
        for k in range(len(times) + 1):
            move = (START[0] + SPEED * float(times[k]), float(times[k])) if k < len(times) else None
            r = K.ue(STEP % dict(arg, read=k > 0, move=move, shot=("f%03d" % (k - 1)) if a.clip and k > 0 else ""))
            if r:
                rows.append(r)
            time.sleep(a.pause)
    finally:
        K.ue(K.PRELUDE + "a = ue_people.find(%r)\nif a:\n    ue_people._actors.destroy_actor(a)" % LABEL)

    ball = {s: np.array([r[s] for r in rows]) for s in ("ball_l", "ball_r")}
    head = np.linalg.norm(np.array([r["head"] for r in rows]) - np.array([r["face_head"] for r in rows]), axis=1)
    slides, signed = [], []
    for s, p in ball.items():
        planted = p[:, 2] < p[:, 2].min() + 0.015
        k = 0
        while k < len(planted):
            if planted[k]:
                j = k
                while j + 1 < len(planted) and planted[j + 1]:
                    j += 1
                if 0 < k and j < len(planted) - 1 and j - k >= 3:          # whole stances only
                    slides.append(float(np.linalg.norm(p[j, :2] - p[k, :2])))
                    signed.append(float(p[j, 0] - p[k, 0]) / ((j - k) / FPS))
                k = j + 1
            else:
                k += 1
    lift = max(float(p[:, 2].max() - p[:, 2].min()) for p in ball.values())
    walked = float(np.array([r["head"] for r in rows])[-1, 0] - rows[0]["head"][0])
    print("%s walked %.1f m in %.0f s; %d steps read" % (person, walked, SECONDS, len(rows)))
    print("feet lift %.0f cm; %d whole stances; a planted foot slides %.1f cm on average, %.1f cm at most"
          % (100.0 * lift, len(slides), 100.0 * float(np.mean(slides or [9.9])), 100.0 * max(slides or [9.9])))
    print("planted feet drift forwards at %.3f m/s on average" % float(np.mean(signed or [0.0])))
    print("head of the face mesh against head of the body: %.1f cm at most" % (100.0 * float(head.max())))
    if a.clip:
        import cv2
        frames = sorted(OUT.glob("f*.png"))
        im0 = cv2.imread(str(frames[0]))
        vw = cv2.VideoWriter(str(OUT / "walk.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (im0.shape[1], im0.shape[0]))
        for f in frames:
            vw.write(cv2.imread(str(f)))
        vw.release()
        print("wrote %s (%d frames)" % (OUT / "walk.mp4", len(frames)))
    ok = lift > 0.05 and len(slides) >= 10 and max(slides) <= SLIDE_MAX and float(head.max()) <= HEAD_MAX
    print("ACCEPT" if ok else "FAIL (feet lift, at least 10 stances, no slide beyond %.0f cm, head within %.0f cm)"
          % (100.0 * SLIDE_MAX, 100.0 * HEAD_MAX))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
