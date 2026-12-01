"""Fetch Roosevelt Island geometry from OpenStreetMap (Overpass API) once and cache it.

Richer than proposal/src/fetch_osm.py: also building parts, trees, land cover, barriers, street furniture,
the tramway and bridge structures, so the Unreal scene and the Python world are built from one extract.
Data (c) OpenStreetMap contributors, ODbL.

Usage:  .venv/bin/python geo/fetch_osm.py      (writes geo/data/roosevelt_island_osm_v2.json)
"""
import json
import pathlib
import sys

import requests

OUT = pathlib.Path(__file__).resolve().parent / "data" / "roosevelt_island_osm_v2.json"
BBOX = (40.7480, -73.9640, 40.7740, -73.9380)          # south, west, north, east (same as the proposal)
B = "(%s,%s,%s,%s)" % BBOX
KEYS = ["building", "building:part", "highway", "natural", "landuse", "leisure", "barrier", "amenity", "man_made",
        "aerialway", "railway", "bridge", "waterway", "place", "tourism", "historic", "golf", "power", "area:highway"]
QUERY = "[out:json][timeout:180];\n(\n" + "".join('  nwr["%s"]%s;\n' % (k, B) for k in KEYS) + ");\nout geom;\n"
ENDPOINTS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
             "https://overpass.private.coffee/api/interpreter"]


def main():
    for url in ENDPOINTS:
        try:
            r = requests.post(url, data={"data": QUERY}, timeout=240, headers={"User-Agent": "osm-geometry-fetch/1.0"})
            r.raise_for_status()
            data = r.json()
        except Exception as exc:
            print("%s: %s: %s" % (url, type(exc).__name__, str(exc)[:120]))
            continue
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(data))
        els = data.get("elements", [])
        kinds = {}
        for e in els:
            kinds[e["type"]] = kinds.get(e["type"], 0) + 1
        print("OK from %s: %d elements %s -> %s (%.2f MB)" % (url, len(els), kinds, OUT, OUT.stat().st_size / 1e6))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
