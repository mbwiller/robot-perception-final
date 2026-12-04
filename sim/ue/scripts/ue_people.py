"""Build MetaHuman pedestrians from the preset characters that ship with MetaHuman Creator Core Data.

    import importlib, ue_people; importlib.reload(ue_people)
    ue_people.presets()                 # names available
    ue_people.build("Ada")              # one character per remote-exec call (about 1-2 minutes, blocking)

Each preset is copied to /Game/Roosevelt/People/Source/<Name>, auto-rigged and textured through Epic's cloud
service, then assembled to /Game/Roosevelt/People/Built/<Name>/BP_<Name>. Needs the editor signed in to Epic.
All faces are synthetic preset characters."""
import re
import time

import unreal

PRESETS = "/MetaHumanCharacter/Optional/Presets"
SRC = "/Game/Roosevelt/People/Source"
BUILT = "/Game/Roosevelt/People/Built"
eal = unreal.EditorAssetLibrary


def _sub():
    return unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)


def safe(name):
    return re.sub(r"[^A-Za-z0-9]", "", name)


def presets():
    return sorted(p.split("/")[-1].split(".")[0] for p in eal.list_assets(PRESETS, recursive=False))


def blueprint_path(name):
    return "%s/%s/BP_%s" % (BUILT, safe(name), safe(name))


def is_built(name):
    return eal.does_asset_exist(blueprint_path(name))


def build(preset, quality="HIGH", force=False):
    name = safe(preset)
    if is_built(preset) and not force:
        print("%s already built" % name)
        return blueprint_path(preset)
    src = "%s/%s" % (SRC, name)
    if not eal.does_asset_exist(src):
        if eal.duplicate_asset("%s/%s" % (PRESETS, preset), src) is None:
            raise RuntimeError("could not copy preset %s" % preset)
    ch = unreal.load_asset(src)
    s = _sub()
    if not s.try_add_object_to_edit(ch):
        raise RuntimeError("could not open %s for editing" % src)
    t0 = time.time()
    try:
        rig = unreal.MetaHumanCharacterAutoRiggingRequestParams()
        rig.blocking, rig.report_progress = True, False
        rig.rig_type = unreal.MetaHumanRigType.JOINTS_ONLY
        s.request_auto_rigging(ch, rig)
        t1 = time.time()
        if not ch.has_high_resolution_textures:
            tex = unreal.MetaHumanCharacterTextureRequestParams()
            tex.blocking, tex.report_progress = True, False
            s.request_texture_sources(ch, tex)
        t2 = time.time()
        if not s.can_build_meta_human(ch, True):
            raise RuntimeError("%s cannot be built (see the log)" % name)
        bp = unreal.MetaHumanCharacterEditorBuildParameters()
        bp.pipeline_type = unreal.MetaHumanDefaultPipelineType.OPTIMIZED
        bp.pipeline_quality = getattr(unreal.MetaHumanQualityLevel, quality)
        bp.absolute_build_path = BUILT
        bp.common_folder_path = BUILT + "/Common"
        bp.enable_wardrobe_item_validation = False
        s.build_meta_human(character=ch, params=bp)
        t3 = time.time()
    finally:
        if s.is_object_added_for_editing(ch):
            s.remove_object_to_edit(ch)
    eal.save_directory("/Game/Roosevelt/People")
    ok = is_built(preset)
    print("%s: rig %.0f s, textures %.0f s, assembly %.0f s -> %s (%s)"
          % (name, t1 - t0, t2 - t1, t3 - t2, blueprint_path(preset), "OK" if ok else "MISSING"))
    return blueprint_path(preset) if ok else None


# ----------------------------------------------------------------------------------------------------------------
# Placement. MetaHuman meshes face UE +Y at zero rotation; model heading is measured from model +x towards +y.
# ----------------------------------------------------------------------------------------------------------------
_actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def find(label):
    for a in _actors.get_all_level_actors():
        if a.get_actor_label() == label:
            return a
    return None


def ue_yaw_for_heading(heading_deg):
    """UE actor yaw that makes the character face the model-frame heading (degrees, 0 = +x, 90 = +y).
    Model +y is UE -Y, so a model heading h is UE yaw -h for the facing direction; the mesh faces +Y at yaw 0."""
    return -heading_deg - 90.0


def spawn(preset, label, x_m, y_m, heading_deg=0.0, stencil=0):
    old = find(label)
    if old:
        _actors.destroy_actor(old)
    cls = eal.load_blueprint_class(blueprint_path(preset))
    a = _actors.spawn_actor_from_class(cls, unreal.Vector(100.0 * x_m, -100.0 * y_m, 0.0),
                                       unreal.Rotator(0.0, 0.0, ue_yaw_for_heading(heading_deg)))
    a.set_actor_label(label)
    a.set_folder_path("People")
    for c in a.get_components_by_class(unreal.PrimitiveComponent):
        if stencil:
            c.set_render_custom_depth(True)
            c.set_custom_depth_stencil_value(stencil)
    full_detail(a)
    return a


def full_detail(actor, lod=0):
    """Hold a person at one level of detail (0: the finest; -1: back to automatic). Left automatic, a MetaHuman takes
    its level from how large it is in the editor's viewport, not in the camera that takes the picture: a person far
    from wherever the viewport happens to look is drawn with a coarse head and hair cards, even in a zoom frame that
    their face fills. Takes effect at the editor's next tick."""
    n = 0
    for c in actor.get_components_by_class(unreal.ActorComponent):
        if c.get_class().get_name() == "LODSyncComponent":
            c.set_editor_property("forced_lod", lod)
            n += 1
    return n


def head_position_m(actor):
    """Model-frame position of the head joint (metres)."""
    for c in actor.get_components_by_class(unreal.SkeletalMeshComponent):
        if c.get_name() == "Face":
            p = c.get_socket_location("FACIAL_C_FacialRoot")
            return (p.x / 100.0, -p.y / 100.0, p.z / 100.0)
    o, e = actor.get_actor_bounds(False)
    return (o.x / 100.0, -o.y / 100.0, (o.z + e.z) / 100.0 - 0.12)


def focus(label, distance_m=1.2):
    """Point the editor viewport at a person's face and ask for their textures. A freshly spawned MetaHuman has
    neither its skin textures (virtual textures, fetched on demand by a view that sees them) nor its hair ready,
    and a scene capture alone does not fetch them: captured at once, the skin is black and the head bald.
    Call this, let the editor run for a few seconds, then capture."""
    import ue_shots
    import frames_contract as fc
    actor = find(label)
    h = head_position_m(actor)
    rot, _, _ = ue_shots.look_rotation((h[0], h[1] - distance_m, h[2]), h)
    unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).set_level_viewport_camera_info(
        unreal.Vector(*fc.model_to_ue_pos(h[0], h[1] - distance_m, h[2])), rot)
    unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_set_viewport_realtime(True)
    for c in actor.get_components_by_class(unreal.SkeletalMeshComponent):
        c.prestream_textures(30.0, True)
    return h


# ----------------------------------------------------------------------------------------------------------------
# Crowds: everybody spawned once, then moved for each frame.
# ----------------------------------------------------------------------------------------------------------------
STENCIL0 = 100                       # person i of a set has custom stencil 100 + i
PARK = (2100.0, 0.0)                 # where people wait out of sight: the far north end of the island


def label(name):
    return "Ped_" + safe(name)


def people():
    """Every person actor in the level, by label."""
    return {a.get_actor_label(): a for a in _actors.get_all_level_actors() if a.get_actor_label().startswith("Ped_")}


def spawn_set(names, clear=True):
    """Spawn these presets (in this order: person i gets stencil 100 + i), parked out of sight. Returns the labels.
    Presets that are not built are left out."""
    if clear:
        for a in people().values():
            _actors.destroy_actor(a)
    out = []
    for n in names:
        if not is_built(n):
            continue
        spawn(n, label(n), PARK[0] + 2.0 * len(out), PARK[1], heading_deg=0.0, stencil=STENCIL0 + len(out))
        out.append(label(n))
    return out


def place(lab, x_m, y_m, heading_deg, t=None, speed=None):
    """Move a person to a model-frame point, facing heading_deg (0 = +x, 90 = +y). t: time along their walk, and
    speed: how fast they walk [m/s], for the pose of the walk cycle when the walking animation exists (see pose)."""
    a = lab if not isinstance(lab, str) else find(lab)
    a.set_actor_location_and_rotation(unreal.Vector(100.0 * x_m, -100.0 * y_m, 0.0),
                                      unreal.Rotator(0.0, 0.0, ue_yaw_for_heading(heading_deg)), False, True)
    if t is not None:
        pose(a, t, speed)
    return a


def park(labels=None):
    for i, (lab, a) in enumerate(sorted(people().items())):
        if labels is None or lab in labels:
            place(a, PARK[0] + 2.0 * i, PARK[1], 0.0)


WALK_ANIM = "/Game/Roosevelt/Handmade/A_Walk"       # task J1: one walk cycle for the MetaHuman body (Epic's
#                                                     AS_MH_Neutral_Walk_Loop_F: 4 s, four strides, in place)
WALK_STRIDE = 2.21          # ground speed the cycle is made for, per metre of hip height [1/s]. The cycle's stride
#                             grows with the legs it is played on: 1.80 m/s on Grace (hips at 0.83 m), 2.06 m/s on
#                             Ada (0.94 m), 2.26 m/s on Bruce (1.00 m). Measured as the speed that keeps planted
#                             feet still (tests/verify_walk.py)


def has_walk():
    return eal.does_asset_exist(WALK_ANIM)


def pose(actor, t, speed=None):
    """Put the body in the pose of the walk cycle at time t (seconds along the walk), played at the rate that makes
    the feet keep pace with `speed` [m/s] on this person's legs (speed None: the cycle at its own rate). Does
    nothing, and returns False, until the walking animation exists (task J1).

    Like a move, the pose shows at the editor's next tick, not in this call: pose in one editor call and take the
    picture in the next. The face is a mesh of its own that copies the body's pose in its animation blueprint, which
    the editor only runs when told to; without that the head stays where the default pose has it."""
    if not has_walk():
        return False
    anim = unreal.load_asset(WALK_ANIM)
    length = anim.get_play_length()
    for c in actor.get_components_by_class(unreal.SkeletalMeshComponent):
        if c.get_name() == "Face":
            c.set_update_animation_in_editor(True)
        if c.get_name() == "Body":
            c.set_update_animation_in_editor(True)
            if c.get_animation_mode() != unreal.AnimationMode.ANIMATION_SINGLE_NODE:
                c.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE)
                c.set_animation(anim)
            rate = 1.0
            if speed is not None:
                hip_m = c.get_ref_pose_position(c.get_bone_index("pelvis")).z / 100.0
                rate = speed / (WALK_STRIDE * hip_m)
            c.set_position((t * rate) % length, False)
    return True
