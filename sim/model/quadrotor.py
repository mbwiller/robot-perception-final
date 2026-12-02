"""Quadrotor model: 12-state Newton-Euler dynamics, cascade controller, path reference,
and the planner-side time model (MODEL_SPEC.md section 3).

Frame: x along the island, y across, z up, metres, radians internally.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class QuadParams:
    m: float = 7.0
    Ixx: float = 0.25
    Iyy: float = 0.25
    Izz: float = 0.40
    g: float = 9.81
    CdS: float = 0.122            # drag area C_D * S [m^2]
    rho: float = 1.225
    max_tilt: float = math.radians(30.0)
    v_a: float = 15.0             # cruise airspeed
    a_lim: float = 3.0            # reference acceleration limit
    v_climb: float = 5.0
    v_descend: float = 3.0
    dt: float = 0.005
    gust_frac: float = 0.20       # gust std as a fraction of mean wind speed
    gust_tau: float = 3.0
    # controller
    pos_wn: float = 1.5
    pos_zeta: float = 1.0
    att_wn: float = 12.0
    att_zeta: float = 0.8
    outer_every: int = 10         # position loop / gust update every this many steps
    yaw_rate_max: float = 1.0     # slew limit on the yaw command [rad/s]
    yaw_min_speed: float = 0.5    # below this reference speed hold yaw


# ----------------------------------------------------------------------------------------
# Planner-side time model (pure functions)
# ----------------------------------------------------------------------------------------
def wind_vector(speed, toward_xy=(0.0, -1.0)):
    """Mean wind vector in the model frame (blows toward `toward_xy`)."""
    n = math.hypot(toward_xy[0], toward_xy[1])
    if n == 0.0:
        return (0.0, 0.0)
    return (speed * toward_xy[0] / n, speed * toward_xy[1] / n)


def ground_speed(v_a, wind_xy, e_xy):
    """v_g = w.e + sqrt(v_a^2 - |w_perp|^2) along horizontal unit direction e."""
    wx, wy = wind_xy
    ex, ey = e_xy
    along = wx * ex + wy * ey
    perp2 = (wx * wx + wy * wy) - along * along
    r = v_a * v_a - perp2
    return along + math.sqrt(r if r > 0.0 else 0.0)


def _leg_profile(p0, p1, wind_xy, P):
    """Return (T, tr, c, D_h): duration, ramp time, cruise rate in leg fraction per second.

    Fraction lambda(t) goes 0->1: ramp up (tr), cruise at c = 1/(T - tr), ramp down (tr).
    """
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    dz = p1[2] - p0[2]
    D = math.hypot(dx, dy)
    adz = abs(dz)
    if D < 1e-9 and adz < 1e-9:
        return 0.0, 0.0, 0.0, 0.0
    a = P.a_lim
    vlim = P.v_climb if dz > 0 else P.v_descend
    if D > 1e-9:
        vg = ground_speed(P.v_a, wind_xy, (dx / D, dy / D))
        if vg < 1.0:
            vg = 1.0
        if D >= vg * vg / a:
            Th = D / vg + vg / a
            tr = vg / a
        else:
            tr = math.sqrt(D / a)
            Th = 2.0 * tr
    else:
        Th = 0.0
        tr = 0.0
    T = Th
    if adz > 1e-9:
        tr = max(tr, vlim / a)
        T = max(Th, adz / vlim + tr, 2.0 * tr)
    c = 1.0 / (T - tr)
    return T, tr, c, D


def leg_time(p0, p1, wind_xy, P=QuadParams()):
    """Hover-to-hover time of one straight leg (horizontal formula, at least the climb time)."""
    return _leg_profile(p0, p1, wind_xy, P)[0]


def path_time(waypoints, wind_xy, P=QuadParams()):
    t = 0.0
    for i in range(len(waypoints) - 1):
        t += leg_time(waypoints[i], waypoints[i + 1], wind_xy, P)
    return t


# ----------------------------------------------------------------------------------------
# Simulated quadrotor
# ----------------------------------------------------------------------------------------
class Quadrotor:
    def __init__(self, pos0, wind_xy=(0.0, 0.0), P=QuadParams(), rng=None, yaw0=0.0):
        self.P = P
        self._wm = (float(wind_xy[0]), float(wind_xy[1]))
        self._rng = rng
        wspd = math.hypot(*self._wm)
        self._sigma = P.gust_frac * wspd if rng is not None else 0.0
        self._gx = 0.0
        self._gy = 0.0
        if rng is not None and self._sigma > 0.0:
            g0 = rng.standard_normal(2)
            self._gx = float(g0[0]) * self._sigma
            self._gy = float(g0[1]) * self._sigma
        x, y, z = (float(pos0[0]), float(pos0[1]), float(pos0[2]))
        self._x, self._y, self._z = x, y, z
        self._u = self._v = self._w = 0.0
        self._p = self._q = self._r = 0.0
        # trim attitude for the mean wind at zero ground velocity
        kdm = 0.5 * P.rho * P.CdS / P.m
        ax = -kdm * wspd * self._wm[0]
        ay = -kdm * wspd * self._wm[1]
        cp, sp = math.cos(yaw0), math.sin(yaw0)
        tx = ax * cp + ay * sp
        ty = -ax * sp + ay * cp
        self._phi = math.atan(-ty / P.g)
        self._theta = math.atan(tx / P.g)
        self._psi = float(yaw0)
        self._psi_c = float(yaw0)
        self._phid = self._phi
        self._thetad = self._theta
        self._azc = 0.0
        self._k = 0
        self._steps = 0
        self._rem = 0.0
        # reference
        self._rx, self._ry, self._rz = x, y, z
        self._legs = []
        self._li = 0
        self._tau = 0.0
        self._done = True

    # -- path ----------------------------------------------------------------------------
    def set_path(self, waypoints):
        """Start a new path from the CURRENT reference position, hover-to-hover on each leg.

        The reference velocity restarts at zero, whatever the drone is doing; if the drone
        is moving, the position loop brakes it (tilt-limited). Call at/near a hover for a
        clean start.
        """
        legs = []
        cur = (self._rx, self._ry, self._rz)
        for wp in waypoints:
            nxt = (float(wp[0]), float(wp[1]), float(wp[2]))
            T, tr, c, D = _leg_profile(cur, nxt, self._wm, self.P)
            if T > 0.0:
                legs.append((cur[0], cur[1], cur[2], nxt[0] - cur[0], nxt[1] - cur[1],
                             nxt[2] - cur[2], T, tr, c, c / tr))
                cur = nxt
        self._legs = legs
        self._li = 0
        self._tau = 0.0
        self._done = len(legs) == 0
        if legs:
            self._rx, self._ry, self._rz = legs[0][0], legs[0][1], legs[0][2]

    # -- integration ---------------------------------------------------------------------
    def advance(self, duration):
        P = self.P
        dt = P.dt
        total = duration + self._rem
        n = int(total / dt + 1e-9)
        self._rem = total - n * dt
        if n <= 0:
            return
        sin, cos, sqrt, atan, atan2, hypot = (math.sin, math.cos, math.sqrt, math.atan,
                                              math.atan2, math.hypot)
        m = P.m
        g = P.g
        Ixx, Iyy, Izz = P.Ixx, P.Iyy, P.Izz
        c1 = (Izz - Iyy) / Ixx
        c2 = (Ixx - Izz) / Iyy
        c3 = (Iyy - Ixx) / Izz
        kd_drag = 0.5 * P.rho * P.CdS
        kdm = kd_drag / m
        kpp = P.pos_wn ** 2
        kdp = 2.0 * P.pos_zeta * P.pos_wn
        kpa = P.att_wn ** 2
        kda = 2.0 * P.att_zeta * P.att_wn
        max_tilt = P.max_tilt
        every = P.outer_every
        dto = every * dt
        yaw_slew = P.yaw_rate_max * dto
        yaw_vmin2 = P.yaw_min_speed ** 2
        pi = math.pi
        twopi = 2.0 * pi
        wmx, wmy = self._wm
        gphi = math.exp(-dto / P.gust_tau)
        gnoise = self._sigma * sqrt(1.0 - gphi * gphi)
        legs = self._legs
        nlegs = len(legs)
        li = self._li
        tau = self._tau
        done = self._done
        k = self._k
        n_outer = (k + n) // every + 1
        if self._rng is not None and self._sigma > 0.0:
            draws = self._rng.standard_normal(2 * n_outer).tolist()
        else:
            draws = None
        di = 0

        u, v, w = self._u, self._v, self._w
        p, q, r = self._p, self._q, self._r
        x, y, z = self._x, self._y, self._z
        phi, theta, psi = self._phi, self._theta, self._psi
        psi_c = self._psi_c
        phid, thetad, azc = self._phid, self._thetad, self._azc
        gx, gy = self._gx, self._gy
        rx, ry, rz = self._rx, self._ry, self._rz
        wx = wmx + gx
        wy = wmy + gy
        vix = viy = viz = 0.0
        # inertial velocity at entry
        sph = sin(phi); cph = cos(phi); sth = sin(theta); cth = cos(theta)
        sps = sin(psi); cps = cos(psi)
        vix = cth * cps * u + (sph * sth * cps - cph * sps) * v + (cph * sth * cps + sph * sps) * w
        viy = cth * sps * u + (sph * sth * sps + cph * cps) * v + (cph * sth * sps - sph * cps) * w
        viz = -sth * u + sph * cth * v + cph * cth * w
        leg = legs[li] if (not done and li < nlegs) else None

        for _ in range(n):
            k += 1
            if k >= every:
                k = 0
                # ---- gust (OU) ----
                if draws is not None:
                    gx = gphi * gx + gnoise * draws[di]
                    gy = gphi * gy + gnoise * draws[di + 1]
                    di += 2
                    wx = wmx + gx
                    wy = wmy + gy
                # ---- reference ----
                if not done:
                    tau += dto
                    while tau >= leg[6]:
                        tau -= leg[6]
                        li += 1
                        if li >= nlegs:
                            done = True
                            last = legs[-1]
                            rx = last[0] + last[3]
                            ry = last[1] + last[4]
                            rz = last[2] + last[5]
                            break
                        leg = legs[li]
                if done:
                    rvx = rvy = rvz = rax = ray = raz = 0.0
                else:
                    T = leg[6]; tr = leg[7]; c = leg[8]; al = leg[9]
                    if tau < tr:
                        lam = 0.5 * al * tau * tau; lad = al * tau; lacc = al
                    elif tau < T - tr:
                        lam = 0.5 * c * tr + c * (tau - tr); lad = c; lacc = 0.0
                    else:
                        s = T - tau
                        lam = 1.0 - 0.5 * al * s * s; lad = al * s; lacc = -al
                    ddx = leg[3]; ddy = leg[4]; ddz = leg[5]
                    rx = leg[0] + lam * ddx
                    ry = leg[1] + lam * ddy
                    rz = leg[2] + lam * ddz
                    rvx = lad * ddx; rvy = lad * ddy; rvz = lad * ddz
                    rax = lacc * ddx; ray = lacc * ddy; raz = lacc * ddz
                # ---- position loop ----
                # drag feed-forward at the reference velocity with the MEAN wind only
                ux_ = rvx - wmx
                uy_ = rvy - wmy
                nrm = sqrt(ux_ * ux_ + uy_ * uy_ + rvz * rvz)
                kn = kdm * nrm
                ax = rax + kpp * (rx - x) + kdp * (rvx - vix) + kn * ux_
                ay = ray + kpp * (ry - y) + kdp * (rvy - viy) + kn * uy_
                azc = raz + kpp * (rz - z) + kdp * (rvz - viz) + kn * rvz
                tz = g + azc
                if tz < 0.3 * g:
                    tz = 0.3 * g
                cp_ = cos(psi); sp_ = sin(psi)
                tx = ax * cp_ + ay * sp_
                ty = -ax * sp_ + ay * cp_
                thetad = atan(tx / tz)
                phid = atan(-ty / tz)
                tl = hypot(phid, thetad)
                if tl > max_tilt:
                    sc = max_tilt / tl
                    phid *= sc
                    thetad *= sc
                # ---- yaw command: along reference ground velocity, hold when slow ----
                if rvx * rvx + rvy * rvy > yaw_vmin2:
                    dyaw = atan2(rvy, rvx) - psi_c
                    dyaw = (dyaw + pi) % twopi - pi
                    if dyaw > yaw_slew:
                        dyaw = yaw_slew
                    elif dyaw < -yaw_slew:
                        dyaw = -yaw_slew
                    psi_c += dyaw

            # ---- attitude loop ----
            sph = sin(phi); cph = cos(phi); sth = sin(theta); cth = cos(theta)
            sps = sin(psi); cps = cos(psi)
            eps = psi_c - psi
            u2 = Ixx * (kpa * (phid - phi) - kda * p)
            u3 = Iyy * (kpa * (thetad - theta) - kda * q)
            u4 = Izz * (kpa * eps - kda * r)
            cc = cph * cth
            if cc < 0.5:
                cc = 0.5
            u1 = m * (g + azc) / cc
            if u1 < 0.0:
                u1 = 0.0

            # ---- dynamics ----
            r11 = cth * cps; r12 = sph * sth * cps - cph * sps; r13 = cph * sth * cps + sph * sps
            r21 = cth * sps; r22 = sph * sth * sps + cph * cps; r23 = cph * sth * sps - sph * cps
            r31 = -sth; r32 = sph * cth; r33 = cph * cth
            vix = r11 * u + r12 * v + r13 * w
            viy = r21 * u + r22 * v + r23 * w
            viz = r31 * u + r32 * v + r33 * w
            vrx = vix - wx
            vry = viy - wy
            vm = kd_drag * sqrt(vrx * vrx + vry * vry + viz * viz)
            fx = -vm * vrx
            fy = -vm * vry
            fz = -vm * viz
            # gravity in body: -m g (r31, r32, r33)
            fbx = r11 * fx + r21 * fy + r31 * fz - m * g * r31
            fby = r12 * fx + r22 * fy + r32 * fz - m * g * r32
            fbz = r13 * fx + r23 * fy + r33 * fz - m * g * r33 + u1
            du = fbx / m - (q * w - r * v)
            dv = fby / m - (r * u - p * w)
            dw = fbz / m - (p * v - q * u)
            dp = (u2 - c1 * Ixx * q * r) / Ixx
            dq = (u3 - c2 * Iyy * r * p) / Iyy
            dr = (u4 - c3 * Izz * p * q) / Izz
            u += dt * du; v += dt * dv; w += dt * dw
            p += dt * dp; q += dt * dq; r += dt * dr
            # kinematics with updated velocities (semi-implicit Euler)
            vix = r11 * u + r12 * v + r13 * w
            viy = r21 * u + r22 * v + r23 * w
            viz = r31 * u + r32 * v + r33 * w
            x += dt * vix; y += dt * viy; z += dt * viz
            qs = q * sph + r * cph
            phi += dt * (p + qs * sth / cth)
            theta += dt * (q * cph - r * sph)
            psi += dt * qs / cth

        self._u, self._v, self._w = u, v, w
        self._p, self._q, self._r = p, q, r
        self._x, self._y, self._z = x, y, z
        self._phi, self._theta, self._psi = phi, theta, psi
        self._psi_c = psi_c
        self._phid, self._thetad, self._azc = phid, thetad, azc
        self._gx, self._gy = gx, gy
        self._rx, self._ry, self._rz = rx, ry, rz
        self._li, self._tau, self._done, self._k = li, tau, done, k
        self._steps += n

    # -- read-only state -----------------------------------------------------------------
    def _vel(self):
        sph = math.sin(self._phi); cph = math.cos(self._phi)
        sth = math.sin(self._theta); cth = math.cos(self._theta)
        sps = math.sin(self._psi); cps = math.cos(self._psi)
        u, v, w = self._u, self._v, self._w
        return (cth * cps * u + (sph * sth * cps - cph * sps) * v + (cph * sth * cps + sph * sps) * w,
                cth * sps * u + (sph * sth * sps + cph * cps) * v + (cph * sth * sps - sph * cps) * w,
                -sth * u + sph * cth * v + cph * cth * w)

    @property
    def t(self):
        return self._steps * self.P.dt

    @property
    def pos(self):
        return (self._x, self._y, self._z)

    @property
    def vel(self):
        return self._vel()

    @property
    def speed(self):
        vx, vy, _ = self._vel()
        return math.hypot(vx, vy)

    @property
    def tilt(self):
        return math.acos(min(1.0, max(-1.0, math.cos(self._phi) * math.cos(self._theta))))

    @property
    def yaw(self):
        return self._psi

    @property
    def wind(self):
        return (self._wm[0] + self._gx, self._wm[1] + self._gy)

    @property
    def done(self):
        return self._done

    @property
    def settled(self):
        if not self._done:
            return False
        vx, vy, vz = self._vel()
        err = math.sqrt((self._x - self._rx) ** 2 + (self._y - self._ry) ** 2
                        + (self._z - self._rz) ** 2)
        return err < 0.5 and math.hypot(vx, vy) < 0.3 and abs(vz) < 0.3

    @property
    def cross_track(self):
        if not self._legs:
            return 0.0
        leg = self._legs[min(self._li, len(self._legs) - 1)]
        ddx, ddy = leg[3], leg[4]
        L2 = ddx * ddx + ddy * ddy
        px = self._x - leg[0]
        py = self._y - leg[1]
        if L2 < 1e-12:
            return math.hypot(px, py)
        s = (px * ddx + py * ddy) / L2
        s = 0.0 if s < 0.0 else (1.0 if s > 1.0 else s)
        return math.hypot(px - s * ddx, py - s * ddy)
