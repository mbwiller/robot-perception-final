"""Build the Roosevelt Island blockout meshes from the cached OpenStreetMap extract.

Everything is written in the model frame of sim/world/world.py: origin at Cornell Tech, x along the island axis,
y across it (towards Manhattan), z up, METRES, right-handed. Unreal imports an OBJ at 1 uu per unit and maps
OBJ +y to UE -Y (measured in the midterm, WP2 report), so every mesh is placed at the origin with actor scale 100
and then agrees with exchange/frames_contract.model_to_ue_pos.

Outputs (sim/geo/out/):
    <name>.obj          one static mesh per material class
    scene.json          mesh list with material and stencil class, tree / bench instances, building table

The ground is a planar partition (pavers, concrete walks, asphalt, lawns, meadow, planting, pitches, courts, worn
footpaths, riprap), all at z = 0, so no two surfaces are coplanar; road markings lie 2 cm above it. Buildings on the
island are stepped volumes measured from the 2017 city lidar inside their mapped footprints (survey.py), so setbacks,
wings and roof plant are real; buildings the survey does not show, and the mainland skyline, are flat-roofed
extrusions. Walls are grouped by facade class so each class is one mesh with one material. Trees come from the map
and from the lidar canopy.

Usage:  .venv/bin/python geo/build_meshes.py
"""
import colorsys
import json
import math
import pathlib
import sys
import zlib

import mapbox_earcut as earcut
import numpy as np
from shapely import make_valid
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import polygonize, unary_union
from shapely.strtree import STRtree

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "world"))
import world as W  # noqa: E402
import bridge  # noqa: E402
import campus  # noqa: E402
import survey  # noqa: E402
from meshkit import (Mesh, add_beam, add_box, add_car, add_cylinder, add_flat, add_lamp, add_tree, add_walls,  # noqa: E402
                     polys as _polys)

OUT = HERE / "out"
DATA = HERE / "data" / "roosevelt_island_osm_v2.json"

WATER_Z = -3.0                       # river surface below the island deck (m)
LEVEL_H = 3.5                        # metres per storey when only building:levels is tagged
STENCIL = {"ground": 1, "building": 2, "vegetation": 3, "water": 4, "structure": 5, "furniture": 6}

# Campus buildings are modelled in campus.py on these footprints. OSM way id -> short name.
CAMPUS = {700380609: "bloomberg", 524727870: "tata", 524729284: "house", 922315195: "hotel_verizon",
          922315193: "hotel", 922315194: "verizon", 1015955710: "utility_plant"}

# Facade classes for generic buildings: name -> sRGB base colour.
FACADES = {"brick": (0.44, 0.29, 0.24), "tan": (0.61, 0.55, 0.47), "concrete": (0.54, 0.53, 0.50),
           "glass": (0.34, 0.41, 0.46), "dark": (0.27, 0.26, 0.26), "white": (0.78, 0.77, 0.75),
           "brown": (0.37, 0.30, 0.26), "cream": (0.70, 0.67, 0.61), "stone": (0.48, 0.46, 0.43),
           "garage": (0.56, 0.55, 0.52)}
FACADE_WEIGHTS = {"brick": 4, "tan": 3, "concrete": 3, "glass": 2, "dark": 1, "white": 2}    # mainland skyline mix
# Island buildings by OSM id, from aerial views (those with a mapped colour take the nearest class instead).
ISLAND_FACADE = {
    241051236: "white", 301238277: "white", 301238279: "white",              # Four Freedoms Park granite
    29185374: "stone", 284882461: "stone", 284880674: "white", 284879988: "stone",   # Smallpox Hospital, Strecker, Blackwell House, chapel
    284882422: "brick", 284882418: "white", 284882431: "tan", 32946762: "concrete",  # Sportspark, tennis bubble, steam plant, tram
    284880000: "tan", 3778568: "brown", 284880680: "brown", 284880004: "brown",      # Rivercross, Roosevelt Landings
    284879998: "concrete", 284880008: "concrete", 284879996: "cream",                # Island House, Westview, PS/IS 217
    284868922: "brick", 284868941: "brick", 284868939: "brick", 284868924: "brick", 284868927: "brick",   # Manhattan Park
    284868932: "garage", 284868947: "concrete", 284878244: "cream", 284878246: "brown",  # Motorgate, AVAC, Octagon, Coler
    889019983: "stone", 889019986: "stone",                                           # lighthouse
}
HEIGHT_OVERRIDE = {889019983: 15.0}                                                   # Blackwell Island Light
CAMPUS_ZONE = (-135.0, 105.0, -100.0, 62.0)      # x0, x1, y0, y1: unclassified ground here is plaza paving
SITE_2017 = (-345.0, 130.0, -96.0, 46.0)         # under construction when the lidar was flown: no trees taken from it

ROAD_WIDTH = {"trunk": 9.0, "secondary": 9.0, "tertiary": 9.5, "unclassified": 9.0, "residential": 7.0, "service": 4.5}
WALK_WIDTH = {"footway": 2.6, "path": 2.0, "cycleway": 3.0, "pedestrian": 5.0, "steps": 2.6}
SOFT = ("grass", "ground", "dirt", "unpaved", "earth", "mud")          # worn footpaths
LOOSE = ("compacted", "fine_gravel", "gravel", "pebblestone")


# ----------------------------------------------------------------------------------------------------------------
# OSM -> shapely in the local frame
# ----------------------------------------------------------------------------------------------------------------
def _xy(geometry):
    x, y = W.to_local([p["lat"] for p in geometry], [p["lon"] for p in geometry])
    return np.column_stack([x, y])


def element_polygon(e):
    """Closed way or multipolygon relation -> shapely geometry (or None)."""
    if e["type"] == "way":
        g = e.get("geometry")
        if not g or len(g) < 4 or (g[0]["lat"], g[0]["lon"]) != (g[-1]["lat"], g[-1]["lon"]):
            return None
        geom = Polygon(_xy(g))
    elif e["type"] == "relation":
        rings = {"outer": [], "inner": []}
        for m in e.get("members", []):
            if m.get("type") == "way" and m.get("geometry") and len(m["geometry"]) >= 2:
                rings["inner" if m.get("role") == "inner" else "outer"].append(LineString(_xy(m["geometry"])))
        if not rings["outer"]:
            return None
        geom = unary_union(list(polygonize(unary_union(rings["outer"]))))
        if rings["inner"]:
            geom = geom.difference(unary_union(list(polygonize(unary_union(rings["inner"])))))
    else:
        return None
    if not geom.is_valid:
        geom = make_valid(geom)
    return None if geom.is_empty or geom.area < 1.0 else geom


def element_line(e):
    g = e.get("geometry")
    return LineString(_xy(g)) if e["type"] == "way" and g and len(g) >= 2 else None


def _num(v):
    try:
        return float(str(v).replace("m", "").split()[0])
    except (ValueError, IndexError):
        return None


def building_height(tags):
    h = _num(tags.get("height")) if tags.get("height") else None
    if h is None and tags.get("name") in W.HEIGHT_FALLBACK:
        h = W.HEIGHT_FALLBACK[tags["name"]]
    if h is None and tags.get("building:levels"):
        lv = _num(tags["building:levels"])
        h = LEVEL_H * lv if lv else None
    return h


def facade_class(tags, osm_id, on_island=False, h=0.0):
    col = tags.get("building:colour", "")
    if col.startswith("#") and len(col) == 7:
        rgb = np.array([int(col[i:i + 2], 16) / 255.0 for i in (1, 3, 5)])
        return min((k for k in FACADES if k != "garage"), key=lambda k: float(np.sum((np.array(FACADES[k]) - rgb) ** 2)))
    if osm_id in ISLAND_FACADE:
        return ISLAND_FACADE[osm_id]
    if on_island:
        return "concrete" if h < 9.0 else "tan"
    if tags.get("building:material") in ("glass", "metal"):
        return "glass"
    if tags.get("building:material") == "brick":
        return "brick"
    names = [k for k, n in FACADE_WEIGHTS.items() for _ in range(n)]
    return names[zlib.crc32(str(osm_id).encode()) % len(names)]


def surf_hard(tags):
    return tags.get("surface") in ("asphalt", "concrete", "acrylic", "paved", "tartan")


def height_raster(mesh_list, res=0.5, window=(-420.0, 420.0, -280.0, 280.0)):
    """Top-down height of a set of meshes: for every cell, the highest surface over its centre (NaN where none).
    This is what a nadir depth render sees, so the Python world can use it where roofs are not flat."""
    P = np.concatenate([m.arrays()[0] for m in mesh_list])
    x0, x1, y0, y1 = window
    lo, hi = P[..., :2].min(axis=(0, 1)), P[..., :2].max(axis=(0, 1))
    x0, y0 = max(x0, math.floor(lo[0]) - 1.0), max(y0, math.floor(lo[1]) - 1.0)
    x1, y1 = min(x1, math.ceil(hi[0]) + 1.0), min(y1, math.ceil(hi[1]) + 1.0)
    nx, ny = int(round((x1 - x0) / res)), int(round((y1 - y0) / res))
    Z = np.full((ny, nx), -np.inf, np.float32)
    for a, b, c in P:
        den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(den) < 1e-6:
            continue                                           # vertical face
        i0 = max(0, int((min(a[0], b[0], c[0]) - x0) / res - 0.5))
        i1 = min(nx - 1, int((max(a[0], b[0], c[0]) - x0) / res + 0.5))
        j0 = max(0, int((min(a[1], b[1], c[1]) - y0) / res - 0.5))
        j1 = min(ny - 1, int((max(a[1], b[1], c[1]) - y0) / res + 0.5))
        if i1 < i0 or j1 < j0:
            continue
        gx = x0 + (np.arange(i0, i1 + 1) + 0.5) * res
        gy = y0 + (np.arange(j0, j1 + 1) + 0.5) * res
        X, Y = np.meshgrid(gx, gy)
        l1 = ((b[1] - c[1]) * (X - c[0]) + (c[0] - b[0]) * (Y - c[1])) / den
        l2 = ((c[1] - a[1]) * (X - c[0]) + (a[0] - c[0]) * (Y - c[1])) / den
        l3 = 1.0 - l1 - l2
        inside = (l1 >= -1e-9) & (l2 >= -1e-9) & (l3 >= -1e-9)
        z = (l1 * a[2] + l2 * b[2] + l3 * c[2]).astype(np.float32)
        blk = Z[j0:j1 + 1, i0:i1 + 1]
        np.maximum(blk, np.where(inside, z, -np.inf), out=blk)
    Z[~np.isfinite(Z)] = np.nan
    return {"z": Z, "x0": x0, "y0": y0, "res": res}


# ----------------------------------------------------------------------------------------------------------------
def main():
    OUT.mkdir(parents=True, exist_ok=True)
    els = json.loads(DATA.read_text())["elements"]
    world = W.World(use_scene=False)        # island outline only; the scene is what this script writes
    island = make_valid(Polygon(world.island))
    island = max(_polys(island), key=lambda p: p.area)
    meshes, meta, scene = {}, {}, {"meshes": [], "trees": [], "benches": [], "buildings": []}

    def mesh(name, material=None, cls=None):
        if material:
            meta[name] = (material, cls or "building")
        return meshes.setdefault(name, Mesh())

    class S:                                  # what bridge.py and campus.py build into
        pass
    S.mesh = staticmethod(mesh)

    # ---- buildings and building parts -----------------------------------------------------------------------
    blds, parts, pylons = [], [], []
    for e in els:
        t = e.get("tags", {})
        is_part = "building:part" in t and t["building:part"] != "no"
        if "building" not in t and not is_part:
            continue
        if t.get("building") in ("no", "roof") and not is_part:
            continue
        if t.get("location") == "underground" or _num(t.get("layer", "0")) not in (None, 0.0) and _num(t.get("layer")) < 0:
            continue
        geom = element_polygon(e)
        if geom is None:
            continue
        if t.get("bridge:support"):              # bridge piers are built by bridge.py
            if t.get("bridge:support") == "pylon":
                pylons.append(geom)
            continue
        rec = {"id": e["id"], "geom": geom, "tags": t, "h": building_height(t),
               "min_h": _num(t.get("min_height")) or (LEVEL_H * (_num(t.get("building:min_level")) or 0.0)),
               "name": t.get("name", ""), "has_parts": False}
        (parts if is_part and "building" not in t else blds).append(rec)
    tree = STRtree([b["geom"] for b in blds])
    for p in parts:
        rp = p["geom"].representative_point()
        for i in tree.query(rp):
            if blds[i]["geom"].contains(rp):
                blds[i]["has_parts"] = True
                if p["h"] is None:
                    p["h"] = blds[i]["h"]
                p["parent"] = blds[i]["id"]
                break
    solids = [b for b in blds if not b["has_parts"]] + parts
    footprints = {CAMPUS[b["id"]]: b["geom"] for b in solids if b["id"] in CAMPUS}
    solids = [b for b in solids if b["id"] not in CAMPUS]

    def record(geom, h, name, campus_name, on, fclass="campus", min_h=0.0, osm_id=0):
        for part in _polys(geom):               # one record per polygon; the Python world rasterises these
            scene["buildings"].append({"id": osm_id, "name": name, "campus": campus_name, "h": round(h, 2),
                                       "min_h": round(min_h, 2), "facade": fclass, "on_island": bool(on),
                                       "footprint": [[round(x, 2), round(y, 2)] for x, y in part.exterior.coords],
                                       "holes": [[[round(x, 2), round(y, 2)] for x, y in r.coords] for r in part.interiors]})

    sv = S.survey = survey.Survey()
    for cname, geom, h in campus.build(S, footprints):
        record(geom, h, "Cornell Tech " + cname, cname, True)
    scene["bridge"] = bridge.build(S, pylons)
    bridge_solids = scene["bridge"].pop("solids")
    for sol in bridge_solids:
        g = Polygon(sol["footprint"])
        record(g, sol["h"], "Queensboro Bridge", "", island.intersects(g), fclass="bridge")
    bridge_zone = unary_union([Polygon(sol["footprint"]) for sol in bridge_solids]).buffer(4.0) if bridge_solids else Polygon()
    # an outline that has parts is normally replaced by them; where the lidar shows the building, the outline with
    # its measured steps is better than the mapped parts
    by_id = {b["id"]: b for b in blds}
    measured = {}
    for b in blds:
        if b["id"] in CAMPUS or not island.contains(b["geom"].representative_point()) or b["min_h"] > 0.0:
            continue
        if b["id"] in HEIGHT_OVERRIDE:
            b["h"] = HEIGHT_OVERRIDE[b["id"]]
            continue
        vols = sv.massing(b["geom"], b["h"], cap=bridge_zone.intersects(b["geom"]))
        if vols:
            measured[b["id"]] = vols
    solids = [b for b in solids if b.get("parent") not in measured] + [b for b in blds if b["has_parts"] and b["id"] in measured]
    n_default = n_measured = 0
    for b in solids:
        campus_name = ""
        c = b["geom"].representative_point()
        on = island.contains(c)
        if b["h"] is None:
            b["h"], n_default = (3.5 if b["geom"].area < 80.0 else W.DEFAULT_HEIGHT), n_default + 1
        if b["h"] <= b["min_h"] + 0.5:
            b["min_h"] = 0.0
        fclass = facade_class(b["tags"], b["id"], on, b["h"])
        walls = "bld_%s_%s" % ("island" if on else "main", fclass)
        roofs = "roofs_%s" % ("island" if on else "main")
        vols = measured.get(b["id"])
        if vols:
            n_measured += 1
            tone = sv.tone(b["geom"].buffer(-1.5))
            if fclass == "white" or (tone and tone[0] > 0.62):
                roofs += "_light"
            elif tone and tone[0] < 0.27:
                roofs += "_dark"
            for k, (poly, z0, z1) in enumerate(vols):
                add_walls(mesh(walls), poly, z0, z1)
                above = vols[k + 1][0] if k + 1 < len(vols) else Polygon()
                add_flat(mesh(roofs), poly.difference(above), z1, up=True)
                record(poly, z1, b["name"], campus_name, on, fclass, 0.0, b["id"])
            continue
        add_walls(mesh(walls), b["geom"], b["min_h"], b["h"])
        add_flat(mesh(roofs), b["geom"], b["h"], up=True)
        if b["min_h"] > 0.0:
            add_flat(mesh(walls), b["geom"], b["min_h"], up=False)
        record(b["geom"], b["h"], b["name"], campus_name, on, fclass, b["min_h"], b["id"])
    # the lighthouse: a lantern on top of its stone shaft
    if 889019983 in by_id:
        lc = by_id[889019983]["geom"].centroid
        add_cylinder(mesh("bld_island_dark"), lc.x, lc.y, 1.3, 15.0, 17.2, n=8, cap=True)
        add_cylinder(mesh("bld_island_stone"), lc.x, lc.y, 2.6, 13.6, 15.0, n=8, r1=2.6, cap=True)

    # ---- island ground partition ----------------------------------------------------------------------------
    # layers in priority order; each takes what the ones before it left
    L = {k: [] for k in ("dirt", "gravel", "pavers", "walk", "path", "road", "court", "pitch", "rock", "planting",
                         "meadow", "grass")}
    road_lines, walk_lines, crossings, seat_walls = [], [], [], []
    for e in els:
        t = e.get("tags", {})
        hw = t.get("highway")
        if e["type"] == "node":
            if hw == "crossing":
                x, y = W.to_local([e["lat"]], [e["lon"]])
                crossings.append((float(x[0]), float(y[0])))
            continue
        if hw and e["type"] == "way":
            if "tunnel" in t or t.get("layer", "0") not in ("0", ""):
                continue
            surf = t.get("surface", "")
            paved = "pavers" if surf in ("paving_stones", "sett", "bricks") else "path" if surf == "asphalt" else "walk"
            if t.get("area") == "yes" or (hw == "pedestrian" and element_polygon(e) is not None and "area" in t):
                g = element_polygon(e)
                if g is not None:
                    L[paved].append(g)
                continue
            line = element_line(e)
            if line is None or "bridge" in t:
                continue
            if hw in ROAD_WIDTH:
                wdt = ROAD_WIDTH[hw]
                L["road"].append(line.buffer(wdt / 2.0, cap_style=2, join_style=1))
                if hw != "service":
                    road_lines.append((line, wdt))
            elif hw in WALK_WIDTH:
                if t.get("footway") == "crossing":          # stays road surface; zebra bars are painted below
                    continue
                wdt = min(_num(t.get("width")) or WALK_WIDTH[hw], 8.0)
                if surf in SOFT:
                    L["dirt"].append(line.buffer(0.8, cap_style=1, join_style=1))
                elif surf in LOOSE:
                    L["gravel"].append(line.buffer(wdt / 2.0, cap_style=1, join_style=1))
                else:
                    L[paved].append(line.buffer(wdt / 2.0, cap_style=1, join_style=1))
                    if t.get("footway") not in ("crossing", "sidewalk"):
                        walk_lines.append((line, wdt))
            continue
        if t.get("barrier") in ("wall", "retaining_wall") and e["type"] == "way":
            line = element_line(e)
            if line is not None:
                seat_walls.append(line)
            continue
        kind = None
        if t.get("leisure") == "pitch":
            kind = "court" if t.get("sport") in ("tennis", "basketball", "table_tennis", "volleyball", "pickleball") \
                or surf_hard(t) else "pitch"
        elif t.get("natural") in ("shingle", "bare_rock", "scree") or t.get("surface") == "rock":
            kind = "rock"
        elif t.get("leisure") == "garden" or t.get("natural") in ("wood", "scrub") or t.get("landuse") == "flowerbed":
            kind = "planting"
        elif t.get("natural") == "grassland" or t.get("landuse") == "meadow":
            kind = "meadow"
        elif t.get("landuse") in ("grass", "village_green", "recreation_ground") or t.get("leisure") in ("park", "playground"):
            kind = "grass"
        elif t.get("amenity") == "parking":
            kind = "road"
        if kind is not None:
            g = element_polygon(e)
            if g is not None:
                L[kind].append(g)

    foot = unary_union([b["geom"] for b in solids if b["min_h"] <= 0.0 and island.intersects(b["geom"])]
                       + [footprints[k].buffer(-3.0) for k in footprints])     # campus ground floors are set back
    part, used = {}, foot
    for k in L:
        g = unary_union(L[k]).intersection(island).difference(used) if L[k] else Polygon()
        part[k] = g
        used = unary_union([used, g])
    rest = island.difference(used)
    zone = lambda z: Polygon([(z[0], z[2]), (z[1], z[2]), (z[1], z[3]), (z[0], z[3])])
    plaza = rest.intersection(zone(CAMPUS_ZONE))
    rest = rest.difference(plaza)
    memorial = rest.intersection(zone((-1000.0, -600.0, -200.0, 200.0)))     # Four Freedoms Park: granite
    rest = rest.difference(memorial)
    green, paved = sv.ground_cover(rest)
    part["pavers"] = unary_union([part["pavers"], plaza])
    part["grass"] = unary_union([part["grass"], green])
    part["granite"], part["base"] = memorial, paved
    for k, geom in part.items():
        if not geom.is_empty:
            add_flat(mesh("ground_" + k), geom.simplify(0.05), 0.0)
    add_walls(mesh("seawall_island"), island, WATER_Z - 2.0, 0.0)
    roads_u, walks_u = part["road"], unary_union([part["pavers"], part["walk"], part["path"]])

    # ---- road markings, parked cars, path lights, seat walls ----------------------------------------------
    ZM = 0.02
    cross_pts = [Point(c) for c in crossings]
    cross_zone = unary_union([c.buffer(4.0) for c in cross_pts]) if cross_pts else Polygon()
    centre = unary_union([line.buffer(0.09, cap_style=2) for line, wdt in road_lines if wdt >= 7.0])
    centre = centre.intersection(roads_u.buffer(-2.0)).difference(cross_zone)
    add_flat(mesh("marking_yellow", "marking_yellow", "ground"), centre, ZM)
    bars = []
    for cx, cy in crossings:                                            # zebra bars along the direction of traffic
        cp = Point(cx, cy)
        cand = [(line.distance(cp), line, wdt) for line, wdt in road_lines]
        if not cand:
            continue
        dist, line, wdt = min(cand, key=lambda v: v[0])
        if dist > 3.0 or not island.contains(cp):
            continue
        sp = line.project(cp)
        a, b = np.array(line.interpolate(max(sp - 0.5, 0.0)).coords[0]), np.array(line.interpolate(min(sp + 0.5, line.length)).coords[0])
        t = (b - a) / max(np.linalg.norm(b - a), 1e-9)
        nv = np.array([-t[1], t[0]])
        c0 = np.array(line.interpolate(sp).coords[0])
        for k in np.arange(-wdt / 2.0 + 0.5, wdt / 2.0 - 0.3, 1.2):
            o = c0 + k * nv
            q = Polygon([o - 1.5 * t, o + 1.5 * t, o + 1.5 * t + 0.6 * nv, o - 1.5 * t + 0.6 * nv])
            if roads_u.contains(q.centroid):
                bars.append(q)
    add_flat(mesh("marking_white", "marking_white", "ground"), unary_union(bars), ZM)
    cars = []
    for li, (line, wdt) in enumerate(road_lines):
        if wdt < 9.0 or line.length < 20.0:
            continue
        side = 1.0 if zlib.crc32(b"side%d" % li) % 2 else -1.0
        sp = 6.0
        while sp < line.length - 6.0:
            r = zlib.crc32(b"car%d_%d" % (li, int(sp * 10)))
            a, b = np.array(line.interpolate(sp - 1.0).coords[0]), np.array(line.interpolate(sp + 1.0).coords[0])
            t = (b - a) / max(np.linalg.norm(b - a), 1e-9)
            nv = np.array([-t[1], t[0]])
            c = np.array(line.interpolate(sp).coords[0]) + side * (wdt / 2.0 - 1.15) * nv
            cp = Point(c)
            ok = (r % 100) < 62 and island.contains(cp) and roads_u.contains(cp.buffer(1.0)) \
                and min((cp.distance(q) for q in cross_pts), default=99.0) > 7.0 \
                and all(cp.distance(l2) > 6.0 for l2, _ in road_lines if l2 is not line)
            if ok:
                colour = ("white", "black", "silver", "silver", "white", "red", "blue", "black")[(r >> 8) % 8]
                add_car(mesh("cars_" + colour, "car_" + colour, "furniture"), mesh("cars_glass", "car_glass", "furniture"),
                        c[0], c[1], math.atan2(t[1], t[0]) + (math.pi if side < 0 else 0.0), r)
                cars.append([round(c[0], 2), round(c[1], 2)])
            sp += 5.9
    scene["cars"] = cars
    lamps = []
    cz = zone((-350.0, 140.0, -112.0, 66.0))                            # path lights on and around the campus
    for li, (line, wdt) in enumerate(walk_lines):
        if line.length < 14.0 or not cz.contains(line.centroid):
            continue
        k = 0
        for sp in np.arange(7.0, line.length - 4.0, 26.0):
            a, b = np.array(line.interpolate(sp - 0.5).coords[0]), np.array(line.interpolate(sp + 0.5).coords[0])
            t = (b - a) / max(np.linalg.norm(b - a), 1e-9)
            side = 1.0 if (k + li) % 2 else -1.0
            nv = side * np.array([-t[1], t[0]])
            c = np.array(line.interpolate(sp).coords[0]) + (wdt / 2.0 + 0.45) * nv
            k += 1
            cp = Point(c)
            if not island.contains(cp) or foot.buffer(1.0).contains(cp) or roads_u.contains(cp) \
                    or any(math.hypot(c[0] - q[0], c[1] - q[1]) < 14.0 for q in lamps):
                continue
            add_lamp(mesh("furniture_lamps", "lamp_grey", "furniture"), c[0], c[1], math.atan2(-nv[1], -nv[0]))
            lamps.append([round(c[0], 2), round(c[1], 2)])
    scene["lamps"] = lamps
    for line in seat_walls:                                             # low concrete seat walls
        pts = np.asarray(line.simplify(0.05).coords)
        if not island.contains(Point(pts[0])):
            continue
        for a, b in zip(pts[:-1], pts[1:]):
            if np.linalg.norm(b - a) > 0.05:
                add_beam(mesh("furniture_walls", "seatwall", "furniture"), (a[0], a[1], 0.23), (b[0], b[1], 0.23), 0.45, 0.46)

    # ---- mainland (Manhattan, Queens): land faces of the bounding box cut by the coastlines -------------------
    s, w_, n, e_ = 40.7480, -73.9640, 40.7740, -73.9380
    bx, by = W.to_local([s, s, n, n], [w_, e_, e_, w_])
    bbox = Polygon(np.column_stack([bx, by]))
    coast = [element_line(e) for e in els if e.get("tags", {}).get("natural") == "coastline"]
    faces = list(polygonize(unary_union([bbox.exterior] + [c for c in coast if c is not None])))
    cents = [b["geom"].representative_point() for b in solids]
    ctree = STRtree(cents)
    land = []
    for f in faces:
        rp = f.representative_point()
        if not bbox.contains(rp) or island.contains(rp) or f.area < 500.0:
            continue
        inside = sum(1 for i in ctree.query(f) if f.contains(cents[i]))
        if inside >= 5:
            land.append(f)
    land_u = unary_union(land)
    mfoot = unary_union([b["geom"] for b in solids if not island.intersects(b["geom"])])
    add_flat(mesh("ground_mainland"), land_u.difference(mfoot).simplify(0.2), 0.0)
    add_walls(mesh("seawall_mainland"), land_u, WATER_Z - 2.0, 0.0)

    # ---- bridges: deck slabs from man_made=bridge outlines -----------------------------------------------------
    bridges = []
    for e in els:
        t = e.get("tags", {})
        if t.get("man_made") == "bridge":
            g = element_polygon(e)
            if g is None:
                continue
            name = t.get("name", "")
            if "Queensboro" in name or "Koch" in name or "59th" in name or g.area > 15000.0:
                continue                             # built by bridge.py
            z0, z1 = 9.0, 11.5
            add_walls(mesh("bridge_deck"), g, z0, z1)
            add_flat(mesh("bridge_deck"), g, z1, up=True)
            add_flat(mesh("bridge_deck"), g, z0, up=False)
            bridges.append({"name": name, "area_m2": round(g.area), "z": [z0, z1]})
    scene["bridges"] = bridges

    # ---- trees: mapped trees, plus the lidar canopy where the map has none --------------------------------------
    blocked = unary_union([foot.buffer(1.5), bridge_zone.buffer(4.0)])
    lidar_trees = [t for t in sv.trees(blocked, island)
                   if not (SITE_2017[0] < t[0] < SITE_2017[1] and SITE_2017[2] < t[1] < SITE_2017[3])]
    lt = np.array([t[:2] for t in lidar_trees]) if lidar_trees else np.zeros((0, 2))
    taken = np.zeros(len(lt), bool)
    trees = []
    for e in els:
        if e["type"] != "node" or e.get("tags", {}).get("natural") != "tree":
            continue
        x, y = W.to_local([e["lat"]], [e["lon"]])
        x, y = float(x[0]), float(y[0])
        if not island.contains(Point(x, y)) or foot.contains(Point(x, y)):
            continue
        r = zlib.crc32(str(e["id"]).encode())
        h, rad = _num(e["tags"].get("height")), None
        if len(lt):
            d = np.hypot(lt[:, 0] - x, lt[:, 1] - y)
            near = d < 4.5
            if near.any():                                   # measured height and crown for a mapped tree
                k = int(np.argmin(d))
                h, rad = h or lidar_trees[k][2], lidar_trees[k][3]
                taken |= near
        if h is None:                                        # young campus and street trees
            h = 5.5 + 3.5 * ((r & 0xFFFF) / 65535.0)
        if rad is None:
            rad = 0.30 * h + 0.5 * (((r >> 16) & 0xFF) / 255.0)
        trees.append((x, y, h, rad, r))
    for k, (x, y, h, rad) in enumerate(lidar_trees):
        if not taken[k]:
            trees.append((x, y, h, rad, zlib.crc32(b"lidar%d" % k)))
    for x, y, h, rad, r in trees:
        rad = min(rad, 0.48 * h)
        zone_name, detail = ("campus", 2) if -360.0 < x < 170.0 else ("mid", 1) if x < 720.0 else ("far", 0)
        scene["trees"].append([round(x, 2), round(y, 2), round(h, 1), round(rad, 2)])
        add_tree(mesh("trees_crowns_" + zone_name, "trees_crowns", "vegetation"), mesh("trees_trunks"), x, y, h, rad, r, detail)

    # ---- benches ---------------------------------------------------------------------------------------------
    for e in els:
        if e["type"] != "node":
            continue
        t = e.get("tags", {})
        x, y = W.to_local([e["lat"]], [e["lon"]])
        x, y = float(x[0]), float(y[0])
        if not island.contains(Point(x, y)):
            continue
        if t.get("amenity") == "bench":
            # OSM direction is a compass bearing the sitter faces; the bench's long side is perpendicular to it
            comp = _num(t.get("direction")) if t.get("direction") else None
            north = W.north_dir()
            if comp is None:
                long_dir = 0.0
            else:
                b = math.radians(comp)
                face = math.cos(b) * north + math.sin(b) * np.array([north[1], -north[0]])
                long_dir = math.atan2(face[1], face[0]) + math.pi / 2.0
            scene["benches"].append([round(x, 2), round(y, 2), round(math.degrees(long_dir), 1)])
            add_box(mesh("furniture_benches"), x, y, 0.0, 0.45, 1.8, 0.5, long_dir)

    # ---- write ---------------------------------------------------------------------------------------------------
    def material_of(name):
        if name in meta:
            return meta[name]
        if name.startswith("bld_"):
            return "facade_" + name.split("_", 2)[2], "building"
        if name.startswith("roofs_"):
            return ("roof_light" if name.endswith("_light") else "roof_dark" if name.endswith("_dark") else "roof"), "building"
        if name.startswith("ground_"):
            return name, "ground"
        if name.startswith("seawall"):
            return "seawall", "ground"
        if name.startswith("trees_"):
            return name, "vegetation"
        if name.startswith("furniture_"):
            return "furniture", "furniture"
        return "bridge", "structure"

    for name in sorted(meshes):
        m = meshes[name]
        if not m.tris:
            continue
        T = m.write(OUT / (name + ".obj"), name)
        mat, cls = material_of(name)
        scene["meshes"].append({"name": name, "file": name + ".obj", "material": mat, "stencil": STENCIL[cls], "tris": T})
    # heights of the detailed models (sloped roofs, canopies, bridge decks and piers; the open truss is left out)
    detail = [m for n, m in meshes.items() if n.startswith("campus_") or n in ("bridge_road", "bridge_piers")]
    hr = height_raster(detail)
    np.savez_compressed(OUT / "detail_heights.npz", **hr)
    scene["detail_heights"] = {"file": "detail_heights.npz", "res": hr["res"], "x0": hr["x0"], "y0": hr["y0"],
                               "shape": list(hr["z"].shape), "cells": int(np.isfinite(hr["z"]).sum())}
    scene["facades"] = FACADES
    scene["frame"] = {"lat0": W.LAT0, "lon0": W.LON0, "axis_angle_deg": math.degrees(W.AXIS_ANGLE),
                      "note": "x along the island axis, y towards Manhattan, z up, metres; UE = (100x, -100y, 100z) cm"}
    scene["water_z"] = WATER_Z
    scene["island_extent"] = [float(v) for v in island.bounds]
    (OUT / "scene.json").write_text(json.dumps(scene))

    on = [b for b in scene["buildings"] if b["on_island"]]
    print("meshes %d, triangles %d" % (len(scene["meshes"]), sum(m["tris"] for m in scene["meshes"])))
    for m in scene["meshes"]:
        print("  %-28s %7d tris  material %-18s stencil %d" % (m["name"], m["tris"], m["material"], m["stencil"]))
    print("buildings: %d solids (%d measured from lidar, %d default height); %d records on the island"
          % (len(solids), n_measured, n_default, len(on)))
    print("ground areas (m2): " + " ".join("%s %.0f" % (k, g.area) for k, g in part.items() if not g.is_empty)
          + " | island %.0f | mainland %.0f in %d faces" % (island.area, land_u.area, len(land)))
    print("trees %d (%d from lidar only), benches %d, cars %d, lamps %d, bridges %s"
          % (len(scene["trees"]), int((~taken).sum()), len(scene["benches"]), len(cars), len(lamps), bridges))
    print("island extent x %.0f..%.0f, y %.0f..%.0f" % (island.bounds[0], island.bounds[2], island.bounds[1], island.bounds[3]))


if __name__ == "__main__":
    main()
