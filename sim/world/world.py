"""Roosevelt Island world model from cached OpenStreetMap data.

Everything is in a local metric frame: origin at the Cornell Tech campus, x along the
island's long axis (towards the north tip), y across it (towards Manhattan), z up.
Provides the island outline, building footprints with roof heights, a 1 m building
height raster for line-of-sight tests, and the walkway graph that pedestrians follow.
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
    def __init__(self, xlim=(-340.0, 340.0), ylim=(-190.0, 190.0), res=1.0, use_scene=True):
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

        self._build_graph()

    # ------------------------------------------------------------------------------------------
    def height_at(self, x, y):
        ix = np.clip(((np.asarray(x) - self.xlim[0]) / self.res).astype(int), 0, self.nx - 1)
        iy = np.clip(((np.asarray(y) - self.ylim[0]) / self.res).astype(int), 0, self.ny - 1)
        return self.hmap[iy, ix]

    def los(self, cam_xy, cam_z, tgt_xy, tgt_z, n=56):
        """Line of sight from camera(s) to target(s) over the building height raster.

        cam_xy, tgt_xy broadcast to (..., 2). Visible iff no sample of the open segment
        lies below a roof. The last 2 m before the target are skipped so a person
        standing beside a wall is not self-occluded by raster quantisation.
        """
        cam_xy, tgt_xy = np.broadcast_arrays(np.asarray(cam_xy, float), np.asarray(tgt_xy, float))
        cam_z, tgt_z = np.asarray(cam_z, float), np.asarray(tgt_z, float)
        d = np.hypot(*(np.moveaxis(tgt_xy - cam_xy, -1, 0)))
        s_max = np.clip(1.0 - 2.0 / np.maximum(d, 1e-6), 0.0, 1.0)
        s = np.linspace(0.02, 1.0, n) * s_max[..., None]
        px = cam_xy[..., None, 0] + s * (tgt_xy[..., None, 0] - cam_xy[..., None, 0])
        py = cam_xy[..., None, 1] + s * (tgt_xy[..., None, 1] - cam_xy[..., None, 1])
        pz = cam_z[..., None] + s * (tgt_z[..., None] - cam_z[..., None])
        return (self.height_at(px, py) < pz).all(axis=-1)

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
