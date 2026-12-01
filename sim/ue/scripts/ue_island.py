"""Import the blockout meshes (sim/geo/out) and build the level L_Roosevelt. Import inside the editor:

    import importlib, ue_island; importlib.reload(ue_island)
    ue_island.import_meshes()        # OBJ -> /Game/Roosevelt/Meshes/SM_<name>
    ue_island.build_level()          # separate remote-exec call

Meshes are in the model frame in metres. They are placed at the origin with actor scale 100: the OBJ importer gives
1 uu per unit and maps OBJ +y to UE -Y, which is exchange/frames_contract.model_to_ue_pos. Idempotent: actors this
script owns carry the label prefix "RI_" (plus the environment labels) and are removed before being re-created."""
import json
import os

import unreal

import ue_env

PROJECT = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())
SIM = os.path.normpath(os.path.join(PROJECT, "..", ".."))
GEO = os.path.join(SIM, "geo", "out")
MESH = "/Game/Roosevelt/Meshes"
MAT = "/Game/Roosevelt/Materials/"
MAP = "/Game/Roosevelt/Maps/L_Roosevelt"
ENV_LABELS = ("Sun", "Sky", "SkyDome", "SkyAtmosphere", "Fog", "PPV_Global", "Water")

_actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
_les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
_sm = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
eal = unreal.EditorAssetLibrary


def scene():
    with open(os.path.join(GEO, "scene.json")) as f:
        return json.load(f)


def import_meshes(only=None):
    """Import every mesh in scene.json (or the names in `only`). Nanite off so the render mesh is the full mesh."""
    out = []
    for m in scene()["meshes"]:
        if only and m["name"] not in only:
            continue
        name = "SM_" + m["name"]
        task = unreal.AssetImportTask()
        task.set_editor_property("filename", os.path.join(GEO, m["file"]))
        task.set_editor_property("destination_path", MESH)
        task.set_editor_property("destination_name", name)
        task.set_editor_property("automated", True)
        task.set_editor_property("save", False)
        task.set_editor_property("replace_existing", True)
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
        mesh = unreal.load_asset(MESH + "/" + name)
        if mesh is None:
            raise RuntimeError("import of %s produced %s" % (m["file"], list(task.get_editor_property("imported_object_paths"))))
        nanite = mesh.get_editor_property("nanite_settings")
        nanite.enabled = False
        _sm.set_nanite_settings(mesh, nanite, apply_changes=True)
        b = mesh.get_bounding_box()
        out.append((name, _sm.get_number_verts(mesh, 0), round(b.max.x - b.min.x, 1), round(b.max.y - b.min.y, 1), round(b.max.z - b.min.z, 1)))
    if not only:                              # meshes that are no longer in the scene
        keep = {"SM_" + m["name"] for m in scene()["meshes"]}
        for path in eal.list_assets(MESH, recursive=False):
            if path.split("/")[-1].split(".")[0] not in keep:
                eal.delete_asset(path.split(".")[0])
    eal.save_directory(MESH)
    for row in out:
        print("%-30s verts %7d  bounds %8.1f x %8.1f x %6.1f uu" % row)
    print("imported %d meshes" % len(out))


def _spawn(cls_or_asset, label, loc=(0, 0, 0)):
    v, r = unreal.Vector(*loc), unreal.Rotator(0, 0, 0)
    if isinstance(cls_or_asset, unreal.Object) and not isinstance(cls_or_asset, unreal.Class):
        a = _actors.spawn_actor_from_object(cls_or_asset, v, r)
    else:
        a = _actors.spawn_actor_from_class(cls_or_asset, v, r)
    a.set_actor_label(label)
    return a


def _clear():
    n = 0
    for a in _actors.get_all_level_actors():
        lbl = a.get_actor_label()
        if lbl.startswith("RI_") or lbl.startswith("Ped_") or lbl.startswith("Water_") or lbl in ENV_LABELS:
            _actors.destroy_actor(a)
            n += 1
    return n


def build_environment(sc):
    sun = _spawn(unreal.DirectionalLight, "Sun", (0, 0, 50000))
    lc = sun.light_component
    lc.set_mobility(unreal.ComponentMobility.MOVABLE)
    lc.set_editor_property("dynamic_shadow_distance_movable_light", 60000.0)     # 600 m of cascaded shadows
    lc.set_editor_property("dynamic_shadow_cascades", 4)
    lc.set_editor_property("cascade_distribution_exponent", 2.5)
    lc.set_editor_property("atmosphere_sun_light", True)
    sky = _spawn(unreal.SkyLight, "Sky", (0, 0, 5000))
    sl = sky.light_component
    sl.set_mobility(unreal.ComponentMobility.MOVABLE)
    sl.set_editor_property("real_time_capture", True)
    sl.set_light_color(unreal.LinearColor(1.0, 0.86, 0.72, 1.0))    # warm the fill: it also stands in for bounce light
    # no bounce light in this scene (Lumen is off): the lower hemisphere stands in for light off the ground
    sl.set_editor_property("lower_hemisphere_is_black", False)
    sl.set_editor_property("lower_hemisphere_color", unreal.LinearColor(0.20, 0.20, 0.18, 1.0))
    _spawn(unreal.SkyAtmosphere, "SkyAtmosphere")
    dome = _spawn(unreal.load_asset("/Engine/BasicShapes/Sphere"), "SkyDome")
    dome.set_actor_scale3d(unreal.Vector(40000, 40000, 40000))
    dc = dome.static_mesh_component
    dc.set_material(0, unreal.load_asset(MAT + "M_SkyDome"))
    dc.set_cast_shadow(False)
    dc.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    _spawn(unreal.ExponentialHeightFog, "Fog")
    pp = _spawn(unreal.PostProcessVolume, "PPV_Global")
    pp.set_editor_property("unbound", True)
    # Water out to the horizon as a 5 x 5 grid of 20 km planes (the engine plane is 1 m). One plane much larger than
    # 20 km shades black, and with a single 20 km plane the bare planet shows as a dark band below the horizon.
    for i in range(-2, 3):
        for j in range(-2, 3):
            water = _spawn(unreal.load_asset("/Engine/BasicShapes/Plane"), "Water" if (i, j) == (0, 0) else "Water_%d_%d" % (i, j),
                           (2.0e6 * i, 2.0e6 * j, 100.0 * sc["water_z"]))
            water.set_actor_scale3d(unreal.Vector(20000, 20000, 1))
            water.set_folder_path("Water")
            wc = water.static_mesh_component
            wc.set_material(0, unreal.load_asset(MAT + "MI_water"))
            wc.set_render_custom_depth(True)
            wc.set_custom_depth_stencil_value(4)
            wc.set_cast_shadow(False)


def build_level():
    sc = scene()
    ue_env.AXIS_ANGLE_DEG = sc["frame"]["axis_angle_deg"]
    if eal.does_asset_exist(MAP):
        if ue_env.world().get_name() != os.path.basename(MAP):
            ue_env.safe_load_level(MAP)
    else:
        _les.new_level(MAP, False)
    removed = _clear()
    build_environment(sc)
    placed = 0
    for m in sc["meshes"]:
        mesh = unreal.load_asset(MESH + "/SM_" + m["name"])
        if mesh is None:
            raise RuntimeError("mesh SM_%s is not imported" % m["name"])
        a = _spawn(mesh, "RI_" + m["name"])
        a.set_actor_scale3d(unreal.Vector(100, 100, 100))
        c = a.static_mesh_component
        mat = unreal.load_asset(MAT + "MI_" + m["material"])
        if mat is None:
            raise RuntimeError("no material MI_%s" % m["material"])
        for i in range(max(1, c.get_num_materials())):
            c.set_material(i, mat)
        c.set_render_custom_depth(True)
        c.set_custom_depth_stencil_value(m["stencil"])
        a.set_folder_path("Island")
        placed += 1
    rig = ue_env.set_lighting_rig("sun")
    ue_env.set_fog(0.0)
    _les.save_current_level()
    print("L_Roosevelt: removed %d old actors, placed %d meshes, rig %s" % (removed, placed, rig))
