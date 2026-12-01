"""Lighting rigs, fog and actor lookup for L_Roosevelt (adapted from the midterm's ue_env.py). Import inside the editor.
Actors are found by label in the current level."""
import math
import sys

import unreal

AXIS_ANGLE_DEG = 55.07     # island axis (model +x), counter-clockwise from east; filled from scene.json by the builder
# rig -> (sun lux, elevation deg, compass azimuth deg, sun shadows, sky intensity, skydome visible,
#         sky atmosphere visible, EV100)
RIGS = {
    "sun":      (80000.0, 45.0, 150.0, True,  3.5, False, True,  12.7),
    "low_sun":  (40000.0, 18.0, 235.0, True,  3.5, False, True,  11.7),
    "overcast": (3000.0,  60.0, 150.0, False, 1.0, True,  False, 8.0),
}
# Sky intensity 3.5: this scene has no bounce light (Lumen is off), and with the physical sky alone open shade came out
# several times darker than it is outdoors. The factor brings shade to roughly a sixth of direct sun.
_actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def world():
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()


def safe_load_level(path):
    """load_level that first drops every Python reference into the old world (the midterm's "World Memory Leaks"
    assert on level switch: remote-exec code runs in __main__, and a cached render target keeps the old world alive)."""
    import __main__
    import gc
    for k, v in list(vars(__main__).items()):
        if not k.startswith("__") and isinstance(v, (unreal.Object, list, tuple, dict)):
            delattr(__main__, k)
    for mod in list(sys.modules.values()):
        d = getattr(mod, "_rt_cache", None)
        if isinstance(d, dict):
            d.clear()
    gc.collect()
    unreal.SystemLibrary.collect_garbage()
    unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(path)


def find(label):
    for a in _actors.get_all_level_actors():
        if a.get_actor_label() == label:
            return a
    return None


def find_prefix(prefix):
    return [a for a in _actors.get_all_level_actors() if a.get_actor_label().startswith(prefix)]


def sun_rotation(elevation_deg, compass_azimuth_deg):
    """Light travels from the sun (compass azimuth, from north clockwise) toward the ground. The model frame is
    rotated from east-north by AXIS_ANGLE_DEG, so the azimuth measured from model +y is the compass one plus that."""
    b = math.radians(compass_azimuth_deg + AXIS_ANGLE_DEG + 180.0)
    yaw = math.degrees(math.atan2(-math.cos(b), math.sin(b)))   # model (sin b, cos b) -> UE (sin b, -cos b)
    return unreal.Rotator(0.0, -elevation_deg, yaw)              # Rotator(roll, pitch, yaw)


def set_lighting_rig(name):
    lux, elev, az, shadows, sky_i, dome, atmo, ev100 = RIGS[name]
    # Distance-field ambient occlusion off: the scene's large merged meshes have poor distance fields, which blotted
    # out sky light and sky reflections in patches and darkened shade far too much.
    unreal.SystemLibrary.execute_console_command(world(), "r.DistanceFieldAO 0")
    sun = find("Sun")
    sun.set_actor_rotation(sun_rotation(elev, az), False)
    lc = sun.light_component
    lc.set_intensity(lux)
    lc.set_cast_shadows(shadows)
    lc.set_visibility(lux > 0.0)
    skyl = find("Sky").light_component
    skyl.set_intensity(sky_i)
    for label, visible in (("SkyDome", dome), ("SkyAtmosphere", atmo)):
        a = find(label)
        if a:
            a.root_component.set_visibility(visible, True)
    skyl.recapture_sky()
    pp = find("PPV_Global")
    s = pp.settings
    s.set_editor_property("override_auto_exposure_method", True)
    s.set_editor_property("auto_exposure_method", unreal.AutoExposureMethod.AEM_MANUAL)
    s.set_editor_property("override_auto_exposure_apply_physical_camera_exposure", True)
    s.set_editor_property("auto_exposure_apply_physical_camera_exposure", False)
    s.set_editor_property("override_auto_exposure_bias", True)
    s.set_editor_property("auto_exposure_bias", -ev100)
    pp.set_editor_property("settings", s)
    return {"lighting_rig": name, "ev100": ev100, "sun_elevation_deg": elev, "sun_azimuth_deg": az}


def set_fog(density, inscatter=(0.62, 0.66, 0.72), scale=1.0):
    """Uniform (height-independent) exponential fog. density 0 hides the fog."""
    fog = find("Fog")
    fc = fog.component
    fc.set_fog_density(density)
    fc.set_editor_property("fog_height_falloff", 0.0001)
    fc.set_fog_inscattering_color(unreal.LinearColor(inscatter[0] * scale, inscatter[1] * scale, inscatter[2] * scale, 1.0))
    fc.set_editor_property("start_distance", 0.0)
    fc.set_fog_max_opacity(1.0)
    fc.set_editor_property("enable_volumetric_fog", False)
    fc.set_visibility(density > 0.0)
    return {"ue_fog_density": density}
