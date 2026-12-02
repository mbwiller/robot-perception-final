"""exchange/crowd_io.py -- the crowd file: who walks where. Read by the Python model and by Unreal.

Pure standard-library Python, so it imports unchanged inside Unreal's editor Python (no numpy).

A crowd file is JSON (written by world/crowd.py):

    {"version": 1, "seed": 7, "duration_s": 960.0,
     "target": 4,                 index into "people" of the missing person, or null when they are absent
     "reference": "Etta",         whose photo the drone carries; when absent, somebody who is not in the crowd
     "people": [{"id": 0, "preset": "Ada", "speed": 1.37, "route": [[x, y], ...]}, ...]}

Positions are model-frame metres (x along the island, y towards Manhattan). A person walks their route at constant
speed from its first point at t = 0. `state(person, t)` is the single definition of where they are.
"""
import bisect
import json
import math


def load(path):
    with open(path, encoding="utf-8") as f:
        crowd = json.load(f)
    for p in crowd["people"]:
        prepare(p)
    return crowd


def prepare(person):
    """Cache the arc length of each route point."""
    r = person["route"]
    s = [0.0]
    for i in range(1, len(r)):
        s.append(s[-1] + math.hypot(r[i][0] - r[i - 1][0], r[i][1] - r[i - 1][1]))
    person["_s"] = s
    return person


def state(person, t):
    """(x, y, heading_rad, distance_walked) at time t. Heading is the direction of travel, from +x towards +y.
    Past the end of the route the person stands at its last point."""
    if "_s" not in person:
        prepare(person)
    r, s = person["route"], person["_s"]
    d = min(max(person["speed"] * t, 0.0), s[-1] - 1e-9)
    i = min(max(bisect.bisect_right(s, d) - 1, 0), len(r) - 2)
    seg = s[i + 1] - s[i]
    f = (d - s[i]) / seg if seg > 0.0 else 0.0
    dx, dy = r[i + 1][0] - r[i][0], r[i + 1][1] - r[i][1]
    return (r[i][0] + f * dx, r[i][1] + f * dy, math.atan2(dy, dx), d)
