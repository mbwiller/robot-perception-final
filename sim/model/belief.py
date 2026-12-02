"""What the drone thinks (MODEL_SPEC.md section 7): the probability that the missing person is not on the island
(pi0), is one of the people being tracked (w of each track), or is somewhere on the paths not yet seen (u, per path
cell and direction of travel), with a second map lam of how many strangers are expected to be still unseen there.

A track is one person being followed: a probability over where on the path network they are and which way they walk,
pushed forward by the motion model of section 6 and corrected by each detection (the forward algorithm of a hidden
Markov chain, one chain per person). A track that has not been seen for a while goes back into u and lam, with its
probability, so nothing known about that person is lost and the live tracks stay few.
"""
import math
import pathlib

import numpy as np
from scipy.spatial import cKDTree

import sensors as S
import world as W
from paths import MEAN_SPEED

CACHE = pathlib.Path(__file__).resolve().parent.parent / "data" / "cache"
BODY_Z = 0.9


class VisTable:
    """How much of a person standing in each path cell can be seen from each point of a 10 m grid at the three flight
    altitudes: 0, 1/3, 2/3 or all of them (line of sight to shin, hip and face). Built once (about two minutes) and
    kept in sim/data/cache/. The belief and the planner read it; the simulated truth uses exact line of sight."""
    GRID, REACH = 10.0, 220.0

    def __init__(self, world, net, verbose=True):
        self.gx = np.arange(W.FLIGHT_X[0], W.FLIGHT_X[1] + 1e-6, self.GRID)
        self.gy = np.arange(W.FLIGHT_Y[0], W.FLIGHT_Y[1] + 1e-6, self.GRID)
        self.alts = np.array(W.ALTITUDES, float)
        key = "vis2_%d_%d_%.3f_%d.npz" % (net.n_cells, len(world.trees), W.CROWN_SOLID, int(self.GRID))
        f = CACHE / key
        if f.exists():
            d = np.load(f)
            self.nu, self.valid = d["nu"], d["valid"]
            return
        if verbose:
            print("building the visibility table (once) ...", flush=True)
        nu = np.zeros((len(self.alts), len(self.gy), len(self.gx), net.n_cells), np.uint8)
        valid = np.zeros(nu.shape[:3], bool)
        cells = net.cell_xy
        for a, z in enumerate(self.alts):
            for j, y in enumerate(self.gy):
                pts = np.column_stack([self.gx, np.full(len(self.gx), y)])
                iy, ix = world._cell(pts[:, 0], pts[:, 1])
                ok = np.maximum(world.hmap[iy, ix], world.tree_top[iy, ix]) < z       # not inside a building or a crown
                valid[a, j] = ok
                ii, cc = np.nonzero(ok[:, None] & (np.hypot(pts[:, None, 0] - cells[None, :, 0],
                                                            pts[:, None, 1] - cells[None, :, 1]) <= self.REACH))
                if len(ii):
                    n = sum(world.los(pts[ii], z, cells[cc], h, step=1.5).astype(np.uint8) for h in W.PERSON_HEIGHTS)
                    nu[a, j, ii, cc] = n
        CACHE.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(f, nu=nu, valid=valid)
        self.nu, self.valid = nu, valid

    def at(self, cam):
        """Visible share of a person in each cell from the grid point nearest cam (x, y, z) that is in the open."""
        fx, fy = (cam[0] - self.gx[0]) / self.GRID, (cam[1] - self.gy[0]) / self.GRID
        a = int(np.argmin(np.abs(self.alts - cam[2])))
        best, bd = None, 1e9
        for i in (int(math.floor(fx)), int(math.floor(fx)) + 1):
            for j in (int(math.floor(fy)), int(math.floor(fy)) + 1):
                ii, jj = min(max(i, 0), len(self.gx) - 1), min(max(j, 0), len(self.gy) - 1)
                d = (fx - ii) ** 2 + (fy - jj) ** 2 + (0.0 if self.valid[a, jj, ii] else 100.0)
                if d < bd:
                    best, bd = (jj, ii), d
        return self.nu[a, best[0], best[1]] * (1.0 / 3.0)


class Track:
    __slots__ = ("id", "w", "b", "t_seen", "hits", "misses", "speed", "anchor", "truth", "looks", "no_face")

    def __init__(self, id_, w, b, t, xy, truth):
        self.id, self.w, self.b, self.t_seen, self.truth = id_, w, b, t, truth
        self.hits, self.misses, self.looks, self.no_face = 1, 0, 0, 0
        self.speed, self.anchor = MEAN_SPEED, (np.array(xy, float), t)


class Belief:
    def __init__(self, net, vis, P, cond):
        self.net, self.vis, self.P, self.cond = net, vis, P, cond
        self.pi0 = P.pi0
        self.u = (1.0 - P.pi0) * net.uniform()
        self.lam = P.n_bar * net.uniform()
        self.tracks = []
        self._next = 0
        self.miss = np.ones(net.n_states)        # chance that this pass's frames all missed a person in each state
        self.sxy = net.cell_xy[net.state_cell]
        self.cell_pts = np.column_stack([net.cell_xy, np.full(net.n_cells, BODY_Z)])
        self._tree = cKDTree(net.cell_xy)
        if not hasattr(net, "_near"):                            # states within reach and walking the same way
            from scipy.sparse import csr_matrix
            pr = cKDTree(self.sxy).query_pairs(30.0, output_type="ndarray")
            i = np.concatenate([pr[:, 0], pr[:, 1], np.arange(net.n_states)])
            j = np.concatenate([pr[:, 1], pr[:, 0], np.arange(net.n_states)])
            v = np.exp(-((self.sxy[i] - self.sxy[j]) ** 2).sum(1) / 200.0) * ((net.state_dir[i] * net.state_dir[j]).sum(1) > 0)
            net._near = csr_matrix((v, (i, j)), shape=(net.n_states, net.n_states))
        self.near = net._near

    # ---- geometry ------------------------------------------------------------------------------------------
    def p_cells(self, cam, yaw, tilt_deg):
        """Probability that one wide frame from cam, panned to yaw and tilted tilt_deg down, detects a person
        standing in each path cell."""
        cam = np.asarray(cam, float)
        d = self.cell_pts - cam
        g = np.hypot(d[:, 0], d[:, 1])
        p = S.p_detect(self.vis.at(cam), np.hypot(g, d[:, 2]), np.arctan2(-d[:, 2], np.maximum(g, 1e-9)), self.cond, self.P)
        return p * S.in_wide_view(cam, yaw, tilt_deg, self.cell_pts, self.P)

    def where(self, tr):
        """Most likely place of a track: (xy, walking direction [rad], share of its probability near there and
        walking that way)."""
        s = int(np.argmax(tr.b))
        return self.sxy[s], float(self.net.state_heading[s]), float((self.near[s] @ tr.b)[0])

    def get(self, id_):
        for tr in self.tracks:
            if tr.id == id_:
                return tr
        return None

    # ---- updates (section 7, items 1 to 5) -----------------------------------------------------------------
    def predict(self, dt):
        self.miss = 1.0 - (1.0 - self.miss) * math.exp(-dt / self.P.visit_s)        # a pass fades into the past
        self.u = self.net.step(self.u, MEAN_SPEED, dt)
        self.lam = self.net.step(self.lam, MEAN_SPEED, dt)
        if self.tracks:
            B = self.net.step(np.stack([t.b for t in self.tracks], 1), np.array([t.speed for t in self.tracks]), dt)
            for k, t in enumerate(self.tracks):
                t.b = B[:, k]

    def _kernel(self, xy):
        d2 = ((self.sxy - xy) ** 2).sum(1)
        return np.where(d2 < 9.0 * self.P.assoc_sigma ** 2, np.exp(-d2 / (2.0 * self.P.assoc_sigma ** 2)), 0.0)

    def wide_update(self, p_cell, dets, now):
        """One wide frame. p_cell: detection probability per cell for this frame. dets: [(xy, truth id or None)];
        the truth id is carried along for the simulation and never used here. Returns the tracks created."""
        P = self.P
        p_s = np.repeat(p_cell, 2)
        kern = [self._kernel(np.asarray(xy, float)) for xy, _ in dets]
        pairs = sorted(((float(t.b @ g), j, k) for j, t in enumerate(self.tracks) for k, g in enumerate(kern)), reverse=True)
        hit_t, hit_d = {}, set()
        for sc, j, k in pairs:
            if sc < P.assoc_min:
                break
            if j not in hit_t and k not in hit_d:
                hit_t[j] = k
                hit_d.add(k)
        keep = []
        for j, t in enumerate(self.tracks):
            if j in hit_t:
                xy, truth = dets[hit_t[j]]
                xy = np.asarray(xy, float)
                t.b = t.b * kern[hit_t[j]]
                step = xy - t.anchor[0]
                dist = float(np.hypot(*step))
                if dist >= 2.0:                                  # which way, and how fast, they have been walking
                    t.b = t.b * np.exp(3.0 * (self.net.state_dir @ (step / dist)))
                    if now - t.anchor[1] < 8.0:
                        t.speed = float(np.clip(dist / max(now - t.anchor[1], 0.5), 1.0, 1.7))
                    t.anchor = (xy, now)
                t.b /= t.b.sum()
                t.t_seen, t.truth, t.hits, t.misses = now, truth, t.hits + 1, 0
                keep.append(t)
                continue
            if float(t.b @ p_s) > 0.5:                           # should have been seen and was not
                t.misses += 1
            t.b = t.b * (1.0 - p_s)
            left = float(t.b.sum())
            if left < 0.05 or t.misses >= 4 or now - t.t_seen > P.track_lost:
                t.b = t.b / max(left, 1e-12)
                self._dissolve(t)
            else:
                t.b /= left
                keep.append(t)
        self.tracks = keep
        # Two tracked people who come this close may have been swapped by the association: from here on either could
        # be the one the earlier looks were at, so they share what those looks said.
        fresh = [t for t in keep if t.t_seen == now]
        if len(fresh) > 1:
            xy = np.array([self.sxy[int(np.argmax(t.b))] for t in fresh])
            for a in range(len(fresh)):
                for c in range(a + 1, len(fresh)):
                    if (xy[a] - xy[c]) @ (xy[a] - xy[c]) <= P.mix_dist ** 2:
                        fresh[a].w = fresh[c].w = 0.5 * (fresh[a].w + fresh[c].w)
        born = []
        n_view = max(int((p_cell > 0.05).sum()), 1)
        for k, (xy, truth) in enumerate(dets):
            if k in hit_d:
                continue
            dist, c = self._tree.query(np.asarray(xy, float))
            if dist > 4.0:
                continue                                         # not on a path: a false detection
            p = max(float(p_cell[c]), 0.05)
            w = (self.u[2 * c] + self.u[2 * c + 1]) * p / ((self.lam[2 * c] + self.lam[2 * c + 1]) * p + P.false_rate / n_view)
            b = kern[k] * (self.u + 1e-15)
            tr = Track(self._next, w, b / b.sum(), now, xy, truth)
            self._next += 1
            self.tracks.append(tr)
            born.append(tr)
        f = self.thin(p_s)
        self.u *= f
        self.lam *= f
        self._normalise()
        return born

    def thin(self, p_s, commit=True, miss=None):
        """Factor by which one more frame with detection probability p_s (per state) and no detection multiplies
        what is unseen there, given the frames of this pass so far (see Params.hidden)."""
        h = self.P.hidden
        m0 = self.miss if miss is None else miss
        m1 = m0 * (1.0 - p_s)
        if commit:
            self.miss = m1
        return (h + (1.0 - h) * m1) / (h + (1.0 - h) * m0)

    def _dissolve(self, t):
        self.u += t.w * t.b
        self.lam += (1.0 if t.hits >= 2 else 0.3) * t.b

    def look_update(self, tr, z, d_model):
        """A zoom look at a track: its odds are multiplied by the likelihood ratio of the score. No face: no change."""
        tr.looks += 1
        if z is None:
            tr.no_face += 1
            return 1.0
        l = float(S.likelihood_ratio(z, d_model, self.P))
        tr.w *= l
        self._normalise()
        return l

    def _normalise(self):
        s = self.pi0 + float(self.u.sum()) + sum(t.w for t in self.tracks)
        self.pi0 /= s
        self.u /= s
        for t in self.tracks:
            t.w /= s

    def decision(self):
        """("absent", None), ("person", track) or None while undecided."""
        if self.pi0 >= self.P.decide:
            return "absent", None
        for t in self.tracks:
            if t.w >= self.P.decide:
                return "person", t
        return None
