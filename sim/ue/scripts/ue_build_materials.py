"""Materials for L_Roosevelt: a flat-colour master (M_Surface) with an instance per surface class, the procedural
ground (M_Ground) and tree foliage (M_Foliage) masters with their instances, the stencil
post-process material for class / pedestrian ID masks, the overcast sky dome and water. Idempotent.
Run in the editor via ue_exec.py."""
import json
import os

import unreal

MAT = "/Game/Roosevelt/Materials"
mel = unreal.MaterialEditingLibrary
eal = unreal.EditorAssetLibrary
tools = unreal.AssetToolsHelpers.get_asset_tools()
SIM = os.path.normpath(os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir()), "..", ".."))
SCENE = json.load(open(os.path.join(SIM, "geo", "out", "scene.json")))

# name -> (sRGB colour, roughness, specular, metallic)
SURFACES = {
    "seawall": ((0.42, 0.41, 0.39), 0.90, 0.3, 0.0),
    "roof": ((0.45, 0.45, 0.44), 0.85, 0.3, 0.0),
    "roof_light": ((0.62, 0.62, 0.60), 0.80, 0.3, 0.0),
    "roof_dark": ((0.27, 0.27, 0.28), 0.85, 0.3, 0.0),
    "bridge": ((0.50, 0.42, 0.36), 0.60, 0.4, 0.3),
    "furniture": ((0.36, 0.26, 0.18), 0.80, 0.3, 0.0),
    "seatwall": ((0.74, 0.73, 0.70), 0.85, 0.3, 0.0),
    "trees_trunks": ((0.25, 0.21, 0.17), 0.95, 0.2, 0.0),
    "lamp_grey": ((0.33, 0.34, 0.35), 0.5, 0.4, 0.4),
    "marking_white": ((0.86, 0.86, 0.84), 0.80, 0.3, 0.0),
    "marking_yellow": ((0.82, 0.66, 0.16), 0.80, 0.3, 0.0),
    "car_white": ((0.86, 0.86, 0.86), 0.30, 0.5, 0.2),
    "car_black": ((0.05, 0.05, 0.06), 0.28, 0.5, 0.3),
    "car_silver": ((0.55, 0.56, 0.58), 0.30, 0.5, 0.6),
    "car_red": ((0.50, 0.08, 0.07), 0.30, 0.5, 0.3),
    "car_blue": ((0.10, 0.18, 0.36), 0.30, 0.5, 0.3),
    "car_glass": ((0.06, 0.07, 0.09), 0.08, 0.9, 0.4),
    # Queensboro Bridge
    "bridge_steel": ((0.74, 0.65, 0.52), 0.55, 0.4, 0.0),
    "bridge_stone": ((0.56, 0.52, 0.46), 0.92, 0.3, 0.0),
    "bridge_road": ((0.21, 0.21, 0.22), 0.85, 0.3, 0.0),
    # campus (flat surfaces; windowed walls are M_Facade instances)
    "glass_lobby": ((0.30, 0.36, 0.38), 0.08, 0.9, 0.5),
    "glass_dark": ((0.20, 0.24, 0.27), 0.10, 0.9, 0.3),
    "bronze": ((0.30, 0.25, 0.19), 0.42, 0.5, 0.35),
    "soffit_bronze": ((0.60, 0.46, 0.30), 0.38, 0.5, 0.40),
    "champagne": ((0.72, 0.70, 0.58), 0.42, 0.5, 0.30),
    "dark_metal": ((0.16, 0.16, 0.17), 0.60, 0.4, 0.30),
    "white_panel": ((0.88, 0.88, 0.87), 0.60, 0.4, 0.0),
    "aluminium": ((0.72, 0.73, 0.74), 0.36, 0.5, 0.50),
    "copper": ((0.62, 0.37, 0.21), 0.50, 0.4, 0.30),
}
# Ground: instances of M_Ground. a, b: the two sRGB tones mixed by patch noise. patch: size of the patches (m) and
# how strongly they show. grain: size (m) and strength of the fine speckle. grid: paver size (m, along x and y of the
# island frame), joint width (m), joint darkening (1 = none), tone variation between pavers, running bond (0/1).
G0 = dict(patch=(8.0, 0.8), grain=(0.05, 0.10), grid=(1.0, 1.0, 0.0, 1.0, 0.0, 0.0), rough=0.92)
GROUND = {
    "ground_pavers": dict(a=(0.55, 0.54, 0.51), b=(0.48, 0.47, 0.45), patch=(9.0, 0.5), grid=(0.60, 0.30, 0.012, 0.72, 0.10, 1.0), rough=0.85),
    "ground_walk": dict(a=(0.50, 0.49, 0.47), b=(0.44, 0.43, 0.42), patch=(7.0, 0.6), grid=(1.5, 1.5, 0.025, 0.70, 0.07, 0.0), rough=0.9),
    "ground_granite": dict(a=(0.70, 0.69, 0.66), b=(0.64, 0.63, 0.61), patch=(10.0, 0.5), grid=(1.8, 0.9, 0.015, 0.78, 0.05, 1.0), rough=0.8),
    "ground_path": dict(a=(0.30, 0.30, 0.30), b=(0.24, 0.24, 0.25), patch=(5.0, 0.8), grain=(0.04, 0.16)),
    "ground_road": dict(a=(0.21, 0.21, 0.22), b=(0.16, 0.16, 0.17), patch=(6.0, 0.9), grain=(0.04, 0.18), rough=0.88),
    "ground_base": dict(a=(0.40, 0.39, 0.38), b=(0.32, 0.32, 0.31), patch=(9.0, 0.9), grain=(0.05, 0.14)),
    "ground_mainland": dict(a=(0.34, 0.34, 0.34), b=(0.28, 0.28, 0.28), patch=(40.0, 0.8), grain=(0.5, 0.0)),
    "ground_grass": dict(a=(0.19, 0.30, 0.11), b=(0.26, 0.36, 0.14), patch=(3.5, 1.0), grain=(0.06, 0.22), rough=0.96),
    "ground_meadow": dict(a=(0.21, 0.28, 0.12), b=(0.31, 0.33, 0.16), patch=(4.5, 1.2), grain=(0.07, 0.28), rough=0.97),
    "ground_planting": dict(a=(0.11, 0.19, 0.07), b=(0.19, 0.23, 0.10), patch=(1.1, 1.5), grain=(0.10, 0.35), rough=0.97),
    "ground_pitch": dict(a=(0.15, 0.28, 0.13), b=(0.18, 0.31, 0.15), patch=(9.0, 0.5), grain=(0.05, 0.10), rough=0.95),
    "ground_court": dict(a=(0.17, 0.28, 0.42), b=(0.15, 0.26, 0.39), patch=(10.0, 0.4), grain=(0.05, 0.05), rough=0.85),
    "ground_dirt": dict(a=(0.47, 0.40, 0.29), b=(0.38, 0.34, 0.25), patch=(1.5, 1.2), grain=(0.05, 0.20), rough=0.96),
    "ground_gravel": dict(a=(0.52, 0.49, 0.42), b=(0.43, 0.41, 0.36), patch=(2.0, 0.8), grain=(0.04, 0.30), rough=0.96),
    "ground_rock": dict(a=(0.46, 0.45, 0.42), b=(0.28, 0.28, 0.27), patch=(0.9, 1.6), grain=(0.25, 0.30), rough=0.95),
}
# Foliage: M_Foliage. dark, light: sRGB range a tree's tint is drawn from.
FOLIAGE = {"trees_crowns": dict(dark=(0.24, 0.35, 0.11), light=(0.44, 0.54, 0.19))}
TEX = "/Game/Roosevelt/Textures"
# Building walls (facade_*, campus_*) are instances of M_Facade: see ue_build_facades.py.


def lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def enum(cls, *names):
    for n in names:
        if hasattr(cls, n):
            return getattr(cls, n)
    raise AttributeError("%s has none of %s" % (cls.__name__, names))


def fresh_material(name):
    """Existing assets are emptied and reused so actors referencing them keep their links."""
    path = "%s/%s" % (MAT, name)
    if eal.does_asset_exist(path):
        m = unreal.load_asset(path)
        mel.delete_all_material_expressions(m)
        return m
    return tools.create_asset(name, MAT, unreal.Material, unreal.MaterialFactoryNew())


def scalar(m, name, value, x, y):
    e = mel.create_material_expression(m, unreal.MaterialExpressionScalarParameter, x, y)
    e.set_editor_property("parameter_name", name)
    e.set_editor_property("default_value", value)
    return e


def build_surface():
    m = fresh_material("M_Surface")
    col = mel.create_material_expression(m, unreal.MaterialExpressionVectorParameter, -400, -150)
    col.set_editor_property("parameter_name", "Colour")
    col.set_editor_property("default_value", unreal.LinearColor(0.2, 0.2, 0.2, 1.0))
    mel.connect_material_property(col, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(scalar(m, "Roughness", 0.9, -400, 50), "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.connect_material_property(scalar(m, "Specular", 0.3, -400, 150), "", unreal.MaterialProperty.MP_SPECULAR)
    mel.connect_material_property(scalar(m, "Metallic", 0.0, -400, 250), "", unreal.MaterialProperty.MP_METALLIC)
    mel.recompile_material(m)
    made = []
    for name, (rgb, rough, spec, metal) in SURFACES.items():
        mi_name = "MI_" + name
        path = "%s/%s" % (MAT, mi_name)
        mi = unreal.load_asset(path) if eal.does_asset_exist(path) else tools.create_asset(
            mi_name, MAT, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(mi, m)
        mel.set_material_instance_vector_parameter_value(mi, "Colour", unreal.LinearColor(lin(rgb[0]), lin(rgb[1]), lin(rgb[2]), 1.0))
        mel.set_material_instance_scalar_parameter_value(mi, "Roughness", rough)
        mel.set_material_instance_scalar_parameter_value(mi, "Specular", spec)
        mel.set_material_instance_scalar_parameter_value(mi, "Metallic", metal)
        mel.update_material_instance(mi)
        made.append(mi_name)
    return len(made)


NOISE = """
struct NZ {
    float h2(float2 p) { return frac(sin(dot(p, float2(127.1, 311.7))) * 43758.5453); }
    float v2(float2 p) {
        float2 i = floor(p); float2 f = frac(p); f = f * f * (3.0 - 2.0 * f);
        return lerp(lerp(h2(i), h2(i + float2(1, 0)), f.x), lerp(h2(i + float2(0, 1)), h2(i + float2(1, 1)), f.x), f.y);
    }
    float h3(float3 p) { return frac(sin(dot(p, float3(127.1, 311.7, 74.7))) * 43758.5453); }
    float v3(float3 p) {
        float3 i = floor(p); float3 f = frac(p); f = f * f * (3.0 - 2.0 * f);
        return lerp(lerp(lerp(h3(i), h3(i + float3(1, 0, 0)), f.x), lerp(h3(i + float3(0, 1, 0)), h3(i + float3(1, 1, 0)), f.x), f.y),
                    lerp(lerp(h3(i + float3(0, 0, 1)), h3(i + float3(1, 0, 1)), f.x), lerp(h3(i + float3(0, 1, 1)), h3(i + float3(1, 1, 1)), f.x), f.y), f.z);
    }
};
NZ nz;
"""
GROUND_CODE = NOISE + """
float2 p = P.xy * 0.01;                                   // metres
float px = max(length(fwidth(p)), 1e-4);                   // metres per pixel
float big = nz.v2(p / Patch) * 0.6 + nz.v2(p / (Patch * 0.23) + 17.3) * 0.4;
float t = saturate(0.5 + (big - 0.5) * 1.6 * PatchAmt);
float3 col = lerp(A, B, t);
float gfade = saturate(2.0 * px / Grain - 0.5);
col *= 1.0 + (nz.h2(floor(p / Grain)) - 0.5) * 2.0 * GrainAmt * (1.0 - gfade);
float2 g = p / float2(GridX, GridY);
g.x += Bond * 0.5 * floor(g.y);
float2 cell = floor(g); float2 f = frac(g);
float2 w = float2(px / GridX, px / GridY);
float2 d = min(f, 1.0 - f) * float2(GridX, GridY);        // metres to the nearest joint
float jm = 1.0 - saturate((min(d.x, d.y) - 0.5 * Joint) / px + 0.5);
float cfade = saturate(2.0 * max(w.x, w.y) - 0.5);
col *= 1.0 + (nz.h2(cell) - 0.5) * 2.0 * CellVar * (1.0 - cfade);
float jmean = saturate(Joint * (1.0 / GridX + 1.0 / GridY));
col *= lerp(1.0, JointDark, lerp(jm, jmean, cfade));
return col;
"""
FOLIAGE_CODE = """
float2 idx = floor(UV);                                    // tint level and height in the crown, see meshkit.add_tree
float3 col = lerp(Dark, Light, idx.x / 7.0) * (0.45 + 1.1 * Tex.g);
col *= 0.58 + 0.42 * saturate(idx.y / 7.0 * 1.35);         // darker underneath and inside
return float4(col, Tex.a);
"""
WATER_CODE = NOISE + """
float2 p = P.xy * 0.01;
float px = max(length(fwidth(p)), 1e-4);
float e = 0.3;
float2 g = 0;
for (int k = 0; k < 2; k++) {
    float s = k == 0 ? 4.0 : 1.1;                          // wave lengths (m)
    float a = k == 0 ? 0.55 : 0.30;
    float2 q = p / s + 31.7 * k;
    float h0 = nz.v2(q);
    g += a * (1.0 - saturate(px / s - 0.3)) * float2(nz.v2(q + float2(e, 0)) - h0, nz.v2(q + float2(0, e)) - h0) / e;
}
return normalize(float3(-g * 0.22, 1.0));
"""


def custom(m, code, out_type, inputs, x, y):
    """inputs: [(name, expression, output pin)]."""
    c = mel.create_material_expression(m, unreal.MaterialExpressionCustom, x, y)
    c.set_editor_property("code", code)
    c.set_editor_property("output_type", out_type)
    ins = []
    for name, _, _ in inputs:
        ci = unreal.CustomInput()
        ci.set_editor_property("input_name", name)
        ins.append(ci)
    c.set_editor_property("inputs", ins)
    for name, e, pin in inputs:
        if not mel.connect_material_expressions(e, pin, c, name):
            raise RuntimeError("custom input %s not connected" % name)
    return c


def vector(m, name, x, y):
    e = mel.create_material_expression(m, unreal.MaterialExpressionVectorParameter, x, y)
    e.set_editor_property("parameter_name", name)
    e.set_editor_property("default_value", unreal.LinearColor(0.2, 0.2, 0.2, 1.0))
    return e


def instance(name, parent):
    path = "%s/MI_%s" % (MAT, name)
    mi = unreal.load_asset(path) if eal.does_asset_exist(path) else tools.create_asset(
        "MI_" + name, MAT, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, parent)
    return mi


def colour(mi, name, rgb):
    mel.set_material_instance_vector_parameter_value(mi, name, unreal.LinearColor(lin(rgb[0]), lin(rgb[1]), lin(rgb[2]), 1.0))


def build_ground():
    """Procedural ground in world space: two tones mixed by patch noise, fine speckle, and an optional paver grid.
    Everything is filtered by the pixel footprint, so it settles to its mean colour with distance."""
    m = fresh_material("M_Ground")
    wp = mel.create_material_expression(m, unreal.MaterialExpressionWorldPosition, -900, -100)
    names = ["Patch", "PatchAmt", "Grain", "GrainAmt", "GridX", "GridY", "Joint", "JointDark", "CellVar", "Bond"]
    ins = [("P", wp, ""), ("A", vector(m, "A", -900, 100), ""), ("B", vector(m, "B", -900, 300), "")]
    ins += [(n, scalar(m, n, 1.0, -900, 500 + 90 * k), "") for k, n in enumerate(names)]
    c = custom(m, GROUND_CODE, unreal.CustomMaterialOutputType.CMOT_FLOAT3, ins, -450, 0)
    mel.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(scalar(m, "Roughness", 0.92, -450, 400), "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.connect_material_property(scalar(m, "Specular", 0.25, -450, 500), "", unreal.MaterialProperty.MP_SPECULAR)
    mel.recompile_material(m)
    for name, spec in GROUND.items():
        p = dict(G0, **spec)
        mi = instance(name, m)
        colour(mi, "A", p["a"])
        colour(mi, "B", p["b"])
        vals = dict(Patch=p["patch"][0], PatchAmt=p["patch"][1], Grain=p["grain"][0], GrainAmt=p["grain"][1], GridX=p["grid"][0],
                    GridY=p["grid"][1], Joint=p["grid"][2], JointDark=p["grid"][3], CellVar=p["grid"][4], Bond=p["grid"][5],
                    Roughness=p["rough"])
        for k, v in vals.items():
            mel.set_material_instance_scalar_parameter_value(mi, k, float(v))
        mel.update_material_instance(mi)
    return len(GROUND)


def import_texture(name, path):
    task = unreal.AssetImportTask()
    task.set_editor_property("filename", path)
    task.set_editor_property("destination_path", TEX)
    task.set_editor_property("destination_name", name)
    task.set_editor_property("automated", True)
    task.set_editor_property("save", True)
    task.set_editor_property("replace_existing", True)
    tools.import_asset_tasks([task])
    tex = unreal.load_asset(TEX + "/" + name)
    if tex is None:
        raise RuntimeError("texture %s was not imported" % path)
    return tex


def build_foliage():
    """Tree crowns: leaf cards cut out by the leaf atlas (masked, two-sided foliage shading so backlit leaves glow),
    tinted per tree and darkened towards the underside from the integer part of the mesh uv."""
    tex = import_texture("T_leaves", os.path.join(SIM, "geo", "out", "tex", "leaves.png"))
    m = fresh_material("M_Foliage")
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
    m.set_editor_property("two_sided", True)
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE)
    uv = mel.create_material_expression(m, unreal.MaterialExpressionTextureCoordinate, -1200, 100)
    ts = mel.create_material_expression(m, unreal.MaterialExpressionTextureSample, -900, -100)
    ts.set_editor_property("texture", tex)
    mel.connect_material_expressions(uv, "", ts, "UVs")
    c = custom(m, FOLIAGE_CODE, unreal.CustomMaterialOutputType.CMOT_FLOAT4,
               [("Tex", ts, "RGBA"), ("UV", uv, ""), ("Dark", vector(m, "Dark", -900, 300), ""), ("Light", vector(m, "Light", -900, 500), "")], -450, 0)
    rgb = mel.create_material_expression(m, unreal.MaterialExpressionComponentMask, -200, -50)
    a = mel.create_material_expression(m, unreal.MaterialExpressionComponentMask, -200, 150)
    for e, chans in ((rgb, "rgb"), (a, "a")):
        for ch in "rgba":
            e.set_editor_property(ch, ch in chans)
        mel.connect_material_expressions(c, "", e, "")
    sub = mel.create_material_expression(m, unreal.MaterialExpressionMultiply, 0, 250)
    mel.connect_material_expressions(rgb, "", sub, "A")
    half = mel.create_material_expression(m, unreal.MaterialExpressionConstant, -200, 320)
    half.set_editor_property("r", 0.9)
    mel.connect_material_expressions(half, "", sub, "B")
    mel.connect_material_property(rgb, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(sub, "", unreal.MaterialProperty.MP_SUBSURFACE_COLOR)
    mel.connect_material_property(a, "", unreal.MaterialProperty.MP_OPACITY_MASK)
    mel.connect_material_property(scalar(m, "Roughness", 0.85, -450, 400), "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.connect_material_property(scalar(m, "Specular", 0.12, -450, 500), "", unreal.MaterialProperty.MP_SPECULAR)
    mel.recompile_material(m)
    for name, spec in FOLIAGE.items():
        mi = instance(name, m)
        colour(mi, "Dark", spec["dark"])
        colour(mi, "Light", spec["light"])
        mel.update_material_instance(mi)
    return len(FOLIAGE)


def build_water():
    """River: grey-green body colour, glossy, with two scales of ripples in the normal so it does not mirror the sky
    like glass. The ripples fade out when they shrink below a pixel."""
    m = fresh_material("M_Water")
    wp = mel.create_material_expression(m, unreal.MaterialExpressionWorldPosition, -900, 0)
    n = custom(m, WATER_CODE, unreal.CustomMaterialOutputType.CMOT_FLOAT3, [("P", wp, "")], -450, 200)
    col = vector(m, "Colour", -450, -200)
    mel.connect_material_property(col, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(n, "", unreal.MaterialProperty.MP_NORMAL)
    # Specular this low also caps the mirror reflection at grazing angles (the engine ties the two), which keeps
    # the far river from turning into a white mirror of the horizon sky.
    mel.connect_material_property(scalar(m, "Roughness", 0.35, -450, 400), "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.connect_material_property(scalar(m, "Specular", 0.012, -450, 500), "", unreal.MaterialProperty.MP_SPECULAR)
    mel.recompile_material(m)
    mi = instance("water", m)
    colour(mi, "Colour", (0.26, 0.32, 0.35))
    # set on the instance too: it may carry values from an earlier parent with the same parameter names
    mel.set_material_instance_scalar_parameter_value(mi, "Roughness", 0.35)
    mel.set_material_instance_scalar_parameter_value(mi, "Specular", 0.03)
    mel.update_material_instance(mi)
    return "rippled"


def build_stencil_pp():
    m = fresh_material("PPM_StencilID")
    m.set_editor_property("material_domain", unreal.MaterialDomain.MD_POST_PROCESS)
    m.set_editor_property("blendable_location", enum(unreal.BlendableLocation, "BL_REPLACING_TONEMAPPER", "BL_REPLACINGTONEMAPPER"))
    st = mel.create_material_expression(m, unreal.MaterialExpressionSceneTexture, -500, 0)
    st.set_editor_property("scene_texture_id", enum(unreal.SceneTextureId, "PPI_CUSTOM_STENCIL"))
    mask = mel.create_material_expression(m, unreal.MaterialExpressionComponentMask, -250, 0)
    for ch, on in (("r", True), ("g", False), ("b", False), ("a", False)):
        mask.set_editor_property(ch, on)
    mel.connect_material_expressions(st, "Color", mask, "")
    mel.connect_material_property(mask, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mel.recompile_material(m)
    return str(m.get_editor_property("blendable_location"))


def build_sky_dome():
    m = fresh_material("M_SkyDome")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("two_sided", True)
    mel.connect_material_property(scalar(m, "Grey", 600.0, -400, 0), "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mel.recompile_material(m)
    return "unlit grey 600"


res = {"surface_instances": build_surface(), "ground_instances": build_ground(), "foliage_instances": build_foliage(),
       "water": build_water(),
       "PPM_StencilID": build_stencil_pp(), "M_SkyDome": build_sky_dome()}
eal.save_directory(MAT)
eal.save_directory(TEX)
print(res)
print("ACCEPT" if res["surface_instances"] == len(SURFACES) else "FAIL")
