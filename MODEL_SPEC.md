# MODEL_SPEC.md — what gets built, with every number

Status: **draft for approval (gate G1 in `TASKS.md`)**. No model code is written until Matt and JP approve section 0.

Every number carries a tag:

| Tag | Meaning |
| --- | --- |
| **S** | Sourced: a datasheet, the textbook, or the map data |
| **M** | Measured by us on renders |
| **F** | Provisional; to be fitted from the two measurement campaigns (tasks J2, J3, M3) |
| **A** | Assumed: a choice made here that has no outside source. Change it if you disagree |

Textbook = Ferrari and Wettergren, *Information-Driven Planning and Control* (2021). Its equation numbers below were read from the PDF for this spec; task M7 re-checks each one before it goes in the report.

---

## 0. Choices to approve

These are the judgement calls. Each has a reason; say yes or give a change.

1. **Who the missing person might be.** At any moment the drone holds a probability for each of: "not on the island", "tracked person j" for every person it has detected, and "someone I have not seen yet, on path cell c". Seeing a new person moves probability from "not seen yet" to a new track. (Section 7.)
2. **Tracks keep their identity.** Once a person has been detected, the drone can always tell which track they are, even after losing sight of them. In Unreal this is enforced with the per-person mask. Real trackers swap identities; we do not model that.
3. **One look cannot decide.** The face score model includes a 2% chance that a look is garbage (wrong face cropped, corrupted frame). This caps how much one look can prove, so naming a person takes at least two agreeing looks at them. It matches what you said about confidence coming from more than one pass, and it protects against one bad frame naming the wrong person. (Section 5.4.)
4. **The person detector is a pretrained network** run on the wide camera: first choice YOLOX-s (Apache-2.0 licence, runs in onnxruntime). If it does poorly on rendered people seen from above, another pretrained detector replaces it and the model form stays. (Section 4.)
5. **29 people in Unreal, not 32.** Epic ships 29 preset characters. Python-only runs still use 8, 16, 32 and 64.
6. **15 minutes is a search time limit, not a battery.** DJI lists up to 55 minutes of flight for the aircraft class we copy (without a camera), so "one battery" would be wrong in the report.
7. **Launch point:** the open lawn south of the campus at (−150, −40) m. 300 m of search area lies north of it and 660 m south, so the drone can choose wrongly.
8. **Search area boundary:** the island south of x = 150 m, just south of the Queensboro Bridge (its two towers on the island stand at x = 170 and 188 m).
9. **Cruise at 15 m/s,** below the aircraft's 17 m/s normal-mode limit.
10. **Wind, light and camera shake** enter through three assumed numbers in section 5.2 (exposure 1 ms at midday and 8 ms at dusk; shake rate 0.011 rad/s in calm air, doubling at 5 m/s wind). They decide how hard dusk and wind are, and nothing outside this project fixes them.
11. **Planner objective:** information gained per second, rather than the textbook's weighted sum of distance and information. (Section 8.3 says why they are the same thing with the weight chosen automatically.)

---

## 1. One run in plain words

1. The drone takes off from the lawn with a map of the island, a reference photo of the missing person, and no knowledge of where anyone is.
2. Its wide camera looks ahead and down as it flies. A person-detector network marks people in each frame. Each new person becomes a track with a position, a walking direction and a probability of being the missing person.
3. To check a tracked person, the drone flies to a point in front of their face, at least 30 m away, hovers, points the zoom camera, and takes a look. A face network compares the face with the reference photo and returns a score.
4. A low score removes most of that person's probability. A high score raises it. Probability removed from one candidate is shared among everyone else, including "not seen yet" and "not on the island".
5. The planner keeps choosing the next flight that gains the most information per second: either a look at a tracked person from a good spot, or a pass over ground it has not seen.
6. The run ends when one person passes 99% ("found"), "not on the island" passes 99%, or 15 minutes pass.

---

## 2. Scenario

Frame: origin at Cornell Tech (40.7557° N, 73.9560° W), x along the island towards the north end, y towards Manhattan, z up, metres. z up matches the textbook's quadcopter convention (§7.2.2).

| Quantity | Value | Tag |
| --- | --- | --- |
| Search area | island with x ≤ 150 m: x −810..150, y −140..76, 13.8 ha | S (map) |
| Paths people walk on | 5.8 km of mapped walkways inside the area; main connected piece 5.58 km, 342 junction or bend points | S (map) |
| Buildings in the area | 49 solids; tallest 86 m (The House), 68 m (hotel), 34 m (Tata), 24 m (Bloomberg) | S, M (lidar) |
| Trees in the area | 569; median height 7.4 m, tallest 24.5 m; crowns cover about 10% of the land | M (lidar) |
| Launch point | (−150, −40, 0) m | A |
| People, Unreal | 29 distinct faces | S (preset count) |
| People, Python | 8, 16, 32, 64 | from the 30 Nov talk |
| Walking speed | constant per person, uniform on 1.1–1.6 m/s | A |
| Person box | 0.5 × 0.3 × 1.7 m; eyes at 1.60 m; eyes 63 mm apart | A; 63 mm S |
| Missing person present | probability 0.8; when absent, the reference photo is of a face that is not in the crowd | from the talk |
| Search time limit | 900 s | from the talk |
| Declare threshold | 0.99 for a person and for "not on the island" | from the talk |
| Flight altitudes | 20, 30, 40 m above ground | from the talk |
| Closest approach | 30 m horizontally from any detected person | from the talk |
| Clearance | 3 m above any roof or tree top under the drone | A |

**Conditions (the handout's "environmental conditions"):**

| Condition | Levels | Affects |
| --- | --- | --- |
| Wind (mean speed) | calm, 5, 10 m/s | the drone's ground speed and tilt; camera shake |
| Visibility | 10 km, 1 km, 300 m | contrast of people and faces with distance |
| Light | midday, dusk | exposure time, hence blur; image noise |

Not modelled: rain, night, sloping ground, people reacting to the drone, hats or hoods, identity swaps between tracks, radio delay.

---

## 3. Robot: quadrotor with a gimballed camera

### 3.1 Dynamics (textbook §7.2.2)

State $[u\ v\ w\ p\ q\ r\ x\ y\ z\ \phi\ \theta\ \psi]^{\mathsf T}$: body velocities, body rates, inertial position, roll, pitch, yaw. Kinematics (7.29)–(7.31). Newton–Euler dynamics (7.32)–(7.33):

$$m\dot{\mathbf v}_B + \boldsymbol\omega\times m\mathbf v_B = \mathbf f_{\rm gravity} + [0\ 0\ u_1]^{\mathsf T} + \mathbf f_{\rm wind},\qquad \mathbf J\dot{\boldsymbol\omega} + \boldsymbol\omega\times\mathbf J\boldsymbol\omega = [u_2\ u_3\ u_4]^{\mathsf T}$$

- $u_1$ is total thrust and $u_2, u_3, u_4$ the body moments, as the textbook defines them from the rotor speeds.
- Wind enters as the textbook does it: air-relative velocity $\mathbf v_r = \mathbf v_I - \boldsymbol\upsilon$ (7.16), drag $f_D = \tfrac12 C_D\rho S V_r^2$ (7.36) along $-\mathbf v_r$.
- Left out: the rotor gyroscopic term (the textbook drops it too in (7.42)), rotor spin-up time, and the rotor side-force tables of (7.39)–(7.40).
- The textbook prints the first three lines of (7.35) with one dot although they are accelerations (its Example 7.4 writes them with two). We use the Newton–Euler form above, which avoids the issue.

| Parameter | Value | Tag and source |
| --- | --- | --- |
| Aircraft class | DJI Matrice 300 RTK with Zenmuse H20 | from the talk |
| Mass $m$ | 7.0 kg | A (6.3 kg aircraft with batteries plus 0.7 kg camera; DJI's figure to be confirmed) |
| Inertia $I_{xx}=I_{yy}$, $I_{zz}$ | 0.25, 0.40 kg m² | A (four 0.5 kg motor-arm masses at 0.45 m plus the body) |
| Max tilt | 30° | S (DJI) |
| Max speed, max climb | 23 m/s (17 m/s normal mode), 6 m/s | S (DJI) |
| Drag area $C_D S$ | 0.122 m² | derived: the value that makes 30° tilt give 23 m/s |
| Air density | 1.225 kg/m³ | S |
| Gust model | mean wind plus a first-order random gust: standard deviation 20% of the mean, time constant 3 s | A |
| Wind direction | from the south-west, across the island | A |
| Integration step | 0.005 s | A |

### 3.2 Controller

The textbook gives no controller, only references to PID about hover. We use a standard cascade designed on the hover linearisation of Example 7.4, equations (7.41)–(7.42):

- Position loop: position and velocity error give a wanted horizontal acceleration, which (7.41) turns into wanted roll and pitch, limited to 30°. Natural frequency 1.5 rad/s, damping 1.0. **A**
- Attitude loop: PD on roll, pitch and yaw error gives $u_2, u_3, u_4$ through (7.42). Natural frequency 12 rad/s, damping 0.8. **A**
- Thrust $u_1$ holds altitude and compensates tilt.
- Yaw points along the direction of travel.

### 3.3 What the planner assumes about flight

The planner does not integrate the dynamics. It uses a time model, and the dynamics then fly the chosen path. Task M5 checks the two agree.

| Quantity | Value | Tag |
| --- | --- | --- |
| Cruise airspeed $v_a$ | 15 m/s | A |
| Acceleration limit | 3 m/s² (17° tilt) | A (midterm value) |
| Climb, descent | 5, 3 m/s | A |
| Hover to hover over distance $D$ | $D/v_g + v_g/a$ for $D \ge v_g^2/a$, else $2\sqrt{D/a}$ | derived |
| Ground speed along a leg with unit direction $\mathbf e$ | $v_g = \bar{\boldsymbol\upsilon}\cdot\mathbf e + \sqrt{v_a^2 - \lVert\bar{\boldsymbol\upsilon}_\perp\rVert^2}$ | derived from (7.16) |

### 3.4 Gimbal

Both cameras sit on one stabilised gimbal and point the same way (as on the H20). Pan $\psi$ and tilt $\phi$ follow the textbook's pan-tilt camera, Example 9.8.

| Quantity | Value | Tag |
| --- | --- | --- |
| Range | pan ±320°, tilt −120° to +30° | S (DJI) |
| Slew rate | 90°/s | A (DJI gives it for the sister model H20N) |
| Settle time after a slew | 0.3 s | A |
| Residual vibration | ±0.01° | S (DJI) |
| Pointing while cruising | along track, 35° below the horizon | A |

---

## 4. Wide camera: the detection sensor

### 4.1 Geometry

Pinhole pan-tilt camera, textbook Example 9.8: rotations (9.59), relative position (9.61)–(9.62), projection (9.63)–(9.64), ground footprint (9.65)–(9.70). Field of view as in Definition 9.1. Line of sight (9.72) with the obstacle set = buildings and tree crowns. Same notation as the midterm report.

| Quantity | Value | Tag |
| --- | --- | --- |
| Sensor | 4056 × 3040 px, focal length 4.5 mm, diagonal field of view 82.9° | S (DJI) |
| Horizontal, vertical field of view | 70.5°, 55.8° | derived |
| Processed at | half resolution, 2028 × 1520 px; pixel angle $\iota_w$ = 697 µrad | A |
| Frame rate used | 2 per second | A (midterm value) |

Height of a person's box in the frame, at slant range $r$ and with the camera at elevation $\varepsilon$ above them:

$$h_{px} = \frac{H_T\cos\varepsilon + D_T\sin\varepsilon}{\iota_w\, r},\qquad H_T = 1.7\ \text{m},\ D_T = 0.3\ \text{m}$$

Examples at 30 m altitude: 49 px at 30 m ground range, 36 px at 60 m, 24 px at 100 m, 16 px at 150 m.

### 4.2 Detection law

Each frame, each person inside the field of view and in line of sight is detected or not: the textbook's Bernoulli measurement (9.46), with the detection probability of a thresholded signal (13.16), written as the midterm did, $P_D = \Phi(\cdot)$:

$$P_D = \Phi\big(a_h\ln\frac{\nu\,h_{px}}{h_{50}} + a_C\ln C_{\rm rel}(r, V) - a_L\,\mathbf 1[\text{dusk}]\big)$$

- $\nu$ is the fraction of the person not hidden by tree crowns or building edges.
- $C_{\rm rel} = 1/\big(1 + K_s(e^{\beta r} - 1)\big)$ with $\beta = 3.912/V$: contrast lost to fog over range $r$ at visibility $V$ (Koschmieder, as in the midterm).
- Outside the field of view or without line of sight, $P_D = 0$.

| Parameter | Provisional value | Tag |
| --- | --- | --- |
| $h_{50}$: box height at 50% detection | 25 px | F |
| $a_h$ | 2.5 | F |
| $a_C$, $K_s$ | 1.5, 6.7 | F; $K_s$ from the midterm ($1/\rho_b$) |
| $a_L$ | 0.5 | F |
| False detections | 0.02 per frame, anywhere in the footprint | F |

With these, detection range (50%, clear midday, nothing in the way) is about 95 m. The search area is at most 216 m wide, so one pass down the middle sees both shores wherever buildings and trees allow.

**Campaign B grid (task J3):** altitude 20, 30, 40 m × ground range 30, 60, 100, 150, 200 m × light midday, dusk × visibility 10 km, 1 km, 300 m = 90 frames with all people on an arc at that range; plus 100 frames from random moments of a crowd walk, for tree cover; plus 20 frames with nobody, for false detections.

### 4.3 Position and heading of a detected person

- Position: the foot of the detection box projected to the ground, as in the midterm's ground-plane fix. With a 3-pixel box error (**A**) and 0.5 m altitude error (**A**), the error at 80 m range is about 0.2 m across the view and 1.3 m along it.
- Track: constant-velocity Kalman filter on the ground plane (the midterm's filter).
- Heading: the direction of the track's velocity. The face is taken to point along the heading, with head yaw noise of 10° and head pitch of −5° ± 5° (**A**).

---

## 5. Zoom camera and face network: the identification sensor

### 5.1 Geometry

| Quantity | Value | Tag |
| --- | --- | --- |
| Sensor | 5184 × 3888 px (20 MP), focal length $\lambda$ from 6.83 to 119.94 mm | S (DJI) |
| Pixel pitch $\mu$ | 1.435 µm | derived from the sensor size |
| Pixel angle $\iota = \mu/\lambda$ | 12.0 µrad at full zoom | derived |
| Field of view at full zoom | 3.55° × 2.66°: a 3.1 × 2.3 m window at 50 m | derived |
| Look | hover, point at the predicted head position, take one frame | from the talk |
| Time per look $t_d$ | 2 s, including settling | from the talk |

In Unreal a look is rendered in two steps that together stand for one 20 MP frame: a low-resolution frame of the whole zoom view to find the head, then a 1024 × 1024 px crop at native resolution around it. If the head is outside the zoom view, the look returns "no face".

### 5.2 Pixels between the eyes

$$n_e = \frac{b_e\cos\alpha}{\iota_{\rm eff}\,r},\qquad \iota_{\rm eff}^2 = \iota^2 + (\omega_j t_e)^2 + \Big(\frac{v_\perp t_e}{r}\Big)^2$$

- $\alpha$: yaw of the camera off the face's forward direction. $r$: slant range. $b_e$ = 63 mm.
- $\omega_j$: residual shake rate of the line of sight. $t_e$: exposure time. $v_\perp$: speed of the camera relative to the face, across the line of sight.
- This is where robot velocity, wind and light reach the measurement.

| Parameter | Value | Tag |
| --- | --- | --- |
| Exposure $t_e$, midday | 1 ms | A (sunlit scene, f/5.6, ISO 100) |
| Exposure $t_e$, dusk | 8 ms | A (just after sunset, f/5.6, ISO 3200) |
| Shake rate $\omega_j$ | $0.011\,(1 + w/5)$ rad/s for mean wind $w$ in m/s | A (±0.01° at 10 Hz in calm air, growing with wind) |
| $v_\perp$ while hovering | walking speed × $\lvert\sin\alpha\rvert$, plus the drone's hover drift from section 3 | derived |

What these give, as the range at which the eyes are 24 / 12 / 6.5 pixels apart, face-on:

| | calm | 5 m/s | 10 m/s |
| --- | --- | --- | --- |
| Midday | 162 / 323 / 596 m | 105 / 210 / 387 m | 75 / 150 / 276 m |
| Dusk | 30 / 59 / 109 m | 15 / 30 / 55 m | 10 / 20 / 37 m |

The closest allowed look is 35.2 m from the eyes (30 m away, 20 m up). So at midday the zoom is never the limit, and at dusk in 10 m/s wind a look from the closest allowed point gets about 6.8 pixels. That is the hard corner of the experiment.

### 5.3 Score separation

The face network (ArcFace, InsightFace `buffalo_l`) returns the cosine similarity $s$ between the face in the look and the reference photo. For a stranger, $s \sim \mathcal N(\mu_0, \sigma_0^2)$. Scaled as $z = (s - \mu_0)/\sigma_0$, the nominal model is the proposal's:

$$z \mid X \sim \mathcal N\big(d'_j\,\mathbf 1\{X = j\},\ 1\big),\qquad d'_j = d'_{\max}\ g_{\rm res}(n_e)\ g_{\rm pose}(\alpha, \varepsilon)\ g_{\rm atm}(r, V)\ g_{\rm light}$$

$$g_{\rm res} = \frac{1}{1 + (n_{50}/n_e)^m},\qquad g_{\rm pose} = \exp\!\Big(-\frac{\alpha^2}{2\sigma_\alpha^2} - \frac{(\varepsilon - \varepsilon_0)^2}{2\sigma_\varepsilon^2}\Big)\ \text{for}\ \lvert\alpha\rvert < \alpha_{\max},\qquad g_{\rm atm} = C_{\rm rel}(r, V)^{a_f}$$

| Parameter | Provisional value | Tag |
| --- | --- | --- |
| $d'_{\max}$ | 12.4 | M (30 Nov: 16 people, face-on, 64 px) |
| $\mu_0$, $\sigma_0$ | 0.15, 0.06 | M (same test) |
| $n_{50}$, $m$ | 6.5 px, 2.7 | M (fit to the seven pixel levels of that test) |
| $\sigma_\alpha$ | 65° | M (three yaw angles only) |
| $\alpha_{\max}$ | 90° | F |
| $\varepsilon_0$, $\sigma_\varepsilon$ | 5°, 35° | F (only 23° elevation has been tested) |
| $a_f$ | 1 | F |
| $g_{\rm light}$ at dusk | 0.9 | F |
| Probability a face is found at all, $P_F$ | 1 for $n_e \ge 6$ px and $\lvert\alpha\rvert \le 60°$ (16 of 16 in every tested case); falls to 0 by 3 px or 100° | M inside the tested range, F outside |

**Campaign A grid (task J2),** per person, at least 26 people:
- Pose and resolution, midday, clear: yaw 0, 30, 60, 75, 90, 105° × camera elevation 10, 20, 30, 45, 60° = 30 renders; each reduced to 48, 24, 16, 12, 8, 6, 4, 3 eye pixels.
- Fog: yaw 0 and 30°, elevation 20°, true range 40, 80, 160 m × visibility 10 km, 1 km, 300 m = 18 renders.
- Light: dusk, yaw 0, 30, 60°, elevation 20° = 3 renders; blur and noise for the three wind levels applied afterwards.
- Walking: mid-stride pose, yaw 0, 30, 60°, elevation 20° = 3 renders.
- Three spot checks at true ranges 30, 60, 120 m, to confirm that eye pixels, not range itself, are what matter.

54 renders per person, about 1,600 in all.

### 5.4 One look cannot decide: the outlier term

With probability $\epsilon$ a look is garbage and its score comes from a flat distribution over the whole score range, whoever the person is. The likelihood ratio of a look at person $j$ is then

$$\ell(z) = \frac{(1-\epsilon)\,\varphi(z - d'_j) + \epsilon q}{(1-\epsilon)\,\varphi(z) + \epsilon q}$$

where $\varphi$ is the standard normal density and $q = \sigma_0/2$ is the flat density in $z$ units. "No face found" carries no identity information ($\ell = 1$). **A**

| Parameter | Value | Tag |
| --- | --- | --- |
| $\epsilon$ | 0.02 | A, then F (share of campaign A looks more than 4 standard deviations from the model) |
| Largest possible $\ell$ | about 650 | derived |
| Smallest possible $\ell$ | about 0.0015 | derived |

Consequences, by arithmetic:
- One low score removes about 99.8% of a person's probability. One look rules a stranger out.
- A new track starts near 0.8/30 = 2.7%. One perfect score lifts it to about 95%, short of 99%. A second agreeing look takes it past 99.9%.
- Even when every other person has been ruled out, the last candidate holds only about 12% (the rest sits on "not on the island"), and one perfect score lifts that to 98.9%. So naming a person always takes at least two agreeing looks at them.
- With $\epsilon = 0$ a single look at $d' = 12$ would be worth a factor of $e^{72}$, and one wrong crop would be unrecoverable.

### 5.5 Where a look is worth taking: the face cone

The textbook's C-target (Definition 24.3, (24.5)) is the set of sensor positions whose field of view meets the target. Ours adds a quality condition, so it depends on which way the person faces and it moves with them:

$$\mathcal{CT}_j(t) = \big\{\mathbf x \in \mathcal C_{\rm free} : \mathbf p_j(t) \in \mathcal S(\mathbf x),\ \text{line of sight},\ d'_j(\mathbf x, t) \ge d_0\big\},\qquad d_0 = 3\ \ (\textbf{A})$$

$\mathcal C_{\rm free}$ (24.7) is the three flight altitudes minus everything within 3 m of a roof or tree top and everything within 30 m of a detected person.

---

## 6. Targets: how people move

Textbook §8.2, the Markov motion model (8.9): the next position depends only on the current position, heading and speed.

- People walk the mapped paths. At a junction the next path is drawn with probability proportional to $\exp(\kappa\cos\Delta\theta)$, where $\Delta\theta$ is the turn angle, and nobody reverses except at a dead end. $\kappa$ = 2.5. **A**
- Speed is constant per person, uniform on 1.1–1.6 m/s. **A**
- Starting points are random path points at least 28 m apart. **A**
- The drone knows these statistics but not anyone's route. It predicts by pushing probability along the path network with the same rule, which is the textbook's density propagation (8.10) restricted to the paths. For this the paths are cut into 5 m cells, each with two directions of travel (about 2,300 states). **A**

---

## 7. Belief: what the drone thinks

Hypotheses: $H = 0$ (not on the island), $H = j$ (tracked person $j$), $H = c$ (not yet seen, in path cell $c$). Probabilities $\pi_0$, $\pi_j$, $u_c$ sum to 1. A second map $\lambda_c$ holds the expected number of not-yet-seen strangers in each cell.

| Quantity | Start value | Tag |
| --- | --- | --- |
| $\pi_0$ | 0.2 | from the talk (absent in 1 trial of 5) |
| $u_c$ | 0.8 × the cell's share of total path length | A (no last-seen location) |
| $\lambda_c$ | $\bar N$ × the cell's share, with $\bar N$ = 30 | A (the drone's guess at the crowd size; the true size varies from 8 to 64) |

Updates, all instances of Bayes' rule (9.44)–(9.45), applied look after look as in (14.10)–(14.11):

1. **Time passes.** $u$ and $\lambda$ move along the paths by the motion model of section 6. Tracks out of sight are predicted the same way.
2. **A wide frame, no new person in cell $c$.** With detection probability $p_c$ there (zero if hidden or out of view): $u_c \leftarrow u_c(1 - p_c)$ and $\lambda_c \leftarrow \lambda_c(1 - p_c)$.
3. **A wide frame, a new person at cell $c$.** A track is created with weight $u_c\,p_c / (\lambda_c\,p_c + \kappa_c)$, where $\kappa_c$ is the false-detection rate for that cell. With the start values this is 0.8/30 wherever the person is found, which is the prior for "one of about 30 people".
4. **A zoom look at track $j$.** $\pi_j \leftarrow \pi_j\,\ell(z)$ with $\ell$ from section 5.4.
5. After any of these, all probabilities are rescaled to sum to 1.

Decision: stop and name $j$ when $\pi_j \ge 0.99$; stop with "not on the island" when $\pi_0 \ge 0.99$. This is the textbook's likelihood-ratio rule (14.4), with more measurements taken until the level is met. If the model is right, a named person is wrong at most 1% of the time.

Graphical model for the report: $X$ → face scores $z_k$, with parents pose, range, wind, light and visibility; path position of each person → detections; one Markov chain per person. Same form as the midterm's network.

---

## 8. Planner: how the path is chosen

### 8.1 What a move is worth

The measure is the textbook's expected entropy reduction, (14.13) with (14.16): how much, on average, a measurement reduces the uncertainty over the hypotheses of section 7.

- **A zoom look** at track $j$ from position $\mathbf x$: the information between "is $j$ the missing person" (probability $\pi_j$) and the look's outcome, computed numerically from section 5.4. It grows with $d'_j(\mathbf x)$ and is largest for people the drone is most unsure about.
- **Wide frames** along a path: for each cell in view, the information between "the missing person is in this cell, unseen" (probability $u_c$) and "a new person is detected here or not". Summed over cells and frames, thinning $u$ as it goes so nothing is counted twice.

### 8.2 The roadmap (textbook §24.2, Algorithm 24.1)

| Step | Textbook | Ours | Tag |
| --- | --- | --- | --- |
| Sample milestones | hybrid density (24.19): $f = w\,g + (1-w)\,h$, with $g$ uniform over free space and $h$ proportional to expected information (24.17)–(24.18) | the same, with $h$ evaluated at the time the drone would arrive, since people move; $h$ includes both face cones and unseen ground | |
| Mixing weight $w$ | 0.4 in Example 24.6 | 0.5 | A |
| Number of milestones $K$ | 100 in Example 24.6 | 400: 200 uniform, kept all run; 200 information-driven, redrawn at every replan | A |
| Connect | nearest $k_{\max}$ within distance $L$ by straight collision-free segments (24.21)–(24.22) | $k_{\max}$ = 12, $L$ = 150 m, across the three altitudes | A |
| Search | Dijkstra or A* on the graph | Dijkstra with flight time (section 3.3) as edge length | |

### 8.3 The choice

Among all roadmap paths from the current position to a milestone, each optionally ending in a look at one track:

$$\max\ \frac{\text{information from wide frames along the path} + \text{information from the look at arrival}}{\text{flight time} + \text{slew time} + t_d}$$

The drone flies the winner, takes the look, updates, and plans again. It also replans when a new person is detected and every 5 s of flight.

The textbook's objective (24.27) is $w_1 \times$ distance $- w_2 \times$ information, with weights chosen by hand. Maximising information per second is the same objective with the weight set to the best achievable rate, so it needs no hand-chosen weights. The report will state this in one line.

Difference from the textbook's treasure hunt (Problem 24.2), which assumes fixed targets whose information value does not depend on viewing angle: here targets move and the value depends on the angle to the face. These are the two extensions the proposal named.

### 8.4 Baselines

1. **Fixed route:** a lawnmower pattern at 30 m; looks at whoever is best placed from the route, never leaves it.
2. **Nearest person first:** flies to 40 m in front of the nearest unresolved track; follows the fixed route when there are no tracks.
3. **Ours without motion prediction:** aims at where each face is now, not where it will be on arrival.

Comparison, if time allows: ours planning two looks ahead.

---

## 9. The two simulation tiers

| | Python only | Unreal in the loop |
| --- | --- | --- |
| Detections | drawn from the law of section 4.2 | the detector network on rendered wide frames |
| Face scores | drawn from the model of section 5 | the face network on rendered zoom frames |
| Line of sight | height raster with tree crowns | the render itself |
| Fog | through $C_{\rm rel}$ | Unreal's fog, set to the visibility with the midterm's calibration |
| Dusk | through $t_e$ and $g_{\rm light}$ | a low-sun lighting rig, plus exposure blur and noise added to the frame |
| Wind | dynamics of section 3, shake in $\iota_{\rm eff}$ | drone positions from the same dynamics; shake as blur added to the frame |
| Use | 300 runs per condition | 10 runs and the video |

Agreement target: the ten Unreal times fall inside the middle 80% of the Python times for the same condition.

---

## 10. What the report will show mathematically

The graduate requirement: starting from the models above, show analytically why they capture the dependence of measurements on robot state, conditions and target characteristics.

**Results**

1. **Face cone (in full).** Along any ray from the face, $d'$ falls with range, and it is single-peaked in yaw and elevation. So the cone is star-shaped about the face and reaches to a closed-form distance $r_{\max}(\alpha, \varepsilon; \text{wind, light, visibility})$, with the Lambert W function in fog as in the midterm. Intersecting with the 30 m rule and the three altitudes gives closed-form conditions for when no legal look exists, such as dusk with strong wind.
2. **Value of a look (in full).** Monotone in $d'$; never more than the uncertainty about that person; for weak looks about $\tfrac12\pi_j(1-\pi_j)d'^2$. With the outlier term, the evidence per look is bounded, which gives the smallest number of looks any policy needs: $K_{\min} = \lceil \ln\big(99\,(1-\pi_j)/\pi_j\big) / \ln \ell_{\max} \rceil$.
3. **Time to identify (the emphasis).** A lower bound for any policy, built from three parts: time to first see the person, bounded by how fast the detection footprint can sweep the area; time to reach a legal point in the face cone at the speed and acceleration limits; and $K_{\min}$ looks of $t_d$ each. Compared against the textbook's random-search law (13.12), $1 - e^{-\gamma p t}$ with search rate $\gamma = 2 r v / A$ (13.5), and against the simulated times of the planner and the baselines. The measure of success is how close the planner sits to the bound.
4. **Quadrotor, by inspection.** From the model: hover tilt against wind $w$ satisfies $\tan\theta = \rho C_D S w^2 / (2mg)$, which is 1.6° at 5 m/s and 6.2° at 10 m/s; top airspeed follows from the tilt limit; bounded tilt bounds acceleration, hence stopping distance and the hover-to-hover time of section 3.3; the linearisation (7.41)–(7.42) shows why position lags tilt.
5. **Pixel budget (a remark).** $n_e^2 \times$ area in view $\le N_x N_y\, b_e^2\cos^2\alpha$. At 16 eye pixels a 20 MP frame covers at most 310 m², so one frame cannot both search and identify, which is why there are two cameras and looks have to be scheduled.

**Dependency table** (one equation, one experiment, one figure each)

| The measurement depends on | Through | Experiment |
| --- | --- | --- |
| Robot position: range | $n_e \propto 1/r$; $h_{px} \propto 1/r$ | score and detection against range, model curve over render points |
| Robot position: angle to the face | $g_{\rm pose}(\alpha, \varepsilon)$ | score against yaw and elevation |
| Robot orientation: gimbal pan and tilt | field of view, (9.59)–(9.64) | predicted pixel position against the rendered mask |
| Robot velocity | $v_\perp t_e / r$ in $\iota_{\rm eff}$ | score against drone speed during a look (the separate sensor test agreed on 30 Nov) |
| Wind | drag and tilt (7.36); shake $\omega_j$ | flight time against wind; score against wind |
| Light | $t_e$, $g_{\rm light}$ | score at midday and dusk |
| Visibility | $C_{\rm rel}(r, V)$ | score and detection against range in three fogs |
| Target heading | the cone turns with the person | information map around a walking person |
| Target speed | $v_\perp$; where the cone will be on arrival | time to identify with and without motion prediction |
| Target head tilt | $\varepsilon - \varepsilon_0$ | score against elevation |
| Obstacles | line of sight (9.72) | Python line of sight against the render, 500 pairs |

---

## 11. Sources for the hardware numbers

- DJI Matrice 300 RTK support and specification pages: maximum speed, tilt, climb rate, flight time.
- DJI Zenmuse H20 series specification pages: both cameras' sensors, focal lengths, fields of view, gimbal range and vibration.
- The gimbal slew rate is from the H20N page, a sister model; DJI does not list one for the H20.

---

## 12. Changes made while building (2 Dec), for approval

Each of these is in the code now. Say no to any and it comes out.

1. **Wind direction.** Section 2 says the wind is from the south-west, across the island. South-west is along the island, not across it. The code blows the wind across (toward model −y). Which is wanted?
2. **Fog brightness.** The engine was adding sky light to the fog, so the fog came out 0.9 times as bright as the ground instead of $K_s$ = 6.7 times. Fixed in `ue_env.set_visibility`; `tests/verify_fog.py` measures visibility within 9% of what is asked and $K_s$ between 5.8 and 6.6.
3. **Camera model.** Unreal renders linear light; exposure, motion blur, resolution and sensor noise are applied in Python (`sensor/camera.py`), so one render serves every wind level and resolution.
4. **Campaign A** has four more renders per person (facing the sun, and facing away from it) and, since item 13, yaw 120, 135 and 150°: 74 per person, 77 with the walking pose.
5. **Detector.** YOLOX-s on 320 px tiles of the wide frame, each enlarged 2 times. From the Mac's own campaign B (2 people, score at least 0.6): $h_{50}$ 8.6 px, $a_h$ 3.6, $a_C$ 1.2, $a_L$ 1.6, and 0.01 false detections per frame; the rerun with people at full detail (item 15; the table in `sim/data/mac_2dec/`) gives 7.0 px, 2.6, 1.1, 1.0 and 0.014. Two people make a rough fit either way. The code uses $h_{50}$ = 10 px, $a_h$ = 3.5, $a_C$ = 1.2, $a_L$ = 1.5, 0.01 per frame until task M3 fits the full table. The first guesses (25 px, 0.02 per frame) were far too cautious: detection range is about 200 m, not 95 m. The first search with Unreal in the loop (item 17) is a much larger check than the two-person table, 4,715 person-frames with 16 people: the numbers in the code predict it well for people in full view (see there).
6. **Tracks (4.3, 7).** A tracked person is filtered on the path network itself (place, direction, speed: one Markov chain per person), not with a planar Kalman filter. A track lives only while the person is being watched; 6 s after the last detection its probability goes back into the "not yet seen" maps $u$ and $\lambda$, and a later detection there gets weight by item 3 of section 7. Longer-lived tracks latched onto other people and caused wrong "not on the island" verdicts. Two tracked people who pass within 3 m share their weights. Tried and left switched off (`Params.memory`): remembering each person whose track has ended as a person of their own, so that a later detection near where they can have walked is probably them again. Over 50 crowds it gave no clear gain: median 200 s against 244 s with the person there, 1,028 s against 942 s to say "not on the island", 98% right against 100%.
7. **A look needs a wide-frame detection to aim by.** The planner multiplies a look's value by the probability of that detection, and the drone skips a look if the person has turned away by the time it arrives. On the way to a look the gimbal follows the person.
8. **Frames moments apart are not independent.** One pass over a cell leaves at least 5% of the probability that someone unseen is there, however many frames it took; passes more than about 10 s apart count separately. Without this the belief became sure too fast and the missing person, once missed, was written off.
9. **Keep-out (5.5).** The 30 m applies to where the drone hovers and looks from, not to flying past overhead.
10. **Run limit** 30 minutes (was 15); crowd files last 31 minutes. Saying "not on the island" takes 14 to 25 minutes with 16 people.
11. **Line of sight.** Tree trunks added to the Python world; crowns block as ellipsoids at 0.90 of the drawn size. Agreement with Unreal 95.1% over 2,000 pairs.
12. **For every script that renders:** after moving people or changing the lighting, the picture must be taken in a later editor call. Parts of a MetaHuman and the sky light only follow at the editor's next tick.
13. **The face law (5.2, 5.3) has a different form.** The Mac's own campaign A (16 people, 7,600 scored images, `sim/data/mac_2dec/`) contradicts the form above in two ways.
    - Identity survives past profile. Measured separation at 20° camera elevation and 24 or more eye pixels: 11.3 face-on, 10.2 at 30° yaw, 8.5 at 60°, 7.7 at 75°, 6.4 at 90°, 4.2 at 105°, 1.6 at 120°, 0.2 at 135°; at 150° no face is found. The form above says zero from 90°.
    - Resolution acts through the size of the head in the frame, not through the eye spacing shrunk by $\cos\alpha$. At 90° yaw the separation still rises with resolution the way it does face-on.

    The law in the code is now
    $$n_e = \frac{b_e}{\iota_{\rm eff}\,r},\qquad \iota_{\rm eff}^2 = \iota^2 + k_b^2\Big[(\omega_j t_e)^2 + \Big(\frac{v_\perp t_e}{r}\Big)^2\Big],\qquad d' = d'_{\max}\,g_{\rm res}(n_e)\,g_{\rm pose}(\alpha,\varepsilon)\,C_{\rm rel}^{a_f}\,g_{\rm light}$$
    with $g_{\rm res}$ and the Gaussian $g_{\rm pose}$ as before, and $g_{\rm pose} = 0$ beyond a yaw limit of 110° (between the 105° and 120° tested) that comes down linearly to 80° as the camera elevation goes from 30° to 60°: from above and behind the ear there is no face to find. $n_e$ is now the eye spacing in pixels as seen face-on. Smear along one direction counts $k_b$ times as much as a pixel of the same length.

    | Parameter | Was | Fitted to the Mac's table |
    | --- | --- | --- |
    | $\mu_0$, $\sigma_0$ | 0.15, 0.06 | 0.068, 0.073 |
    | $d'_{\max}$ | 12.4 | 12.0 |
    | $n_{50}$, $m$ | 6.5 px, 2.7 | 5.8 px, 2.5 |
    | $\sigma_\alpha$ | 65° | 78° |
    | $\varepsilon_0$, $\sigma_\varepsilon$ | 5°, 35° | 6°, 44° |
    | $a_f$ | 1 | 0.17 (faces lose little to fog) |
    | $g_{\rm light}$ at dusk | 0.9 | 0.70 |
    | $g_{\rm light}$ at midday, the sun on another side of the face than on the reference photo | 1 | 0.80 |
    | $k_b$ | 1 (implied) | 0.5 |
    | Face found, $P_F$ | 1 from 6 px and to 60°, 0 by 3 px or 100° | 1 from 4 px and to 100°, 0 by 2 px or 150° |

    The fitted law is within 20% of the measured separation in 99% of the 221 grid cells where the separation is 3 or more (the cells where a look is worth taking); the old form reaches 71% at best. `python model/fit_sensors.py --tables data/mac_2dec` prints this. Light: the reference photo and most of the campaign have the sun 65° to one side of the face. Turned straight to the sun or straight away from it the same face scores 20% lower (9.2 and 8.5 against 11.5), and so did the missing person in the first search with Unreal in the loop (item 17). A search meets every sun direction, so at midday the law takes $g_{\rm light}$ = 0.80; the campaign's own renders, lit as the photo is, are fitted with 1. What it does not capture: single looks scatter 1.2 times as widely about the law as strangers' scores do (the model takes equal spread), and between 110° and 135° a face is often still found and carries a little identity (separation 1.6 at 120°) where the law says none.
    The cone of section 5.5 keeps its shape for the math of section 10: along a ray from the face the pose factor is constant and the resolution and fog factors fall with range, so the cone is still star-shaped with a closed-form reach. It is wider than the proposal's: it reaches round to 110°.
14. **Score scale.** $\mu_0$ = 0.068 and $\sigma_0$ = 0.073 are the mean and spread of strangers' scores over all of campaign A. The earlier 0.15 and 0.06 were reference photo against reference photo, which is a better image than any look. Strangers' mean score moves with image quality (0.15 face-on at high resolution, 0.05 at 90° yaw, 0.01 at 3 eye pixels), so a stranger's $z$ is centred between −0.8 and +1.1 rather than at 0. Single looks at the right person scatter 1.2 times as widely as the model's unit spread. Checked on every scored image against every reference photo, where the law says 3 or more: a look at the right person multiplies the odds by more than 100 in 82% of looks and by less than 1 in 3.3%; a look at a stranger multiplies them by less than 0.01 in 91% and by more than 100 in 0.007% (4 of 54,300).
15. **People are drawn at full detail everywhere.** Left to itself a MetaHuman takes its level of detail from its size in the editor's viewport, not in the camera taking the picture: far from the viewport, a zoom frame showed a bald, coarse head. `ue_people.spawn` now holds every person at the finest level. Campaign A was not affected (each person stood in front of the viewport); campaign B and every look were.
16. **Unreal in the loop (section 9), as built in `campaigns/closed_loop.py`.**
    - A box counts as a detection from score 0.6. Its place on the ground is the middle of the box projected to 0.85 m above the ground, not the foot of the box (section 4.3): measured against the true positions that is closer (median error 0.16 m against 0.31 m).
    - A look aims at where the latest wide frame detected the person, when that is at most a second old; otherwise at the track's estimate.
    - The zoom crop is a 0.6 m window round the head at the camera's own pixel angle, capped at 1024 px, as in campaign A. Unreal says whether a head is inside the zoom view; the crop is taken round the head nearest the aim point.
    - Wide frames are smeared by the shake of the line of sight and by the drone's own motion over the exposure (up to about 3 px at dusk at full speed).
    - The person declared is the one the last look at that track was really at.
17. **What the first search with Unreal in the loop showed** (crowd 1, 16 people, midday, clear; `sim/data/closed_loop/`). The right person was declared after 649 s and 45 looks. The same crowd in the Python tier, ten draws of the sensors: right every time, 212 to 594 s, median 433 s.
    - *Detection law.* Per person inside the wide frame, the law's probability against what the detector did:

      | People, by what the Python world says of the view | Person-frames | Detected | Law |
      | --- | --- | --- | --- |
      | hidden | 1,653 | 0.01 | 0 |
      | in full view, box 9 to 12 px (about 245 m) | 147 | 0.32 | 0.30 |
      | in full view, box 12 to 16 px (175 m) | 165 | 0.76 | 0.76 |
      | in full view, box 16 to 22 px (130 m) | 581 | 0.90 | 0.96 |
      | in full view, box over 22 px (under 100 m) | 1,576 | 0.96 | 1.00 |
      | more than half but not all in view | 248 | 0.29 | 0.65 |
      | less than half in view | 256 | 0.10 | 0.13 |

      Two things the law lacks: a ceiling of about 0.97 for people in plain view, and people at the edge of a tree crown, whom the Python world calls mostly visible and the detector finds half as often as the law says (5% of person-frames).
    - *False detections* came at 0.05 per frame, not 0.01: 62 boxes on tree trunks and their shadows, each for a few frames in a row, all with scores between 0.60 and 0.84 (people: median 0.84). Counting boxes only from score 0.70 would leave 0.02 per frame and keep 93% of the detections of people; from 0.75, 0.004 and 86%. The threshold stays at 0.6 until task M3 fits campaign B.
    - *Face scores.* Strangers: z = −0.7 on average over 31 looks (the law says 0). The missing person: 6.2 to 6.5 in five looks at 124 to 151 m, where the law said 8.4 to 10.3. The cause is the light: the reference photo and most of campaign A have the sun 65° to one side of the face, and a search meets every sun direction. Campaign A's eight sun renders per person say the same (item 13), so the law now has $g_{\rm light}$ = 0.80 at midday for a face lit from another side than on the photo.
    - *Looks.* A head was inside the zoom view in 42 of 45 looks and a face was found in 36. In most of the others leaves hid the head: the Python world's ellipsoid crowns are not the leaves Unreal draws.
18. **The sensor laws fitted to the Windows machine's campaigns (task M3, 6 Dec).** These are the numbers in `model/params.py` now; `python model/fit_sensors.py` prints them. Tables: `sim/data/face_scores.csv` (29 people, 16,385 scored images) and `sim/data/detector_hits.csv` (29 people, 210 frames). The forms of items 13 and of section 4.2 are kept.

    | Face law | Mac, 16 people | Fitted, 29 people |
    | --- | --- | --- |
    | $\mu_0$, $\sigma_0$ | 0.068, 0.073 | 0.062, 0.077 |
    | $d'_{\max}$ | 12.0 | 11.5 |
    | $n_{50}$, $m$ | 5.8 px, 2.5 | 6.0 px, 2.5 |
    | $\sigma_\alpha$ | 78° | 78° |
    | $\varepsilon_0$, $\sigma_\varepsilon$ | 6°, 44° | 4°, 45° |
    | $a_f$ | 0.17 | 0.12 |
    | $g_{\rm light}$ at dusk; at midday with the sun on another side | 0.70; 0.80 | 0.71; 0.81 |
    | $k_b$ | 0.5 | 0.5 |

    | Detection law | Mac, 2 people | Fitted, 29 people |
    | --- | --- | --- |
    | $h_{50}$ | 10 px | 8.5 px |
    | $a_h$, $a_C$, $a_L$ | 3.5, 1.2, 1.5 | 3.0, 1.1, 1.2 |
    | False detections per frame | 0.01 | 0.043 (9 in the 210 frames; the first search had 0.05) |

    - *Face law: passes.* Within 20% of the measured separation in 284 of the 288 cells where the separation is 3 or more (99%). One look in such a cell multiplies the odds of the right person by more than 100 in 86% of 8,431 looks, and those of a stranger by more than 1 in 0.3% of 236,068.
    - *Detection law: 70 of 90 arc cells within 0.1 (78%), short of the 90% asked for.* Where the law says under 0.1 or over 0.9 it is right in 64 of 65 cells. The other 25 cells are the ranges where detection falls off. There the law is right on average (0.56 against 0.61 detected) and wrong cell by cell (6 of 25): a cell is one frame with everybody at one range, and they are found or missed together (at 100 m in 300 m visibility at midday: 0.45, 0.86 and 0.00 of 29 people from 20, 30 and 40 m altitude, at box heights within 2 px of each other). Six other forms of the law were tried (the fog term different at dusk, $K_s$ free, an exponent on $\nu$, size and contrast as two separate thresholds); none passes more than 70 cells. The law is kept. What decides a search is at what range detection falls off, and that the law has.
    - People half hidden by a tree are found less often than the law says, as in item 17: 0.29 against 0.55 for 0.4 to 0.6 in view, 0.57 against 0.83 for 0.6 to 0.8 (14 people each).
19. **A walking person scores lower in a search than the face law says: new factor $g_{\rm walk}$ = 0.6 (6 Dec).** In the two searches run with people walking, the looks at the missing person scored 0.57 of the law: on the Mac 3.8 on average against 6.7 (16 people, 5 looks, camera 36 to 46° up), on the Windows machine 4.5 against 7.9 (29 people, 8 looks). With people in the standing pose the same Mac searches gave 0.77 (4 looks). Campaign A does not show it: its three walking renders per person score as the standing ones do (1.00 for each of the 29 people), but they are taken mid-stride from 20° up, lit as on the reference photo. The cause is not found. The law in the code is now $d' \to g_{\rm walk}\,d'$ for a person who walks, in both tiers. Why it goes in without a cause: a law that says 7 where the score is 4 makes each such look count for little (the five looks on the Mac multiplied the odds by 8, 6, 0.7, 11 and 5), so the search needs five looks where two would do; a law that is too low costs much less. Two things follow in the Python tier: looks are worth taking from fewer places (the separation reaches 3 only within about 75° of face-on and from low elevations), and searches take longer (median 277 s on crowds 1 to 50 with 16 people, 96% right, against 254 s before). The ten runs of task J5 measure the factor on more people; `fit_sensors.py` prints it from the run logs.
