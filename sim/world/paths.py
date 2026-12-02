"""The path network of the search area: where people walk, and how the drone predicts them (MODEL_SPEC.md section 6).

The mapped walkways inside the search area form a graph. Its main connected piece is cut into links (the stretches
between junctions and dead ends), and each link into cells about 5 m long. A person is a point moving along a link at
constant speed; at a junction the next link is drawn with probability proportional to exp(kappa cos(turn angle)), and
nobody reverses except at a dead end. This is the Markov motion model of textbook section 8.2, equation (8.9).

The same rule gives the drone's prediction. A state is (cell, direction of travel); `advance` is the matrix that moves
each state to the state one cell further on. Over a time step dt a person of speed v leaves a cell of length L with
probability v dt / L, so a probability vector b over states becomes

    b + v dt (A - I) (b / L)

which is density propagation, equation (8.10), restricted to the paths.

    net = PathNet(world)
    route = net.sample_route(rng, length=1500.0)      # polyline a person walks
    b = net.step(b, speed=1.35, dt=0.5)               # one prediction step for a vector or a (states, n) matrix
"""
from __future__ import annotations

import math

import numpy as np
from scipy.sparse import csr_matrix
from scipy.spatial import cKDTree

from world import SEARCH_X_MAX, World

CELL = 5.0            # target cell length [m]
KAPPA = 2.5           # concentration of the turn rule
MEAN_SPEED = 1.35     # mean of the walking speeds, uniform on 1.1..1.6 m/s
SPEED_RANGE = (1.1, 1.6)
START_GAP = 28.0      # people start at least this far apart [m]


class PathNet:
    def __init__(self, world: World, cell=CELL, kappa=KAPPA, x_max=SEARCH_X_MAX):
        self.kappa = kappa
        nodes = world.nodes
        keep = set(np.nonzero(nodes[:, 0] <= x_max)[0].tolist())
        adj = {i: sorted(j for j in world.adj[i] if j in keep) for i in keep}
        # largest connected piece, by path length
        seen, best = set(), (-1.0, None)
        for i in sorted(keep):
            if i in seen:
                continue
            comp, stack = [], [i]
            seen.add(i)
            while stack:
                k = stack.pop()
                comp.append(k)
                for j in adj[k]:
                    if j not in seen:
                        seen.add(j)
                        stack.append(j)
            length = sum(float(np.linalg.norm(nodes[a] - nodes[b])) for a in comp for b in adj[a] if a < b)
            if length > best[0]:
                best = (length, set(comp))
        comp = best[1]
        adj = {i: adj[i] for i in comp}
        self.total_length = best[0]

        # ---- links: chains of degree-2 nodes between key nodes (junctions and dead ends) ----------------------
        key = {i for i in comp if len(adj[i]) != 2}
        if not key:
            key = {min(comp)}
        self.links = []                         # each: {"a": key node, "b": key node, "pts": (K, 2), "s": (K,)}
        done = set()
        for a in sorted(key):
            for first in adj[a]:
                if (a, first) in done:
                    continue
                chain, prev, cur = [a, first], a, first
                while cur not in key:
                    nxt = [j for j in adj[cur] if j != prev][0]
                    chain.append(nxt)
                    prev, cur = cur, nxt
                done.add((a, first))
                done.add((cur, chain[-2]))
                pts = nodes[chain]
                seg = np.hypot(*np.diff(pts, axis=0).T)
                self.links.append({"a": a, "b": cur, "pts": pts, "s": np.concatenate([[0.0], np.cumsum(seg)])})
        self.key_nodes = sorted(key)
        self.node_xy = {i: nodes[i] for i in key}

        # ---- cells ------------------------------------------------------------------------------------------
        xy, tan, length, link_of, first = [], [], [], [], []
        for k, ln in enumerate(self.links):
            L = float(ln["s"][-1])
            n = max(1, int(round(L / cell)))
            ln["cell0"], ln["n"], ln["len"] = len(xy), n, L
            first.append(len(xy))
            for i in range(n):
                p = self.point_on_link(k, (i + 0.5) * L / n)
                a, b = self.point_on_link(k, i * L / n), self.point_on_link(k, (i + 1) * L / n)
                t = (b - a) / (np.linalg.norm(b - a) + 1e-12)
                xy.append(p)
                tan.append(t)
                length.append(L / n)
                link_of.append(k)
        self.cell_xy, self.cell_tan = np.array(xy), np.array(tan)
        self.cell_len, self.cell_link = np.array(length), np.array(link_of)
        self.n_cells = len(xy)
        self.n_states = 2 * self.n_cells                        # state = 2 * cell + direction (0 forward, 1 back)
        self.state_len = np.repeat(self.cell_len, 2)
        self.state_cell = np.repeat(np.arange(self.n_cells), 2)
        d = np.empty((self.n_states, 2))
        d[0::2], d[1::2] = self.cell_tan, -self.cell_tan
        self.state_dir = d                                      # unit direction of travel of each state
        self.state_heading = np.arctan2(d[:, 1], d[:, 0])
        self._tree = cKDTree(self.cell_xy)

        # ---- which links leave each key node, and in which direction ----------------------------------------
        self.exits = {i: [] for i in key}                       # node -> [(link, direction of travel, unit vector)]
        for k, ln in enumerate(self.links):
            p = ln["pts"]
            self.exits[ln["a"]].append((k, 0, self._unit(p[1] - p[0])))
            self.exits[ln["b"]].append((k, 1, self._unit(p[-2] - p[-1])))

        # ---- advance matrix: column s holds where state s goes next ------------------------------------------
        rows, cols, vals = [], [], []
        for k, ln in enumerate(self.links):
            c0, n = ln["cell0"], ln["n"]
            for i in range(n):
                for dr in (0, 1):
                    s = 2 * (c0 + i) + dr
                    inside = (i + 1 < n) if dr == 0 else (i > 0)
                    if inside:
                        rows.append(2 * (c0 + i + (1 if dr == 0 else -1)) + dr)
                        cols.append(s)
                        vals.append(1.0)
                        continue
                    for (m, dm, w) in self.next_links(k, dr):
                        lm = self.links[m]
                        entry = lm["cell0"] if dm == 0 else lm["cell0"] + lm["n"] - 1
                        rows.append(2 * entry + dm)
                        cols.append(s)
                        vals.append(w)
        self.advance = csr_matrix((vals, (rows, cols)), shape=(self.n_states, self.n_states))

    # ----------------------------------------------------------------------------------------------------------
    @staticmethod
    def _unit(v):
        return v / (np.linalg.norm(v) + 1e-12)

    def point_on_link(self, k, s):
        ln = self.links[k]
        return np.array([np.interp(s, ln["s"], ln["pts"][:, 0]), np.interp(s, ln["s"], ln["pts"][:, 1])])

    def next_links(self, k, dr):
        """Where a walker goes on leaving link k in direction dr: [(link, direction, probability)]."""
        ln = self.links[k]
        node = ln["b"] if dr == 0 else ln["a"]
        p = ln["pts"]
        u = self._unit(p[-1] - p[-2]) if dr == 0 else self._unit(p[0] - p[1])
        out = [(m, dm, v) for (m, dm, v) in self.exits[node] if not (m == k and dm == 1 - dr)]
        if not out:                                             # dead end: turn round
            return [(k, 1 - dr, 1.0)]
        w = np.array([math.exp(self.kappa * float(u @ v)) for (_, _, v) in out])
        w /= w.sum()
        return [(m, dm, float(wi)) for (m, dm, _), wi in zip(out, w)]

    # ---- prediction ------------------------------------------------------------------------------------------
    def step(self, b, speed=MEAN_SPEED, dt=0.5):
        """One prediction step. b: (states,) or (states, n); speed: scalar or (n,)."""
        q = np.minimum(np.asarray(speed, float) * dt / (self.state_len if b.ndim == 1 else self.state_len[:, None]), 1.0)
        moved = b * q
        return b - moved + self.advance @ moved

    def uniform(self):
        """Probability over states for a person somewhere on the paths with no other information."""
        return self.state_len / self.state_len.sum()

    def cells_of(self, xy):
        """Nearest cell to each point (..., 2)."""
        return self._tree.query(np.asarray(xy, float))[1]

    def per_cell(self, b):
        """Sum the two directions: (states, ...) -> (cells, ...)."""
        return b[0::2] + b[1::2]

    # ---- people ----------------------------------------------------------------------------------------------
    def sample_route(self, rng, length, taken=None, gap=START_GAP):
        """A walker's route: a polyline at least `length` metres long, starting at a random point of the network
        (uniform over path length, at least `gap` from every point in `taken`) in a random direction."""
        for _ in range(4000):
            c = int(rng.choice(self.n_cells, p=self.cell_len / self.cell_len.sum()))
            k = int(self.cell_link[c])
            ln = self.links[k]
            s0 = float((c - ln["cell0"] + rng.random()) * ln["len"] / ln["n"])
            p0 = self.point_on_link(k, s0)
            if taken is not None and len(taken) and np.min(np.hypot(*(np.asarray(taken) - p0).T)) < gap:
                continue
            dr = int(rng.integers(2))
            pts, total = [p0], 0.0
            while total < length:
                ln = self.links[k]
                inner = ln["pts"][ln["s"] > s0 + 1e-6] if dr == 0 else ln["pts"][ln["s"] < s0 - 1e-6][::-1]
                pts.extend(inner)
                total += (ln["len"] - s0) if dr == 0 else s0
                nxt = self.next_links(k, dr)
                j = int(rng.choice(len(nxt), p=[w for _, _, w in nxt]))
                k, dr = nxt[j][0], nxt[j][1]
                s0 = 0.0 if dr == 0 else self.links[k]["len"]
            pts = np.array(pts)
            keep = np.concatenate([[True], np.hypot(*np.diff(pts, axis=0).T) > 1e-6])
            return pts[keep]
        raise RuntimeError("could not place a walker %.0f m from the others" % gap)


if __name__ == "__main__":
    net = PathNet(World.search())
    deg = np.bincount([len(v) for v in net.exits.values()])
    print("main piece %.0f m, %d links, %d cells (%d states), cell length %.2f..%.2f m"
          % (net.total_length, len(net.links), net.n_cells, net.n_states, net.cell_len.min(), net.cell_len.max()))
    print("key nodes by degree:", {d: int(n) for d, n in enumerate(deg) if n})
    col = np.asarray(net.advance.sum(axis=0)).ravel()
    print("advance matrix columns sum to 1: %s (min %.6f, max %.6f)" % (np.allclose(col, 1.0), col.min(), col.max()))
    b = net.uniform()
    for _ in range(1800):
        b = net.step(b)
    print("uniform start after 900 s: total %.6f, max/mean per state %.2f" % (b.sum(), b.max() / b.mean()))
    rng = np.random.default_rng(0)
    r = net.sample_route(rng, 1500.0)
    print("sample route: %d points, %.0f m, x %.0f..%.0f" % (len(r), np.hypot(*np.diff(r, axis=0).T).sum(), r[:, 0].min(), r[:, 0].max()))
