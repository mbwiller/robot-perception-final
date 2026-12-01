"""exchange/frames_contract.py -- the single coordinate and projection contract between the Python model and Unreal.

Pure standard-library Python so it imports unchanged inside Unreal's editor Python (no numpy) and on Matt's machine.
Nobody re-implements any of this; both tracks import it. Spec: UE_SIMULATION_PLAN.md section 2.4 and the math model
sections 2-4 (inputs/Math model (1).md). Run `python3 exchange/frames_contract.py` for the self-test.

Model frame (right-handed): x east, y north, z up, METRES.
    Pan psi and tilt phi per (2.1). delta = phi - 90 deg is the depression angle: 0 = horizon, 90 = nadir.
    phi lies in [90, 180] deg. Optical axis (2.3): o = (sin psi cos delta, -cos psi cos delta, -sin delta),
    so psi = 0 looks SOUTH and psi = 90 deg looks EAST.
    Camera frame (2.2): (r_T)_B = H_phi^T H_psi^T r_T. x_B points image-LEFT, y_B points image-UP, z_B along the axis.
    Pixels (3.2): row = N_y/2 - y_V/mu (down), col = N_x/2 - x_V/mu (right); origin top-left; (row, col) = (x_P, y_P).

UE frame (left-handed): X forward = model east, Y right = model south, Z up, CENTIMETRES.
    Rotator (Pitch, Yaw, Roll) in degrees; Yaw positive from +X toward +Y; Pitch positive nose-up.
    Yaw_UE = 90 - psi, Pitch_UE = -delta, Roll = 0.
    CAUTION: the unreal.Rotator(...) constructor takes (roll, pitch, yaw), not (pitch, yaw, roll).
    Use ue_rotator_args() to get the constructor order.
"""
import math

# --------------------------------------------------------------------------------------------------------------
# Cameras (math model section 16; plan section 2.5). lambda_px is for the NATIVE size; scale with render_scale.
# --------------------------------------------------------------------------------------------------------------
CAMERAS = {
    #        native N_x, N_y, HFOV (deg) fixed by the native focal length in pixels
    "ir":  {"native_N_x": 640,  "native_N_y": 512,  "lambda_px_native": 1125.0,
            "hfov_deg": 2.0 * math.degrees(math.atan(320.0 / 1125.0)),            # 31.756 deg
            "default_render_scale": 2.0},
    "rgb": {"native_N_x": 4056, "native_N_y": 3040,
            "lambda_px_native": (0.5 * math.hypot(4056.0, 3040.0)) / math.tan(math.radians(82.9 / 2.0)),  # 2870.6
            "hfov_deg": None,                                                       # filled below
            "default_render_scale": 0.25},
    "dep": {"native_N_x": 848,  "native_N_y": 480,  "lambda_px_native": 424.0,
            "hfov_deg": 90.0, "default_render_scale": 1.0},
}
CAMERAS["rgb"]["hfov_deg"] = 2.0 * math.degrees(math.atan(2028.0 / CAMERAS["rgb"]["lambda_px_native"]))  # 70.49 deg


def lambda_px_from_hfov(N_x, hfov_deg):
    """(3.5): lambda_px = N_x / (2 tan eta_h)."""
    return N_x / (2.0 * math.tan(math.radians(hfov_deg) / 2.0))


def hfov_from_lambda_px(N_x, lambda_px):
    return 2.0 * math.degrees(math.atan(N_x / (2.0 * lambda_px)))


def half_angles_deg(lambda_px, N_x, N_y):
    """(3.5): (eta_h, eta_v) in degrees."""
    return (math.degrees(math.atan(N_x / (2.0 * lambda_px))), math.degrees(math.atan(N_y / (2.0 * lambda_px))))


def camera_spec(name, render_scale=None):
    """Rendered-image camera block: sizes, lambda_px and IFOV iota at the render scale (plan section 2.5)."""
    c = CAMERAS[name]
    s = c["default_render_scale"] if render_scale is None else float(render_scale)
    N_x, N_y = int(round(c["native_N_x"] * s)), int(round(c["native_N_y"] * s))
    lam = c["lambda_px_native"] * s
    eta_h, eta_v = half_angles_deg(lam, N_x, N_y)
    return {"name": name, "N_x": N_x, "N_y": N_y, "native_N_x": c["native_N_x"], "native_N_y": c["native_N_y"],
            "hfov_deg": c["hfov_deg"], "lambda_px": lam, "lambda_px_native": c["lambda_px_native"],
            "iota_rad": 1.0 / lam, "render_scale": s, "eta_h_deg": eta_h, "eta_v_deg": eta_v}


# --------------------------------------------------------------------------------------------------------------
# Positions and rotations
# --------------------------------------------------------------------------------------------------------------
def ue_to_model_pos(X_cm, Y_cm, Z_cm):
    """UE centimetres (left-handed) -> model metres (right-handed, z up)."""
    return (X_cm / 100.0, -Y_cm / 100.0, Z_cm / 100.0)


def model_to_ue_pos(x_m, y_m, z_m):
    """Model metres -> UE centimetres."""
    return (100.0 * x_m, -100.0 * y_m, 100.0 * z_m)


def model_to_ue_rot(pan_psi_deg, tilt_phi_deg):
    """Model (psi, phi) in degrees -> UE rotator as (pitch, yaw, roll) in degrees."""
    delta = tilt_phi_deg - 90.0
    return (-delta, (90.0 - pan_psi_deg) % 360.0, 0.0)


def ue_to_model_rot(pitch_deg, yaw_deg, roll_deg=0.0):
    """UE (pitch, yaw[, roll]) in degrees -> model (psi, phi) in degrees. Roll must be 0."""
    if abs(((roll_deg + 180.0) % 360.0) - 180.0) > 1e-6:
        raise ValueError("camera roll must be 0 (gimbal-stabilised); got %r" % roll_deg)
    delta = -pitch_deg
    return ((90.0 - yaw_deg) % 360.0, 90.0 + delta)


def ue_rotator_args(pitch_deg, yaw_deg, roll_deg=0.0):
    """Argument order for the unreal.Rotator constructor: (roll, pitch, yaw)."""
    return (roll_deg, pitch_deg, yaw_deg)


def depression_deg(tilt_phi_deg):
    return tilt_phi_deg - 90.0


# --------------------------------------------------------------------------------------------------------------
# Rotation matrices (2.1) and camera axes
# --------------------------------------------------------------------------------------------------------------
def _H_psi(psi):
    c, s = math.cos(psi), math.sin(psi)
    return ((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0))


def _H_phi(phi):
    c, s = math.cos(phi), math.sin(phi)
    return ((1.0, 0.0, 0.0), (0.0, c, -s), (0.0, s, c))


def _matvec(M, v):
    return tuple(M[i][0] * v[0] + M[i][1] * v[1] + M[i][2] * v[2] for i in range(3))


def _matTvec(M, v):
    return tuple(M[0][i] * v[0] + M[1][i] * v[1] + M[2][i] * v[2] for i in range(3))


def camera_axes(pan_psi_deg, tilt_phi_deg):
    """Unit vectors (x_B, y_B, z_B) of the camera frame expressed in the model frame: columns of H_psi H_phi.
    x_B = image-left, y_B = image-up, z_B = optical axis (2.3)."""
    Hpsi, Hphi = _H_psi(math.radians(pan_psi_deg)), _H_phi(math.radians(tilt_phi_deg))
    axes = []
    for e in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)):
        axes.append(_matvec(Hpsi, _matvec(Hphi, e)))
    return tuple(axes)


def optical_axis(pan_psi_deg, tilt_phi_deg):
    """(2.3) o = (sin psi cos delta, -cos psi cos delta, -sin delta)."""
    ps, d = math.radians(pan_psi_deg), math.radians(tilt_phi_deg - 90.0)
    return (math.sin(ps) * math.cos(d), -math.cos(ps) * math.cos(d), -math.sin(d))


def to_camera_frame(xc_m, pan_psi_deg, tilt_phi_deg, xT_m):
    """(2.2): (r_x, r_y, r_z) of point xT relative to pinhole xc, in the camera frame (metres)."""
    Hpsi, Hphi = _H_psi(math.radians(pan_psi_deg)), _H_phi(math.radians(tilt_phi_deg))
    rT = (xT_m[0] - xc_m[0], xT_m[1] - xc_m[1], xT_m[2] - xc_m[2])
    return _matTvec(Hphi, _matTvec(Hpsi, rT))


def project(xc_m, pan_psi_deg, tilt_phi_deg, xT_m, lambda_px, N_x, N_y):
    """(2.2), (3.1), (3.2): returns (row, col, r_z, r). Row down, col right, image centre at (N_y/2, N_x/2).
    Pixel centres sit at half-integers: the pixel (i, j) covers rows [i, i+1) and cols [j, j+1).
    Raises ValueError when the point is behind the camera (r_z <= 0)."""
    bx, by, bz = to_camera_frame(xc_m, pan_psi_deg, tilt_phi_deg, xT_m)
    if bz <= 0.0:
        raise ValueError("point is behind the camera (r_z = %.3f m)" % bz)
    col = N_x / 2.0 - lambda_px * bx / bz           # x_V points image-left
    row = N_y / 2.0 - lambda_px * by / bz           # y_V points image-up
    return row, col, bz, math.sqrt(bx * bx + by * by + bz * bz)


def in_image(row, col, N_x, N_y):
    """(4.1) for one point: its image lies on the sensor rectangle."""
    return 0.0 <= row <= N_y and 0.0 <= col <= N_x


def pixel_ray(pan_psi_deg, tilt_phi_deg, row, col, lambda_px, N_x, N_y):
    """Unit direction in the model frame of the ray through image point (row, col). Inverse of project()."""
    xV = N_x / 2.0 - col                             # in pixels (mu = 1 pixel)
    yV = N_y / 2.0 - row
    xB, yB, zB = camera_axes(pan_psi_deg, tilt_phi_deg)
    v = tuple(xV * xB[i] + yV * yB[i] + lambda_px * zB[i] for i in range(3))
    n = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2)
    return (v[0] / n, v[1] / n, v[2] / n)


def back_project(xc_m, pan_psi_deg, tilt_phi_deg, row, col, r_z_m, lambda_px, N_x, N_y):
    """(3.4): world point of pixel (row, col) with planar depth r_z (metres). Use for the depth EXR (cm / 100)."""
    xV = N_x / 2.0 - col
    yV = N_y / 2.0 - row
    xB, yB, zB = camera_axes(pan_psi_deg, tilt_phi_deg)
    k = r_z_m / lambda_px
    return tuple(xc_m[i] + k * (xV * xB[i] + yV * yB[i] + lambda_px * zB[i]) for i in range(3))


def range_from_depth(row, col, r_z_m, lambda_px, N_x, N_y):
    """(3.3): slant range from planar depth."""
    xV = N_x / 2.0 - col
    yV = N_y / 2.0 - row
    return r_z_m * math.sqrt(1.0 + (xV * xV + yV * yV) / (lambda_px * lambda_px))


def aim_at(xc_m, xT_m):
    """(psi, phi) in degrees that put point xT on the optical axis of a camera at xc (inverse of (2.3))."""
    dx, dy, dz = (xT_m[i] - xc_m[i] for i in range(3))
    psi = math.degrees(math.atan2(dx, -dy)) % 360.0
    delta = math.degrees(math.atan2(-dz, math.hypot(dx, dy)))
    if delta < 0.0:
        raise ValueError("target is above the horizon (delta = %.2f deg); the gimbal only looks down" % delta)
    return psi, 90.0 + delta


def ground_hit(xc_m, direction, z_ground_m=0.0):
    """Intersection of a ray from xc along `direction` with the plane z = z_ground, or None if it points up."""
    if direction[2] >= 0.0:
        return None
    t = (z_ground_m - xc_m[2]) / direction[2]
    return (xc_m[0] + t * direction[0], xc_m[1] + t * direction[1], z_ground_m)


def footprint_corners(xc_m, pan_psi_deg, tilt_phi_deg, lambda_px, N_x, N_y, z_ground_m=0.0):
    """(4.2) on flat ground: the four sensor corners (pixel edges, not pixel centres) sent to the ground.
    Order: top-left, top-right, bottom-right, bottom-left of the image. Entries are None where the corner ray
    does not reach the ground (looks at or above the horizon)."""
    out = []
    for row, col in ((0.0, 0.0), (0.0, float(N_x)), (float(N_y), float(N_x)), (float(N_y), 0.0)):
        out.append(ground_hit(xc_m, pixel_ray(pan_psi_deg, tilt_phi_deg, row, col, lambda_px, N_x, N_y), z_ground_m))
    return out


# --------------------------------------------------------------------------------------------------------------
# Self-test: run `python3 exchange/frames_contract.py`
# --------------------------------------------------------------------------------------------------------------
def _close(a, b, tol):
    return abs(a - b) <= tol


def self_test(verbose=True):
    checks = []

    def ok(name, cond):
        checks.append((name, bool(cond)))
        if verbose:
            print("%s  %s" % ("PASS" if cond else "FAIL", name))

    # camera geometry against Section 15
    ir, rgb, dep = camera_spec("ir", 1.0), camera_spec("rgb", 1.0), camera_spec("dep", 1.0)
    ok("lambda_px ir/rgb/dep = 1125 / 2870 / 424", _close(ir["lambda_px"], 1125, 0.5) and _close(rgb["lambda_px"], 2870, 1.0)
       and _close(dep["lambda_px"], 424, 0.5))
    ok("iota ir/rgb/dep = 0.889 / 0.348 / 2.358 mrad", _close(1e3 * ir["iota_rad"], 0.889, 0.001)
       and _close(1e3 * rgb["iota_rad"], 0.348, 0.001) and _close(1e3 * dep["iota_rad"], 2.358, 0.001))
    ok("half angles ir 15.9/12.8, rgb 35.3/27.9, dep 45.0/29.5 deg",
       _close(ir["eta_h_deg"], 15.9, 0.1) and _close(ir["eta_v_deg"], 12.8, 0.1) and _close(rgb["eta_h_deg"], 35.3, 0.1)
       and _close(rgb["eta_v_deg"], 27.9, 0.1) and _close(dep["eta_h_deg"], 45.0, 0.01) and _close(dep["eta_v_deg"], 29.5, 0.1))
    ok("HFOV ir/rgb/dep = 31.756 / 70.49 / 90.0 deg", _close(ir["hfov_deg"], 31.756, 0.002) and _close(rgb["hfov_deg"], 70.49, 0.01)
       and _close(dep["hfov_deg"], 90.0, 1e-9))
    ir2 = camera_spec("ir", 2.0)
    ok("render_scale 2 doubles lambda_px and sizes (2250, 1280x1024)", ir2["lambda_px"] == 2250.0 and (ir2["N_x"], ir2["N_y"]) == (1280, 1024))
    rgbq = camera_spec("rgb", 0.25)
    ok("render_scale 0.25 rgb -> 1014x760, lambda_px 717.6", (rgbq["N_x"], rgbq["N_y"]) == (1014, 760) and _close(rgbq["lambda_px"], 717.6, 0.3))

    # rotation round trips and the UE forward/right/up identities
    allok = True
    for psi in (0.0, 37.0, 90.0, 180.0, 215.0, 359.0):
        for phi in (90.0, 120.0, 150.0, 180.0):
            p, y, r = model_to_ue_rot(psi, phi)
            ps2, ph2 = ue_to_model_rot(p, y, r)
            allok &= _close((ps2 - psi + 180.0) % 360.0 - 180.0, 0.0, 1e-9) and _close(ph2, phi, 1e-9)
            # UE forward/right/up for (pitch p, yaw y), converted to the model frame by (X, -Y, Z)
            pr, yr = math.radians(p), math.radians(y)
            fwd_ue = (math.cos(pr) * math.cos(yr), math.cos(pr) * math.sin(yr), math.sin(pr))
            right_ue = (-math.sin(yr), math.cos(yr), 0.0)
            up_ue = (-math.sin(pr) * math.cos(yr), -math.sin(pr) * math.sin(yr), math.cos(pr))
            to_model = lambda v: (v[0], -v[1], v[2])
            xB, yB, zB = camera_axes(psi, phi)
            o = optical_axis(psi, phi)
            allok &= all(_close(a, b, 1e-9) for a, b in zip(to_model(fwd_ue), o))
            allok &= all(_close(a, b, 1e-9) for a, b in zip(to_model(fwd_ue), zB))
            allok &= all(_close(a, -b, 1e-9) for a, b in zip(to_model(right_ue), xB))   # x_B = -UE right (image-left)
            allok &= all(_close(a, b, 1e-9) for a, b in zip(to_model(up_ue), yB))       # y_B = UE up (image-up)
    ok("model_to_ue_rot <-> ue_to_model_rot round trip; UE forward = optical axis, x_B = -right, y_B = up", allok)
    ok("psi = 0 looks south, psi = 90 looks east", all(_close(a, b, 1e-12) for a, b in zip(optical_axis(0.0, 90.0), (0.0, -1.0, 0.0)))
       and all(_close(a, b, 1e-12) for a, b in zip(optical_axis(90.0, 90.0), (1.0, 0.0, 0.0))))
    ok("nadir: model (psi 0, phi 180) -> UE (pitch -90, yaw 90, roll 0)", model_to_ue_rot(0.0, 180.0) == (-90.0, 90.0, 0.0))
    ok("ue_rotator_args(pitch -90, yaw 90) = (0, -90, 90) for unreal.Rotator(roll, pitch, yaw)", ue_rotator_args(-90.0, 90.0) == (0.0, -90.0, 90.0))
    ok("positions: model (1, 2, 3) m <-> UE (100, -200, 300) cm", model_to_ue_pos(1, 2, 3) == (100.0, -200.0, 300.0)
       and ue_to_model_pos(100.0, -200.0, 300.0) == (1.0, 2.0, 3.0))

    # projection at nadir from 50 m, thermal native
    lam, Nx, Ny = ir["lambda_px"], ir["N_x"], ir["N_y"]
    xc = (0.0, 0.0, 50.0)
    row, col, rz, r = project(xc, 0.0, 180.0, (0.0, 0.0, 0.0), lam, Nx, Ny)
    ok("nadir target below the camera projects to the image centre (256, 320), r_z = r = 50", _close(row, 256, 1e-9) and _close(col, 320, 1e-9)
       and _close(rz, 50, 1e-9) and _close(r, 50, 1e-9))
    row_e, col_e, _, _ = project(xc, 0.0, 180.0, (8.0, 0.0, 0.0), lam, Nx, Ny)
    row_n, col_n, _, _ = project(xc, 0.0, 180.0, (0.0, 8.0, 0.0), lam, Nx, Ny)
    ok("psi = 0 nadir: east is image-LEFT (col 140), north is image-DOWN (row 436)",
       _close(col_e, 320 - 1125 * 8 / 50, 1e-9) and _close(row_e, 256, 1e-9) and _close(row_n, 256 + 180, 1e-9) and _close(col_n, 320, 1e-9))
    row_e2, col_e2, _, _ = project(xc, 90.0, 180.0, (8.0, 0.0, 0.0), lam, Nx, Ny)
    ok("psi = 90 nadir: east is image-UP (row 76)", _close(row_e2, 76, 1e-9) and _close(col_e2, 320, 1e-9))
    # 1 m is 22.5 px at 50 m: g = iota r = 4.44 cm
    ok("pixel ground size at 50 m nadir = 4.44 cm", _close(100 * ir["iota_rad"] * 50.0, 4.44, 0.005))

    # oblique: camera north of target, psi = 0, delta = 60 -> target on axis
    psi, phi = aim_at((0.0, 50.0 / math.tan(math.radians(60.0)), 50.0), (0.0, 0.0, 0.0))
    ok("aim_at: camera 28.87 m north of target at h 50 -> psi 0, delta 60", _close(psi, 0.0, 1e-9) and _close(phi, 150.0, 1e-9))
    psi, phi = aim_at((60.0, 0.0, 50.0), (165.0, 0.0, 0.0))
    ok("aim_at: LOS test geometry -> psi 90, delta = atan(50/105) = 25.46", _close(psi, 90.0, 1e-9) and _close(phi - 90.0, math.degrees(math.atan(50.0 / 105.0)), 1e-9))

    # footprint at delta = 60 from (4.3): D_near 15.5, D_far 46.3, W_near 29.0, W_far 37.8 (Section 15)
    h = 50.0
    c = footprint_corners((0.0, 0.0, h), 0.0, 150.0, lam, Nx, Ny)
    # looking south: near edge is the image bottom, far edge the image top; distances are -y
    d_far = -0.5 * (c[0][1] + c[1][1]); d_near = -0.5 * (c[2][1] + c[3][1])
    w_far = abs(c[0][0] - c[1][0]); w_near = abs(c[2][0] - c[3][0])
    ok("footprint corners at delta 60, h 50: D 15.5/46.3, W 29.0/37.8", _close(d_near, 15.5, 0.05) and _close(d_far, 46.3, 0.05)
       and _close(w_near, 29.0, 0.05) and _close(w_far, 37.8, 0.05))
    c = footprint_corners((0.0, 0.0, h), 0.0, 120.0, lam, Nx, Ny)
    d_far = -0.5 * (c[0][1] + c[1][1]); d_near = -0.5 * (c[2][1] + c[3][1])
    w_far = abs(c[0][0] - c[1][0]); w_near = abs(c[2][0] - c[3][0])
    ok("footprint corners at delta 30, h 50: D 54.0/161.7, W 40.8/93.9", _close(d_near, 54.0, 0.05) and _close(d_far, 161.7, 0.1)
       and _close(w_near, 40.8, 0.05) and _close(w_far, 93.9, 0.1))

    # back-projection inverts projection on an oblique look
    xc, psi, phi = (12.0, -7.0, 50.0), 215.0, 140.0
    pt = (30.0, 20.0, 1.3)
    row, col, rz, r = project(xc, psi, phi, pt, lam, Nx, Ny)
    back = back_project(xc, psi, phi, row, col, rz, lam, Nx, Ny)
    ok("back_project(project(p)) == p and range_from_depth == r", all(_close(a, b, 1e-9) for a, b in zip(back, pt))
       and _close(range_from_depth(row, col, rz, lam, Nx, Ny), r, 1e-9))

    n_fail = sum(1 for _, c in checks if not c)
    if verbose:
        print("%d checks, %d failed" % (len(checks), n_fail))
    return n_fail == 0


if __name__ == "__main__":
    import sys
    sys.exit(0 if self_test() else 1)
