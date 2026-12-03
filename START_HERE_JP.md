# START HERE (JP)

Tonight's job: rebuild the island on your machine and build the 29 people. About 1.5 to 2 hours, most of it unattended. After that, your tasks are in `TASKS.md`.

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
- Campaign A is 74 renders per person (77 once the walking animation of J1 exists): on the Mac about 60 s per person, rendering and scoring together. It writes `sim\data\face_scores.csv`. Done when its last lines say `rows per person 562; every cell filled: yes` (565 with the walking animation) with at least 26 people.
- `git pull` before campaign A: since 2 Dec evening the table also has rows for the drone's speed and for wind at midday (blocks `speed` and `wind`, smear applied to renders it already makes, no extra renders). A table without them has 475 rows per person; `--score-only` adds them without the editor if the renders are still there.
- Campaign A now keeps its renders (about 0.2 GB a person in `sim\ue\renders\campaign_a\`), so the scoring can be repeated without rendering again. Delete the folder by hand once the table is final.
- If the editor runs out of video memory with all people in the level, do it in sittings: `campaign_a_faces.py --people Ada,Aera,Aoi,Asha,Bo --render-only` for five or so people at a time, with a fresh editor in between, then one `campaign_a_faces.py --score-only` at the end, which scores every person whose renders are on disk. A sitting that dies is simply run again; renders that exist are skipped.
- Campaign B is 210 wide frames. It fetches the person detector (YOLOX-s, 36 MB) on first use, and writes `sim\data\detector_hits.csv` and `detector_frames.csv`. Done when its summary says `arc cells filled: 90 of 90`. Run it again after J1: without the walking animation people stand in the default pose in the 100 crowd frames.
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
for seeds 1 to 6:   closed_loop.py --seed N --n 29
seeds 7, 8:         closed_loop.py --seed N --n 29 --light dusk
seeds 9, 10:        closed_loop.py --seed N --n 29 --visibility 1000
```

  with `--present no` on seeds 6 and 10 (the two runs where the person is not on the island; those take longest).
- On the Mac a frame takes 1.1 to 1.5 s, so a 5 minute search is about 12 minutes of computing. If yours is slower than 2 s a frame, the detector is on the CPU: see the `onnxruntime-directml` line in section 9.

## Using Claude Code

Open Claude Code in the repo root with the editor open and paste:

```
Read START_HERE_JP.md and sim/README.md. Do steps 1 to 6 of START_HERE_JP.md in order. Fix Windows-specific problems in the scripts as you meet them, keeping each fix small and working on both Windows and macOS, and commit each fix by itself. Do not change what the scripts build. Stop after step 6 and give me the items under "Send Matt".
```
