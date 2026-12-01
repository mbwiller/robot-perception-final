"""Queensboro Bridge: a two-level cantilever truss on four masonry tower piers, with anchor piers and approaches.

The four tower positions are the OSM `bridge:support=pylon` outlines; their spacing reproduces the real spans
(360 m west channel, 190 m island, 300 m east channel). Everything else is parametric and sized from published
dimensions and photographs: trusses 18.3 m apart, lower deck about 40 m above the water, towers about 56 m of steel
above the piers, top chords sagging between towers like a suspension cable (the bridge has no suspended spans).

Station s runs along the bridge axis from Manhattan to Queens; lateral offset v is to the left of that direction."""
import math

import numpy as np
from shapely.geometry import Polygon

import meshkit as mk

ZB = 36.0            # bottom chord (model z; the river surface is at -3)
LOWER, UPPER = 1.2, 9.4      # deck surfaces above the bottom chord
HALF = 9.15          # truss planes at +-HALF from the centre line
H_TOWER = 56.0       # top chord above the bottom chord at a tower
H_END = 12.0         # at the anchor piers
H_MID = {"island": 24.0, "channel": 17.0}
ANCHOR_SPAN = (143.0, 140.0)         # Manhattan, Queens (m)
STEEL, STONE, ROAD = "bridge_steel", "bridge_stone", "bridge_road"


class Axis:
    def __init__(self, centres):
        c = np.asarray(centres, float)
        c = c[np.argsort(-c[:, 1])]                               # Manhattan first
        mean = c.mean(axis=0)
        _, _, vt = np.linalg.svd(c - mean)
        a = vt[0] if vt[0][1] < 0 else -vt[0]                     # towards Queens (-y)
        self.o, self.a, self.l = mean, a, np.array([-a[1], a[0]])
        self.towers = sorted(float((p - mean) @ a) for p in c)

    def p(self, s, v=0.0, z=0.0):
        xy = self.o + s * self.a + v * self.l
        return np.array([xy[0], xy[1], z])

    def rect(self, s0, s1, half_w):
        return Polygon([self.p(s0, -half_w)[:2], self.p(s1, -half_w)[:2], self.p(s1, half_w)[:2], self.p(s0, half_w)[:2]])


def _spans(ax):
    t = ax.towers
    return [("anchor_m", t[0] - ANCHOR_SPAN[0], t[0], 18), ("channel", t[0], t[1], 44), ("island", t[1], t[2], 24),
            ("channel", t[2], t[3], 36), ("anchor_q", t[3], t[3] + ANCHOR_SPAN[1], 18)]


def _height(kind, s0, s1, s):
    """Top chord height above the bottom chord at station s of a span."""
    if kind == "anchor_m":
        u = (s - s0) / (s1 - s0)
        return H_END + (H_TOWER - H_END) * u ** 1.5
    if kind == "anchor_q":
        u = (s1 - s) / (s1 - s0)
        return H_END + (H_TOWER - H_END) * u ** 1.5
    u = abs(s - 0.5 * (s0 + s1)) / (0.5 * (s1 - s0))
    return H_MID[kind] + (H_TOWER - H_MID[kind]) * u ** 1.6


def _pier(mesh, ax, s, half_w=17.0, thick=10.0, top=ZB, arch=True):
    """Masonry pier: battered shaft with a cornice, pierced by a tall arch, extruded along the bridge axis."""
    base = -8.0
    out = [(-half_w, base), (half_w, base), (half_w - 1.6, top - 3.2), (half_w - 0.8, top - 3.2), (half_w - 0.8, top),
           (-half_w + 0.8, top), (-half_w + 0.8, top - 3.2), (-half_w + 1.6, top - 3.2)]
    holes = []
    if arch:
        r, spring = 5.5, top - 15.0
        ang = np.linspace(0.0, math.pi, 13)
        holes = [[(r, 1.5)] + [(r * math.cos(a), spring + r * math.sin(a)) for a in ang] + [(-r, 1.5)]]
    mk.add_prism(mesh, Polygon(out, holes), ax.p(s)[:2], ax.l, -thick / 2.0, thick / 2.0)


def build(S, pylons):
    """S.mesh(name, material, cls) returns a Mesh. pylons: shapely polygons of the four tower piers.
    Returns metadata for scene.json, including the solids the Python world should treat as opaque."""
    ax = Axis([p.centroid.coords[0] for p in pylons])
    steel = S.mesh("bridge_truss", STEEL, "structure")
    stone = S.mesh("bridge_piers", STONE, "structure")
    road = S.mesh("bridge_road", ROAD, "structure")
    spans = _spans(ax)
    s_start, s_end = spans[0][1], spans[-1][2]

    # ---- panel points -----------------------------------------------------------------------------------------
    pts = []                                       # (s, top height above ZB, is_tower)
    for kind, s0, s1, n in spans:
        for i in range(n):
            s = s0 + (s1 - s0) * i / n
            pts.append((s, _height(kind, s0, s1, s), any(abs(s - t) < 1e-6 for t in ax.towers)))
    pts.append((s_end, H_END, False))
    tower_idx = [i for i, p in enumerate(pts) if p[2]]

    def diag_up_at_left(i):
        """Warren pattern: in panel i (points i, i+1) the diagonal's upper end is at the point nearer a tower,
        alternating with distance from that tower."""
        k = min(tower_idx, key=lambda t: min(abs(i - t), abs(i + 1 - t)))
        if i >= k:
            return (i - k) % 2 == 0
        return (k - 1 - i) % 2 == 1

    for sign in (1.0, -1.0):
        v = sign * HALF
        side = np.array([ax.l[0], ax.l[1], 0.0])
        for i, (s, h, tw) in enumerate(pts):
            if tw:                                               # tower post, taller and heavier, with a finial
                mk.add_beam(steel, ax.p(s, v, ZB), ax.p(s, v, ZB + h + 3.0), 2.6, 2.6, side=side)
                mk.add_beam(steel, ax.p(s, v, ZB + h + 3.0), ax.p(s, v, ZB + h + 5.0), 3.4, 3.4, side=side)
                mk.add_cylinder(steel, *ax.p(s, v)[:2], 1.2, ZB + h + 5.0, ZB + h + 14.0, n=8, r1=0.05, cap=False)
            else:
                mk.add_beam(steel, ax.p(s, v, ZB), ax.p(s, v, ZB + h), 0.7, 0.7, side=side)
            if i + 1 == len(pts):
                continue
            s2, h2, _ = pts[i + 1]
            mk.add_beam(steel, ax.p(s, v, ZB), ax.p(s2, v, ZB), 1.2, 1.6, side=side)                    # bottom chord
            mk.add_beam(steel, ax.p(s, v, ZB + h), ax.p(s2, v, ZB + h2), 1.1, 1.1, side=side)            # top chord
            mk.add_beam(steel, ax.p(s, v, ZB + UPPER - 0.6), ax.p(s2, v, ZB + UPPER - 0.6), 0.7, 1.4, side=side)
            if diag_up_at_left(i):
                mk.add_beam(steel, ax.p(s, v, ZB + h), ax.p(s2, v, ZB), 0.6, 0.6, side=side)
            else:
                mk.add_beam(steel, ax.p(s, v, ZB), ax.p(s2, v, ZB + h2), 0.6, 0.6, side=side)
            if min(h, h2) > 30.0:                                # tall panels near the towers: a sub-strut
                zm, zm2 = ZB + 0.5 * (UPPER + h), ZB + 0.5 * (UPPER + h2)
                mk.add_beam(steel, ax.p(s, v, zm), ax.p(s2, v, zm2), 0.5, 0.5, side=side)

    # ---- across the bridge: top struts, top laterals, sway frames, tower portals -------------------------------
    for i, (s, h, tw) in enumerate(pts):
        a, b = ax.p(s, -HALF, ZB + h), ax.p(s, HALF, ZB + h)
        mk.add_beam(steel, a, b, 0.8, 0.8)
        clear = ZB + UPPER + 6.5
        if h > UPPER + 9.0:
            mk.add_beam(steel, ax.p(s, -HALF, clear), ax.p(s, HALF, clear), 0.6, 0.6)
            tiers = max(1, int(round((ZB + h - clear) / 14.0)))
            for k in range(tiers):
                z0 = clear + (ZB + h - clear) * k / tiers
                z1 = clear + (ZB + h - clear) * (k + 1) / tiers
                mk.add_beam(steel, ax.p(s, -HALF, z0), ax.p(s, HALF, z1), 0.45, 0.45)
                mk.add_beam(steel, ax.p(s, HALF, z0), ax.p(s, -HALF, z1), 0.45, 0.45)
                if k:
                    mk.add_beam(steel, ax.p(s, -HALF, z0), ax.p(s, HALF, z0), 0.5, 0.5)
        if tw:
            mk.add_beam(steel, ax.p(s, -HALF, ZB + h + 4.0), ax.p(s, HALF, ZB + h + 4.0), 1.2, 2.0)
        if i + 1 < len(pts):
            s2, h2, _ = pts[i + 1]
            lo, hi = (-HALF, HALF) if i % 2 == 0 else (HALF, -HALF)
            mk.add_beam(steel, ax.p(s, lo, ZB + h), ax.p(s2, hi, ZB + h2), 0.4, 0.4)

    # ---- decks ------------------------------------------------------------------------------------------------
    decks = []
    for half_w, z_top, thick in ((13.5, ZB + LOWER, 1.2), (8.4, ZB + UPPER, 0.8)):
        r = ax.rect(s_start, s_end, half_w)
        mk.add_walls(steel, r, z_top - thick, z_top)
        mk.add_flat(steel, r, z_top - thick, up=False)
        mk.add_flat(road, r, z_top, up=True)
        decks.append((r, z_top))

    # ---- piers ------------------------------------------------------------------------------------------------
    solids = []
    for s in ax.towers:
        _pier(stone, ax, s)
        solids.append((ax.rect(s - 5.0, s + 5.0, 17.0), ZB))
    for s, sgn in ((s_start, -1.0), (s_end, 1.0)):               # anchor piers with their stone turrets
        _pier(stone, ax, s + sgn * 5.0, half_w=15.0, thick=16.0, top=ZB, arch=False)
        solids.append((ax.rect(s + sgn * 5.0 - 8.0, s + sgn * 5.0 + 8.0, 15.0), ZB))
        for v in (-14.5, 14.5):
            c = ax.p(s + sgn * 5.0, v)
            box = Polygon([ax.p(s + sgn * 5.0 + du, v + dv)[:2] for du, dv in ((-4, -4), (4, -4), (4, 4), (-4, 4))])
            mk.add_walls(stone, box, ZB - 2.0, ZB + 17.0)
            mk.add_cylinder(stone, c[0], c[1], 5.4, ZB + 17.0, ZB + 18.2, n=12)
            mk.add_cylinder(stone, c[0], c[1], 4.6, ZB + 18.2, ZB + 23.5, n=12, r1=1.2)

    # ---- approaches: decks descending to street level on piers -------------------------------------------------
    def approach(s_from, s_to, z_to, step, mesh_piers, arch):
        n = max(2, int(round(abs(s_to - s_from) / step)))
        for half_w, z_from, z_end, thick in ((13.5, ZB + LOWER, z_to, 1.4), (8.4, ZB + UPPER, z_to + 5.0, 0.9)):
            for i in range(n):
                sa = s_from + (s_to - s_from) * i / n
                sb = s_from + (s_to - s_from) * (i + 1) / n
                za = z_from + (z_end - z_from) * i / n
                zb = z_from + (z_end - z_from) * (i + 1) / n
                mk.add_beam(steel, ax.p(sa, 0.0, za - thick / 2.0), ax.p(sb, 0.0, zb - thick / 2.0), 2.0 * half_w, thick,
                            side=np.array([ax.l[0], ax.l[1], 0.0]))
                top = Polygon([ax.p(sa, -half_w)[:2], ax.p(sb, -half_w)[:2], ax.p(sb, half_w)[:2], ax.p(sa, half_w)[:2]])
                pl = mk.plane3(ax.p(sa, -half_w)[:2], za + 0.02, ax.p(sb, -half_w)[:2], zb + 0.02, ax.p(sa, half_w)[:2], za + 0.02)
                mk.add_flat(road, top, pl, up=True)
                if half_w > 10.0:
                    decks.append((top, max(za, zb) + 8.2))
        for i in range(1, n):
            s = s_from + (s_to - s_from) * i / n
            zt = ZB + LOWER + (z_to - ZB - LOWER) * i / n - 1.4
            if zt < 4.0:
                continue
            if arch:
                _pier(mesh_piers, ax, s, half_w=13.0, thick=4.0, top=zt, arch=zt > 22.0)
            else:
                for v in (-9.0, 9.0):
                    mk.add_beam(mesh_piers, ax.p(s, v, -1.0), ax.p(s, v, zt), 1.4, 1.4, side=np.array([ax.l[0], ax.l[1], 0.0]))
                mk.add_beam(mesh_piers, ax.p(s, -11.0, zt - 0.8), ax.p(s, 11.0, zt - 0.8), 1.4, 1.6)

    approach(s_start - 13.0, s_start - 250.0, 4.0, 24.0, stone, True)        # Manhattan: masonry arcade
    approach(s_end + 13.0, s_end + 790.0, 7.0, 26.0, steel, False)           # Queens: steel viaduct

    for r, z in decks:
        solids.append((r, z))
    return {"name": "Queensboro Bridge", "towers_xy": [[round(float(v), 2) for v in ax.p(s)[:2]] for s in ax.towers],
            "axis": [round(float(v), 5) for v in ax.a], "z_bottom_chord": ZB, "z_lower_deck": ZB + LOWER,
            "z_upper_deck": ZB + UPPER, "z_tower_top": ZB + H_TOWER + 14.0,
            "solids": [{"footprint": [[round(x, 2), round(y, 2)] for x, y in g.exterior.coords], "h": round(float(h), 2)}
                       for g, h in solids]}
