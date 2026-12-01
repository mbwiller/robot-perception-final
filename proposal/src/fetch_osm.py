"""Fetch Roosevelt Island geometry from OpenStreetMap (Overpass API) once and cache it.

Buildings (footprints + height tags), walkways, and the island outline. OSM's NYC
buildings were imported from the city's open Building Footprints dataset, so the
heights are the city's roof heights. Data (c) OpenStreetMap contributors, ODbL.

Usage:  python3 fetch_osm.py            (writes ../data/roosevelt_island_osm.json)
"""
import json
import pathlib
import sys

import requests

OUT = pathlib.Path(__file__).resolve().parent.parent / "data" / "roosevelt_island_osm.json"
# south, west, north, east
BBOX = (40.7480, -73.9640, 40.7740, -73.9380)
QUERY = f"""
[out:json][timeout:90];
(
  way["building"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
  relation["building"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
  way["highway"~"footway|pedestrian|path|steps|living_street|residential|service|cycleway|tertiary|secondary"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
  way["place"~"island|islet"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
  relation["place"~"island|islet"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
  way["natural"="coastline"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
  way["leisure"="park"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
  way["man_made"="bridge"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});
);
out geom;
"""
ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]


def main() -> int:
    for url in ENDPOINTS:
        try:
            r = requests.post(url, data={"data": QUERY}, timeout=120,
                              headers={"User-Agent": "course-project-map-figure/1.0"})
            r.raise_for_status()
            data = r.json()
        except Exception as exc:  # try the next mirror
            print(f"{url}: {type(exc).__name__}: {str(exc)[:120]}")
            continue
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(data))
        els = data.get("elements", [])
        kinds = {}
        for e in els:
            t = e.get("tags", {})
            k = ("building" if "building" in t else "highway" if "highway" in t else
                 "island" if "place" in t else "coast" if t.get("natural") == "coastline" else
                 "park" if t.get("leisure") == "park" else "other")
            kinds[k] = kinds.get(k, 0) + 1
        print(f"OK from {url}: {len(els)} elements {kinds} -> {OUT} ({OUT.stat().st_size/1e6:.2f} MB)")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
