"""Mesh accumulator and primitives shared by the scene builders (build_meshes.py, bridge.py, campus.py).

Everything is in the model frame (x along the island axis, y towards Manhattan, z up, metres). Triangles are wound
counter-clockwise seen from outside, so the right-hand normal points out of the solid.

A height can be a number, a plane (c, a, b) meaning z = c + a*x + b*y, or a function of an (N, 2) array."""
import math

import mapbox_earcut as earcut
import numpy as np
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.polygon import orient
from shapely.validation import make_valid


class Mesh:
    """Unindexed triangles with per-corner uv and normals."""

    def __init__(self):
        self.P, self.UV, self.N = [], [], []

    def add(self, pts, uvs, normal):
        """pts (T, 3, 3), uvs (T, 3, 2), normal (3,), (T, 3) per triangle, or (T, 3, 3) per corner."""
        pts = np.asarray(pts, float).reshape(-1, 3, 3)
        if not len(pts):
            return
        nrm = np.asarray(normal, float)
        if nrm.ndim == 2:
            nrm = nrm[:, None, :]
        self.P.append(pts)
        self.UV.append(np.asarray(uvs, float).reshape(-1, 3, 2))
        self.N.append(np.broadcast_to(nrm, (len(pts), 3, 3)).copy())

    @property
    def tris(self):
        return sum(len(p) for p in self.P)

    def arrays(self):
        """(P, UV, N) with zero-area triangles removed."""
        P, UV, N = np.concatenate(self.P), np.concatenate(self.UV), np.concatenate(self.N)
        area = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
        keep = area > 1e-7
        return P[keep], UV[keep], N[keep]

    def write(self, path, comment):
        P, UV, N = self.arrays()
        T = len(P)
        with open(path, "w") as f:
            f.write("# %s\n# model frame: x along the island axis, y towards Manhattan, z up, metres\n" % comment)
            np.savetxt(f, P.reshape(-1, 3), fmt="v %.3f %.3f %.3f")
            np.savetxt(f, UV.reshape(-1, 2), fmt="vt %.3f %.3f")
            np.savetxt(f, N.reshape(-1, 3), fmt="vn %.4f %.4f %.4f")
            i = np.arange(T) * 3 + 1
            rows = np.column_stack([i, i, i, i + 1, i + 1, i + 1, i + 2, i + 2, i + 2])
            np.savetxt(f, rows, fmt="f %d/%d/%d %d/%d/%d %d/%d/%d")
        return T


# ----------------------------------------------------------------------------------------------------------------
# Heights
# ----------------------------------------------------------------------------------------------------------------
def plane3(p1, z1, p2, z2, p3, z3):
    """Plane (c, a, b) through three (x, y) points with the given heights."""
    A = np.array([[1.0, p1[0], p1[1]], [1.0, p2[0], p2[1]], [1.0, p3[0], p3[1]]])
    return tuple(np.linalg.solve(A, np.array([z1, z2, z3], float)))


def zf(spec):
    """Height spec -> function of an (N, 2) array."""
    if callable(spec):
        return spec
    if isinstance(spec, (tuple, list, np.ndarray)):
        c, a, b = spec
        return lambda xy: c + a * np.asarray(xy)[:, 0] + b * np.asarray(xy)[:, 1]
    return lambda xy: np.full(len(xy), float(spec))


def zmax(spec, geom):
    """Largest height of a spec over a geometry's vertices."""
    pts = np.vstack([np.asarray(p.exterior.coords) for p in polys(geom)])
    return float(zf(spec)(pts).max())


# ----------------------------------------------------------------------------------------------------------------
# Polygons
# ----------------------------------------------------------------------------------------------------------------
def polys(geom):
    """Flatten any geometry into a list of clean, CCW-oriented polygons."""
    if geom is None or geom.is_empty:
        return []
    if not geom.is_valid:
        geom = make_valid(geom)
    if isinstance(geom, Polygon):
        parts = [geom]
    elif hasattr(geom, "geoms"):
        parts = [g for g in geom.geoms if isinstance(g, (Polygon, MultiPolygon))]
        parts = [p for g in parts for p in (g.geoms if isinstance(g, MultiPolygon) else [g])]
    else:
        parts = []
    return [orient(p, 1.0) for p in parts if p.area > 0.02]


def rounded(poly, r, segs=6):
    """Round convex and concave corners of a polygon to radius r."""
    return poly.buffer(-r, quad_segs=segs).buffer(2.0 * r, quad_segs=segs).buffer(-r, quad_segs=segs)


def half_plane(p, n, size=2000.0):
    """Polygon covering the side of the line through p that the normal n points to."""
    p, n = np.asarray(p, float), np.asarray(n, float) / np.linalg.norm(n)
    t = np.array([-n[1], n[0]])
    return Polygon([p - size * t, p + size * t, p + size * t + size * n, p - size * t + size * n])


def _triangulate(poly):
    rings = [np.asarray(poly.exterior.coords)[:-1]] + [np.asarray(r.coords)[:-1] for r in poly.interiors]
    verts = np.vstack(rings)
    ends = np.cumsum([len(r) for r in rings]).astype(np.uint32)
    idx = earcut.triangulate_float64(verts, ends).reshape(-1, 3)
    return verts, idx


def add_flat(mesh, geom, z, up=True, uv_rot=0.0):
    """Cap over a polygon at height spec z, facing up or down. uv = (x, y) in metres, rotated by uv_rot radians."""
    f = zf(z)
    c, s = math.cos(uv_rot), math.sin(uv_rot)
    for poly in polys(geom):
        verts, idx = _triangulate(poly)
        if not len(idx):
            continue
        a, b, cc = verts[idx[:, 0]], verts[idx[:, 1]], verts[idx[:, 2]]
        ccw = ((b[:, 0] - a[:, 0]) * (cc[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (cc[:, 0] - a[:, 0])) > 0
        want = ccw if up else ~ccw
        b2, c2 = np.where(want[:, None], b, cc), np.where(want[:, None], cc, b)
        tri2 = np.stack([a, b2, c2], axis=1)
        zz = f(tri2.reshape(-1, 2)).reshape(-1, 3, 1)
        pts = np.concatenate([tri2, zz], axis=2)
        n = np.cross(pts[:, 1] - pts[:, 0], pts[:, 2] - pts[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        uv = np.stack([c * tri2[..., 0] + s * tri2[..., 1], -s * tri2[..., 0] + c * tri2[..., 1]], axis=-1)
        mesh.add(pts, uv, n)


def add_walls(mesh, geom, z0, z1):
    """Vertical faces around every ring, facing away from the solid, between height specs z0 and z1.
    uv = (distance along the ring, z) in metres."""
    f0, f1 = zf(z0), zf(z1)
    for poly in polys(geom):
        for ring in [poly.exterior] + list(poly.interiors):
            xy = np.asarray(ring.coords)
            p, q = xy[:-1], xy[1:]
            d = q - p
            L = np.hypot(d[:, 0], d[:, 1])
            keep = L > 1e-4
            p, q, d, L = p[keep], q[keep], d[keep], L[keep]
            if not len(p):
                continue
            s1 = np.cumsum(L)
            s0 = s1 - L
            nrm = np.column_stack([d[:, 1] / L, -d[:, 0] / L, np.zeros(len(L))])
            zp0, zq0, zp1, zq1 = f0(p), f0(q), f1(p), f1(q)
            p0, q0 = np.column_stack([p, zp0]), np.column_stack([q, zq0])
            p1, q1 = np.column_stack([p, zp1]), np.column_stack([q, zq1])
            up0, uq0 = np.column_stack([s0, zp0]), np.column_stack([s1, zq0])
            up1, uq1 = np.column_stack([s0, zp1]), np.column_stack([s1, zq1])
            mesh.add(np.stack([p0, q0, q1], 1), np.stack([up0, uq0, uq1], 1), nrm)
            mesh.add(np.stack([p0, q1, p1], 1), np.stack([up0, uq1, up1], 1), nrm)


def add_wall_path(mesh, pts, z0, z1, s0=0.0):
    """Vertical faces along an open polyline (N, 2), facing the right-hand side of the direction of travel (the
    outside, when the polyline follows a CCW footprint). uv = (s0 + distance along the path, z)."""
    f0, f1 = zf(z0), zf(z1)
    xy = np.asarray(pts, float)
    p, q = xy[:-1], xy[1:]
    d = q - p
    L = np.hypot(d[:, 0], d[:, 1])
    keep = L > 1e-4
    p, q, d, L = p[keep], q[keep], d[keep], L[keep]
    if not len(p):
        return
    s1 = s0 + np.cumsum(L)
    sa = s1 - L
    nrm = np.column_stack([d[:, 1] / L, -d[:, 0] / L, np.zeros(len(L))])
    zp0, zq0, zp1, zq1 = f0(p), f0(q), f1(p), f1(q)
    p0, q0 = np.column_stack([p, zp0]), np.column_stack([q, zq0])
    p1, q1 = np.column_stack([p, zp1]), np.column_stack([q, zq1])
    up0, uq0 = np.column_stack([sa, zp0]), np.column_stack([s1, zq0])
    up1, uq1 = np.column_stack([sa, zp1]), np.column_stack([s1, zq1])
    mesh.add(np.stack([p0, q0, q1], 1), np.stack([up0, uq0, uq1], 1), nrm)
    mesh.add(np.stack([p0, q1, p1], 1), np.stack([up0, uq1, up1], 1), nrm)


def add_solid(walls, roof, geom, z0, z1, bottom=None):
    """Walls plus a top cap (and a bottom cap on `bottom` when the solid floats)."""
    add_walls(walls, geom, z0, z1)
    add_flat(roof, geom, z1, up=True)
    if bottom is not None:
        add_flat(bottom, geom, z0, up=False)


# ----------------------------------------------------------------------------------------------------------------
# Faces oriented away from a reference point (convex pieces: beams, lofts, cones)
# ----------------------------------------------------------------------------------------------------------------
def add_faces(mesh, quads, ref):
    """quads (Q, 4, 3) planar, in ring order. Each is wound so its normal points away from ref (3,) or (Q, 3)."""
    q = np.asarray(quads, float).reshape(-1, 4, 3)
    n = np.cross(q[:, 1] - q[:, 0], q[:, 3] - q[:, 0])
    n2 = np.cross(q[:, 2] - q[:, 1], q[:, 3] - q[:, 1])          # second triangle, for quads that collapse to a triangle
    n = np.where((np.linalg.norm(n, axis=1) > 1e-9)[:, None], n, n2)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = n / np.maximum(ln, 1e-12)
    flip = np.einsum("ij,ij->i", n, q.mean(axis=1) - np.asarray(ref, float)) < 0
    q = np.where(flip[:, None, None], q[:, ::-1], q)
    n = np.where(flip[:, None], -n, n)
    e1 = np.linalg.norm(q[:, 1] - q[:, 0], axis=1)
    e2 = np.linalg.norm(q[:, 3] - q[:, 0], axis=1)
    z, o = np.zeros(len(q)), np.ones(len(q))
    uv = np.stack([np.column_stack([z, z]), np.column_stack([e1, z]), np.column_stack([e1, e2]), np.column_stack([z, e2])], 1)
    mesh.add(q[:, [0, 1, 2]], uv[:, [0, 1, 2]], n)
    mesh.add(q[:, [0, 2, 3]], uv[:, [0, 2, 3]], n)


def add_beam(mesh, p0, p1, w, d, side=None, caps=True):
    """Box member from p0 to p1. w is the size along `side` (default: horizontal, across the member), d the other."""
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    a = p1 - p0
    L = np.linalg.norm(a)
    if L < 1e-6:
        return
    a = a / L
    if side is None:
        side = np.cross((0.0, 0.0, 1.0), a)
        if np.linalg.norm(side) < 1e-6:
            side = np.array([1.0, 0.0, 0.0])
    side = np.asarray(side, float)
    side = side - a * (side @ a)
    side /= np.linalg.norm(side)
    third = np.cross(a, side)
    hw, hd = 0.5 * w * side, 0.5 * d * third
    c0 = [p0 - hw - hd, p0 + hw - hd, p0 + hw + hd, p0 - hw + hd]
    c1 = [p1 - hw - hd, p1 + hw - hd, p1 + hw + hd, p1 - hw + hd]
    quads = [[c0[i], c0[(i + 1) % 4], c1[(i + 1) % 4], c1[i]] for i in range(4)]
    if caps:
        quads += [c0, c1]
    add_faces(mesh, quads, 0.5 * (p0 + p1))


def add_box(mesh, cx, cy, z0, z1, length, width, heading_rad):
    """Axis box of length x width rotated by heading about z (walls and top)."""
    c, s_ = math.cos(heading_rad), math.sin(heading_rad)
    corners = [(-length / 2, -width / 2), (length / 2, -width / 2), (length / 2, width / 2), (-length / 2, width / 2)]
    poly = Polygon([(cx + c * u - s_ * v, cy + s_ * u + c * v) for u, v in corners])
    add_walls(mesh, poly, z0, z1)
    add_flat(mesh, poly, z1, up=True)


def add_loft(mesh, ring_a, ring_b, closed=True):
    """Skin between two rings of matching vertices, (N, 3) each. Faces point away from the rings' common centre."""
    A, B = np.asarray(ring_a, float), np.asarray(ring_b, float)
    n = len(A)
    idx = np.arange(n if closed else n - 1)
    j = (idx + 1) % n
    quads = np.stack([A[idx], A[j], B[j], B[idx]], axis=1)
    add_faces(mesh, quads, 0.5 * (A.mean(axis=0) + B.mean(axis=0)))


def add_cylinder(mesh, cx, cy, r, z0, z1, n=32, r1=None, cap=True):
    """Vertical cylinder (or cone frustum when r1 is given). uv = (arc length, z)."""
    r1 = r if r1 is None else r1
    ang = np.linspace(0.0, 2.0 * np.pi, n + 1)
    c, s = np.cos(ang), np.sin(ang)
    lo = np.column_stack([cx + r * c, cy + r * s, np.full(n + 1, z0)])
    hi = np.column_stack([cx + r1 * c, cy + r1 * s, np.full(n + 1, z1)])
    nr = np.column_stack([c, s, np.zeros(n + 1)])
    u = ang * max(r, r1)
    uv_lo, uv_hi = np.column_stack([u, np.full(n + 1, z0)]), np.column_stack([u, np.full(n + 1, z1)])
    mesh.add(np.stack([lo[:-1], lo[1:], hi[1:]], 1), np.stack([uv_lo[:-1], uv_lo[1:], uv_hi[1:]], 1),
             np.stack([nr[:-1], nr[1:], nr[1:]], 1))
    mesh.add(np.stack([lo[:-1], hi[1:], hi[:-1]], 1), np.stack([uv_lo[:-1], uv_hi[1:], uv_hi[:-1]], 1),
             np.stack([nr[:-1], nr[1:], nr[:-1]], 1))
    if cap and r1 > 1e-6:
        centre = np.broadcast_to([cx, cy, z1], (n, 3))
        mesh.add(np.stack([centre, hi[:-1], hi[1:]], 1), np.stack([centre[:, :2], hi[:-1, :2], hi[1:, :2]], 1), (0.0, 0.0, 1.0))


def add_prism(mesh, poly_uz, origin, u_dir, t0, t1):
    """Extrude a polygon drawn in a vertical plane. Its coordinates are (u, z): u runs along the horizontal unit
    vector u_dir from origin (x, y). The solid spans t0..t1 along the horizontal direction 90 deg CCW from u_dir.
    uv = (u or t, z)."""
    o = np.asarray(origin, float)
    ud = np.asarray(u_dir, float) / np.linalg.norm(u_dir)
    td = np.array([-ud[1], ud[0]])

    def world(u, t, z):
        return np.column_stack([o[0] + u * ud[0] + t * td[0], o[1] + u * ud[1] + t * td[1], z])

    for poly in polys(poly_uz):
        verts, idx = _triangulate(poly)
        a, b, c = verts[idx[:, 0]], verts[idx[:, 1]], verts[idx[:, 2]]
        ccw = ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])) > 0
        b, c = np.where(ccw[:, None], b, c), np.where(ccw[:, None], c, b)
        tri = np.stack([a, b, c], axis=1)                         # CCW in (u, z): normal is -t
        for t, rev in ((t0, False), (t1, True)):
            tt = tri[:, ::-1] if rev else tri
            pts = world(tt[..., 0].ravel(), np.full(tt.shape[0] * 3, t), tt[..., 1].ravel()).reshape(-1, 3, 3)
            nrm = np.array([td[0], td[1], 0.0]) * (1.0 if rev else -1.0)
            mesh.add(pts, tt, nrm)
        for ring in [poly.exterior] + list(poly.interiors):
            uz = np.asarray(ring.coords)
            p, q = uz[:-1], uz[1:]
            d = q - p
            L = np.hypot(d[:, 0], d[:, 1])
            keep = L > 1e-5
            p, q, d, L = p[keep], q[keep], d[keep], L[keep]
            n_uz = np.column_stack([d[:, 1] / L, -d[:, 0] / L])   # outward in the (u, z) plane
            nrm = np.column_stack([n_uz[:, 0] * ud[0], n_uz[:, 0] * ud[1], n_uz[:, 1]])
            k = len(p)
            a0, b0 = world(p[:, 0], np.full(k, t0), p[:, 1]), world(q[:, 0], np.full(k, t0), q[:, 1])
            a1, b1 = world(p[:, 0], np.full(k, t1), p[:, 1]), world(q[:, 0], np.full(k, t1), q[:, 1])
            ua0, ub0 = np.column_stack([np.full(k, t0), p[:, 1]]), np.column_stack([np.full(k, t0), q[:, 1]])
            ua1, ub1 = np.column_stack([np.full(k, t1), p[:, 1]]), np.column_stack([np.full(k, t1), q[:, 1]])
            mesh.add(np.stack([a0, b1, b0], 1), np.stack([ua0, ub1, ub0], 1), nrm)
            mesh.add(np.stack([a0, a1, b1], 1), np.stack([ua0, ua1, ub1], 1), nrm)


def ring_normals(ring_xy):
    """Outward unit normals at the vertices of a CCW ring (N, 2) without the closing point."""
    r = np.asarray(ring_xy, float)
    t = np.roll(r, -1, axis=0) - np.roll(r, 1, axis=0)
    n = np.column_stack([t[:, 1], -t[:, 0]])
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def resample_ring(poly, step):
    """Exterior ring of a polygon resampled at about `step` metres, CCW, (N, 2) without the closing point."""
    ring = orient(poly, 1.0).exterior
    n = max(8, int(round(ring.length / step)))
    return np.array([ring.interpolate(i / n, normalized=True).coords[0] for i in range(n)])


# ----------------------------------------------------------------------------------------------------------------
# Trees
# ----------------------------------------------------------------------------------------------------------------
def _icosphere(level=1):
    t = (1.0 + 5.0 ** 0.5) / 2.0
    v = np.array([[-1, t, 0], [1, t, 0], [-1, -t, 0], [1, -t, 0], [0, -1, t], [0, 1, t], [0, -1, -t], [0, 1, -t],
                  [t, 0, -1], [t, 0, 1], [-t, 0, -1], [-t, 0, 1]], float)
    f = np.array([[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4], [11, 10, 2],
                  [10, 7, 6], [7, 1, 8], [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9], [4, 9, 5], [2, 4, 11],
                  [6, 2, 10], [8, 6, 7], [9, 8, 1]])
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    for _ in range(level):
        a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
        ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
        tris = np.concatenate([np.stack([a, ab, ca], 1), np.stack([b, bc, ab], 1), np.stack([c, ca, bc], 1),
                               np.stack([ab, bc, ca], 1)])
        v, inv = np.unique(np.round(tris.reshape(-1, 3), 9), axis=0, return_inverse=True)
        v /= np.linalg.norm(v, axis=1, keepdims=True)
        f = inv.reshape(-1, 3)
    return v, f


_ICO_V, _ICO_F = _icosphere(1)


def add_tree(crowns, trunks, x, y, h, r, seed, detail=1):
    """A tree: tapered trunk, limbs, and a crown made of a lumpy core wrapped in leaf cards.

    h total height, r crown radius (m). detail 0: far trees (core and a few large cards), 1: mid distance,
    2: trees the drone flies beside (a few hundred small cards and limbs).

    Crown uv addresses the leaf atlas (see make_textures.py) in its fractional part; the integer parts carry a
    per-tree tint level (u, 0..7) and the height within the crown (v, 0..7), which the foliage material uses to
    vary trees and darken the underside. The core samples the opaque centre of the atlas. Crown normals point
    away from the crown centre so the canopy shades as one rounded mass."""
    rng = np.random.default_rng(seed)
    tint = int(rng.integers(0, 8))
    trunk_h = float(np.clip(0.30 * h, 1.6, 5.0))
    tr = 0.020 * h + 0.05
    n = 6 if detail == 0 else 8
    ang = np.linspace(0.0, 2.0 * np.pi, n + 1)
    c, s_ = np.cos(ang), np.sin(ang)
    top_z = trunk_h + 0.45 * (h - trunk_h)                           # the trunk runs up into the crown
    lo = np.column_stack([x + tr * c, y + tr * s_, np.zeros(n + 1)])
    hi = np.column_stack([x + 0.4 * tr * c, y + 0.4 * tr * s_, np.full(n + 1, top_z)])
    nr = np.column_stack([c, s_, np.zeros(n + 1)])
    uv_lo, uv_hi = np.column_stack([ang, np.zeros(n + 1)]), np.column_stack([ang, np.full(n + 1, top_z)])
    trunks.add(np.stack([lo[:-1], lo[1:], hi[1:]], 1), np.stack([uv_lo[:-1], uv_lo[1:], uv_hi[1:]], 1),
               np.stack([nr[:-1], nr[1:], nr[1:]], 1))
    trunks.add(np.stack([lo[:-1], hi[1:], hi[:-1]], 1), np.stack([uv_lo[:-1], uv_hi[1:], uv_hi[:-1]], 1),
               np.stack([nr[:-1], nr[1:], nr[:-1]], 1))
    hc = 0.5 * (h - trunk_h)
    mid = np.array([x, y, trunk_h + hc])
    half = np.array([r, r, hc])
    waves = [(rng.normal(size=3), rng.uniform(0.0, 6.28), 1.5 + 0.9 * k) for k in range(4)]

    def lumps(d):                                                    # smooth radius factor over direction
        return 1.0 + 0.20 * sum(np.sin(d @ w * f + ph) / (1.0 + 0.6 * k) for k, (w, ph, f) in enumerate(waves)) / 1.8

    def level(local_z):
        return np.clip(np.floor(0.5 * (local_z + 1.0) * 8.0), 0, 7)

    # core: one lumpy blob a little inside the crown surface
    core_r = 0.72 if detail == 2 else 0.86
    V, F = _ICO_V, _ICO_F
    local = V * (lumps(V) * core_r)[:, None]
    uv = np.column_stack([np.full(len(V), tint + 0.5), level(local[:, 2]) + 0.5])
    crowns.add((mid + local * half)[F], uv[F], V[F])
    # leaf cards on and just under the crown surface
    k = (16, 70, 220)[detail]
    k = int(k * np.clip(r / 3.0, 0.6, 1.8) ** 2) if detail else k
    d = rng.normal(size=(k, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    d[:, 2] = np.abs(d[:, 2]) * rng.choice([1.0, 1.0, 1.0, -1.0], k)         # fewer cards underneath
    rho = lumps(d) * (1.0 - 0.32 * rng.random(k) ** 2)
    ctr = mid + d * rho[:, None] * half
    size = (0.55 + 0.14 * r) * rng.uniform(0.75, 1.3, k) * (1.0, 1.35, 2.2)[2 - detail]
    nrm = d + rng.normal(0.0, 0.45, (k, 3))
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
    ref = np.where(np.abs(nrm[:, 2:3]) < 0.9, np.array([[0.0, 0.0, 1.0]]), np.array([[1.0, 0.0, 0.0]]))
    t1 = np.cross(nrm, ref)
    t1 /= np.linalg.norm(t1, axis=1, keepdims=True)
    t2 = np.cross(nrm, t1)
    roll = rng.uniform(0.0, 6.28, k)
    u = (np.cos(roll)[:, None] * t1 + np.sin(roll)[:, None] * t2) * (0.5 * size)[:, None]
    v = (-np.sin(roll)[:, None] * t1 + np.cos(roll)[:, None] * t2) * (0.5 * size)[:, None]
    q = np.stack([ctr - u - v, ctr + u - v, ctr + u + v, ctr - u + v], 1)             # (k, 4, 3)
    lv = level(d[:, 2] * rho)
    base = np.column_stack([np.full(k, float(tint)), lv])
    quv = base[:, None, :] + np.array([[0.02, 0.02], [0.98, 0.02], [0.98, 0.98], [0.02, 0.98]])[None]
    shade = d * np.array([1.0, 1.0, 0.7]) + np.array([0.0, 0.0, 0.35])                  # soft, slightly upward normals
    shade /= np.linalg.norm(shade, axis=1, keepdims=True)
    crowns.add(q[:, [0, 1, 2]], quv[:, [0, 1, 2]], shade)
    crowns.add(q[:, [0, 2, 3]], quv[:, [0, 2, 3]], shade)
    if detail == 2:                                                   # limbs from the trunk into the crown
        for j in range(4):
            a = 2.0 * np.pi * (j + rng.uniform(-0.2, 0.2)) / 4.0
            p0 = np.array([x, y, trunk_h * rng.uniform(0.8, 1.05)])
            p1 = np.array([x + 0.6 * r * math.cos(a), y + 0.6 * r * math.sin(a), trunk_h + 0.9 * hc])
            add_beam(trunks, p0, p1, 0.45 * tr, 0.45 * tr, caps=False)


def add_car(body, glass, x, y, heading_rad, seed):
    """A parked car: lower body, tapered cabin with dark glass sides, on the ground at (x, y)."""
    rng = np.random.default_rng(seed)
    L, Wd = rng.uniform(4.2, 4.9), rng.uniform(1.75, 1.9)
    tall = rng.random() < 0.4                                         # SUV or van
    zb, zr = (0.95, 1.75) if tall else (0.85, 1.42)
    c, s_ = math.cos(heading_rad), math.sin(heading_rad)

    def rect(l0, l1, w):
        return np.array([(x + c * u - s_ * v, y + s_ * u + c * v) for u, v in ((l0, -w), (l1, -w), (l1, w), (l0, w))])

    lower = rect(-L / 2, L / 2, Wd / 2)
    add_walls(body, Polygon(lower), 0.22, zb)
    add_flat(body, Polygon(lower), zb, up=True)
    belt = rect(-0.30 * L, 0.20 * L if not tall else 0.36 * L, Wd / 2 - 0.06)
    roof = rect(-0.20 * L, 0.10 * L if not tall else 0.33 * L, Wd / 2 - 0.22)
    add_loft(glass, np.column_stack([belt, np.full(4, zb)]), np.column_stack([roof, np.full(4, zr)]))
    add_flat(body, Polygon(roof), zr, up=True)


def add_lamp(mesh, x, y, heading_rad, h=4.3):
    """A path light: slim pole with a short arm and a flat head."""
    add_cylinder(mesh, x, y, 0.05, 0.0, h, n=6, cap=True)
    c, s_ = math.cos(heading_rad), math.sin(heading_rad)
    add_beam(mesh, (x, y, h - 0.05), (x + 0.6 * c, y + 0.6 * s_, h - 0.05), 0.14, 0.06)
