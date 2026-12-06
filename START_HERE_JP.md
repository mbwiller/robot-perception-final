# START HERE (JP)

Tonight's job: rebuild the island on your machine and build the 29 people. About 1.5 to 2 hours, most of it unattended. After that, your tasks are in `TASKS.md`.

**Steps 1 to 6, J1 and J2 are done. What to do now, in order, is section 11.**

Background, if you want it: `CONVERSATION.md` section 1 is the table of what we decided on 30 Nov, and `sim/README.md` describes the simulation.

## How the project is shared

- Git holds the code, the map and lidar data, and the docs. Nothing under Unreal's `Content/` is in git except the editor start-up script. The island, the materials and the people are rebuilt by scripts on each machine, so there is nothing binary to merge and nothing multi-gigabyte to send.
- The people are Epic's preset MetaHuman characters, built by name. "Ada" on your machine is the same character as "Ada" on Matt's.
- Rules: `git pull --rebase` before you start and before you push; small commits to `main`; never commit `Content/`, `renders/`, or a `.uproject` change you made for a local plugin.

## 1. Clone and set up Python

```
git clone https://github.com/mbwiller/robot-perception-final.git
cd robot-perception-final\sim
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

Python 3.12 or newer (Matt's Mac runs 3.14). Every command below is run from `sim\`.

## 2. Engine

- Both machines are on UE 5.8.4.
- Epic Games Launcher → Library → the arrow next to your 5.8 engine → Options → tick **MetaHuman Creator Core Data** → Apply. Without it the preset characters do not exist, skin textures are not made, and hair and clothing are missing.
- If the engine is not installed at `C:\Program Files\Epic Games\UE_5.8`, set the environment variable `UE_ROOT` to its folder.

## 3. Generate the meshes (about 2 minutes)

```
.venv\Scripts\python geo\make_textures.py
.venv\Scripts\python geo\build_meshes.py
```

No downloads: the map, lidar and aerial data are already in `geo\data\`. The last lines should report about 75 meshes, about 1,500 trees and an island extent of x −810..2331, y −161..109.

## 4. Open the project

Double-click `sim\ue\RooseveltSearchSim\RooseveltSearchSim.uproject`. The first open compiles shaders and warns that the start-up level is missing; that is expected, step 5 creates it.

The project starts its own command server when the editor opens (`Content\Python\init_unreal.py`; the Output Log shows `ue_tcp_exec: listening on 127.0.0.1:…`). Check it:

```
.venv\Scripts\python ue\scripts\ue_exec.py -c "print('hello from the editor')"
```

Your Unreal MCP plugin is not needed. If you want it anyway, enable it locally and do not commit the `.uproject`.

## 5. Build the island (about 5 minutes)

```
.venv\Scripts\python ue\scripts\ue_exec.py ue\scripts\ue_build_materials.py
.venv\Scripts\python ue\scripts\ue_exec.py ue\scripts\ue_build_facades.py
.venv\Scripts\python ue\scripts\ue_exec.py -c "import importlib, ue_island; importlib.reload(ue_island); ue_island.import_meshes()"
.venv\Scripts\python ue\scripts\ue_exec.py -c "import importlib, ue_island; importlib.reload(ue_island); ue_island.build_level()"
.venv\Scripts\python tests\verify_geometry.py
.venv\Scripts\python ue\scripts\ue_exec.py -c "import importlib, ue_refviews; importlib.reload(ue_refviews); ue_refviews.render()"
```

Import and level build must stay separate calls.

Done when:
- `verify_geometry.py` ends with **ACCEPT**. On the Mac: 99.80% of roof pixels within 0.5 m.
- Your `ue\renders\refviews\aerial_plaza.png`, `lawn_north.png`, `island_south.png` and `bridge_from_queens.png` look like the four pictures in `ue\reference\`.

These scripts have only run on a Mac. If one trips on Windows (a path, a missing package), fix it in a way that still works on both, and commit the fix by itself.

## 6. Build the people (about 30 to 40 minutes, unattended)

The editor must be signed in to your Epic account, because rigging and skin textures come from Epic's cloud service. Starting the editor from the Epic Games Launcher normally takes care of that.

```
.venv\Scripts\python ue\scripts\build_people.py
```

It builds every preset that is not built yet, one per call, about a minute each, and tries failures once more at the end. `--list` shows the state without building. You can keep using the computer, but leave the editor open.

- 29 presets exist. Matt's Mac has 16: Ada, Aera, Aoi, Asha, Bo, Bruce, Cameron, Celeste, Dominic, Etta, Grace, Isaiah, Jelena, Jorge, Kelvin, Mikel.
- The 13 that are new: Lani, Lorenzo, Mateo, Omari, Orlando, Sook-ja, Sunita, Trey, Tuya, Victor, Vivian, Walter, Zuri.
- On the Mac, Lani, Lorenzo and Mateo failed with "Character is not rigged" (the cloud rigging step), and one assembly took 10 minutes instead of under one. If that happens, run the command again later; built characters are skipped.
- Disk: about 10 GB for all 29.

Done when `build_people.py --list` ends with `29 of 29 built`. If some keep failing, say which; 26 is enough to carry on.

## 7. Face models (not needed tonight)

For runs that score faces, put the InsightFace `buffalo_l` model pack (`buffalo_l.zip` from the InsightFace project's GitHub releases, v0.7) in `sim\sensor\models\buffalo_l\`. The code opens `det_10g.onnx` and `w600k_r50.onnx`. Non-commercial research licence.

## 8. Send Matt

- GPU and exact engine version.
- How long steps 3, 5 and 6 took, and how long the 27 reference views took to render.
- The last lines of `verify_geometry.py`.
- The last line of `build_people.py`, and the names of any people that failed.
- Anything you had to change to make it run on Windows.

## 9. The two measurement campaigns (tasks J2 and J3)

With the editor open on `L_Roosevelt` and the face models of step 7 in place, from `sim\`:

```
git pull
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python tests\verify_fog.py
.venv\Scripts\python campaigns\campaign_a_faces.py --people Ada,Bo
.venv\Scripts\python campaigns\campaign_a_faces.py
.venv\Scripts\python campaigns\campaign_b_detector.py
```

- `verify_fog.py` should print ACCEPT (the fog gives the visibility it is asked for on your machine too).
- The `--people Ada,Bo` line is a two-minute trial. Look at a few frames in `sim\ue\renders\campaign_a\` before the full run: faces lit and sharp, nobody bald, fog frames washed out but not black.
- Campaign A is 77 renders per person with the walking animation of J1 (74 without it): on the Mac about 60 s per person, rendering and scoring together. It writes `sim\data\face_scores.csv`. Done when its last lines say `rows per person 565; every cell filled: yes` (562 without the walking animation) with at least 26 people. The order of work is in section 11.
- `git pull` before campaign A: since 2 Dec evening the table also has rows for the drone's speed and for wind at midday (blocks `speed` and `wind`, smear applied to renders it already makes, no extra renders). A table without them has 475 rows per person; `--score-only` adds them without the editor if the renders are still there.
- Campaign A now keeps its renders (about 0.2 GB a person in `sim\ue\renders\campaign_a\`), so the scoring can be repeated without rendering again. Delete the folder by hand once the table is final.
- If the editor runs out of video memory with all people in the level, do it in sittings: `campaign_a_faces.py --people Ada,Aera,Aoi,Asha,Bo --render-only` for five or so people at a time, with a fresh editor in between, then one `campaign_a_faces.py --score-only` at the end, which scores every person whose renders are on disk. A sitting that dies is simply run again; renders that exist are skipped.
- Campaign B is 210 wide frames. It fetches the person detector (YOLOX-s, 36 MB) on first use, and writes `sim\data\detector_hits.csv` and `detector_frames.csv`. Done when its summary says `arc cells filled: 90 of 90`. With the walking animation of J1 everybody is in a pose of the walk cycle, in the crowd frames and on the arcs.
- Both can be stopped and started again; frames already rendered are kept. `--score-only` repeats the scoring without the editor.
- Campaign B keeps its renders too since 3 Dec (about 4 GB in `sim\ue\renders\campaign_b\`); before that a full run deleted them at the end. Delete the folder by hand once the table is final.
- Since 3 Dec the person detector drops a second box on the same person (see section 10). In campaign B this changes only the count of boxes per frame, not who is detected: on the Mac all 285 rows of `detector_hits.csv` stay as they were. A campaign B made before that pull does not have to be done again.
- The detector runs on the graphics card if `onnxruntime` can use it. If campaign B's scoring crawls (more than about 2 s per frame), `pip install onnxruntime-directml` in the venv, in place of `onnxruntime`.
- Push the three CSV files (they are small), and send the last 30 lines each script printed.

## 10. The look renderer and the closed loop (tasks J4 and J5)

`git pull` first: since 2 Dec people are held at full detail wherever the editor's viewport happens to look. Before that fix, a person far from the viewport was drawn with a coarse head, which changes both campaigns. If you ran campaign A or B before pulling, run them again.

`git pull` again before any closed-loop run: since 3 Dec the person detector keeps one box per person. Before, it put a second box on half of a person, inside the box on the whole person, in about one wide frame in eight. The search took the second box for another person, started a track for it, and lost time on tracks that led nowhere: on the Mac two searches took 649 s and 1218 s where the Python tier takes about 450 s and 300 s on the same crowds; repeated after the fix they took 254 s and 359 s. A closed-loop run made before this pull is to be run again.

A closed-loop run cannot be resumed. If the editor dies, the run starts over, so open a fresh editor for each run of J5.

```
.venv\Scripts\python campaigns\looks.py --make-test 20
.venv\Scripts\python campaigns\closed_loop.py --seed 1 --n 16
```

- `looks.py --make-test 20` renders 20 wide frames and about 20 zoom looks of 16 walking people and should print ACCEPT (every fully visible person within 5 px of where the model puts them). Its second-to-last lines give seconds per wide frame and per zoom frame: that is task J4. On the Mac: 0.35 s and 0.13 s.
- `closed_loop.py` is one whole search with Unreal in the loop: the same drone, belief and planner as the Python search, but every wide frame is rendered and goes through the person detector, and every look is a rendered zoom crop scored by the face network. It prints a line per plan and per look, and at the end who it declared, the time, and how the looks scored.
- It writes `sim\data\closed_loop\<run>.json` (small: push these) and, under `sim\ue\renders\closed_loop\<run>\`, every wide frame as a jpg, every zoom crop as a png, and `frames.jsonl` with the drone, the boxes and the tracks at every frame. Those are for the video and stay on your machine (about 0.4 GB for a 10 minute search).
- The ten runs of J5, after J1 (walking animation) and after the full campaigns have been fitted:

```
for seeds 1 to 6:   closed_loop.py --seed N --n 16
seeds 7, 8:         closed_loop.py --seed N --n 16 --light dusk
seeds 9, 10:        closed_loop.py --seed N --n 16 --visibility 1000
```

  with `--present no` on seeds 6 and 10 (the two runs where the person is not on the island; those take longest). The exact lines and their order are in section 12.
- On the Mac a frame takes 1.1 to 1.5 s, so a 5 minute search is about 12 minutes of computing. If yours is slower than 2 s a frame, the detector is on the CPU: see the `onnxruntime-directml` line in section 9.

## 11. What to do next (written 3 Dec, after your J1 and J2 pushes)

Where things stand: J0, J1 and J2 are done. Your two points about the walking code are fixed on `main`, with two more faults found on the Mac (the face mesh did not follow the walking body; the stride of the cycle differs from person to person). The details are under J1 in `TASKS.md`.

Do these in order. Each step says what "done" looks like. Every command is run from `sim\` with the editor open on `L_Roosevelt`.

Two rules for your machine (8 GB of video memory):

- If the editor dies or says "Out of video memory": close it, open it again, and run the same command again. Campaign A, campaign B and the walk check keep what they have rendered. Only a closed-loop run starts over.
- Open a fresh editor before each long job (each sitting of campaign A, campaign B, each closed-loop run).

**Step 1. Get the fixes (2 minutes).** Close the editor, then:

```
git checkout main
git pull
```

Open the editor again.

**Step 2. Check the walk (3 minutes).**

```
.venv\Scripts\python tests\verify_walk.py --person Bruce
.venv\Scripts\python tests\verify_walk.py --person Grace --clip
```

- Done when both end with `ACCEPT`. On the Mac with your `A_Walk`: a planted foot slides 1.9 cm at most on Bruce and 2.6 cm on Grace, and the head of the face mesh is 0.0 cm from the head of the body.
- Watch `sim\ue\renders\verify_walk\walk.mp4` (10 s, side view): the head stays on the body and the clothes follow.
- If the head line says more than 1 cm, stop and send Matt the output.

**Step 3. Campaign A: add the walking renders (about an hour, most of it unattended).** Your 74 renders a person from J2 are kept in `sim\ue\renders\campaign_a\`, so each sitting only renders the 3 walking shots per person (about a minute). If you deleted that folder, the same lines render everything again (about an hour more).

```
.venv\Scripts\python campaigns\campaign_a_faces.py --render-only --people Ada,Aera,Aoi,Asha,Bo
.venv\Scripts\python campaigns\campaign_a_faces.py --render-only --people Bruce,Cameron,Celeste,Dominic,Etta
.venv\Scripts\python campaigns\campaign_a_faces.py --render-only --people Grace,Isaiah,Jelena,Jorge,Kelvin
.venv\Scripts\python campaigns\campaign_a_faces.py --render-only --people Lani,Lorenzo,Mateo,Mikel,Omari
.venv\Scripts\python campaigns\campaign_a_faces.py --render-only --people Orlando,Sook-ja,Sunita,Trey,Tuya
.venv\Scripts\python campaigns\campaign_a_faces.py --render-only --people Victor,Vivian,Walter,Zuri
.venv\Scripts\python campaigns\campaign_a_faces.py --score-only
```

- Fresh editor between sittings if memory is short. If J2 ran with more people in one sitting on your machine, use that grouping.
- The scoring pass needs no editor: close it and let the pass run. It took 30 minutes for 16 people on the Mac.
- Done when the scoring pass ends with `face_scores.csv: 16385 rows, 29 people`, a line that starts `walk` with 87 images, and `rows per person 565; every cell filled: yes`.
- Open two or three `*_walk_y000.exr` files in `sim\ue\renders\campaign_a\`: the face is in the middle of the picture and on the body.

**Step 4. Campaign B, task J3 (about half an hour).** Fresh editor first. If `sim\ue\renders\campaign_b\` holds frames from before this pull, delete the folder: the poses have changed.

```
.venv\Scripts\python campaigns\campaign_b_detector.py
```

- Done when its summary says `arc cells filled: 90 of 90`.
- This puts all 29 people in the level at once. If the editor dies, open it and run the same line again; it goes on from the frames it has. If it dies three times, delete `sim\ue\renders\campaign_b\` and run it with the Mac's 16 people instead, and say so: `--people Ada,Aera,Aoi,Asha,Bo,Bruce,Cameron,Celeste,Dominic,Etta,Grace,Isaiah,Jelena,Jorge,Kelvin,Mikel`. Never mix frames of two different sets of people in that folder.
- If scoring takes more than about 2 s a frame, the detector is on the CPU: `.venv\Scripts\python -m pip uninstall -y onnxruntime` and then `.venv\Scripts\python -m pip install onnxruntime-directml`.

**Step 5. Fit, push, report (10 minutes).**

```
.venv\Scripts\python model\fit_sensors.py
git add data/face_scores.csv data/face_scores_full.npz data/detector_hits.csv data/detector_frames.csv data/sensor_fit.json
git commit -m "J2 with the walking renders, J3: campaign tables from the Windows machine"
git pull --rebase
git push
```

- `fit_sensors.py` changes no code. It prints how well the two sensor laws fit your tables and ends with ACCEPT or FAIL. FAIL is a result, not an error: push anyway.
- `face_scores_full.npz` was not in your J2 push; the fit uses it.
- Send Matt the last 30 lines of campaign A's scoring pass, of campaign B, and of `fit_sensors.py`.
- Tick J2 and J3 in `TASKS.md` in the same push, each with one line of numbers.
- Matt then fits the model to your tables (task M3) and pushes the new numbers. The ten runs of step 7 wait for that push.

**Step 6. Throughput, task J4, and one trial search (about an hour).** These do not wait for Matt. If you ran J4 before this pull, run it again: the posing code has changed.

```
.venv\Scripts\python campaigns\looks.py --make-test 20
.venv\Scripts\python campaigns\closed_loop.py --seed 1 --n 29 --name trial_n29
```

- `looks.py` should print `ACCEPT`. The line that starts `20 wide frames` gives seconds per wide frame and per look: write both in the table at the end of `TASKS.md`. On the Mac with people walking: 0.41 s and 0.14 s. If it stops with "is not a stencil image (mask material not ready)", run it again: that happens once in a fresh editor.
- The trial search answers two questions: do 29 people fit in the video memory, and how long does a frame take. Its last lines give who was declared, the time, and seconds per wide frame. On the Mac with 16 people walking: the right person after 224 s and 17 looks, 1.49 s per wide frame, 11 minutes of computing. If the editor dies with 29, run it once more with `--n 16 --name trial_n16`.
- Send Matt: the ACCEPT lines, the two times, and the last 10 lines of the trial. Do not push `trial_*.json`.

**Step 7. The ten closed-loop runs, task J5.** Only after Matt's push that says M3 is done. That push has been made: go to section 12.

**Also, with no computer (10 minutes):** read section 0 of `MODEL_SPEC.md` (11 choices) and send Matt "yes" or a change for each. That closes gate G1.

**Do not** change what a script builds, renders or measures. If a script fails for a reason that is not about Windows or memory, stop and send Matt the traceback, as you did for the walking code.

## 12. The ten closed-loop runs, task J5 (written 6 Dec, after your campaign tables)

M3 is done: the model now has the numbers fitted to your two tables. Your trial with 29 people worked, but the ten runs use **16 people**: the experiments in Python that these runs are compared with have 16, and a run with 29 took you 40 minutes, which makes ten runs more than eight hours.

**Before the first run (2 minutes).** Close the editor, then, from `sim\`:

```
git checkout -- data/crowds/crowd_n16_s0001_mac.json
git pull
```

The first line puts back the crowd file your test run changed. Open the editor on `L_Roosevelt`.

**The runs, in this order.** From `sim\`, a fresh editor for each run. The order matters: if time runs out, the runs at the top are the ones the report needs most.

```
.venv\Scripts\python campaigns\closed_loop.py --seed 1 --n 16
.venv\Scripts\python campaigns\closed_loop.py --seed 2 --n 16
.venv\Scripts\python campaigns\closed_loop.py --seed 3 --n 16
.venv\Scripts\python campaigns\closed_loop.py --seed 4 --n 16
.venv\Scripts\python campaigns\closed_loop.py --seed 5 --n 16
.venv\Scripts\python campaigns\closed_loop.py --seed 7 --n 16 --light dusk
.venv\Scripts\python campaigns\closed_loop.py --seed 9 --n 16 --visibility 1000
.venv\Scripts\python campaigns\closed_loop.py --seed 8 --n 16 --light dusk
.venv\Scripts\python campaigns\closed_loop.py --seed 6 --n 16 --present no
.venv\Scripts\python campaigns\closed_loop.py --seed 10 --n 16 --visibility 1000 --present no
```

- How long: a run with the person there is about 5 minutes of search, 15 to 20 minutes of computing at your 1.9 s a frame. The last two, with nobody to find, search for 15 to 25 minutes: about an hour of computing each. About five hours in all.
- If the editor dies during a run: open it and start that run again. A run cannot be resumed.
- A run that ends `undecided` or `wrong` is a result. Do not repeat it.

**Push after every two or three runs,** not all at the end, so that Matt can start on the comparison:

```
git add data/closed_loop/*.json data/closed_loop/*.csv
git commit -m "J5: closed-loop runs, seeds ..."
git pull --rebase
git push
```

Do not add `trial_*.json`. Send Matt the last 10 lines of each run.

**Keep the frames.** `sim\ue\renders\closed_loop\<run>\` holds every wide frame and zoom crop of each run. The video is made from one of these runs, so delete nothing there.

## Using Claude Code

Open Claude Code in the repo root with the editor open and paste:

```
Read START_HERE_JP.md and sim/README.md. Do steps 1 to 6 of section 11 of START_HERE_JP.md in order. Fix Windows-specific problems in the scripts as you meet them, keeping each fix small and working on both Windows and macOS, and commit each fix by itself. Do not change what the scripts build, render or measure. After each step give me the lines that step asks to send Matt. Stop after step 6.
```
