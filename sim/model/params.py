"""Every number of the model in one place (MODEL_SPEC.md; section numbers in the comments). Values tagged F there are
provisional until task M3 fits them to the campaign tables."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Conditions:
    """One experimental condition (section 2)."""
    light: str = "midday"            # "midday" or "dusk"
    visibility: float = 10000.0      # meteorological visibility [m]
    wind: float = 0.0                # mean wind [m/s]


@dataclass(frozen=True)
class Params:
    # ---- wide camera and the detection law (4.1, 4.2)
    nx: int = 2028
    ny: int = 1520
    hfov: float = 70.49              # [deg]
    iota_w: float = 697e-6           # pixel angle [rad]
    frame_dt: float = 0.5            # two frames a second
    cruise_tilt: float = 35.0        # below the horizon while cruising [deg] (3.4)
    H_T: float = 1.7
    D_T: float = 0.3
    # Detection law: provisional values from the Mac's own run of campaign B on 2 Dec (sim/data/mac_2dec/; 2 people,
    # 260 rows, detector score >= 0.6). The fit gave h50 8.6 px, a_h 3.6, a_C 1.2, a_L 1.6, and 0.01 false detections
    # per frame; rounded here to the cautious side. The first guesses were h50 25 px, a_h 2.5, a_C 1.5, a_L 0.5 and
    # 0.02 per frame. Task M3 replaces these with the fit to the full table.
    h50: float = 10.0
    a_h: float = 3.5
    a_C: float = 1.2
    K_s: float = 6.7
    a_L: float = 1.5
    false_rate: float = 0.01         # false detections per frame, anywhere in the footprint
    pos_noise: tuple = (0.5, 0.01)   # error of a detected position [m]: constant part, part per metre of range (4.3)
    # ---- zoom camera and the face network (5.1 - 5.5)
    iota: float = 1.435e-6 / 119.94e-3
    b_e: float = 0.063
    t_e_midday: float = 1e-3
    t_e_dusk: float = 8e-3
    shake: float = 0.011             # line-of-sight shake rate in calm air [rad/s], x (1 + wind / 5)
    d_max: float = 12.4
    mu0: float = 0.15
    sigma0: float = 0.06
    n50: float = 6.5
    m_res: float = 2.7
    sigma_alpha: float = 65.0        # [deg]
    alpha_max: float = 90.0
    eps0: float = 5.0
    sigma_eps: float = 35.0
    a_f: float = 1.0
    g_dusk: float = 0.9
    eps_out: float = 0.02            # share of looks that are garbage (5.4)
    head_yaw_sd: float = 10.0        # the head against the walking direction [deg] (4.3)
    t_look: float = 2.0              # one look, settling included [s]
    slew_rate: float = 90.0          # gimbal [deg/s] (3.4)
    d0: float = 3.0                  # a look is worth taking from here up (5.5)
    keep_out: float = 30.0           # no hover closer to a detected person, on the ground [m] (5.5)
    look_range: float = 150.0        # no look from further than this on the ground [m]
    face_z: float = 1.55
    # ---- belief (7)
    pi0: float = 0.2
    n_bar: float = 30.0
    decide: float = 0.99
    assoc_sigma: float = 3.0         # a detection belongs to a track whose predicted place is this near [m]
    assoc_min: float = 0.02
    track_lost: float = 6.0          # a track unseen this long goes back to the "not yet seen" maps [s]
    mix_dist: float = 3.0            # two tracked people this close can be confused: they share their weights [m]
    # Frames taken moments apart are not independent tries: a person hidden from the drone by something the
    # Python world does not have (it disagrees with Unreal on about 5 % of sight lines, tests/verify_los.py) stays
    # hidden for a while. So however many frames of one pass show nobody in a cell, the pass leaves at least
    # `hidden` of the probability that somebody is there; passes more than a few `visit_s` apart count separately.
    hidden: float = 0.05
    visit_s: float = 10.0
    # ---- planner (8)
    k_fixed: int = 200
    k_info: int = 200
    k_max: int = 12
    L: float = 150.0
    replan_every: float = 5.0
    switch_gain: float = 1.5         # a new plan replaces the one being flown only if it is this much better
    t_max: float = 1800.0            # a run stops undecided after this long [s]

    def t_e(self, light):
        return self.t_e_dusk if light == "dusk" else self.t_e_midday
