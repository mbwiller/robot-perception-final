"""Face-identification sensor model and a 2-D prototype of the information-driven planner.

Sensor model (the face CNN treated as a sensor):
    one look at pedestrian j returns a normalised match score  z ~ N(d' * 1{H = j}, 1),
    d' = d'_max * g_res(n_e) * g_pose(alpha, eps) * tau(r) * LOS,
    n_e = b_e cos(alpha) / (iota_eff * r)        pixels between the eyes,
    iota_eff^2 = iota^2 + (omega t_e)^2 + (v_perp t_e / r)^2   (zoom, wind jitter, motion blur).
Every numerical parameter below is a PLACEHOLDER to be replaced by values measured on
Unreal Engine renders with the real CNN. The prototype is kinematic (no wind on the path),
flies at one altitude, and ignores trees.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

from world import World


@dataclass
class Params:
    b_e: float = 0.063                 # distance between the eyes [m]
    iota: float = 12e-6                # rad per pixel at full zoom (1.435 um / 119.94 mm)
    jitter: float = 52e-6              # omega * t_e: line-of-sight jitter during one exposure [rad]
    t_e: float = 2e-3                  # exposure time [s]
    n50: float = 16.0                  # eye pixels at half quality
    m: float = 3.0                     # steepness of the resolution law
    sig_yaw: float = math.radians(30.0)
    sig_pitch: float = math.radians(18.0)
    head_pitch: float = math.radians(-5.0)
    dprime_max: float = 6.0
    beta_vis: float = 3.912 / 10_000.0  # Koschmieder, V = 10 km
    head_h: float = 1.65
    keepout: float = 12.0              # minimum horizontal stand-off from any person [m]
    z_min: float = 5.0                 # minimum flight altitude above ground [m]
    z_d: float = 10.0                  # flight altitude above ground [m]
    v_d: float = 10.0                  # drone speed [m/s]
    t_dwell: float = 2.0               # time per look [s]
    stop: float = 0.99                 # declare when a posterior passes this
    prior_absent: float = 0.05


# ---------------------------------------------------------------------------------------------
#  Sensor model
# ---------------------------------------------------------------------------------------------
def eye_pixels(P: Params, r, alpha, v_perp=0.0):
    iota_eff = np.sqrt(P.iota ** 2 + P.jitter ** 2 + (v_perp * P.t_e / np.maximum(r, 1e-6)) ** 2)
    return P.b_e * np.maximum(np.cos(alpha), 0.0) / (iota_eff * np.maximum(r, 1e-6))


def dprime(P: Params, cam_xy, ped_xy, ped_heading, ped_speed=1.4, z_d=None):
    """Score separation d' of one look, WITHOUT line of sight. Arrays broadcast; (..., 2) points."""
    z_d = P.z_d if z_d is None else z_d
    dx = np.asarray(cam_xy, float) - np.asarray(ped_xy, float)
    rho = np.hypot(dx[..., 0], dx[..., 1])
    h = z_d - P.head_h
    r = np.hypot(rho, h)
    alpha = np.arctan2(dx[..., 1], dx[..., 0]) - ped_heading
    alpha = (alpha + np.pi) % (2 * np.pi) - np.pi
    eps = np.arctan2(h, np.maximum(rho, 1e-6)) - P.head_pitch
    n_e = eye_pixels(P, r, alpha, ped_speed * np.abs(np.sin(alpha)))
    g_res = 1.0 / (1.0 + (P.n50 / np.maximum(n_e, 1e-9)) ** P.m)
    g_pose = np.exp(-alpha ** 2 / (2 * P.sig_yaw ** 2) - eps ** 2 / (2 * P.sig_pitch ** 2))
    g_pose = np.where(np.abs(alpha) < np.pi / 2, g_pose, 0.0)
    d = P.dprime_max * g_res * g_pose * np.exp(-P.beta_vis * r)
    return np.where(rho >= P.keepout, d, 0.0)


_GH_X, _GH_W = np.polynomial.hermite_e.hermegauss(48)
_GH_W = _GH_W / math.sqrt(2 * math.pi)


def eer(p, d):
    """Expected entropy reduction of one look [nats] = I(B; Z), B ~ Bern(p), Z = d B + N(0,1)."""
    p = float(min(max(p, 1e-12), 1 - 1e-12))
    d = np.asarray(d, float)[..., None]
    a1 = -np.log(p + (1 - p) * np.exp(-d * _GH_X - d * d / 2))
    a0 = -np.log(p * np.exp(d * _GH_X - d * d / 2) + (1 - p))
    return np.maximum((p * a1 + (1 - p) * a0) @ _GH_W, 0.0)


def entropy(pi):
    pi = np.asarray(pi, float)
    return float(-(pi[pi > 0] * np.log(pi[pi > 0])).sum())


# ---------------------------------------------------------------------------------------------
#  Pedestrians: Markov walks on the walkway graph, replayed deterministically in time
# ---------------------------------------------------------------------------------------------
class Pedestrian:
    def __init__(self, route, speed):
        self.route, self.speed = np.asarray(route, float), float(speed)
        seg = np.diff(self.route, axis=0)
        self.seg_len = np.hypot(seg[:, 0], seg[:, 1])
        self.s = np.concatenate([[0.0], np.cumsum(self.seg_len)])
        self.seg_heading = np.arctan2(seg[:, 1], seg[:, 0])

    def state(self, t):
        """Position (..., 2) and heading (...) at time(s) t."""
        s = np.clip(np.asarray(t, float) * self.speed, 0.0, self.s[-1] - 1e-6)
        xy = np.stack([np.interp(s, self.s, self.route[:, 0]), np.interp(s, self.s, self.route[:, 1])], axis=-1)
        k = np.clip(np.searchsorted(self.s, s, side="right") - 1, 0, len(self.seg_heading) - 1)
        return xy, self.seg_heading[k]


def sample_crowd(world: World, rng, n=16, window=((-300.0, 320.0), (-190.0, 190.0)), length=1300.0):
    peds, starts = [], []
    while len(peds) < n:
        route = world.sample_route(rng, length=length, window=window, start_clear=starts)
        starts.append(route[0])
        peds.append(Pedestrian(route, rng.uniform(1.1, 1.6)))
    return peds


# ---------------------------------------------------------------------------------------------
#  Free space: approximate cell decomposition at the flight altitude + shortest paths
# ---------------------------------------------------------------------------------------------
class FreeSpace:
    def __init__(self, world: World, z_d, cell=4.0, clearance=2.0):
        self.world, self.cell = world, cell
        k = int(round(cell / world.res))
        ny, nx = world.ny // k, world.nx // k
        roof = world.hmap[: ny * k, : nx * k].reshape(ny, k, nx, k).max(axis=(1, 3))
        occ = roof > (z_d - clearance)
        grown = occ.copy()                       # grow obstacles by one cell (C-obstacle of a disc robot)
        grown[1:, :] |= occ[:-1, :]; grown[:-1, :] |= occ[1:, :]
        grown[:, 1:] |= occ[:, :-1]; grown[:, :-1] |= occ[:, 1:]
        self.free, self.ny, self.nx = ~grown, ny, nx
        self.cx = world.xlim[0] + (np.arange(nx) + 0.5) * cell
        self.cy = world.ylim[0] + (np.arange(ny) + 0.5) * cell
        self.X, self.Y = np.meshgrid(self.cx, self.cy)
        self.cells = np.stack([self.X.ravel(), self.Y.ravel()], axis=-1)
        idx = np.arange(ny * nx).reshape(ny, nx)
        rows, cols, wts = [], [], []
        for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
            a = idx[max(0, -dy): ny - max(0, dy), max(0, -dx): nx - max(0, dx)]
            b = idx[max(0, dy): ny - max(0, -dy), max(0, dx): nx - max(0, -dx)]
            ok = self.free.ravel()[a] & self.free.ravel()[b]
            if dy and dx:                        # no corner cutting on diagonals
                ok &= self.free[max(0, -dy): ny - max(0, dy), max(0, dx): nx - max(0, -dx)] if dx > 0 else \
                      self.free[max(0, -dy): ny - max(0, dy), 0: nx - 1]
            rows.append(a[ok]); cols.append(b[ok]); wts.append(np.full(ok.sum(), cell * math.hypot(dy, dx)))
        r, c, w = np.concatenate(rows), np.concatenate(cols), np.concatenate(wts)
        self.graph = coo_matrix((np.r_[w, w], (np.r_[r, c], np.r_[c, r])), shape=(ny * nx, ny * nx)).tocsr()

    def cell_of(self, xy):
        ix = int(np.clip((xy[0] - self.world.xlim[0]) / self.cell, 0, self.nx - 1))
        iy = int(np.clip((xy[1] - self.world.ylim[0]) / self.cell, 0, self.ny - 1))
        if not self.free[iy, ix]:                # snap to the nearest free cell
            d = np.where(self.free, np.hypot(self.X - xy[0], self.Y - xy[1]), np.inf)
            iy, ix = np.unravel_index(np.argmin(d), d.shape)
        return iy * self.nx + ix

    def distances(self, xy):
        return dijkstra(self.graph, directed=False, indices=self.cell_of(xy), return_predecessors=True)

    def path(self, pred, goal_cell):
        out, k = [], goal_cell
        while k >= 0:
            out.append(self.cells[k]); k = pred[k]
        return self._shortcut(np.array(out[::-1]))

    def _visible(self, a, b):
        n = max(2, int(np.hypot(*(b - a)) / (self.cell * 0.5)))
        p = a + np.linspace(0, 1, n)[:, None] * (b - a)
        ix = np.clip(((p[:, 0] - self.world.xlim[0]) / self.cell).astype(int), 0, self.nx - 1)
        iy = np.clip(((p[:, 1] - self.world.ylim[0]) / self.cell).astype(int), 0, self.ny - 1)
        return bool(self.free[iy, ix].all())

    def _shortcut(self, pts):
        """String-pull the grid path into a few straight legs."""
        if len(pts) < 3:
            return pts
        out, i = [pts[0]], 0
        while i < len(pts) - 1:
            j = len(pts) - 1
            while j > i + 1 and not self._visible(pts[i], pts[j]):
                j -= 1
            out.append(pts[j]); i = j
        return np.array(out)


# ---------------------------------------------------------------------------------------------
#  Closed-loop search
# ---------------------------------------------------------------------------------------------
class Search:
    def __init__(self, world, free, peds, target, P: Params, rng, start=(-250.0, 150.0)):
        self.w, self.fs, self.peds, self.target, self.P, self.rng = world, free, peds, target, P, rng
        n = len(peds)
        self.pi = np.r_[P.prior_absent, np.full(n, (1 - P.prior_absent) / n)]   # pi[0] = "not here"
        self.t, self.x = 0.0, np.asarray(start, float)
        self.trail, self.looks, self.hist = [self.x.copy()], [], [(0.0, self.pi.copy())]
        self.patrol_i, self.current = 0, None

    # d' with line of sight, for candidate camera points `cam` looking at pedestrian j at times `t`
    def _d(self, j, cam, t):
        xy, hd = self.peds[j].state(t)
        d = dprime(self.P, cam, xy, hd, self.peds[j].speed)
        m = d > 0.3
        if np.any(m):
            vis = self.w.los(np.broadcast_to(cam, d.shape + (2,))[m], self.P.z_d,
                             np.broadcast_to(xy, d.shape + (2,))[m], self.P.head_h)
            d = d.copy(); d[m] = np.where(vis, d[m], 0.0)
        return np.where(m, d, 0.0)

    def field(self, weighted=True):
        """Information value [nats per look] of every free cell at the current time."""
        out = np.zeros(len(self.fs.cells))
        for j in range(len(self.peds)):
            d = self._d(j, self.fs.cells, self.t)
            out = np.maximum(out, eer(self.pi[j + 1], d) if weighted else 0.5 * d * d)
        return np.where(self.fs.free.ravel(), out, np.nan).reshape(self.fs.ny, self.fs.nx)

    def _look(self, j):
        d = float(self._d(j, self.x[None, :], self.t)[0])
        z = self.rng.normal(d if j == self.target else 0.0, 1.0)
        lr = math.exp(d * z - 0.5 * d * d)
        self.pi[j + 1] *= lr
        self.pi /= self.pi.sum()
        self.looks.append({"t": self.t, "x": self.x.copy(), "j": j, "d": d, "z": z,
                           "ped": self.peds[j].state(self.t)[0].copy()})
        self.hist.append((self.t, self.pi.copy()))

    def _fly(self, path, dist):
        self.trail.extend(path[1:]); self.x = np.asarray(path[-1], float).copy()
        self.t += dist / self.P.v_d

    # ---- policies -----------------------------------------------------------------------------
    def plan_info(self):
        """Ours: maximise expected entropy reduction per second, aiming at where each face WILL be."""
        dist, pred = self.fs.distances(self.x)
        ta = dist / self.P.v_d
        ok = np.isfinite(dist)
        best = (-1.0, None, None)
        for j in range(len(self.peds)):
            if self.pi[j + 1] < 1e-4:
                continue
            d = np.zeros(len(dist)); d[ok] = self._d(j, self.fs.cells[ok], self.t + ta[ok])
            m = d > 0.3                                   # cells inside this person's cone
            if not m.any():
                continue
            rate = np.zeros(len(dist))
            rate[m] = eer(self.pi[j + 1], d[m]) / (ta[m] + self.P.t_dwell)
            k = int(np.argmax(rate))
            if rate[k] > best[0]:
                best = (float(rate[k]), j, k)
        return best, dist, pred

    def step_info(self):
        (rate, j, k), dist, pred = self.plan_info()
        if j is None or rate <= 1e-9:
            return self.step_nearest()
        self._fly(self.fs.path(pred, k), dist[k]); self.t += self.P.t_dwell
        self._look(j)

    def step_nearest(self, standoff=40.0):
        """Baseline: go to the nearest not-yet-excluded person and look from straight ahead of them."""
        n = len(self.peds)
        if self.current is None or self.pi[self.current + 1] < 0.2 / n:
            cand = [j for j in range(n) if self.pi[j + 1] >= 0.2 / n]
            if not cand:
                cand = [int(np.argmax(self.pi[1:]))]
            pos = np.array([self.peds[j].state(self.t)[0] for j in cand])
            self.current = cand[int(np.argmin(np.hypot(*(pos - self.x).T)))]
        j = self.current
        xy, hd = self.peds[j].state(self.t)
        goal = xy + standoff * np.array([math.cos(hd), math.sin(hd)])
        dist, pred = self.fs.distances(self.x)
        k = self.fs.cell_of(goal)
        if not np.isfinite(dist[k]):
            k = int(np.argmin(np.where(np.isfinite(dist), np.hypot(*(self.fs.cells - goal).T), np.inf)))
        self._fly(self.fs.path(pred, k), dist[k]); self.t += self.P.t_dwell
        self._look(j)

    def step_patrol(self, loop):
        """Baseline: a fixed pre-assigned route (as in the midterm); look at whoever is best from it."""
        goal = loop[self.patrol_i % len(loop)]
        step = self.P.v_d * self.P.t_dwell
        v = goal - self.x
        if np.hypot(*v) <= step:
            self.x = goal.copy(); self.patrol_i += 1
        else:
            self.x = self.x + step * v / np.hypot(*v)
        self.trail.append(self.x.copy()); self.t += self.P.t_dwell
        val = [float(eer(self.pi[j + 1], self._d(j, self.x[None, :], self.t))[0]) for j in range(len(self.peds))]
        self._look(int(np.argmax(val)))

    def run(self, policy="info", t_max=900.0, loop=None, until_step=None):
        steps = 0
        while self.t < t_max:
            if policy == "info":
                self.step_info()
            elif policy == "nearest":
                self.step_nearest()
            else:
                self.step_patrol(loop)
            steps += 1
            j = int(np.argmax(self.pi))
            if self.pi[j] >= self.P.stop:
                return {"time": self.t, "declared": j - 1, "correct": (j - 1) == self.target,
                        "looks": len(self.looks), "steps": steps}
            if until_step is not None and steps >= until_step:
                break
        return {"time": float("inf") if until_step is None else self.t, "declared": None,
                "correct": False, "looks": len(self.looks), "steps": steps}


def shoreline_loop(world: World, free: FreeSpace, xr=(-300.0, 320.0), offshore=22.0, spacing=40.0):
    """Fixed patrol route: a loop just offshore of both promenades of the working window."""
    xs = np.arange(xr[0], xr[1] + 1, spacing)
    isl = world.island
    top, bot = [], []
    for x in xs:
        near = isl[np.abs(isl[:, 0] - x) < 60.0]
        top.append([x, near[:, 1].max() + offshore]); bot.append([x, near[:, 1].min() - offshore])
    loop = np.array(top + bot[::-1])
    return np.array([free.cells[free.cell_of(p)] for p in loop])
