"""Fetch public survey data for the island and resample it into the model frame (see world.py).

    lidar   Airborne lidar of New York City (public domain), read from the public Entwine point tiles: the 2017
            city topobathymetric survey (NOAA Digital Coast 9306; the campus academic buildings and The House are
            in it, the hotel and Verizon are not) or the 2014 USGS post-Sandy survey (before the campus).
            Written as rasters on a regular grid: highest return, lowest ground return, point count and the number
            of points that are one of several returns (high over trees, low over roofs).
            -> geo/data/lidar_<year>.npz
    ortho   New York State orthoimagery (public domain), from the state's ArcGIS map service.
            -> geo/data/ortho_<name>.jpg plus a json sidecar with the window and resolution

Both are used as reference for roof steps, tree positions and ground layout; neither is needed at run time.

Usage:  .venv/bin/python geo/fetch_open_data.py lidar [2017|2014]
        .venv/bin/python geo/fetch_open_data.py ortho [name x0 x1 y0 y1 metres_per_pixel [layer]]
"""
import io
import json
import math
import pathlib
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import requests

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "world"))
import world as W  # noqa: E402

DATA = HERE / "data"
UA = {"User-Agent": "geo-fetch/1.0"}
R_MERC = 6378137.0
LIDAR = {"2017": ("https://noaa-nos-coastal-lidar-pds.s3.amazonaws.com/entwine/geoid18/9306", "utm18", 10),
         "2014": ("https://s3-us-west-2.amazonaws.com/usgs-lidar-public/NY_NewYorkCity", "merc", 10)}
ORTHO = "https://orthos.its.ny.gov/arcgis/rest/services/wms/Latest/MapServer/export"
WINDOW = (-900.0, 2420.0, -230.0, 230.0)          # model-frame x0, x1, y0, y1 covering the island


def merc_to_local(X, Y):
    lon = np.degrees(np.asarray(X) / R_MERC)
    lat = np.degrees(np.arctan(np.sinh(np.asarray(Y) / R_MERC)))
    return W.to_local(lat, lon)


def local_to_merc(x, y):
    c, s = math.cos(W.AXIS_ANGLE), math.sin(W.AXIS_ANGLE)
    e, n = c * np.asarray(x) - s * np.asarray(y), s * np.asarray(x) + c * np.asarray(y)
    lon, lat = W.LON0 + e / W.M_PER_DEG_LON, W.LAT0 + n / W.M_PER_DEG_LAT
    return R_MERC * np.radians(lon), R_MERC * np.log(np.tan(np.pi / 4.0 + np.radians(lat) / 2.0))


def _tm(lat, lon, lon0=-75.0, inverse_of=None):
    """Transverse Mercator on GRS80, UTM zone 18N (Krueger series). Forward: (lat, lon) -> (E, N)."""
    a, f = 6378137.0, 1.0 / 298.257222101
    n = f / (2.0 - f)
    A = a / (1.0 + n) * (1.0 + n ** 2 / 4.0 + n ** 4 / 64.0)
    al = (n / 2.0 - 2.0 * n ** 2 / 3.0 + 5.0 * n ** 3 / 16.0, 13.0 * n ** 2 / 48.0 - 3.0 * n ** 3 / 5.0, 61.0 * n ** 3 / 240.0)
    be = (n / 2.0 - 2.0 * n ** 2 / 3.0 + 37.0 * n ** 3 / 96.0, n ** 2 / 48.0 + n ** 3 / 15.0, 17.0 * n ** 3 / 480.0)
    de = (2.0 * n - 2.0 * n ** 2 / 3.0 - 2.0 * n ** 3, 7.0 * n ** 2 / 3.0 - 8.0 * n ** 3 / 5.0, 56.0 * n ** 3 / 15.0)
    k0, fe = 0.9996, 500000.0
    if inverse_of is None:
        phi, lam = np.radians(lat), np.radians(np.asarray(lon) - lon0)
        s2 = 2.0 * math.sqrt(n) / (1.0 + n)
        t = np.sinh(np.arctanh(np.sin(phi)) - s2 * np.arctanh(s2 * np.sin(phi)))
        xi, eta = np.arctan2(t, np.cos(lam)), np.arctanh(np.sin(lam) / np.sqrt(1.0 + t * t))
        E = fe + k0 * A * (eta + sum(al[j] * np.cos(2 * (j + 1) * xi) * np.sinh(2 * (j + 1) * eta) for j in range(3)))
        N = k0 * A * (xi + sum(al[j] * np.sin(2 * (j + 1) * xi) * np.cosh(2 * (j + 1) * eta) for j in range(3)))
        return E, N
    E, N = inverse_of
    xi, eta = np.asarray(N) / (k0 * A), (np.asarray(E) - fe) / (k0 * A)
    xi2 = xi - sum(be[j] * np.sin(2 * (j + 1) * xi) * np.cosh(2 * (j + 1) * eta) for j in range(3))
    eta2 = eta - sum(be[j] * np.cos(2 * (j + 1) * xi) * np.sinh(2 * (j + 1) * eta) for j in range(3))
    chi = np.arcsin(np.sin(xi2) / np.cosh(eta2))
    phi = chi + sum(de[j] * np.sin(2 * (j + 1) * chi) for j in range(3))
    return np.degrees(phi), lon0 + np.degrees(np.arctan2(np.sinh(eta2), np.cos(xi2)))


def utm_to_local(E, N):
    lat, lon = _tm(None, None, inverse_of=(E, N))
    return W.to_local(lat, lon)


def local_to_utm(x, y):
    c, s = math.cos(W.AXIS_ANGLE), math.sin(W.AXIS_ANGLE)
    e, n = c * np.asarray(x) - s * np.asarray(y), s * np.asarray(x) + c * np.asarray(y)
    return _tm(W.LAT0 + n / W.M_PER_DEG_LAT, W.LON0 + e / W.M_PER_DEG_LON)


# ---------------------------------------------------------------------------------------------------------------
def lidar(year="2017", window=WINDOW, res=0.5):
    import laspy
    from shapely.geometry import Polygon, box

    EPT, crs, depth = LIDAR[year]
    to_local_xy, from_local_xy = (utm_to_local, local_to_utm) if crs == "utm18" else (merc_to_local, local_to_merc)
    x0, x1, y0, y1 = window
    cx, cy = from_local_xy([x0, x1, x1, x0], [y0, y0, y1, y1])
    region = Polygon(np.column_stack([cx, cy])).buffer(5.0)
    meta = requests.get(EPT + "/ept.json", headers=UA, timeout=60).json()
    b = meta["bounds"]
    size = b[3] - b[0]

    def bounds(key):
        d, i, j, k = key
        s = size / (1 << d)
        return b[0] + i * s, b[1] + j * s, b[2] + k * s, s

    hier = {}

    def load(key):
        name = "%d-%d-%d-%d" % key
        h = requests.get("%s/ept-hierarchy/%s.json" % (EPT, name), headers=UA, timeout=60).json()
        for k, n in h.items():
            kk = tuple(int(v) for v in k.split("-"))
            bx, by, bz, s = bounds(kk)
            if kk[0] > depth or not region.intersects(box(bx, by, bx + s, by + s)):
                continue
            if n == -1:
                if kk != key:
                    load(kk)
            else:
                hier[kk] = n

    load((0, 0, 0, 0))
    keys = sorted(hier)
    print("lidar: %d tiles to depth %d, %d points before clipping" % (len(keys), depth, sum(hier.values())))

    nx, ny = int(round((x1 - x0) / res)), int(round((y1 - y0) / res))
    top = np.full(ny * nx, -np.inf, np.float32)
    ground = np.full(ny * nx, np.inf, np.float32)
    count = np.zeros(ny * nx, np.int32)
    multi = np.zeros(ny * nx, np.int32)
    tsum, tn = 0.0, 0

    def fetch(key):
        for attempt in range(4):
            try:
                r = requests.get("%s/ept-data/%d-%d-%d-%d.laz" % ((EPT,) + key), headers=UA, timeout=120)
                r.raise_for_status()
                las = laspy.read(io.BytesIO(r.content))
                return (np.asarray(las.x), np.asarray(las.y), np.asarray(las.z), np.asarray(las.classification),
                        np.asarray(las.number_of_returns), np.asarray(las.gps_time))
            except Exception as exc:                           # network hiccup: try again
                err = exc
        raise err

    with ThreadPoolExecutor(8) as pool:
        for n_done, (X, Y, Z, C, NR, T) in enumerate(pool.map(fetch, keys)):
            x, y = to_local_xy(X, Y)
            i, j = np.floor((x - x0) / res).astype(int), np.floor((y - y0) / res).astype(int)
            ok = (i >= 0) & (i < nx) & (j >= 0) & (j < ny) & (C != 7) & (C != 18)
            idx, z = (j * nx + i)[ok], Z[ok].astype(np.float32)
            np.maximum.at(top, idx, z)
            g = C[ok] == 2
            np.minimum.at(ground, idx[g], z[g])
            np.add.at(count, idx, 1)
            np.add.at(multi, idx, (NR[ok] > 1).astype(np.int32))
            tsum, tn = tsum + float(T[ok].sum()), tn + int(ok.sum())
            if n_done % 100 == 0:
                print("  %d / %d tiles" % (n_done, len(keys)), flush=True)
    top[~np.isfinite(top)] = np.nan
    ground[~np.isfinite(ground)] = np.nan
    out = DATA / ("lidar_%s.npz" % year)
    np.savez_compressed(out, top=top.reshape(ny, nx), ground=ground.reshape(ny, nx), count=count.reshape(ny, nx),
                        multi=multi.reshape(ny, nx), x0=x0, y0=y0, res=res, mean_gps_time=tsum / max(tn, 1))
    print("lidar: %d points kept, %.1f per m2, mean gps time %.0f -> %s"
          % (tn, tn / ((x1 - x0) * (y1 - y0)), tsum / max(tn, 1), out))


# ---------------------------------------------------------------------------------------------------------------
def ortho(name="island", window=WINDOW, mpp=0.3, layer=None):
    """Aerial image resampled so that pixel (col, row) is model (x0 + col * mpp, y1 - row * mpp): x to the right,
    y up, like a map of the model frame."""
    import cv2

    x0, x1, y0, y1 = window
    nx, ny = int(round((x1 - x0) / mpp)), int(round((y1 - y0) / mpp))
    gx, gy = np.meshgrid(x0 + (np.arange(nx) + 0.5) * mpp, y1 - (np.arange(ny) + 0.5) * mpp)
    MX, MY = local_to_merc(gx, gy)
    scale = 1.0 / math.cos(math.radians(W.LAT0))              # mercator units per metre here
    step = mpp * scale * 0.9                                   # source pixel, a little finer than the target
    bx0, bx1, by0, by1 = MX.min() - 4 * step, MX.max() + 4 * step, MY.min() - 4 * step, MY.max() + 4 * step
    sw, sh = int(math.ceil((bx1 - bx0) / step)), int(math.ceil((by1 - by0) / step))
    src = np.zeros((sh, sw, 3), np.uint8)
    T = 2048
    jobs = [(c, r) for r in range(0, sh, T) for c in range(0, sw, T)]
    corners = np.column_stack([MX[::64, ::64].ravel(), MY[::64, ::64].ravel()])

    def fetch(job):
        c, r = job
        w, h = min(T, sw - c), min(T, sh - r)
        ex0, ey1 = bx0 + c * step, by1 - r * step
        ex1, ey0 = ex0 + w * step, ey1 - h * step
        inside = (corners[:, 0] > ex0 - 50) & (corners[:, 0] < ex1 + 50) & (corners[:, 1] > ey0 - 50) & (corners[:, 1] < ey1 + 50)
        if not inside.any():
            return job, None
        p = {"bbox": "%f,%f,%f,%f" % (ex0, ey0, ex1, ey1), "bboxSR": 3857, "imageSR": 3857, "size": "%d,%d" % (w, h),
             "format": "jpg", "f": "image"}
        if layer is not None:
            p["layers"] = "show:%s" % layer
        for attempt in range(4):
            try:
                resp = requests.get(ORTHO, params=p, headers=UA, timeout=180)
                resp.raise_for_status()
                img = cv2.imdecode(np.frombuffer(resp.content, np.uint8), cv2.IMREAD_COLOR)
                if img is not None and img.shape[:2] == (h, w):
                    return job, img
            except Exception:
                pass
        raise RuntimeError("ortho tile failed at %s" % (job,))

    with ThreadPoolExecutor(4) as pool:
        for (c, r), img in pool.map(fetch, jobs):
            if img is not None:
                src[r:r + img.shape[0], c:c + img.shape[1]] = img
    mapx = ((MX - bx0) / step - 0.5).astype(np.float32)
    mapy = ((by1 - MY) / step - 0.5).astype(np.float32)
    out = cv2.remap(src, mapx, mapy, cv2.INTER_LINEAR)
    path = DATA / ("ortho_%s.jpg" % name)
    cv2.imwrite(str(path), out, [cv2.IMWRITE_JPEG_QUALITY, 92])
    (DATA / ("ortho_%s.json" % name)).write_text(json.dumps({"x0": x0, "x1": x1, "y0": y0, "y1": y1, "mpp": mpp,
                                                             "layer": layer, "source": ORTHO}))
    print("ortho: %d x %d px at %.2f m -> %s" % (nx, ny, mpp, path))


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "lidar":
        lidar(sys.argv[2] if len(sys.argv) > 2 else "2017")
    elif what == "ortho":
        a = sys.argv[2:]
        if a:
            ortho(a[0], tuple(float(v) for v in a[1:5]), float(a[5]), a[6] if len(a) > 6 else None)
        else:
            ortho()
    else:
        sys.exit(__doc__)
