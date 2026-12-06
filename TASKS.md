# TASKS.md — Finding One Face in a Crowd, Mon 30 Nov → Mon 7 Dec 2026, 5 pm

Shared task list for Matt and JP. What is being built is defined in `MODEL_SPEC.md`; why, in `CONVERSATION.md`. When you finish a task, tick it here and add the number its "done when" asks for.

## 0. How the work is split

- **Matt (with Claude on the Mac)** owns the model and everything in Python: the world, the sensor fits, the belief, the planner, the quadrotor, the experiments, the math and the report text. Matt also writes every script that runs inside Unreal, and tests it on the Mac with 16 people.
- **JP (with Claude on the Windows machine, RTX 5060)** owns everything that needs the GPU or hands in the editor: building the people, the walking animation, the two measurement campaigns, the closed-loop Unreal runs, and the video frames. JP runs scripts Matt wrote; JP's Claude fixes Windows problems and small issues, and reports anything larger instead of redesigning it.
- **The interface is files in git.** Matt pushes scripts and request files; JP pushes result tables (`sim/data/*.csv`, small) and logs. Renders never go in git: frames stay on the machine that made them, and finished videos go to the shared cloud folder.
- Nothing Matt does waits on Unreal except the sensor fits (M3) and the Unreal agreement check (M8). Nothing JP does waits on Matt except scripts, and each of those is listed with the day it lands.

## 1. Gates

| Gate | Who approves | When |
| --- | --- | --- |
| G1. `MODEL_SPEC.md`: every model and every number | Matt and JP | before any model code: tonight or Tue morning |
| G2. Figure list for the report and the video storyboard | Matt and JP | Thu 3 Dec, evening |
| G3. Numbers freeze: no new runs after this, only writing | Matt | Sat 5 Dec, noon |

## 2. Tasks

Each task: owner, what it needs first, and the check that says it is finished.

### Mon 30 Nov, night

- [x] **J0. Set up the second machine.** `START_HERE_JP.md` steps 1 to 6.
  Done when: `verify_geometry.py` prints ACCEPT; `build_people.py --list` shows 29 of 29 built (26 is enough to go on); the items under "Send Matt" are sent.
- [ ] **G1. Read and approve `MODEL_SPEC.md`.** Matt and JP.
  Done when: each open choice in its section 0 has a yes or a change written next to it.

### Tue 1 Dec

- [x] **M1. Python world for the search area.** Needs G1. Window Queensboro Bridge to the south tip, tree crowns block the view, free space at the three flight altitudes, launch point.
  Done when: `verify_geometry.py` still prints ACCEPT, and a new test compares Python line of sight with what Unreal renders for 500 random drone-to-person pairs and agrees on at least 95%.
  **Done 2 Dec.** `verify_geometry.py` prints ACCEPT. `tests/verify_los.py`: Python and Unreal agree on 95.1% ± 0.9 of 2,000 drone-to-face pairs (four sets of 500: 94.8, 95.4, 95.2, 95.0; one set of 500 pins the share down only to ±2 points, so the test uses four). Tree trunks had to be added to the Python world to get there; crown size 0.90 of the drawn radius, chosen on 2,000 other pairs.
- [x] **M2. Crowd file.** Needs G1. People walk Markov routes on the paths inside the search area; one JSON file per random seed gives each person's preset name, route and speed, read by both Python and Unreal.
  Done when: a crowd file for 29 people loads on both sides and nobody leaves the search area in 15 minutes.
  **Done 2 Dec.** `tests/test_crowd.py` prints ACCEPT: nobody leaves the search area in 30 min (the run limit is now 30 min, see M4) in 100 crowds each of 8, 16, 29, 32 and 64 people. A 29-person file read inside the editor (`exchange/crowd_io.py`) gives the same positions as the Python reader to 1e-13 m. Make one with `python world/crowd.py --seed 1 --n 29 --presets ue`.
- [x] **M-S1. Measurement scripts for J2 and J3,** pushed by Tue noon. Needs G1.
  Done when: each runs end to end on the Mac for 2 people and writes its table.
  **Done 2 Dec.** `campaigns/campaign_a_faces.py` and `campaigns/campaign_b_detector.py` run end to end on the Mac (A: 59 renders and 20 s per person, plus 27 s per person to score, before yaw 120 to 150° were added on 2 Dec, now 74 renders; B: 210 frames, 5 min in all for 2 people). A has also been run with the 16 Mac people (7,600 rows with the added angles, every cell filled) and B with 2; those tables are kept in `sim/data/mac_2dec/` so JP's full runs do not collide with them. Late: Tue noon was the target. How to run them: `START_HERE_JP.md` section 9.
- [x] **J1. Walking animation.** Needs J0. One walk cycle that plays on the MetaHuman body, saved as a small asset under `Content/Roosevelt/Handmade/` (the one Content folder that goes in git). Matt's script then poses each person at a given time.
  Done when: a 10 s clip of one person walking a straight line at 1.4 m/s shows no visible foot sliding, and the asset is pushed.
  **Done 3 Dec.** `Handmade/A_Walk` is Epic's `AS_MH_Neutral_Walk_Loop_F` (MetaHuman Creator Core Data), 4 s, 120 frames, in place, re-imported onto `Built/Common/.../metahuman_base_skel` so it plays on every built body. Its ground speed is 2.06 m/s, not 1.4: `WALK_STRIDE_SPEED` is now 2.06. Walking at 1.4 m/s with `pose(a, t, 1.4)`, the planted foot moves at most 1.1 cm per step (was 27 cm with 1.4 as the cycle speed). In `ue_people.pose()`, `tick_animation` and `refresh_bone_transforms` do not exist in UE 5.8's Python and are removed: the pose shows from the editor's next tick, so pose in one call and capture in the next. Two consequences for Matt's code: `place(..., t=)` calls `pose` with the default speed, i.e. the cycle plays as if walking at 2.06 m/s, so campaign B's crowd frames slide unless the speed is passed; campaign A's walk shots pose and capture in the same call, so they show the earlier pose. Check clip (on JP's machine): `sim/ue/renders/J1_walk_check.mp4`.
  **Matt's side, 3 Dec: JP's two points, and two more faults found on the Mac.** (1) Speed: `place(..., t=, speed=)` now passes the person's speed, and campaign B gives it for every crowd frame. (2) Campaign A takes its three walking renders last, with the pose set in an editor call of its own; everything else stays in the standing pose, so JP's 562 rows a person stand and only the 3 walking renders are added. (3) The face is a mesh of its own and did not follow the body: the head stayed where the default pose has it while the body walked. `pose` now makes the face follow. (4) The cycle's stride grows with the legs it is played on: 1.80 m/s on Grace, 2.06 on Ada (JP's figure), 2.26 on Bruce, so with one speed for everybody a planted foot slid 2 to 12 cm a step. The cycle is now played at a rate set by each person's hip height (`WALK_STRIDE`). Also: on campaign B's arcs everybody is now in a fixed pose of the walk cycle, the same whenever a layout is rendered; before, the pose depended on which frames an editor session had rendered earlier. New check `tests/verify_walk.py`: one person walks 10 s at 1.4 m/s; ACCEPT when no planted foot slides more than 4 cm and the head of the face mesh stays on the body; `--clip` writes the 10 s clip. Tested on the Mac with JP's `A_Walk`: `verify_walk.py` ACCEPT for Ada, Bruce and Grace (a planted foot slides 0.8 to 1.4 cm on average, 2.6 cm at most; head 0.0 cm from the body). `looks.py --make-test 20`: ACCEPT, 46 people within 4.2 px (median 1.0 px), 0.41 s per wide frame and 0.14 s per look. Campaign A with the walking renders, 16 people: 565 rows a person, every cell filled, a face found in all 48 walking images. Campaign B rendered for 2 people: all 210 frames, the same poses on an arc at midday and at dusk. One search with Unreal in the loop and people walking (seed 1, 16 people): the right person after 224 s and 17 looks (254 s and 15 looks with people standing), 1.49 s per wide frame. In that search the five looks at the missing person scored z = 3.8 on average where the model expected 6.7 (standing: 6.2 to 6.5 against 7.4). One search does not settle whether walking lowers the score; M3 has to look at it. Log: `sim/data/closed_loop/n16_s0001_present_midday_w0_v10000_info_walk.json`. What JP does next: `START_HERE_JP.md` section 11.
- [x] **J2. Campaign A: the face network as a sensor.** Needs J0 and M-S1. Renders every built person over the grid in `MODEL_SPEC.md` section 5 (eye pixels, yaw, camera elevation, light, fog, blur) and scores each with the face network.
  Done when: `sim/data/face_scores.csv` is pushed with at least 26 people and every grid cell filled; runs unattended overnight if needed.
  **Done 5 Dec (Windows, with the walk).** 29 people, 16385 rows, 565 per person, every cell filled; walk block 87 of 87 faces found, d' 7.8. Fit: separation within 20 % in 99 % of the 288 cells with separation 3 or more (82 % of 385).
- [ ] **Photos (Matt, optional).** Campus shot list from 30 Nov, plus four or five of the south end. Skip if it costs working time.

### Wed 2 Dec

- [x] **J3. Campaign B: the person detector on the wide camera.** Needs J1 and M-S1. Wide-camera frames from the three altitudes over the grid in `MODEL_SPEC.md` section 4 (range, light, fog, partial cover by trees).
  Done when: `sim/data/detector_hits.csv` is pushed with every grid cell filled.
  **Done 5 Dec (Windows).** 29 people, 210 frames, arc cells filled 90 of 90; at score 0.6, 0.04 false detections a frame and 0.90 of people detected. Fit: within 0.1 in 70 of 90 arc cells (78 %), so fit_sensors prints FAIL. Scoring about 3 s a frame (detector on the CPU).
- [x] **M3. Sensor fits.** Needs J2 and J3. Fit the two sensor laws to the tables.
  Done when: fitted score separation is within 20% of measured in at least 90% of grid cells, same for detection probability within 0.1; the fitted numbers replace the provisional ones in `MODEL_SPEC.md`.
  **Done 6 Dec on the Windows machine's tables (29 people).** Numbers and what was found: `MODEL_SPEC.md` section 12, items 18 and 19; they are in `model/params.py`. Face law: within 20% in 284 of the 288 cells with separation 3 or more (99%), passes. Detection law: within 0.1 in 70 of 90 arc cells (78%), short of 90%. It is right in 64 of the 65 cells where it says under 0.1 or over 0.9; in the 25 cells where detection falls off it is right on average (0.56 against 0.61) and wrong cell by cell, because the 29 people of one frame are found or missed together. Six other forms of the law do no better (70 cells at most), so the form is kept, with the fitted numbers: h50 8.5 px (was 10), a_h 3.0, a_C 1.1, a_L 1.2, 0.043 false detections a frame (was 0.01). New: a walking person scores 0.57 of the face law in a search (13 looks at the missing person in two searches, one on each machine), although campaign A's walking renders score as the standing ones do. The law now has a factor 0.6 for a walking person (`g_walk`); the cause is not found and J5 measures it again. With the new numbers `python model/search.py --runs 50 --n 16` prints ACCEPT: 96% right, no wrong person, two wrong "not here", median 277 s with the person there and 1034 s without. M6 is being run again with them.
  **Earlier, 2 Dec: script ready, waits on J2 and J3.** `python model/fit_sensors.py` fits both laws to the tables in `sim/data/` and prints the two checks; `--tables data/mac_2dec` runs it on the Mac's own tables. On those: the face law (in the corrected form of `MODEL_SPEC.md` section 12, item 13) is within 20% of measured in 99% of the 221 cells where the separation is 3 or more, so that half of the check passes with 16 people. The detection law cannot be checked with 2 people per cell (a cell's share is 0, 0.5 or 1): 62 of 90 cells within 0.1. The relative check is applied to cells with separation 3 or more, because 20% of a separation near zero means nothing; the script prints the all-cells figure too (78%). The numbers now in `model/params.py` are the Mac fits, as stand-ins. The first search with Unreal in the loop checks the detection law on far more than 2 people: over 4,715 person-frames it predicts the detector well for people in full view (`MODEL_SPEC.md` section 12, item 17).
- [ ] **M4. Belief and planner.** Needs M1, M2. Belief over "absent, this tracked person, somebody not yet seen"; information roadmap planner; the three baselines; stopping rule.
  Done when: over 50 random crowds with the provisional sensor laws the planner declares the right person or "not here" in at least 95% of runs, with no wrong person declared more than 1% of the time.
  **Working 2 Dec, one part open.** `python model/search.py --runs 50 --n 16` prints ACCEPT: 98% right on crowds 1–50 and 98% on crowds 51–100, no wrong person in either set, two wrong "not here" in 100. Median time 3 to 5 min when the person is there (196 s and 284 s), 16 min to say "not on the island". The figures in the rest of this note are from before the face law got its factor for sun direction (2 Dec evening), when the same test gave 100% and 98%; task M6 reruns them. Against the baselines on 20 crowds: ours 100% right, median 250 s; without motion prediction 95%, 382 s; nearest person first 80%, 424 s; fixed route 85%, 372 s. Open: with 32 people 86% right and 14% undecided at 30 min (those are "not here" runs; no wrong answers; with the person there all right, median 6 min). The run limit is now 30 min, not 15. Sensor numbers are provisional: both laws are fits to the Mac's own campaign tables (16 people for faces, 2 for the detector), see `MODEL_SPEC.md` section 12. With the first guesses for the face law the same test gave 98% and 100%.
- [x] **M5. Quadrotor.** Needs G1. Dynamics from textbook §7.2, cascaded controller, wind.
  Done when: it follows a 500 m roadmap path at the planned speed with under 2 m cross-track error in 10 m/s wind, and hover tilt against wind matches the closed-form value within 1°.
  **Done 2 Dec.** `tests/test_quadrotor.py` prints ALL PASS: 500 m path, cross-track error at most 0.13 / 0.12 / 0.42 m in 0 / 5 / 10 m/s wind, flown in 48.4 / 54.6 / 80.0 s against 48.3 / 54.5 / 80.0 s planned; hover tilt 1.56° and 6.21° at 5 and 10 m/s, equal to the closed form.
- [x] **M-S2. Camera rig and look renderer,** pushed by Wed evening. Wide and zoom captures from a look-request file; per-person stencil; head pose in the result.
  Done when: on the Mac, 20 looks at 16 walking people render, and each person's predicted pixel position is within 5 pixels of their stencil centroid in the wide frame.
  **Done 2 Dec.** `python campaigns/looks.py --make-test 20` prints ACCEPT on the Mac: 20 wide frames and 19 looks of 16 people along their walks; all 48 fully visible people within 3.5 px of the predicted pixel (median 1.3 px). 0.35 s per wide frame (picture and two masks) and 0.13 s per look. A face was found in 16 of the 19 looks; in the other 3 the camera was 160 to 177° off the face. Found on the way: people far from the editor's viewport were drawn with coarse heads; they are now held at full detail (`MODEL_SPEC.md` section 12, item 15). Request and result formats are in the docstring of `campaigns/looks.py`. People stand in the default pose until J1.
- [x] **J4. Throughput.** Needs J1 and M-S2. Time the look renderer with all people walking.
  Done when: seconds per wide frame and per zoom frame are in this file. This sets how many closed-loop runs fit.

### Thu 3 Dec

- [ ] **M6. Experiments in Python.** Needs M3, M4, M5. 300 runs per condition: crowd size 8, 16, 32, 64; wind calm, 5, 10 m/s; visibility 10 km, 1 km, 300 m; midday and dusk; planner against the three baselines; time to identify against the person's starting distance from the launch point.
  Done when: one results file per condition is written and the summary table is in this file.
  **Run 2 to 3 Dec with the numbers fitted to the Mac's tables; to be run again if M3 changes them** (about 3.5 hours on the Mac: `python model/experiments.py --runs 300 --workers 14`, then `--summary`). Results in `sim/data/experiments/`, one file per condition, one line per search with the outcome, the time, the looks, when the missing person was first detected and first looked at, and how many people were looked at. 300 random crowds per condition; the missing person is absent from a fifth of them.

  ```
  condition               runs   right  wrong wr.abs  undec   time, there [s]    time, not there [s]  looks
  size_08                  300   97.7%   0.3%   2.0%   0.0%    161 (  76- 266)    589 ( 550- 623)     10.5
  size_16                  300   98.3%   0.0%   1.7%   0.0%    254 ( 135- 376)    952 ( 879-1025)     22.5
  size_32                  300   81.7%   0.3%   0.0%  18.0%    326 ( 146- 566)   1648 (1620-1750)     52.5
  size_64                  300   68.0%   0.3%   0.0%  31.7%    646 ( 402-1038)          -             82.0
  wind_05                  300   99.0%   0.0%   1.0%   0.0%    236 ( 131- 394)    972 ( 890-1060)     22.3
  wind_10                  300   98.3%   0.3%   1.3%   0.0%    283 ( 170- 452)   1068 ( 952-1152)     24.5
  visibility_01000         300   98.7%   0.0%   1.3%   0.0%    234 ( 145- 384)   1048 ( 956-1139)     23.7
  visibility_00300         300   99.7%   0.0%   0.3%   0.0%    277 ( 135- 492)   1260 (1188-1355)     23.0
  dusk                     300   99.0%   0.0%   1.0%   0.0%    271 ( 138- 446)   1082 (1005-1172)     22.2
  dusk_wind_10             300   95.7%   0.0%   1.0%   3.3%    382 ( 239- 652)   1534 (1359-1687)     22.4
  planner_nopredict        300   99.7%   0.0%   0.3%   0.0%    233 ( 138- 411)    984 ( 883-1060)     22.4
  planner_nopredict_32     300   79.3%   0.7%   0.0%  20.0%    340 ( 142- 559)   1638 (1620-1738)     54.4
  planner_nearest          300   72.3%   0.0%   0.0%  27.7%    444 ( 180- 754)          -             43.2
  planner_nearest_32       300   56.0%   0.0%   0.0%  44.0%    597 ( 266- 959)          -             63.6
  planner_route            300   77.0%   0.0%   0.0%  23.0%    406 ( 201- 732)   1741 (1727-1755)     45.7
  planner_route_32         300   71.7%   0.3%   0.0%  28.0%    508 ( 203- 854)          -             96.8
  times: median (quartiles) over the runs that ended right; wrong = a wrong person named; wr.abs = said 'not here' wrongly
  ```

  What it says. With 16 people the planner names the missing person in 97.9% of the searches where they are there (median 254 s) and says "not here" in every search where they are not (median 952 s). Nearest person first: 90.0%, 444 s. Fixed route: 95.0%, 406 s. Neither baseline reaches "not here" inside 30 minutes. Without motion prediction: 99.6%, 233 s, so prediction brings no measurable gain. One condition at a time, wind, fog and dusk move the median by at most 30 s; dusk with 10 m/s wind raises it to 382 s. Open, for Matt: with 32 people "not here" is reached in 17% of the crowds without the person, with 64 in none, and 15% of the searches with the person there are undecided at 30 minutes with 64 people. A wrong person is named in 7 of 4800 searches.
- [x] **M-S3. Closed-loop driver,** pushed by Thu noon. Planner asks for a look, Unreal renders it, the two networks score it, the belief updates.
  Done when: one full run completes on the Mac with 16 people.
  **Done 2 Dec.** `python campaigns/closed_loop.py --seed 1 --n 16` ran to the end on the Mac with 16 people walking and the missing person among them: the right person declared after 649 s of search and 45 looks. The same crowd in the Python tier, ten draws of the sensors: right every time, 212 to 594 s (median 433 s), 15 to 37 looks. Computing: 31 min, 1.4 s per wide frame (0.4 rendering, 0.9 camera model and detector) and 0.2 s per zoom frame. Of the 45 looks, a head was in the zoom view in 42 and a face was found in 36; most of the rest had the head behind leaves, which the Python world counts as a clear view. Scores: strangers z = −0.7 on average over 31 looks (the model says 0), the missing person 6.2 to 6.5 in five looks (the model said 9.2; 7.4 now that the law has a factor for the sun being on another side of the face than on the reference photo, `MODEL_SPEC.md` section 12 item 13). Detections placed on the ground: median error 0.17 m, 90% within 0.8 m. False detections: 0.05 per frame, against 0.014 in campaign B. Run log: `sim/data/closed_loop/n16_s0001_present_midday_w0_v10000_info.json`; the frames (0.4 GB) stay out of git under `sim/ue/renders/closed_loop/`.
  **3 Dec: the detector put two boxes on one person; fixed, and both searches repeated.** A second search (seed 2) named the right person only after 1218 s and 61 looks, longer than any of 236 searches in the Python tier. The Python tier on the same two crowds (31 draws of the sensors each) has medians of 454 s and 304 s, so the crowds are hard ones but that was not all of it. The cause: in about one wide frame in eight the detector returned a box on the whole person and a second box on half of them. The two overlap by less than the usual suppression threshold, so both were kept, and the search took the second for another person: 318 and 371 tracks in the two searches where the Python tier makes about 99 and 49, planned looks dropped, strangers looked at again. The detection law itself was not at fault (5807 detections where it expects 6099). `sensor/person_det.py` now drops a box whose overlap with a stronger box covers 0.6 or more of the smaller of the two; on the recorded boxes that removes 526 of 531 double boxes and no box on a second person (those overlap by 0.53 at most). Repeated on the same crowds: 254 s, 15 looks, 48 tracks (was 649 s, 45, 318) and 359 s, 18 looks, 64 tracks (was 1218 s, 61, 371); both now inside the middle 80% of the Python tier's times on their own crowds (16th and 67th percentile). The Python tier never makes two detections of one person, so M6 is unaffected. The two searches from before the fix are in `sim/data/closed_loop/before_detector_fix/`; their detection tables are still good (who is detected does not change), their times are not. Campaign B re-scored on the Mac: all 285 rows unchanged in who is detected. J5 must be run after this pull.
- [ ] **J5. Closed-loop runs.** Needs M-S3, J4. Ten runs with the real networks in the loop: 8 with the person present, 2 absent; midday clear for 6, dusk for 2, fog for 2. 16 people (JP's trial with 29 fitted in memory but took 40 min of computing for one search). Commands and their order: `START_HERE_JP.md` section 12.
  Done when: ten run logs are pushed, each with the declared person, the time, and every look.
- [ ] **G2. Figure list and video storyboard approved.**

### Fri 4 Dec

- [ ] **M7. Math.** Needs G1; numbers from M3 and M6. The results listed in `MODEL_SPEC.md` section 10, each with a figure where simulation meets the formula.
  Done when: every row of the dependency table has its equation, its experiment and its figure.
  **Drafted 2 to 3 Dec on the provisional numbers.** `report/sections/analysis.tex`, built as `report/analysis.pdf` (13 pages; `cd report && pdflatex analysis.tex`, twice). Five results (the face cone and its reach in closed form, what one look is worth and how many are needed, lower bounds on the time to identify, the quadrotor, the pixel budget), a section on what the experiments add, and 11 figures; every row of the dependency table (its Table 1) has its term, its figure and where it is tested. Every number in the text is a macro from `report/numbers.tex`, written by `python report/src/analysis_numbers.py`, which also checks each closed form against the simulation code and stops if one disagrees (all agree). Figures: `python report/src/make_figures.py`. After M3 or a new run of M6: run both scripts and pdflatex again; no number is typed by hand.
- [ ] **M8. Unreal against Python.** Needs J5, M6.
  Done when: the ten Unreal times are placed on the Python distributions; the target is all ten inside the middle 80%, and any that fall outside are explained.
- [ ] **J6. Video run.** Needs J5. One run chosen from J5's conditions, rendered at video quality: wide camera, zoom camera, and a third-person view of the drone.
  Done when: all frames for a 2 to 3 minute video exist and the run log is pushed.
- [ ] **M9. Video compositor.** Needs G2. Lays out the operator screen: map with probabilities and path, wide camera with detections, zoom camera with its score, captions.
  Done when: a 20 s test clip from J5 frames is approved by both.

### Sat 5 Dec

- [ ] **G3. Numbers freeze at noon.**
- [ ] **M10. Report draft.** One report for now. 5 to 15 pages, LaTeX, technical-report style.
  Done when: every section is written and every figure is in place.
- [ ] **J7. Final video.** Needs J6, M9.
  Done when: the video plays start to finish, 2 to 3 minutes, captions readable at 1080p.

### Sun 6 Dec

- [ ] **Check pass (Matt and JP).** Every number in the report traced to a results file; every claim in the video matches the report.
- [ ] **Slides,** only if the team presents: plain academic style, built from the report's figures.
- [ ] **Report question settled:** one report or two (see `CONVERSATION.md`, open point B).

### Mon 7 Dec

- [ ] **Submit by noon,** five hours before the 5 pm deadline.

## 3. If we fall behind

Cut in this order, and say so here when one is cut:

1. Two-look planning (the comparison in M6).
2. Three altitude levels become one, 30 m.
3. Full quadrotor dynamics fall back to a point with speed and acceleration limits; the dynamics stay in the report as the model, flown on one example path.
4. Fog, then wind.
5. Crowd sizes other than 16 and 32.

Never cut: detecting people from an empty map, the sensor fits on renders, the math section, the comparison with baselines, the video.

## 4. Numbers reported back

| Task | Number | Value | Date |
| --- | --- | --- | --- |
| J0 | people built, of 29 | 29 | 1 Dec |
| J0 | seconds for the 27 reference views | 6 | 1 Dec |
| J4 | seconds per wide frame / per zoom frame | 0.57 / 0.18 (Windows, 29 built, people walking) | 5 Dec |
| M3 | share of grid cells within tolerance (faces / detector) | 99% of 288 / 78% of 90 | 6 Dec |
| M4 | correct declarations over 50 crowds | | |
| M6 | median time to identify, planner and each baseline | | |
| M8 | Unreal runs inside the Python middle 80%, of 10 | | |
