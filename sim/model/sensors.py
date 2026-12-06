"""The two sensor laws (MODEL_SPEC.md sections 4 and 5) and what a measurement is worth. All functions take arrays."""
import math

import numpy as np
from scipy.special import ndtr

from params import Params


# ---- wide camera ---------------------------------------------------------------------------------------------
def c_rel(r, V, K_s):
    """Contrast left by fog over range r at visibility V (Koschmieder)."""
    return 1.0 / (1.0 + K_s * np.expm1(np.minimum(3.912 / V * np.asarray(r, float), 50.0)))


def box_px(slant, elev, P):
    """Height of a person's box in the wide frame [px]; elev: camera elevation above the person [rad]."""
    return (P.H_T * np.cos(elev) + P.D_T * np.sin(elev)) / (P.iota_w * np.maximum(slant, 1e-6))


def p_detect(nu, slant, elev, cond, P):
    """Detection probability of a person of whom the share nu is in view (4.2)."""
    h = np.maximum(nu * box_px(slant, elev, P), 1e-9)
    x = P.a_h * np.log(h / P.h50) + P.a_C * np.log(c_rel(slant, cond.visibility, P.K_s)) - P.a_L * (cond.light == "dusk")
    return np.where(np.asarray(nu) > 0, ndtr(x), 0.0)


def view_axes(yaw, tilt_deg):
    """Forward, right and up unit vectors of a camera panned to yaw [rad] and tilted tilt_deg below the horizon."""
    t = math.radians(tilt_deg)
    f = np.array([math.cos(yaw) * math.cos(t), math.sin(yaw) * math.cos(t), -math.sin(t)])
    r = np.array([math.sin(yaw), -math.cos(yaw), 0.0])
    return f, r, np.cross(r, f)


def in_wide_view(cam, yaw, tilt_deg, pts, P):
    """Which points (n, 3) fall inside the wide frame of a camera at cam."""
    f, r, u = view_axes(yaw, tilt_deg)
    d = np.asarray(pts, float) - np.asarray(cam, float)
    z = d @ f
    th = math.tan(math.radians(P.hfov) / 2.0)
    tv = th * P.ny / P.nx
    zz = np.maximum(z, 1e-9)
    return (z > 1.0) & (np.abs(d @ r) < th * zz) & (np.abs(d @ u) < tv * zz)


def aim(cam, pt):
    """Yaw [rad] and tilt below the horizon [deg] that point the gimbal from cam at pt."""
    d = np.asarray(pt, float) - np.asarray(cam, float)
    return math.atan2(d[1], d[0]), math.degrees(math.atan2(-d[2], math.hypot(d[0], d[1])))


# ---- zoom camera and face network ----------------------------------------------------------------------------
def look_geometry(cam, head_xy, facing, P):
    """Slant range, yaw off the face alpha [deg] and camera elevation [deg] for looks from cam (..., 3) at heads at
    head_xy (..., 2) that face the direction `facing` [rad]."""
    cam = np.asarray(cam, float)
    dx, dy = cam[..., 0] - head_xy[..., 0], cam[..., 1] - head_xy[..., 1]
    g = np.hypot(dx, dy)
    dz = cam[..., 2] - P.face_z
    alpha = np.degrees(np.abs((np.arctan2(dy, dx) - facing + np.pi) % (2.0 * np.pi) - np.pi))
    return np.hypot(g, dz), alpha, np.degrees(np.arctan2(dz, np.maximum(g, 1e-9))), g


def eye_px(r, v_perp, cond, P):
    """Pixels between the eyes of a face seen face-on from range r (5.2): what the camera resolves at the head.
    Smear during the exposure (shake of the line of sight, the person moving across it) coarsens it; smear along
    one direction counts k_blur times as much as a pixel of the same length."""
    t_e = P.t_e(cond.light)
    r = np.maximum(r, 1e-6)
    blur = np.hypot(P.shake * (1.0 + cond.wind / 5.0) * t_e, v_perp * t_e / r)
    return P.b_e / (np.sqrt(P.iota ** 2 + (P.k_blur * blur) ** 2) * r)


def alpha_limit(elev_deg, P):
    """Yaw beyond which a look tells nothing [deg]: alpha_max, less when the camera is high (from above and behind
    the ear there is no face to find)."""
    e0, e1, a1 = P.alpha_high
    return np.interp(elev_deg, [e0, e1], [P.alpha_max, a1])


def d_prime(r, alpha_deg, elev_deg, speed, cond, P):
    """Score separation of a look (5.3) and the probability that a face is found at all."""
    alpha_deg = np.abs(alpha_deg)
    n_e = eye_px(r, speed * np.abs(np.sin(np.radians(alpha_deg))), cond, P)
    g_res = 1.0 / (1.0 + (P.n50 / np.maximum(n_e, 1e-9)) ** P.m_res)
    g_pose = np.exp(-alpha_deg ** 2 / (2.0 * P.sigma_alpha ** 2) - (elev_deg - P.eps0) ** 2 / (2.0 * P.sigma_eps ** 2))
    g_pose = np.where(alpha_deg < alpha_limit(elev_deg, P), g_pose, 0.0)
    d = P.d_max * g_res * g_pose * c_rel(r, cond.visibility, P.K_s) ** P.a_f * (P.g_dusk if cond.light == "dusk" else P.g_sun)
    d = d * np.where(np.asarray(speed) > 0.0, P.g_walk, 1.0)         # a walking person (params.py, g_walk)
    p_face = (np.clip((n_e - P.pf_n[0]) / (P.pf_n[1] - P.pf_n[0]), 0.0, 1.0)
              * np.clip((P.pf_alpha[1] - alpha_deg) / (P.pf_alpha[1] - P.pf_alpha[0]), 0.0, 1.0))
    return d, p_face


def z_range(P):
    """The whole range of the scaled score z = (s - mu0) / sigma0 for s in [-1, 1]."""
    return (-1.0 - P.mu0) / P.sigma0, (1.0 - P.mu0) / P.sigma0


def _phi(x):
    return np.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def likelihood_ratio(z, d, P):
    """l(z) of section 5.4: how much a look's score multiplies the odds that this is the missing person."""
    q = P.sigma0 / 2.0
    return ((1.0 - P.eps_out) * _phi(z - d) + P.eps_out * q) / ((1.0 - P.eps_out) * _phi(z) + P.eps_out * q)


def sample_look(rng, is_target, d, p_face, P):
    """Outcome of one look: None when no face is found, else the scaled score z."""
    if rng.random() >= p_face:
        return None
    if rng.random() < P.eps_out:
        return float(rng.uniform(*z_range(P)))
    return float(rng.normal(d if is_target else 0.0, 1.0))


class Info:
    """Expected entropy reduction (textbook (14.13)) of the two kinds of measurement, in nats."""

    def __init__(self, P=Params()):
        self.P = P
        lo, hi = z_range(P)
        z = np.linspace(lo, hi, 1401)
        dz = z[1] - z[0]
        q = P.sigma0 / 2.0
        self.d_grid = np.linspace(0.0, 14.0, 57)
        self.lp_grid = np.linspace(-12.0, 12.0, 97)                 # log odds of "this is the person"
        pi = 1.0 / (1.0 + np.exp(-self.lp_grid))
        p0 = (1.0 - P.eps_out) * _phi(z) + P.eps_out * q
        tab = np.zeros((len(self.lp_grid), len(self.d_grid)))
        for k, d in enumerate(self.d_grid):
            p1 = (1.0 - P.eps_out) * _phi(z - d) + P.eps_out * q
            m = pi[:, None] * p1 + (1.0 - pi[:, None]) * p0
            tab[:, k] = dz * np.sum(pi[:, None] * p1 * np.log(p1 / m) + (1.0 - pi[:, None]) * p0 * np.log(p0 / m), axis=1)
        self.tab = np.maximum(tab, 0.0)

    def look(self, pi, d, p_face=1.0):
        """Information of one look at a track of probability pi from where the separation is d."""
        pi = np.clip(np.asarray(pi, float), 1e-12, 1.0 - 1e-12)
        x = np.clip((np.log(pi / (1.0 - pi)) - self.lp_grid[0]) / (self.lp_grid[1] - self.lp_grid[0]), 0.0, len(self.lp_grid) - 1.001)
        y = np.clip(np.asarray(d, float) / (self.d_grid[1] - self.d_grid[0]), 0.0, len(self.d_grid) - 1.001)
        x, y = np.broadcast_arrays(x, y)
        i, j = x.astype(int), y.astype(int)
        fx, fy = x - i, y - j
        t = self.tab
        v = (t[i, j] * (1 - fx) * (1 - fy) + t[i + 1, j] * fx * (1 - fy) + t[i, j + 1] * (1 - fx) * fy + t[i + 1, j + 1] * fx * fy)
        return v * p_face

    @staticmethod
    def wide(u, lam, p, kappa):
        """Information of watching path cells for a new person: between "the missing person is here, unseen"
        (probability u) and "a new person is detected here or not". p: probability of detecting a person there at
        least once; lam: expected unseen strangers there; kappa: expected false detections there. Per cell."""
        b = -np.expm1(-(lam * p + kappa))                            # a new detection without the missing person
        a = 1.0 - (1.0 - p) * (1.0 - b)                              # and with them there
        m = u * a + (1.0 - u) * b

        def h(x):
            x = np.clip(x, 1e-300, 1.0 - 1e-16)
            return -x * np.log(x) - (1.0 - x) * np.log1p(-x)
        return np.maximum(h(m) - u * h(a) - (1.0 - u) * h(b), 0.0)
