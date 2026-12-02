"""SceneCapture2D helper (from the midterm's ue_capture.py, stencil route only). Import inside the editor.
One reusable capture actor; each call sets source, target, exposure and show flags, captures and exports.

The capture must have always_persist_rendering_state = True: without a persistent view state, UE 5.8 scene captures
silently skip manual exposure and post-process materials (PPM_StencilID)."""
import os

import unreal

MAT = "/Game/Roosevelt/Materials/"
PPM = MAT + "PPM_StencilID"
_actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
_rt_cache = {}

# EyeAdaptation stays on: UE5 manual exposure runs through the eye-adaptation pass
OFF_FLAGS = ["MotionBlur", "Bloom", "Vignette", "LensFlares", "Grain", "DepthOfField"]
SENSOR_OFF_FLAGS = ["AntiAliasing", "TemporalAA", "ScreenSpaceReflections", "AmbientOcclusion"]

SCS, RTF = unreal.SceneCaptureSource, unreal.TextureRenderTargetFormat
# channel -> (capture source, render target format, fog on, stencil mask, file extension, sensor-clean flags)
CHANNELS = {
    "depth": (SCS.SCS_SCENE_DEPTH, RTF.RTF_RGBA16F, False, False, ".exr", True),
    "mask": (SCS.SCS_FINAL_COLOR_HDR, RTF.RTF_RGBA16F, False, True, ".exr", True),
    "rgb_lin": (SCS.SCS_SCENE_COLOR_HDR, RTF.RTF_RGBA16F, True, False, ".exr", True),
    "rgb": (SCS.SCS_FINAL_COLOR_LDR, RTF.RTF_RGBA8, True, False, ".png", True),
    # what the cameras of the search deliver: the finished frame (skin, hair, fog) as linear radiance, before any
    # tone curve. The camera model in sensor/camera.py turns it into an 8-bit image (exposure, noise, blur).
    "lin": (SCS.SCS_FINAL_COLOR_HDR, RTF.RTF_RGBA16F, True, False, ".exr", True),
    "beauty": (SCS.SCS_FINAL_COLOR_LDR, RTF.RTF_RGBA8, True, False, ".png", False),
}


def world():
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()


def capture_actor():
    for a in _actors.get_all_level_actors():
        if a.get_actor_label() == "CamRig":
            return a
    a = _actors.spawn_actor_from_class(unreal.SceneCapture2D, unreal.Vector(0, 0, 0))
    a.set_actor_label("CamRig")
    c = a.capture_component2d
    c.set_editor_property("capture_every_frame", False)
    c.set_editor_property("capture_on_movement", False)
    c.set_editor_property("always_persist_rendering_state", True)
    return a


def _target(w, h, fmt):
    key = (w, h, str(fmt))
    rt = _rt_cache.get(key)
    if rt is None:
        rt = unreal.RenderingLibrary.create_render_target2d(world(), w, h, fmt)
        _rt_cache[key] = rt
    return rt


def _rig_ev100():
    for a in _actors.get_all_level_actors():
        if a.get_actor_label() == "PPV_Global":
            return -a.settings.get_editor_property("auto_exposure_bias")
    return 12.5


def _flush(c):
    """Skinned meshes apply material/visibility/transform changes one capture late; an 8x8 throwaway capture
    pushes pending render-state updates so the real capture sees current state."""
    keep_rt, keep_src = c.get_editor_property("texture_target"), c.get_editor_property("capture_source")
    c.set_editor_property("texture_target", _target(8, 8, RTF.RTF_RGBA16F))
    c.set_editor_property("capture_source", SCS.SCS_SCENE_DEPTH)
    c.capture_scene()
    c.set_editor_property("texture_target", keep_rt)
    c.set_editor_property("capture_source", keep_src)


def capture(channel, location_cm, rotation, fov_deg, width, height, out_path, hidden=(), ev100=None, warmup=0):
    """rotation: unreal.Rotator. out_path without extension; returns the written file path.
    warmup: extra full-size captures before the kept one (lets temporal AA settle on beauty shots)."""
    source, fmt, fog, mask, ext, clean = CHANNELS[channel]
    a = capture_actor()
    a.set_actor_location_and_rotation(location_cm, rotation, False, False)
    c = a.capture_component2d
    c.set_editor_property("always_persist_rendering_state", True)
    c.set_editor_property("fov_angle", fov_deg)
    c.set_editor_property("capture_source", source)
    rt = _target(width, height, fmt)
    c.set_editor_property("texture_target", rt)
    off = OFF_FLAGS + (SENSOR_OFF_FLAGS if clean else [])
    flags = [unreal.EngineShowFlagsSetting(show_flag_name=f, enabled=False) for f in off]
    flags.append(unreal.EngineShowFlagsSetting(show_flag_name="Fog", enabled=fog))
    c.set_editor_property("show_flag_settings", flags)
    pps = c.get_editor_property("post_process_settings")
    for k, v in (("auto_exposure_method", unreal.AutoExposureMethod.AEM_MANUAL),
                 ("auto_exposure_apply_physical_camera_exposure", False),
                 ("auto_exposure_bias", -(_rig_ev100() if ev100 is None else ev100))):
        pps.set_editor_property("override_" + k, True)
        pps.set_editor_property(k, v)
    blend = [unreal.WeightedBlendable(weight=1.0, object=unreal.load_asset(PPM))] if mask else []
    pps.set_editor_property("weighted_blendables", unreal.WeightedBlendables(array=blend))
    c.set_editor_property("post_process_settings", pps)
    c.set_editor_property("post_process_blend_weight", 1.0)
    c.clear_hidden_components()
    for h in hidden:
        if h:
            c.hide_actor_components(h, True)
    _flush(c)
    for _ in range(warmup):
        c.capture_scene()
    c.capture_scene()
    folder, stem = os.path.split(out_path)
    os.makedirs(folder, exist_ok=True)
    final = out_path + ext
    for p in (out_path, final):
        if os.path.exists(p):
            os.remove(p)
    unreal.RenderingLibrary.export_render_target(world(), rt, folder, stem + ext)
    if not os.path.exists(final) and os.path.exists(out_path):
        os.replace(out_path, final)
    return final
