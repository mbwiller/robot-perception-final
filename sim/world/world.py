"""Roosevelt Island world model from cached OpenStreetMap data.

Everything is in a local metric frame: origin at the Cornell Tech campus, x along the
island's long axis (towards the north tip), y across it (towards Manhattan), z up.
Provides the island outline, building footprints with roof heights, a 1 m building
height raster for line-of-sight tests, and the walkway graph that pedestrians follow.

For the search (MODEL_SPEC.md section 2) it also holds the tree crowns as view-blocking volumes, the free
space of the three flight altitudes, and the search area itself:

    w = World.search()                      # the window from the Queensboro Bridge to the south tip
    w.los(cam_xy, cam_z, tgt_xy, tgt_z)     # buildings and tree crowns block the view
    w.visible_fraction(cam_xy, cam_z, xy)   # share of a standing person that is in view
    w.free_at(xy, z), w.segment_free(a, b)  # flight clearance for points and straight legs
"""
from __future__ import annotations

import json
import math
import pathlib

import numpy as np
from matplotlib.path import Path as MplPath
from PIL import Image, ImageDraw

DATA = pathlib.Path(__file__).resolve().parent.parent / "geo" / "data" / "roosevelt_island_osm_v2.json"
SCENE = pathlib.Path(__file__).resolve().parent.parent / "geo" / "out" / "scene.json"

LAT0, LON0 = 40.7557, -73.9560          # Cornell Tech campus
SOUTH_TIP = (40.7497, -73.9615)
NORTH_TIP = (40.7730, -73.9402)
ISLAND_COAST_WAYS = (16762562, 919309549, 200955549, 630828561, 1213322022, 630828560)
M_PER_DEG_LAT = 110_574.0
M_PER_DEG_LON = 111_320.0 * math.cos(math.radians(LAT0))

# Roof heights (m) for campus buildings whose OSM footprint has no height tag (approximate).
HEIGHT_FALLBACK = {
    "Bloomberg Center": 21.0,
    "Tata Innovation Center": 30.0,
    "Verizon Executive Education Center": 15.0,
    "Graduate New York": 60.0,
    "Graduate Roosevelt Island": 60.0,
    "Smallpox Hospital": 12.0,
}
DEFAULT_HEIGHT = 12.0
WALK_TAGS = {"footway", "pedestrian", "path", "cycleway"}

# ---- the search (MODEL_SPEC.md section 2) ---------------------------------------------------------------------
SEARCH_X_MAX = 150.0                               # search area: the island south of this line
FLIGHT_X = (-870.0, 140.0)                         # where the drone may fly: the search area and 60 m of river round it,
FLIGHT_Y = (-200.0, 140.0)                         # stopping 10 m short of the bridge
SEARCH_WINDOW = ((-870.0, 170.0), (-200.0, 140.0))  # raster window that holds both
ALTITUDES = (20.0, 30.0, 40.0)                     # flight levels above ground [m]
LAUNCH = (-150.0, -40.0)                           # open lawn south of the campus
CLEARANCE = 3.0                                    # above any roof or tree top, and sideways from them [m]
PERSON_HEIGHTS = (0.25, 0.90, 1.55)                # shin, hip and face of a 1.7 m person: the points line of sight tests
# A crown is drawn in Unreal as a lumpy core at 0.72-0.86 of the crown radius wrapped in leaf cards out to the full
# radius (geo/meshkit.add_tree). For line of sight it is a solid ellipsoid at this share of the radius; the value is
# set by tests/verify_los.py against rendered depth.
CROWN_SOLID = 0.90
TRUNK_REACH = 1.5             # a cell knows the nearest tree axis within this distance [m]


def _enu(lat, lon):
    return (np.asarray(lon) - LON0) * M_PER_DEG_LON, (np.asarray(lat) - LAT0) * M_PER_DEG_LAT


_e0, _n0 = _enu(SOUTH_TIP[0], SOUTH_TIP[1])
_e1, _n1 = _enu(NORTH_TIP[0], NORTH_TIP[1])
AXIS_ANGLE = math.atan2(_n1 - _n0, _e1 - _e0)      # island axis, CCW from east
_C, _S = math.cos(-AXIS_ANGLE), math.sin(-AXIS_ANGLE)


def to_local(lat, lon):
    """(lat, lon) -> (x, y) in metres, x along the island axis."""
    e, n = _enu(lat, lon)
    return _C * e - _S * n, _S * e + _C * n


def north_dir():
    """Unit vector of geographic north in the local (rotated) frame."""
    return np.array([-_S, _C])


def _xy(way):
    g = way["geometry"]
    x, y = to_local([p["lat"] for p in g], [p["lon"] for p in g])
    return np.column_stack([x, y])


def _height(tags):
    h = tags.get("height")
    if h:
        try:
            return float(str(h).split()[0])
        except ValueError:
            pass
    name = tags.get("name", "")
    if name in HEIGHT_FALLBACK:
        return HEIGHT_FALLBACK[name]
    lv = tags.get("building:levels")
    if lv:
        try:
            return 3.5 * float(lv)
        except ValueError:
            pass
    return DEFAULT_HEIGHT


class World:
    @classmethod
    def search(cls, res=1.0):
        """The world for the search: Queensboro Bridge to the south tip, with the river round it."""
        return cls(xlim=SEARCH_WINDOW[0], ylim=SEARCH_WINDOW[1], res=res)

    def __init__(self, xlim=(-340.0, 340.0), ylim=(-190.0, 190.0), res=1.0, use_scene=True, crown_solid=CROWN_SOLID):
        els = json.loads(DATA.read_text())["elements"]
        ways = {e["id"]: e for e in els if e["type"] == "way" and "geometry" in e}
        self.xlim, self.ylim, self.res = xlim, ylim, res

        # --- island outline: chain the coastline ways into one ring -------------------------
        segs = [_xy(ways[i]) for i in ISLAND_COAST_WAYS if i in ways]
        ring = [segs.pop(0)]
        while segs:
            tail = ring[-1][-1]
            k = min(range(len(segs)),
                    key=lambda i: min(np.hypot(*(segs[i][0] - tail)), np.hypot(*(segs[i][-1] - tail))))
            s = segs.pop(k)
            if np.hypot(*(s[-1] - tail)) < np.hypot(*(s[0] - tail)):
                s = s[::-1]
            ring.append(s)
        self.island = np.vstack(ring)
        self._island_path = MplPath(self.island)

        # --- other shores (Manhattan, Queens) for drawing -----------------------------------
        self.other_coast = [_xy(e) for e in els if e.get("tags", {}).get("natural") == "coastline"
                            and e["id"] not in ISLAND_COAST_WAYS and "geometry" in e]

        # --- buildings ------------------------------------------------------------------------
        # The same solids the Unreal scene is built from (geo/build_meshes.py -> geo/out/scene.json): building
        # parts replace their outlines, relations are included, campus heights are set. Falls back to the raw
        # OSM ways when the scene has not been generated.
        self.buildings = []
        if use_scene and SCENE.exists():
            for b in json.loads(SCENE.read_text())["buildings"]:
                self.buildings.append({"xy": np.array(b["footprint"]), "h": b["h"], "min_h": b["min_h"],
                                       "holes": [np.array(h) for h in b["holes"]], "name": b["name"],
                                       "campus": b["campus"], "on_island": b["on_island"],
                                       "detail": b.get("facade") in ("campus", "bridge"),
                                       "bridge": b.get("facade") == "bridge"})
        else:
            for e in ways.values():
                t = e.get("tags", {})
                if "building" not in t:
                    continue
                xy = _xy(e)
                if len(xy) < 4:
                    continue
                c = xy.mean(axis=0)
                self.buildings.append({"xy": xy, "h": _height(t), "min_h": 0.0, "holes": [], "name": t.get("name", ""),
                                       "campus": "", "on_island": bool(self._island_path.contains_point(c))})

        # --- parks (drawing only) -------------------------------------------------------------
        self.parks = [_xy(e) for e in ways.values()
                      if e.get("tags", {}).get("leisure") == "park"
                      and self._island_path.contains_point(_xy(e).mean(axis=0))]

        # --- walkways on the island (no bridges, no tunnels) -----------------------------------
        self.walkways = []
        for e in ways.values():
            t = e.get("tags", {})
            if t.get("highway") not in WALK_TAGS or "bridge" in t or "tunnel" in t:
                continue
            if t.get("layer", "0") not in ("0", ""):
                continue
            xy = _xy(e)
            if self._island_path.contains_points(xy).all():
                self.walkways.append(xy)
        self.roads = [_xy(e) for e in ways.values()
                      if e.get("tags", {}).get("highway") in {"residential", "tertiary", "secondary", "service"}
                      and "bridge" not in e.get("tags", {})
                      and self._island_path.contains_points(_xy(e)).all()]

        # --- rasters over the working window ---------------------------------------------------
        self.nx = int(round((xlim[1] - xlim[0]) / res))
        self.ny = int(round((ylim[1] - ylim[0]) / res))
        img = Image.new("F", (self.nx, self.ny), 0.0)
        drw = ImageDraw.Draw(img)
        to_px = lambda ring: [((x - xlim[0]) / res, (y - ylim[0]) / res) for x, y in ring]
        detail = SCENE.parent / "detail_heights.npz"
        use_detail = use_scene and detail.exists()
        span = Image.new("L", (self.nx, self.ny), 0)             # cells under the bridge decks and piers
        for b in self.buildings:
            if b.get("bridge"):
                ImageDraw.Draw(span).polygon(to_px(b["xy"]), fill=1)
        self.under_bridge = np.asarray(span, dtype=bool)         # the height raster cannot describe what is below a deck
        for b in sorted(self.buildings, key=lambda b: b["h"]):
            if use_detail and b.get("detail"):
                continue                                         # sloped roofs and canopies come from the raster below
            if b["holes"]:                                       # courtyards stay open: draw on a mask, then paste
                m = Image.new("L", (self.nx, self.ny), 0)
                md = ImageDraw.Draw(m)
                md.polygon(to_px(b["xy"]), fill=1)
                for h in b["holes"]:
                    md.polygon(to_px(h), fill=0)
                img.paste(float(b["h"]), mask=m.point(lambda v: 255 * v))
            else:
                drw.polygon(to_px(b["xy"]), fill=float(b["h"]))
        self.hmap = np.array(img, dtype=np.float32)              # [iy, ix] roof height, 0 = open
        if use_detail:
            # Campus buildings and the bridge: highest surface over each cell, rasterised from the same meshes
            # Unreal renders (geo/build_meshes.py). Pooled by maximum when this raster is coarser.
            d = np.load(detail)
            z, rx0, ry0, rres = d["z"], float(d["x0"]), float(d["y0"]), float(d["res"])
            jj, ii = np.nonzero(np.isfinite(z))
            ix = np.floor((rx0 + (ii + 0.5) * rres - xlim[0]) / res).astype(int)
            iy = np.floor((ry0 + (jj + 0.5) * rres - ylim[0]) / res).astype(int)
            ok = (ix >= 0) & (ix < self.nx) & (iy >= 0) & (iy < self.ny)
            np.maximum.at(self.hmap, (iy[ok], ix[ok]), np.maximum(z[jj[ok], ii[ok]], 0.0))
        land = Image.new("L", (self.nx, self.ny), 0)
        ImageDraw.Draw(land).polygon([((x - xlim[0]) / res, (y - ylim[0]) / res) for x, y in self.island], fill=1)
        self.land = np.asarray(land, dtype=bool)

        self._build_trees(json.loads(SCENE.read_text())["trees"] if use_scene and SCENE.exists() else [], crown_solid)
        self._build_free_space()
        self._build_graph()

    # ------------------------------------------------------------------------------------------
    def _build_trees(self, trees, crown_solid):
        """Tree crowns as view-blocking volumes: for each cell, the lowest and highest point of any crown over it.

        The shape is the one geo/meshkit.add_tree draws: an ellipsoid of half-axes (r, r, hc) centred at
        trunk_h + hc, with trunk_h = clip(0.3 h, 1.6, 5) and hc = (h - trunk_h) / 2. `tree_top` keeps the full height
        (for flight clearance); the view-blocking ellipsoid is `crown_solid` of that size.

        Trunks are cones on the tree's axis, as drawn: radius 0.02 h + 0.05 m at the ground, 0.4 of that where the
        trunk ends, 45 % of the way up the crown. They are far thinner than a cell, so `trunk_id` only says which
        tree's axis is within TRUNK_REACH of a cell and `los` does the geometry."""
        xl, yl, res = self.xlim, self.ylim, self.res
        self.trees = np.array([t for t in trees if xl[0] - 15 < t[0] < xl[1] + 15 and yl[0] - 15 < t[1] < yl[1] + 15],
                              dtype=float).reshape(-1, 4)
        self.crown_bot = np.full((self.ny, self.nx), np.inf, np.float32)
        self.crown_top = np.full((self.ny, self.nx), -np.inf, np.float32)
        self.tree_top = np.zeros((self.ny, self.nx), np.float32)
        for x, y, h, r in self.trees:
            trunk_h = float(np.clip(0.30 * h, 1.6, 5.0))
            hc = 0.5 * (h - trunk_h)
            zc = trunk_h + hc
            i0, i1 = int(np.floor((x - r - xl[0]) / res)), int(np.ceil((x + r - xl[0]) / res))
            j0, j1 = int(np.floor((y - r - yl[0]) / res)), int(np.ceil((y + r - yl[0]) / res))
            i0, i1, j0, j1 = max(i0, 0), min(i1, self.nx), max(j0, 0), min(j1, self.ny)
            if i0 >= i1 or j0 >= j1:
                continue
            cx = xl[0] + (np.arange(i0, i1) + 0.5) * res - x
            cy = yl[0] + (np.arange(j0, j1) + 0.5) * res - y
            d2 = (cx[None, :] ** 2 + cy[:, None] ** 2) / (r * r)
            full = d2 < 1.0
            np.maximum(self.tree_top[j0:j1, i0:i1], np.where(full, zc + hc * np.sqrt(np.clip(1.0 - d2, 0.0, 1.0)), 0.0),
                       out=self.tree_top[j0:j1, i0:i1])
            d2s = d2 / (crown_solid * crown_solid)
            solid = d2s < 1.0
            half = crown_solid * hc * np.sqrt(np.clip(1.0 - d2s, 0.0, 1.0))
            self.crown_bot[j0:j1, i0:i1] = np.where(solid, np.minimum(self.crown_bot[j0:j1, i0:i1], zc - half),
                                                    self.crown_bot[j0:j1, i0:i1])
            self.crown_top[j0:j1, i0:i1] = np.where(solid, np.maximum(self.crown_top[j0:j1, i0:i1], zc + half),
                                                    self.crown_top[j0:j1, i0:i1])
        self.trunk_id = np.full((self.ny, self.nx), -1, np.int32)
        self.trunks = np.zeros((0, 4))                           # axis x, y, height of the trunk's top, radius at ground
        if len(self.trees):
            from scipy.spatial import cKDTree
            h = self.trees[:, 2]
            trunk_h = np.clip(0.30 * h, 1.6, 5.0)
            self.trunks = np.column_stack([self.trees[:, :2], trunk_h + 0.45 * (h - trunk_h), 0.020 * h + 0.05])
            X = xl[0] + (np.arange(self.nx) + 0.5) * res
            Y = yl[0] + (np.arange(self.ny) + 0.5) * res
            gx, gy = np.meshgrid(X, Y)
            dist, k = cKDTree(self.trees[:, :2]).query(np.column_stack([gx.ravel(), gy.ravel()]),
                                                       distance_upper_bound=TRUNK_REACH)
            self.trunk_id = np.where(np.isfinite(dist), k, -1).astype(np.int32).reshape(self.ny, self.nx)

    def _build_free_space(self):
        """`ceiling`: the lowest altitude at which the drone may be over each cell: CLEARANCE above the highest roof
        or tree top within CLEARANCE sideways. Infinite outside the flight window and under the bridge."""
        from scipy import ndimage as ndi
        k = int(np.ceil(CLEARANCE / self.res))
        yy, xx = np.mgrid[-k:k + 1, -k:k + 1]
        disc = (xx * xx + yy * yy) * self.res ** 2 <= CLEARANCE ** 2 + 1e-9
        top = np.maximum(self.hmap, self.tree_top)
        self.ceiling = ndi.maximum_filter(top, footprint=disc, mode="nearest") + CLEARANCE
        self.ceiling[ndi.binary_dilation(self.under_bridge, structure=disc)] = np.inf
        X = self.xlim[0] + (np.arange(self.nx) + 0.5) * self.res
        Y = self.ylim[0] + (np.arange(self.ny) + 0.5) * self.res
        self.ceiling[:, (X < FLIGHT_X[0]) | (X > FLIGHT_X[1])] = np.inf
        self.ceiling[(Y < FLIGHT_Y[0]) | (Y > FLIGHT_Y[1]), :] = np.inf
        self.search_area = self.land & (X[None, :] <= SEARCH_X_MAX)      # where people can be

    def _cell(self, x, y):
        ix = np.clip(np.floor((np.asarray(x, float) - self.xlim[0]) / self.res).astype(int), 0, self.nx - 1)
        iy = np.clip(np.floor((np.asarray(y, float) - self.ylim[0]) / self.res).astype(int), 0, self.ny - 1)
        return iy, ix

    def in_window(self, x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        return (x >= self.xlim[0]) & (x < self.xlim[1]) & (y >= self.ylim[0]) & (y < self.ylim[1])

    def free_at(self, xy, z):
        """True where a drone at (x, y) and altitude z has its clearance. Arrays broadcast."""
        xy = np.asarray(xy, float)
        iy, ix = self._cell(xy[..., 0], xy[..., 1])
        return self.in_window(xy[..., 0], xy[..., 1]) & (self.ceiling[iy, ix] <= np.asarray(z, float))

    def segment_free(self, a, b, step=2.0):
        """True where the straight leg from a to b (..., 3) keeps its clearance all the way."""
        a, b = np.broadcast_arrays(np.asarray(a, float), np.asarray(b, float))
        n = int(max(2, np.ceil(float(np.max(np.linalg.norm(b - a, axis=-1), initial=0.0)) / step) + 1))
        s = np.linspace(0.0, 1.0, n)
        p = a[..., None, :] + s[:, None] * (b - a)[..., None, :]
        return self.free_at(p[..., :2], p[..., 2]).all(axis=-1)

    # ------------------------------------------------------------------------------------------
    def height_at(self, x, y):
        ix = np.clip(((np.asarray(x) - self.xlim[0]) / self.res).astype(int), 0, self.nx - 1)
        iy = np.clip(((np.asarray(y) - self.ylim[0]) / self.res).astype(int), 0, self.ny - 1)
        return self.hmap[iy, ix]

    def los(self, cam_xy, cam_z, tgt_xy, tgt_z, n=None, trees=True, step=1.0):
        """Line of sight from camera(s) to target(s): buildings (the roof-height raster), tree crowns and trunks
        block it.

        cam_xy, tgt_xy broadcast to (..., 2). Visible iff no sample of the open segment lies below a roof or
        inside a crown, and the line misses every trunk it passes. The last 2 m before the target are skipped so a
        person standing beside a wall is not hidden by raster quantisation. Samples are `step` metres apart (or
        `n` of them when n is given)."""
        cam_xy, tgt_xy = np.broadcast_arrays(np.asarray(cam_xy, float), np.asarray(tgt_xy, float))
        cam_z, tgt_z = np.asarray(cam_z, float), np.asarray(tgt_z, float)
        d = np.hypot(*(np.moveaxis(tgt_xy - cam_xy, -1, 0)))
        if n is None:
            n = int(np.clip(np.ceil(float(np.max(d, initial=1.0)) / step), 8, 600))
        s_max = np.clip(1.0 - 2.0 / np.maximum(d, 1e-6), 0.0, 1.0)
        s = np.linspace(1.0 / n, 1.0, n) * s_max[..., None]
        px = cam_xy[..., None, 0] + s * (tgt_xy[..., None, 0] - cam_xy[..., None, 0])
        py = cam_xy[..., None, 1] + s * (tgt_xy[..., None, 1] - cam_xy[..., None, 1])
        pz = cam_z[..., None] + s * (tgt_z[..., None] - cam_z[..., None])
        iy, ix = self._cell(px, py)
        clear = self.hmap[iy, ix] < pz
        if trees:
            clear &= ~((self.crown_bot[iy, ix] < pz) & (pz < self.crown_top[iy, ix]))
            k = self.trunk_id[iy, ix]
            near = np.nonzero(k >= 0)                            # samples with a tree's axis close by
            if len(near[0]):
                at = lambda a: np.broadcast_to(a, k.shape)[near]
                tr = self.trunks[k[near]]
                cx, cy = at(cam_xy[..., None, 0]), at(cam_xy[..., None, 1])
                dx, dy = at(tgt_xy[..., None, 0]) - cx, at(tgt_xy[..., None, 1]) - cy
                dz = at(tgt_z[..., None]) - at(cam_z[..., None])
                L2 = np.maximum(dx * dx + dy * dy, 1e-9)
                ax, ay = tr[:, 0] - cx, tr[:, 1] - cy
                sc = (ax * dx + ay * dy) / L2                     # where the line passes nearest the axis
                gap = np.abs(ax * dy - ay * dx) / np.sqrt(L2)
                zc = at(cam_z[..., None]) + sc * dz
                hit = ((sc > 0.0) & (sc < at(s_max[..., None])) & (zc > 0.0) & (zc < tr[:, 2])
                       & (gap < tr[:, 3] * (1.0 - 0.6 * np.clip(zc / tr[:, 2], 0.0, 1.0))))
                clear[near] &= ~hit
        return clear.all(axis=-1)

    def visible_fraction(self, cam_xy, cam_z, tgt_xy, heights=PERSON_HEIGHTS):
        """Share of a standing person at tgt_xy that the camera can see: the mean of line of sight to points up the
        body (nu in MODEL_SPEC.md section 4.2)."""
        return np.mean([self.los(cam_xy, cam_z, tgt_xy, h) for h in heights], axis=0)

    # ------------------------------------------------------------------------------------------
    def _build_graph(self):
        """Walkway graph: nodes are way vertices (merged at 0.3 m), edges are way segments."""
        key = lambda p: (int(round(p[0] / 0.3)), int(round(p[1] / 0.3)))
        self.nodes, index, self.adj = [], {}, {}
        for xy in self.walkways:
            prev = None
            for p in xy:
                k = key(p)
                if k not in index:
                    index[k] = len(self.nodes)
                    self.nodes.append(p)
                    self.adj[index[k]] = set()
                i = index[k]
                if prev is not None and prev != i:
                    self.adj[i].add(prev)
                    self.adj[prev].add(i)
                prev = i
        self.nodes = np.array(self.nodes)

    def sample_route(self, rng, length=420.0, kappa=2.5, window=None, start_clear=None):
        """Markov walk on the walkway graph: a polyline of at least `length` metres.

        At each junction the next edge is drawn with probability proportional to
        exp(kappa * cos(turn angle)), never reversing unless at a dead end. This is the
        Markov motion model of the target (heading transitions at maneuver points).
        """
        xl, yl = window if window else (self.xlim, self.ylim)
        for _ in range(4000):
            i = int(rng.integers(len(self.nodes)))
            p = self.nodes[i]
            if not (xl[0] < p[0] < xl[1] and yl[0] < p[1] < yl[1]) or not self.adj[i]:
                continue
            if start_clear is not None and len(start_clear) and \
                    np.min(np.hypot(*(np.asarray(start_clear) - p).T)) < 28.0:
                continue
            route, prev, total = [i], None, 0.0
            while total < length:
                cur = route[-1]
                nbrs = [j for j in self.adj[cur] if j != prev] or list(self.adj[cur])
                if prev is None:
                    j = nbrs[int(rng.integers(len(nbrs)))]
                else:
                    u = self.nodes[cur] - self.nodes[prev]
                    u = u / (np.linalg.norm(u) + 1e-9)
                    w = []
                    for j in nbrs:
                        v = self.nodes[j] - self.nodes[cur]
                        w.append(math.exp(kappa * float(u @ v) / (np.linalg.norm(v) + 1e-9)))
                    w = np.array(w) / np.sum(w)
                    j = nbrs[int(rng.choice(len(nbrs), p=w))]
                total += float(np.linalg.norm(self.nodes[j] - self.nodes[cur]))
                prev = cur
                route.append(j)
                if len(route) > 3000:
                    break
            if total >= length:
                return self.nodes[route]
        raise RuntimeError("could not sample a walkway route")


if __name__ == "__main__":
    w = World()
    on = [b for b in w.buildings if b["on_island"]]
    print(f"island ring {len(w.island)} pts, closed gap {np.hypot(*(w.island[0]-w.island[-1])):.1f} m")
    print(f"buildings {len(w.buildings)} ({len(on)} on island), walkways {len(w.walkways)}, graph nodes {len(w.nodes)}")
    print(f"island extent x [{w.island[:,0].min():.0f}, {w.island[:,0].max():.0f}] m, y [{w.island[:,1].min():.0f}, {w.island[:,1].max():.0f}] m; axis {math.degrees(AXIS_ANGLE):.1f} deg from east")
    for b in on:
        if b["name"] and w.xlim[0] < b["xy"][:, 0].mean() < w.xlim[1]:
            print(f"  {b['name']:45s} h={b['h']:5.1f}  at ({b['xy'][:,0].mean():6.0f},{b['xy'][:,1].mean():6.0f})")
    deg = np.array([len(v) for v in w.adj.values()])
    print("graph degree histogram", np.bincount(deg))
