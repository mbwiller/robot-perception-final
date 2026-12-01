"""Measured shape from the public surveys fetched by fetch_open_data.py, in the model frame.

    Survey.massing(footprint)   stepped volumes of a building from the 2017 lidar: its real setbacks, wings and roof
                                plant instead of one extrusion of the footprint
    Survey.trees(...)           tree positions, heights and crown radii from the lidar canopy
    Survey.tone(geom)           brightness of the aerial image over a polygon (for roof and ground classes)

Heights are above the ground beside each building, so they sit on the model's flat z = 0 ground."""
import json
import pathlib

import cv2
import numpy as np
from scipy import ndimage as ndi
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union
from shapely.validation import make_valid

DATA = pathlib.Path(__file__).resolve().parent / "data"


def _polys(g):
    if g is None or g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    return [p for p in getattr(g, "geoms", []) if isinstance(p, Polygon) and not p.is_empty]


def _nearest_fill(a):
    bad = ~np.isfinite(a)
    if not bad.any():
        return a
    idx = ndi.distance_transform_edt(bad, return_distances=False, return_indices=True)
    return a[tuple(idx)]


class Survey:
    def __init__(self, year="2017"):
        d = np.load(DATA / ("lidar_%s.npz" % year))
        self.x0, self.y0, self.res = float(d["x0"]), float(d["y0"]), float(d["res"])
        self.top = d["top"].astype(np.float32)
        self.count, self.multi = d["count"], d["multi"]
        self.ny, self.nx = self.top.shape
        g = d["ground"].astype(np.float32)
        self.ground = ndi.median_filter(_nearest_fill(g), 9)                   # bare-earth surface, holes filled
        self.ortho = None
        meta = DATA / "ortho_island.json"
        if meta.exists():
            self.ortho_meta = json.loads(meta.read_text())
            self.ortho = cv2.imread(str(DATA / "ortho_island.jpg"))

    # ---- raster helpers ---------------------------------------------------------------------------------------
    def _window(self, bounds, pad):
        i0 = max(0, int((bounds[0] - pad - self.x0) / self.res))
        i1 = min(self.nx, int((bounds[2] + pad - self.x0) / self.res) + 1)
        j0 = max(0, int((bounds[1] - pad - self.y0) / self.res))
        j1 = min(self.ny, int((bounds[3] + pad - self.y0) / self.res) + 1)
        return i0, i1, j0, j1

    def _mask(self, geom, win):
        i0, i1, j0, j1 = win
        m = np.zeros((j1 - j0, i1 - i0), np.uint8)
        for p in _polys(geom):
            for ring, v in [(p.exterior, 1)] + [(r, 0) for r in p.interiors]:
                P = np.asarray(ring.coords)
                cv2.fillPoly(m, [np.round(np.column_stack([(P[:, 0] - self.x0) / self.res - i0 - 0.5,
                                                           (P[:, 1] - self.y0) / self.res - j0 - 0.5])).astype(np.int32)], v)
        return m.astype(bool)

    def _vector(self, mask, win, tol=0.6):
        """Raster mask -> polygons (with holes) in model coordinates."""
        i0, _, j0, _ = win
        cnt, hier = cv2.findContours(mask.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        if hier is None:
            return Polygon()
        out = []

        def ring(c):
            return np.column_stack([self.x0 + (c[:, 0, 0] + i0 + 0.5) * self.res, self.y0 + (c[:, 0, 1] + j0 + 0.5) * self.res])

        for k, c in enumerate(cnt):
            if hier[0][k][3] != -1 or len(c) < 3:
                continue
            holes, h = [], hier[0][k][2]
            while h != -1:
                if len(cnt[h]) >= 3:
                    holes.append(ring(cnt[h]))
                h = hier[0][h][0]
            p = make_valid(Polygon(ring(c), holes)).buffer(self.res * 0.5, join_style=2)
            out.append(p)
        g = unary_union(out).simplify(tol)
        return g if g.is_valid else make_valid(g)

    def ground_beside(self, geom):
        win = self._window(geom.bounds, 10.0)
        m = self._mask(geom, win)
        ring = ndi.binary_dilation(m, iterations=int(8.0 / self.res)) & ~ndi.binary_dilation(m, iterations=int(2.5 / self.res))
        i0, i1, j0, j1 = win
        g = self.ground[j0:j1, i0:i1]
        return float(np.median(g[ring])) if ring.any() else float(np.median(g))

    # ---- buildings --------------------------------------------------------------------------------------------
    def massing(self, geom, osm_h=None, min_step=2.0, min_area=10.0, base=None, cap=False):
        """Stepped volumes [(polygon, z_bottom, z_top)] for a footprint, lowest first; each volume stands on the one
        below. None when the survey does not show the building (too few returns, or built after 2017). cap: drop
        returns far above the mapped height (a bridge overhead)."""
        win = self._window(geom.bounds, 2.0)
        i0, i1, j0, j1 = win
        if i1 - i0 < 4 or j1 - j0 < 4:
            return None
        m = self._mask(geom, win)
        if m.sum() * self.res ** 2 < 12.0:
            return None
        g0 = self.ground_beside(geom) if base is None else base
        h = self.top[j0:j1, i0:i1] - g0
        ok = np.isfinite(h)
        if cap and osm_h:
            ok &= h < 1.6 * osm_h + 8.0
        elif cap:
            return None
        if (ok & m).sum() < 0.5 * m.sum():
            return None
        h = ndi.median_filter(_nearest_fill(np.where(ok, h, np.nan)), 3)
        h = ndi.grey_dilation(h, size=3)                         # roof edges: wall hits read low, grow roofs one cell
        inside = h[m]
        p90 = float(np.percentile(inside, 90))
        if p90 < 2.5 or (osm_h and p90 < 0.5 * osm_h):
            return None
        # levels: peaks of the height histogram, at least min_step apart
        cell = self.res ** 2
        hi = float(inside.max()) + 1.0
        hist, edges = np.histogram(inside[inside >= 2.5], bins=np.arange(2.5, hi + 0.5, 0.5))
        sm = ndi.uniform_filter1d(hist.astype(float), 3)
        levels = []
        for k in np.argsort(-sm):
            if sm[k] * cell * 3 < min_area:
                break
            z = 0.5 * (edges[k] + edges[k + 1])
            if all(abs(z - l) >= max(min_step, 0.035 * z) for l in levels):
                levels.append(z)
        if not levels:
            return None
        levels = np.array(sorted(levels))
        lev = np.argmin(np.abs(h[..., None] - levels[None, None, :]), axis=2)
        lev = np.where(h < 2.5, -1, lev)
        lev = ndi.median_filter(lev, 5)
        # exact height of each level: median of its cells
        zs = [float(np.median(h[m & (lev == k)])) if (m & (lev == k)).sum() else float(levels[k]) for k in range(len(levels))]
        out, below, band = [], None, geom.difference(geom.buffer(-1.3, join_style=2))
        z_prev = 0.0
        for k in range(len(levels)):
            s = m & (lev >= k)
            lab, n = ndi.label(s)
            if n:
                area = ndi.sum(s, lab, np.arange(1, n + 1)) * cell
                s = np.isin(lab, 1 + np.flatnonzero(area >= min_area))
            s = ndi.binary_fill_holes(s) & (m & (lev >= k) | ~ndi.binary_dilation(~s, iterations=2))
            if not s.any() or zs[k] <= z_prev + 0.3:
                continue
            if k == 0 and s.sum() > 0.93 * m.sum():
                p = geom                                          # the whole footprint: keep its exact outline
            else:
                p = self._vector(s, win)
                p = unary_union([p, band.intersection(p.buffer(1.3, join_style=2))]).intersection(geom)   # flush walls
                p = p.buffer(0.3, join_style=2).buffer(-0.3, join_style=2)
            if below is not None:
                p = p.intersection(below)
            p = unary_union([q for q in _polys(p if p.is_valid else make_valid(p)) if q.area >= min_area])
            if p.is_empty:
                continue
            out.append((p, z_prev, zs[k]))
            below, z_prev = p, zs[k]
        return out or None

    # ---- trees ------------------------------------------------------------------------------------------------
    def trees(self, exclude, island, min_h=4.0, max_h=34.0, spacing=5.0):
        """Tree tops from the canopy height model: [(x, y, height, crown radius)]. `exclude` is a geometry where
        nothing is reported (buildings, bridges); `island` limits the search."""
        f = int(round(1.0 / self.res))                           # work at 1 m
        ny, nx = self.ny // f * f, self.nx // f * f
        blk = lambda a, fn: fn(fn(a[:ny, :nx].reshape(ny // f, f, nx // f, f), 3), 1)
        with np.errstate(all="ignore"):
            top = blk(np.where(np.isfinite(self.top), self.top, -np.inf), np.max)
        grd = blk(self.ground, np.mean)
        cnt, mul = blk(self.count, np.sum), blk(self.multi, np.sum)
        chm = np.where(np.isfinite(top), top - grd, 0.0)
        rough = mul / np.maximum(cnt, 1)                         # share of returns that are one of several
        res = self.res * f
        keep = np.zeros(chm.shape, np.uint8)
        for geom, v in ((island, 1), (exclude, 0)):
            for p in _polys(geom):
                P = np.asarray(p.exterior.coords)
                cv2.fillPoly(keep, [np.round(np.column_stack([(P[:, 0] - self.x0) / res - 0.5, (P[:, 1] - self.y0) / res - 0.5])).astype(np.int32)], v)
        veg = (keep > 0) & (chm >= min_h) & (chm <= max_h) & (ndi.uniform_filter(rough, 3) > 0.12)
        veg = ndi.binary_opening(veg, iterations=1)
        c = ndi.gaussian_filter(np.where(veg, chm, 0.0), 1.2)
        size = int(round(spacing / res)) | 1
        peak = (c == ndi.maximum_filter(c, size=size)) & veg & (c >= min_h * 0.8)
        js, is_ = np.nonzero(peak)
        lab, _ = ndi.label(veg)
        dist = ndi.distance_transform_edt(veg) * res
        out = []
        for j, i in zip(js, is_):
            hgt = float(chm[max(0, j - 1):j + 2, max(0, i - 1):i + 2].max())
            r = float(np.clip(max(dist[j, i] * 0.9, 0.22 * hgt), 1.2, 0.5 * hgt + 1.0))
            out.append((self.x0 + (i + 0.5) * res, self.y0 + (j + 0.5) * res, hgt, r))
        return out

    # ---- aerial image -----------------------------------------------------------------------------------------
    def tone(self, geom):
        """(median luminance 0..1, warmth = median of (R - B) / 255) of the aerial image over a polygon, or None."""
        if self.ortho is None or geom.is_empty:
            return None
        m = self.ortho_meta
        b = geom.bounds
        c0, c1 = int((b[0] - m["x0"]) / m["mpp"]), int((b[2] - m["x0"]) / m["mpp"]) + 1
        r0, r1 = int((m["y1"] - b[3]) / m["mpp"]), int((m["y1"] - b[1]) / m["mpp"]) + 1
        if c0 < 0 or r0 < 0 or c1 > self.ortho.shape[1] or r1 > self.ortho.shape[0] or c1 - c0 < 2 or r1 - r0 < 2:
            return None
        mask = np.zeros((r1 - r0, c1 - c0), np.uint8)
        for p in _polys(geom):
            P = np.asarray(p.exterior.coords)
            cv2.fillPoly(mask, [np.round(np.column_stack([(P[:, 0] - m["x0"]) / m["mpp"] - c0, (m["y1"] - P[:, 1]) / m["mpp"] - r0])).astype(np.int32)], 1)
        px = self.ortho[r0:r1, c0:c1][mask > 0].astype(np.float32) / 255.0
        if len(px) < 4:
            return None
        lum = 0.114 * px[:, 0] + 0.587 * px[:, 1] + 0.299 * px[:, 2]
        return float(np.median(lum)), float(np.median(px[:, 2] - px[:, 0]))

    def ground_cover(self, region, res=2.0):
        """Split a ground region with no map class into (green, paved) by the aerial image: lawns and bare soil are
        warmer than pavement. The image is from winter and has shadows, so this is coarse and only used far from the
        campus."""
        if self.ortho is None or region.is_empty:
            return Polygon(), region
        m = self.ortho_meta
        f = max(1, int(round(res / m["mpp"])))
        img = cv2.resize(self.ortho, (self.ortho.shape[1] // f, self.ortho.shape[0] // f), interpolation=cv2.INTER_AREA).astype(np.float32)
        img = cv2.GaussianBlur(img, (0, 0), 1.0)
        b, g, r = img[..., 0], img[..., 1], img[..., 2]
        lum = (0.114 * b + 0.587 * g + 0.299 * r) / 255.0
        warm = ((r - b) / 255.0 > 0.045) | ((g - 0.5 * (r + b)) / 255.0 > 0.02)
        green = warm & (lum > 0.16) & (lum < 0.72)
        green = cv2.morphologyEx(green.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        green = cv2.morphologyEx(green, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        mpp = m["mpp"] * f
        cnt, hier = cv2.findContours(green, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        polys = []
        if hier is not None:
            for k, c in enumerate(cnt):
                if hier[0][k][3] != -1 or len(c) < 3:
                    continue
                holes, h = [], hier[0][k][2]
                while h != -1:
                    if len(cnt[h]) >= 3:
                        holes.append(np.column_stack([m["x0"] + (cnt[h][:, 0, 0] + 0.5) * mpp, m["y1"] - (cnt[h][:, 0, 1] + 0.5) * mpp]))
                    h = hier[0][h][0]
                p = Polygon(np.column_stack([m["x0"] + (c[:, 0, 0] + 0.5) * mpp, m["y1"] - (c[:, 0, 1] + 0.5) * mpp]), holes)
                if p.area >= 60.0:
                    polys.append(make_valid(p))
        gr = unary_union(polys).buffer(mpp * 0.5).simplify(1.0).intersection(region) if polys else Polygon()
        return gr, region.difference(gr)
