"""Every number of the model in one place (MODEL_SPEC.md; section numbers in the comments). Values tagged F there are
fitted to the campaign tables by task M3 on 6 Dec."""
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
    # Detection law: fitted on 6 Dec (task M3) to campaign B from the Windows machine (sim/data/detector_hits.csv:
    # 29 people, 210 frames, 2,757 people in frame; a box counts from detector score 0.6) by model/fit_sensors.py.
    # Where the law says under 0.1 or over 0.9 it is within 0.1 of the detected share in 64 of 65 arc cells. In the
    # 25 cells in between it is right on average (0.56 against 0.61 detected) and wrong cell by cell (6 of 25):
    # a cell is one frame, and the people of one frame are found or missed together. Before: the Mac's 2 people,
    # h50 10 px, a_h 3.5, a_C 1.2, a_L 1.5, 0.01 false detections per frame.
    h50: float = 8.5
    a_h: float = 3.0
    a_C: float = 1.1
    K_s: float = 6.7
    a_L: float = 1.2
    false_rate: float = 0.043        # false detections per frame, anywhere in the footprint (9 in the 210 frames)
    pos_noise: tuple = (0.5, 0.01)   # error of a detected position [m]: constant part, part per metre of range (4.3)
    # ---- zoom camera and the face network (5.1 - 5.5)
    iota: float = 1.435e-6 / 119.94e-3
    b_e: float = 0.063
    t_e_midday: float = 1e-3
    t_e_dusk: float = 8e-3
    shake: float = 0.011             # line-of-sight shake rate in calm air [rad/s], x (1 + wind / 5)
    # Face law: fitted on 6 Dec (task M3) to campaign A from the Windows machine (sim/data/face_scores.csv: 29
    # people, 16,385 rows) by model/fit_sensors.py: within 20 % of the measured separation in 284 of the 288 cells
    # where it is 3 or more. Before: the Mac's 16 people, d_max 12.0, mu0 0.068, sigma0 0.073, n50 5.8, eps0 6,
    # sigma_eps 44, a_f 0.17, g_dusk 0.70, g_sun 0.80.
    d_max: float = 11.5
    mu0: float = 0.062
    sigma0: float = 0.077
    n50: float = 6.0
    m_res: float = 2.5
    sigma_alpha: float = 78.0        # [deg]
    alpha_max: float = 110.0         # no look counts from further round than this [deg]: just past the 105 tested
    alpha_high: tuple = (30.0, 60.0, 80.0)   # above 30 deg of camera elevation that limit falls, to 80 deg at 60 deg
    eps0: float = 4.0
    sigma_eps: float = 45.0
    a_f: float = 0.12
    g_dusk: float = 0.71
    g_sun: float = 0.81              # midday, the face lit from another side than on the reference photo
    # A walking person in a search, against the law above. Not from campaign A: its walking renders (mid-stride, the
    # camera 20 deg up, lit as on the reference photo) score as the standing ones do, 1.00 for every one of the 29
    # people. From the looks at the missing person in the two searches run with people walking (Mac, 16 people, 5
    # looks from 36 to 46 deg up; Windows, 29 people, 8 looks): the score was 0.57 of the law in both. Cause not
    # found. The ten runs of task J5 measure it on more people (model/fit_sensors.py prints it).
    g_walk: float = 0.6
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
