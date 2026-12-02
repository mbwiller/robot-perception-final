"""The planner (MODEL_SPEC.md section 8): an information roadmap, textbook section 24.2 and Algorithm 24.1.

Milestones: K/2 uniform over free space at the three flight altitudes, kept all run; K/2 drawn where information is
expected (in front of unresolved people where they will be on arrival, and within sight of ground not yet seen),
redrawn at every plan. Edges: nearest k_max within L by straight collision-free segments. Dijkstra on flight time.
The plan is the roadmap path, optionally ending in a look at one track, with the most information per second.

modes: "info" (ours), "nopredict" (ours, aiming at where each face is now), "nearest" (fly to 40 m in front of the
nearest unresolved track), "route" (a fixed lawnmower route, looks only from the route).
"""
import math

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

import sensors as S
import world as W
from quadrotor import QuadParams, wind_vector

HORIZON = 45.0          # looks and wide frames are valued for arrivals up to this far ahead [s]
STEP = 2.5              # time step of the people's predicted places [s]
SLEW = 1.0              # gimbal slew allowed for before a look [s]
T_MIN = 8.0             # a move without a look is rated over at least this long: short hops are mostly stopping [s]


class Plan:
    def __init__(self, waypoints, look, value, time):
        self.waypoints, self.look, self.value, self.time = waypoints, look, value, time
        self.dest = np.asarray(waypoints[-1], float)


class Planner:
    def __init__(self, world, net, P, cond, rng, mode="info", QP=QuadParams()):
        self.w, self.net, self.P, self.cond, self.rng, self.mode, self.QP = world, net, P, cond, rng, mode, QP
        self.wind = np.array(wind_vector(cond.wind))
        self.info = S.Info(P)
        self.fixed = self._uniform(P.k_fixed)
        self._fixed_edges = self._edges(self.fixed, np.arange(len(self.fixed)), self.fixed)
        self.route = self._lawnmower() if mode in ("route", "nearest") else None
        self.route_i = 0

    # ---- roadmap ---------------------------------------------------------------------------------------------
    def _uniform(self, k):
        out = []
        while len(out) < k:
            p = np.array([self.rng.uniform(*W.FLIGHT_X), self.rng.uniform(*W.FLIGHT_Y), self.rng.choice(W.ALTITUDES)])
            if self.w.free_at(p[:2], p[2]):
                out.append(p)
        return np.array(out)

    def _lawnmower(self):
        """Two passes along the island at 30 m, 60 m either side of its axis, then back: the fixed route."""
        xs = np.arange(-840.0, 121.0, 60.0)
        pts = [(x, 45.0, 30.0) for x in xs] + [(x, -45.0, 30.0) for x in xs[::-1]]
        pts = [p for p in pts if self.w.free_at(np.array(p[:2]), p[2])]
        k = int(np.argmin([math.hypot(p[0] - W.LAUNCH[0], p[1] - W.LAUNCH[1]) for p in pts]))
        return np.array(pts[k:] + pts[:k])

    def leg_times(self, A, B):
        """Hover-to-hover flight time of straight legs A -> B (n, 3), as in section 3.3 and model/quadrotor.py."""
        Q = self.QP
        d = B - A
        D = np.hypot(d[:, 0], d[:, 1])
        e = d[:, :2] / np.maximum(D, 1e-9)[:, None]
        along = e @ self.wind
        vg = np.maximum(along + np.sqrt(np.maximum(Q.v_a ** 2 - (self.wind @ self.wind - along ** 2), 0.0)), 1.0)
        far = D >= vg * vg / Q.a_lim
        tr = np.where(far, vg / Q.a_lim, np.sqrt(D / Q.a_lim))
        T = np.where(far, D / vg + vg / Q.a_lim, 2.0 * tr)
        adz = np.abs(d[:, 2])
        vlim = np.where(d[:, 2] > 0, Q.v_climb, Q.v_descend)
        tr2 = np.maximum(tr, vlim / Q.a_lim)
        return np.where(adz > 1e-9, np.maximum(np.maximum(T, adz / vlim + tr2), 2.0 * tr2), T)

    def _edges(self, X, src, nodes):
        """Free straight edges from nodes X[src] to their nearest k_max among `nodes` within L: (i, j) index pairs
        into X (i from src) with i != j."""
        k = min(self.P.k_max + 1, len(nodes))
        dist, nb = cKDTree(nodes).query(X[src], k=k, distance_upper_bound=self.P.L)
        i = np.repeat(src, k)
        j, dist = nb.ravel(), dist.ravel()
        ok = np.isfinite(dist) & (dist > 1e-6)
        i, j = i[ok], j[ok]
        free = self.w.segment_free(X[i], nodes[j])
        return i[free], j[free]

    # ---- the plan ----------------------------------------------------------------------------------------------
    def plan(self, belief, pos, now, current=None):
        """Best plan from pos. current: the Plan being flown, kept unless the best one is clearly better (then None
        is returned)."""
        if self.mode == "route":
            return self._plan_route(belief, pos)
        if self.mode == "nearest":
            return self._plan_nearest(belief, pos)
        P, b = self.P, belief
        pos = np.asarray(pos, float)
        cand = [t for t in b.tracks if float(self.info.look(t.w, 8.0)) * 0.5 ** t.no_face > 1e-5]
        cand = sorted(cand, key=lambda t: -float(self.info.look(t.w, 8.0)))[:12]
        pred = self._predict(b, cand)
        extra = [pos] + ([current.dest] if current is not None else [])
        X = np.vstack(extra + [self.fixed, self._informed(b, cand, pred, pos)])
        n0, nf = len(extra), len(self.fixed)
        # edges: the fixed ones, plus those of the source, the current destination and the new milestones
        src = np.concatenate([np.arange(n0), np.arange(n0 + nf, len(X))])
        i, j = self._edges(X, src, X)
        if not (i == 0).any():                                    # the drone is not in free space: let it leave
            near = np.argsort(np.linalg.norm(X[1:] - pos, axis=1))[:4] + 1
            i, j = np.concatenate([i, np.zeros(4, int)]), np.concatenate([j, near])
        fi, fj = self._fixed_edges
        I = np.concatenate([i, j, fi + n0, fj + n0])
        J = np.concatenate([j, i, fj + n0, fi + n0])
        G = csr_matrix((self.leg_times(X[I], X[J]) + 1e-6, (I, J)), shape=(len(X), len(X)))
        T, parent = dijkstra(G, directed=True, indices=0, return_predecessors=True, min_only=False)
        # information from wide frames along each roadmap path, thinning what is unseen as it goes
        kappa = P.false_rate / 200.0
        nc = self.net.n_cells
        U = np.zeros((len(X), nc))
        Lm = np.zeros((len(X), nc))
        gain = np.zeros(len(X))
        U[0], Lm[0] = self.net.per_cell(b.u), self.net.per_cell(b.lam)
        M = np.zeros((len(X), nc))                                # this pass's miss chance per cell, as in Belief.thin
        M[0] = 0.5 * self.net.per_cell(b.miss)
        h = P.hidden
        order = np.argsort(T)
        reach = [n for n in order[1:] if T[n] <= HORIZON]
        for n in reach:
            p = parent[n]
            d = X[n] - X[p]
            U[n], Lm[n], gain[n], M[n] = U[p], Lm[p], gain[p], M[p]
            if math.hypot(d[0], d[1]) < 5.0:
                continue
            yaw = math.atan2(d[1], d[0])
            k = max((T[n] - T[p]) / P.frame_dt / 2.0, 0.5)
            miss = (1.0 - b.p_cells(X[p], yaw, P.cruise_tilt)) ** k * (1.0 - b.p_cells(X[n], yaw, P.cruise_tilt)) ** k
            fade = math.exp(-(T[n] - T[p]) / P.visit_s)
            m0 = M[p]
            m1 = m0 * miss
            f = (h + (1.0 - h) * m1) / (h + (1.0 - h) * m0)        # what this leg's frames leave of the unseen
            gain[n] += float(self.info.wide(U[p], Lm[p], 1.0 - f, kappa).sum())
            U[n], Lm[n], M[n] = U[p] * f, Lm[p] * f, 1.0 - (1.0 - m1) * fade
        # the best look on arrival at each milestone
        nodes = np.array([0] + reach)
        look = np.zeros(len(X))
        who = np.full(len(X), -1)
        if cand:
            kk = np.clip(np.round((T[nodes] + SLEW) / STEP).astype(int), 0, pred["xy"].shape[0] - 1)
            if self.mode == "nopredict":
                kk[:] = 0
            now_xy = pred["xy"][0]
            hover_ok = (np.hypot(X[nodes, None, 0] - now_xy[None, :, 0], X[nodes, None, 1] - now_xy[None, :, 1])
                        >= P.keep_out).all(axis=1)
            for q, t in enumerate(cand):
                xy, hd, conf = pred["xy"][kk, q], pred["hd"][kk, q], pred["conf"][kk, q]
                r, alpha, elev, g = S.look_geometry(X[nodes], xy, hd, P)
                d, pf = S.d_prime(r, alpha, elev, t.speed, self.cond, P)
                v = self.info.look(t.w, d, pf) * conf * 0.5 ** t.no_face * self._aimable(X[nodes], xy)
                v = np.where((d >= P.d0) & (g >= P.keep_out) & (g <= P.look_range) & hover_ok, v, 0.0)
                m = np.nonzero(v > look[nodes])[0]
                if len(m):
                    seen = self.w.los(X[nodes[m], :2], X[nodes[m], 2], xy[m], P.face_z)
                    m = m[seen]
                    look[nodes[m]], who[nodes[m]] = v[m], q
        value = np.full(len(X), -1.0)
        value[nodes] = np.maximum(gain[nodes] / np.maximum(T[nodes], T_MIN),
                                  (gain[nodes] + look[nodes]) / (T[nodes] + SLEW + P.t_look))
        with_look = (gain + look) / (T + SLEW + P.t_look) >= gain / np.maximum(T, T_MIN)
        value[0] = look[0] / (SLEW + P.t_look) if look[0] > 0 else -1.0
        best = int(np.argmax(value))
        # The plan being flown is kept unless the best one now is clearly better than it was worth when chosen (and
        # than it is worth now): every change of plan costs a stop, and a plan half flown has already collected the
        # frames that made it attractive, so judging it only by what is left would change plans all the time.
        if current is not None and best != 1 and value[best] < P.switch_gain * max(value[1], current.value):
            return None
        path = [best]
        while path[-1] != 0:
            path.append(int(parent[path[-1]]))
        path = path[::-1]
        way, k = [], 0
        while k < len(path) - 1:                                  # string-pull: skip milestones a straight leg can
            m = len(path) - 1
            while m > k + 1 and not self.w.segment_free(X[path[k]], X[path[m]]):
                m -= 1
            way.append(X[path[m]])
            k = m
        if not way:
            way = [pos]
        tr = cand[who[best]].id if who[best] >= 0 and (with_look[best] or best == 0) else None
        return Plan(way, tr, float(value[best]), float(T[best]))

    def _aimable(self, cam, xy):
        """Probability that the wide camera detects a person at xy from cam during a look, in the open: the zoom frame
        is aimed by that detection."""
        g = np.hypot(cam[..., 0] - xy[..., 0], cam[..., 1] - xy[..., 1])
        dz = cam[..., 2] - 0.9
        p = S.p_detect(1.0, np.hypot(g, dz), np.arctan2(dz, np.maximum(g, 1e-9)), self.cond, self.P)
        return 1.0 - (1.0 - p) ** (self.P.t_look / self.P.frame_dt)

    def _predict(self, b, cand):
        """Where each candidate track will most likely be at each time step ahead: place, walking direction, and the
        share of its probability near there."""
        n = int(HORIZON / STEP) + 2
        out = {"xy": np.zeros((n, len(cand), 2)), "hd": np.zeros((n, len(cand))), "conf": np.zeros((n, len(cand)))}
        if not cand:
            return out
        B = np.stack([t.b for t in cand], 1)
        speed = np.array([t.speed for t in cand])
        q = np.arange(len(cand))
        for k in range(n):
            s = np.argmax(B, axis=0)
            out["xy"][k], out["hd"][k], out["conf"][k] = b.sxy[s], self.net.state_heading[s], (b.near @ B)[s, q]
            B = self.net.step(B, speed, STEP)
        return out

    def _informed(self, b, cand, pred, pos):
        """Milestones where information is expected: in front of the people worth a look, and in sight of path
        cells where the missing person may still be unseen."""
        P, out = self.P, []
        per = max(4, min(10, (P.k_info // 2) // max(len(cand), 1)))
        for q in range(len(cand)):
            got = 0
            for _ in range(4 * per):
                if got == per:
                    break
                k = 0 if self.mode == "nopredict" else int(self.rng.integers(1, pred["xy"].shape[0] - 6))
                xy, hd = pred["xy"][k, q], pred["hd"][k, q]
                a = hd + math.radians(self.rng.uniform(-50.0, 50.0))
                g = self.rng.uniform(P.keep_out + 2.0, 75.0)
                p = np.array([xy[0] + g * math.cos(a), xy[1] + g * math.sin(a), self.rng.choice(W.ALTITUDES)])
                if self.w.free_at(p[:2], p[2]):
                    out.append(p)
                    got += 1
        left = P.k_info - len(out)
        val = self.info.wide(self.net.per_cell(b.u), self.net.per_cell(b.lam), 0.9, P.false_rate / 200.0) + 1e-12
        cells = self.rng.choice(self.net.n_cells, size=3 * left, p=val / val.sum())
        a = self.rng.uniform(0.0, 2.0 * math.pi, 3 * left)
        g = self.rng.uniform(25.0, 90.0, 3 * left)
        pts = np.column_stack([self.net.cell_xy[cells, 0] + g * np.cos(a), self.net.cell_xy[cells, 1] + g * np.sin(a),
                               self.rng.choice(W.ALTITUDES, 3 * left)])
        pts = pts[self.w.free_at(pts[:, :2], pts[:, 2])][:left]
        return np.vstack(out + [pts]) if out else pts

    # ---- baselines (section 8.4) ---------------------------------------------------------------------------
    def _best_look_from(self, belief, pos):
        """The track best placed for a look from pos right now, or None."""
        best, tid = 0.0, None
        for t in belief.tracks:
            xy, hd, conf = belief.where(t)
            r, alpha, elev, g = S.look_geometry(pos, xy, hd, self.P)
            d, pf = S.d_prime(r, alpha, elev, t.speed, self.cond, self.P)
            v = float(self.info.look(t.w, d, pf)) * conf * 0.5 ** t.no_face * float(self._aimable(pos, xy))
            if d >= self.P.d0 and self.P.keep_out <= g <= self.P.look_range and v > max(best, 1e-4) \
                    and self.w.los(pos[:2], pos[2], xy, self.P.face_z):
                best, tid = v, t.id
        return tid

    def _plan_route(self, belief, pos):
        pos = np.asarray(pos, float)
        tid = self._best_look_from(belief, pos)
        if tid is not None:
            return Plan([pos], tid, 1.0, 0.0)
        if np.linalg.norm(self.route[self.route_i] - pos) < 3.0:
            self.route_i = (self.route_i + 1) % len(self.route)
        return Plan([self.route[self.route_i]], None, 0.0, 0.0)

    def _plan_nearest(self, belief, pos):
        pos = np.asarray(pos, float)
        open_ = [t for t in belief.tracks if float(self.info.look(t.w, 8.0)) * 0.5 ** t.no_face > 1e-4]
        if not open_:
            return self._plan_route(belief, pos)
        t = min(open_, key=lambda t: float(np.hypot(*(belief.where(t)[0] - pos[:2]))))
        xy, hd, _ = belief.where(t)
        for g in (40.0, 50.0, 35.0, 60.0):
            for da in (0.0, 20.0, -20.0, 40.0, -40.0):
                a = hd + math.radians(da)
                for z in (20.0, 30.0, 40.0):
                    p = np.array([xy[0] + g * math.cos(a), xy[1] + g * math.sin(a), z])
                    if self.w.free_at(p[:2], z) and self.w.los(p[:2], z, xy, self.P.face_z):
                        way = [p] if self.w.segment_free(pos, p) else [np.array([pos[0], pos[1], 40.0]), np.array([p[0], p[1], 40.0]), p]
                        return Plan(way, t.id, 1.0, 0.0)
        return self._plan_route(belief, pos)
