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
    # Detection law: provisional values from the Mac's own runs of campaign B on 2 Dec (2 people, detector score
    # >= 0.6). Two fits, both rough with 2 people: the first run gave h50 8.6 px, a_h 3.6, a_C 1.2, a_L 1.6 and
    # 0.01 false detections per frame; the rerun with people at full detail (the table in sim/data/mac_2dec/,
    # model/fit_sensors.py) h50 7.0, a_h 2.6, a_C 1.1, a_L 1.0 and 0.014. The values here are on the cautious side
    # of both. The first guesses were h50 25 px, a_h 2.5, a_C 1.5, a_L 0.5 and 0.02 per frame. Task M3 replaces
    # these with the fit to the full table.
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
    # Face law: provisional values from the Mac's own campaign A (sim/data/mac_2dec/, 16 people, 5,440 rows), fitted
    # by model/fit_sensors.py on 2 Dec. Task M3 replaces them with the fit to the full table.
    d_max: float = 12.0
    mu0: float = 0.068
    sigma0: float = 0.073
    n50: float = 5.8
    m_res: float = 2.5
    sigma_alpha: float = 78.0        # [deg]
    alpha_max: float = 110.0         # no look counts from further round than this [deg]: just past the 105 tested
    alpha_high: tuple = (30.0, 60.0, 80.0)   # above 30 deg of camera elevation that limit falls, to 80 deg at 60 deg
    eps0: float = 6.0
    sigma_eps: float = 44.0
    a_f: float = 0.17
    g_dusk: float = 0.70
    g_sun: float = 0.80              # midday, the face lit from another side than on the reference photo
    k_blur: float = 0.5              # smear along one direction counts this much of a pixel of the same length
    pf_n: tuple = (2.0, 4.0)         # a face starts to be found / is always found from this many eye pixels
    pf_alpha: tuple = (100.0, 150.0) # a face is always found up to / never found beyond this yaw [deg]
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
    # A person whose track has ended is remembered: they still exist, with what the looks at them said, somewhere
    # the walking model can have taken them. A later detection there is probably them again. False: they are folded
    # into the "not yet seen" maps and forgotten as soon as the drone looks at an empty place where they might be.
    memory: bool = False             # tried 2 Dec: no shorter searches (present 200 s against 244, absent 1028 against 942)
    exists: float = 0.95             # chance that an ended track was a person of their own (not somebody tracked twice)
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
