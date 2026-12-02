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
    # the two light levels of the search (MODEL_SPEC.md section 2): "sun" is midday; "dusk" is the sun on the
    # south-western horizon, long soft shadows and a sky-lit scene. Frames are exposed by the camera model
    # (sensor/camera.py), so the EV100 here only keeps the values in a comfortable range.
    "dusk":     (800.0,    2.0, 240.0, True,  3.5, False, True,  7.0),
}
LIGHT = {"midday": "sun", "dusk": "dusk"}
# Fog (the midterm's calibration, ue/reports/wp4/fog_calibration.json there; checked on this level by
# tests/verify_fog.py): extinction beta [1/m] = BETA_PER_DENSITY x FogDensity, and visibility V = 3.912 / beta.
# The fog's own brightness is K_S x the fog-free radiance of open ground, as in the model's contrast law.
BETA_PER_DENSITY = 0.04821
K_S = 6.7
FOG_HUE = (0.62, 0.66, 0.72)
GROUND_PROBE = ((-150.0, -40.0, 60.0), (-150.0, -40.001, 0.0))     # camera and aim point over the launch lawn
_state = {"rig": None}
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
    _state["rig"] = name
    _state["ev100"] = ev100
    return {"lighting_rig": name, "ev100": ev100, "sun_elevation_deg": elev, "sun_azimuth_deg": az}


def _probe_luminance():
    """Mean luminance of the linear frame looking straight down at the launch lawn (a 5 x 5 grid of pixels)."""
    import ue_capture
    import ue_shots
    cam, look = GROUND_PROBE
    ue_shots.shot("_probe", cam, look, 20.0, (64, 64), channel="lin", folder="_probe")
    rt = ue_capture._target(64, 64, unreal.TextureRenderTargetFormat.RTF_RGBA16F)
    tot = 0.0
    for i in range(5):
        for j in range(5):
            c = unreal.RenderingLibrary.read_render_target_raw_uv(world(), rt, 0.1 + 0.2 * i, 0.1 + 0.2 * j)
            tot += 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b
    return tot / 25.0


def set_visibility(V_m):
    """Uniform fog of meteorological visibility V_m metres (None or >= 50 km: no fog). The fog's brightness is set
    from three probe frames in the current lighting rig: the fog-free lawn, and the same view through fog so thick
    that only the fog shows, once with no colour (what is left is light the engine adds by itself; set_fog turns the
    sky's share off, so this should be zero) and once with a known colour (the frame value of a unit of fog colour).
    The probe reads frame values up to 1 only, so the known colour is chosen to land near 0.5."""
    if V_m is None or V_m >= 50000.0:
        return dict(set_fog(0.0), visibility_m=None)
    set_fog(0.0)
    ground = _probe_luminance()
    set_fog(40.0, inscatter=(0.0, 0.0, 0.0))
    base = _probe_luminance()
    c = 0.6 * 2.0 ** _state.get("ev100", 12.7)
    for _ in range(8):
        set_fog(40.0, inscatter=(c, c, c))
        lit = _probe_luminance() - base
        if lit > 0.9 - base:
            c /= 8.0
        elif lit < 0.05:
            c *= 8.0
        else:
            break
    unit = lit / c
    hue_lum = 0.2126 * FOG_HUE[0] + 0.7152 * FOG_HUE[1] + 0.0722 * FOG_HUE[2]
    scale = max(K_S * ground - base, 0.0) / max(unit, 1e-12) / hue_lum
    density = 3.912 / V_m / BETA_PER_DENSITY
    out = set_fog(density, inscatter=FOG_HUE, scale=scale)
    out.update(visibility_m=V_m, beta_per_m=3.912 / V_m, ground_luminance=ground, fog_unit_luminance=unit,
               fog_base_luminance=base)
    return out


def set_conditions(light="midday", visibility_m=None):
    """The lighting rig and the fog for one condition of the search. Returns what was set."""
    out = set_lighting_rig(LIGHT[light]) if _state["rig"] != LIGHT[light] else {"lighting_rig": LIGHT[light]}
    out.update(set_visibility(visibility_m), light=light)
    return out


def set_fog(density, inscatter=(0.62, 0.66, 0.72), scale=1.0):
    """Uniform (height-independent) exponential fog. density 0 hides the fog."""
    fog = find("Fog")
    fc = fog.component
    # the engine would add the sky's light to the fog on top of the colour set here (at midday that alone is about as
    # bright as the lawn, and nothing set below could make the fog dimmer or a known amount brighter)
    fc.set_editor_property("sky_atmosphere_ambient_contribution_color_scale", unreal.LinearColor(0.0, 0.0, 0.0, 1.0))
    fc.set_editor_property("directional_inscattering_luminance", unreal.LinearColor(0.0, 0.0, 0.0, 1.0))
    fc.set_fog_density(density)
    fc.set_editor_property("fog_height_falloff", 0.0001)
    fc.set_fog_inscattering_color(unreal.LinearColor(inscatter[0] * scale, inscatter[1] * scale, inscatter[2] * scale, 1.0))
    fc.set_editor_property("start_distance", 0.0)
    fc.set_fog_max_opacity(1.0)
    fc.set_editor_property("enable_volumetric_fog", False)
    fc.set_visibility(density > 0.0)
    return {"ue_fog_density": density}
