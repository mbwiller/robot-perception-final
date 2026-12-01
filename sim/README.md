# sim — Roosevelt Island simulation

Python owns the ground truth (geometry, pedestrians, planner); Unreal 5.8.4 renders requested views. Both are built
from the same data (OpenStreetMap outlines, with building steps, roof heights and tree canopy measured from the
public 2017 city lidar), in one frame: origin at Cornell Tech (40.7557, −73.9560), x along the island
axis, y towards Manhattan, z up, metres. Unreal positions are `(100x, −100y, 100z)` cm via
`exchange/frames_contract.py`.

## Layout

| Path | What it is |
|---|---|
| `geo/fetch_osm.py` | Downloads the OSM extract to `geo/data/` (buildings and parts, paths, land cover, trees, bridges). |
| `geo/fetch_open_data.py` | Downloads the public surveys to `geo/data/`: city lidar (2017, and 2014) as height rasters, and state aerial imagery, all resampled into the model frame. |
| `geo/survey.py` | Reads them: stepped building volumes inside a footprint, tree tops and crown sizes, ground cover and roof tone from the aerial image. |
| `geo/build_meshes.py` | Writes the meshes, `scene.json` and `detail_heights.npz` to `geo/out/`. |
| `geo/make_textures.py` | Draws the leaf atlas used by tree crowns (`geo/out/tex/`). |
| `geo/meshkit.py` | Mesh accumulator and primitives (walls, caps with sloped planes, beams, prisms, lofts, trees, cars, lamps). |
| `geo/bridge.py` | Queensboro Bridge: cantilever truss, arched stone piers, two decks, approaches, on the four mapped tower positions. |
| `geo/campus.py` | The five Cornell Tech buildings as parametric models on their mapped footprints; Bloomberg, Tata and The House use lidar roof heights. |
| `world/world.py` | Python world: island outline, building solids from `scene.json`, roof-height raster (campus and bridge heights from `detail_heights.npz`), line of sight, walkway graph. |
| `world/facecone.py` | Sensor model and planner prototype, copied from the proposal (parameters still placeholders). |
| `exchange/frames_contract.py` | The only place frame and projection conventions live (from the midterm). |
| `sensor/face_id.py` | Face detector and ArcFace embedding (InsightFace `buffalo_l`, onnxruntime). Models in `sensor/models/`. |
| `ue/RooseveltSearchSim/` | The Unreal project. Level: `/Game/Roosevelt/Maps/L_Roosevelt`. |
| `ue/scripts/` | Editor scripts and the remote-execution client. `ue_refviews.py` holds the fixed reference views. |
| `tests/verify_geometry.py` | Renders nadir depth and compares it with the Python world. |
| `tests/identity_separation.py` | Renders every built MetaHuman and measures how well the face CNN separates them. |
| `ue/renders/` | Render output (not for version control). `refviews/` are the reference views, `compare/` puts them beside photographs. |

## Running

```sh
cd sim
.venv/bin/python geo/fetch_open_data.py lidar 2017   # once: lidar rasters (about 3 minutes)
.venv/bin/python geo/fetch_open_data.py ortho        # once: aerial image of the island
.venv/bin/python geo/make_textures.py                # once: leaf atlas
.venv/bin/python geo/build_meshes.py                 # regenerate meshes and scene.json
open -n -a /Applications/UE_5.8/Engine/Binaries/Mac/UnrealEditor.app --args "$PWD/ue/RooseveltSearchSim/RooseveltSearchSim.uproject"
.venv/bin/python ue/scripts/ue_exec.py ue/scripts/ue_build_materials.py
.venv/bin/python ue/scripts/ue_exec.py ue/scripts/ue_build_facades.py
.venv/bin/python ue/scripts/ue_exec.py -c "import importlib, ue_island; importlib.reload(ue_island); ue_island.import_meshes()"
.venv/bin/python ue/scripts/ue_exec.py -c "import importlib, ue_island; importlib.reload(ue_island); ue_island.build_level()"
.venv/bin/python tests/verify_geometry.py            # prints ACCEPT when Unreal and Python agree
.venv/bin/python ue/scripts/ue_exec.py -c "import importlib, ue_refviews; importlib.reload(ue_refviews); ue_refviews.render()"
.venv/bin/python tests/identity_separation.py        # about 3 minutes for 16 people
```

The editor starts a command server on 127.0.0.1:6776 (`Content/Python/init_unreal.py`); `ue_exec.py` sends it
Python to run. Import and level build go in separate calls.

## Notes

- If the editor fails with "missing Metal Toolchain", run `xcodebuild -downloadComponent MetalToolchain`.
- MetaHumans need the "MetaHuman Creator Core Data" engine component (Epic Games Launcher, engine install options).
  Without it, skin textures are not synthesized and hair and clothing are missing.
- Lighting has no bounce (Lumen is off). The sky light is scaled by 3.5 and tinted warm to stand in for it, and
  distance-field ambient occlusion is off because the large merged meshes gave it blotchy, far too dark results.
- A freshly spawned MetaHuman has no skin textures or hair in a scene capture until an editor viewport has looked
  at it for a few seconds (`ue_people.focus`). Captured at once, the skin is black and the head bald.
- The Python world is one height per cell. Under the bridge decks it holds the deck height, so line of sight from
  above treats everything below a deck as hidden.
- Roof heights of the Bloomberg Center, Tata and The House are lidar measurements relative to Tech Walk. The hotel
  and the Verizon centre were built after the 2017 survey, so theirs, and all storey heights and overhangs, are
  estimates from photographs; see the comments in `geo/campus.py` and `geo/bridge.py`.
- The ground is flat. The real campus sits about 2 m above the loop roads and the south lawn rises another 4 to 5 m;
  neither is modelled.
- Buildings finished after 2017 (Riverwalk Park, Riverwalk Heights) are single extrusions at their mapped height.
- A material instance keeps parameter values from an earlier parent when the names match (this made the river a
  mirror once); set the values on the instance when a material is moved to a new master.
- One water plane much larger than 20 km renders black, so the river is a 5 x 5 grid of 20 km planes.
- Lidar: NOAA Digital Coast 9306 (2017 NYC topobathymetric) and USGS 3DEP; imagery: New York State orthoimagery
  program. All public domain.
- Map data © OpenStreetMap contributors (ODbL). Face models are for non-commercial research use.
