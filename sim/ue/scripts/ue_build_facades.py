"""Window-grid facade material (M_Facade) with one instance per facade class and campus wall, and its flat-field
variant (M_Panels) for photovoltaic canopies. Idempotent.
Run in the editor via ue_exec.py, after ue_build_materials.py.

The pattern needs no textures: bays run along the wall (mesh UV u = distance along the footprint ring, metres) and
floors come from world height. Each bay/floor cell holds one window; a per-cell hash turns some into drawn blinds.
Edges are filtered with screen-space derivatives and the pattern fades to its mean when cells shrink below a pixel,
so far skyline buildings do not shimmer in captures that run without anti-aliasing."""
import json
import os

import unreal

MAT = "/Game/Roosevelt/Materials"
mel = unreal.MaterialEditingLibrary
eal = unreal.EditorAssetLibrary
tools = unreal.AssetToolsHelpers.get_asset_tools()
SIM = os.path.normpath(os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir()), "..", ".."))
SCENE = json.load(open(os.path.join(SIM, "geo", "out", "scene.json")))

# Instance parameters. wall: sRGB of the wall or mullion. bay, floor: cell size in metres. win_w, win_h: window size
# as a fraction of the cell. z0: height of the lowest floor line. blind: fraction of panes drawn as blinds or opaque
# panels. solid: fraction of cells with no window at all, chosen per `group` floors. glass: pane sRGB.
F = SCENE["facades"]
DEFAULT = dict(bay=2.4, floor=3.4, win_w=0.5, win_h=0.5, rough=0.8, metal=0.0, z0=0.0, blind=0.10, solid=0.0, group=1.0,
               glass=(0.15, 0.18, 0.21), glass_metal=0.0, glass_rough=0.06, blind_rgb=(0.50, 0.49, 0.46))
FACADES = {
    "facade_brick": dict(wall=F["brick"], bay=2.2, floor=2.9, win_w=0.44, win_h=0.52, rough=0.85),
    "facade_tan": dict(wall=F["tan"], bay=3.0, floor=3.4, win_w=0.50, win_h=0.50),
    "facade_concrete": dict(wall=F["concrete"], bay=2.6, floor=3.5, win_w=0.60, win_h=0.45),
    "facade_glass": dict(wall=(0.24, 0.27, 0.30), bay=1.5, floor=3.6, win_w=0.90, win_h=0.82, rough=0.35, metal=0.5,
                         glass=(0.30, 0.38, 0.43), glass_metal=0.5, blind_rgb=(0.40, 0.45, 0.48), blind=0.08),
    "facade_dark": dict(wall=F["dark"], bay=1.8, floor=3.2, win_w=0.62, win_h=0.58, rough=0.60, metal=0.2,
                        glass=(0.16, 0.20, 0.24), blind_rgb=(0.34, 0.34, 0.35), blind=0.08),
    "facade_white": dict(wall=F["white"], bay=2.4, floor=3.1, win_w=0.45, win_h=0.52, rough=0.75, glass=(0.24, 0.28, 0.32)),
    "facade_brown": dict(wall=F["brown"], bay=2.4, floor=2.9, win_w=0.46, win_h=0.50, rough=0.88),
    "facade_cream": dict(wall=F["cream"], bay=2.6, floor=3.1, win_w=0.48, win_h=0.52, rough=0.8),
    "facade_stone": dict(wall=F["stone"], bay=3.2, floor=4.0, win_w=0.28, win_h=0.50, rough=0.92, blind=0.0,
                         glass=(0.07, 0.08, 0.09)),
    # parking decks: an open dark band on every level
    "facade_garage": dict(wall=F["garage"], bay=8.0, floor=3.1, win_w=0.94, win_h=0.42, rough=0.9, blind=0.0,
                          glass=(0.06, 0.06, 0.07), glass_rough=0.9),
    # Bloomberg: bronze panel with continuous ribbon windows on the three upper floors
    "campus_bloomberg": dict(wall=(0.31, 0.26, 0.20), bay=3.0, floor=4.67, win_w=0.985, win_h=0.40, rough=0.42, metal=0.35,
                             z0=5.0, blind=0.0, glass=(0.22, 0.27, 0.30), glass_metal=0.4),
    # Tata: glass curtain wall with close vertical mullions
    "campus_tata": dict(wall=(0.55, 0.57, 0.58), bay=1.5, floor=4.3, win_w=0.90, win_h=0.90, rough=0.4, metal=0.5, z0=5.2,
                        blind=0.05, glass=(0.40, 0.50, 0.55), glass_metal=0.55, glass_rough=0.08, blind_rgb=(0.50, 0.57, 0.60)),
    # The House: pale metal panel, a ribbon per floor in which glass alternates with grey panels
    "campus_house": dict(wall=(0.68, 0.70, 0.72), bay=1.5, floor=2.99, win_w=1.0, win_h=0.46, rough=0.5, metal=0.1, z0=4.6,
                         blind=0.12, glass=(0.20, 0.25, 0.29), glass_metal=0.3, blind_rgb=(0.42, 0.45, 0.48)),
    # Graduate hotel: white panel with vertical window strips that come and go in two-floor groups
    "campus_hotel": dict(wall=(0.86, 0.86, 0.85), bay=1.45, floor=3.09, win_w=0.42, win_h=0.90, rough=0.6, z0=8.6,
                         blind=0.10, solid=0.14, group=2.0, glass=(0.18, 0.23, 0.27), glass_metal=0.3),
    "campus_hotel_glass": dict(wall=(0.50, 0.52, 0.54), bay=1.45, floor=3.09, win_w=0.92, win_h=0.86, rough=0.4, metal=0.4,
                               z0=8.6, blind=0.06, glass=(0.26, 0.34, 0.39), glass_metal=0.7),
    # glazed ground floors: tall panes between dark mullions, one transom
    "campus_storefront": dict(wall=(0.14, 0.14, 0.15), bay=1.5, floor=3.0, win_w=0.94, win_h=0.95, rough=0.5, metal=0.4,
                              blind=0.0, glass=(0.24, 0.30, 0.33), glass_metal=0.45, glass_rough=0.08),
    "campus_utility_plant": dict(wall=(0.52, 0.52, 0.52), bay=4.0, floor=6.0, win_w=0.30, win_h=0.20, rough=0.7, metal=0.2),
}
# Flat panel fields in mesh uv (metres): the photovoltaic canopies.
PANELS = {
    "pv": dict(wall=(0.58, 0.59, 0.60), bay=1.05, floor=2.1, win_w=0.95, win_h=0.96, rough=0.5, metal=0.3, blind=0.0,
               solid=0.03, group=1.0, glass=(0.05, 0.07, 0.14), glass_metal=0.5, glass_rough=0.22),
}
CODE = """
float2 q = float2(U / Bay, (Z - Z0) / Floor);
float2 cell = floor(q);
float2 f = frac(q);
float2 w = max(fwidth(q), 1e-5);
float mx = saturate((0.5 * WinW - abs(f.x - 0.5)) / w.x + 0.5);
float my = saturate((0.5 * WinH - abs(f.y - 0.56)) / w.y + 0.5);
float m = mx * my;
float h = frac(sin(dot(cell, float2(12.9898, 78.233))) * 43758.5453);
float hs = frac(sin(dot(float2(cell.x, floor(cell.y / Group)), float2(39.3468, 11.135))) * 24634.6345);
m *= 1.0 - step(hs, SolidFrac - 1e-4);
float blind = step(1.0 - BlindFrac, h);
float fade = saturate(2.0 * max(w.x, w.y) - 0.5);
m = lerp(m, WinW * WinH * (1.0 - SolidFrac), fade);
blind = lerp(blind, BlindFrac, fade);
m *= 1.0 - step(0.5, abs(NZ));      // no windows on roofs and soffits
return float4(m, blind, h, 0.0);
"""


def lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def scalar(m, name, value, x, y):
    e = mel.create_material_expression(m, unreal.MaterialExpressionScalarParameter, x, y)
    e.set_editor_property("parameter_name", name)
    e.set_editor_property("default_value", value)
    return e


def vec(m, name, rgb, x, y):
    e = mel.create_material_expression(m, unreal.MaterialExpressionVectorParameter, x, y)
    e.set_editor_property("parameter_name", name)
    e.set_editor_property("default_value", unreal.LinearColor(rgb[0], rgb[1], rgb[2], 1.0))
    return e


def const(m, v, x, y):
    e = mel.create_material_expression(m, unreal.MaterialExpressionConstant, x, y)
    e.set_editor_property("r", v)
    return e


def lerp(m, a, b, alpha, x, y, a_out="", b_out="", alpha_out=""):
    e = mel.create_material_expression(m, unreal.MaterialExpressionLinearInterpolate, x, y)
    ok = [mel.connect_material_expressions(a, a_out, e, "A"), mel.connect_material_expressions(b, b_out, e, "B"),
          mel.connect_material_expressions(alpha, alpha_out, e, "Alpha")]
    if not all(ok):
        raise RuntimeError("lerp wiring failed %s" % ok)
    return e


def mask(m, src, ch, x, y):
    e = mel.create_material_expression(m, unreal.MaterialExpressionComponentMask, x, y)
    for c in "rgba":
        e.set_editor_property(c, c == ch)
    if not mel.connect_material_expressions(src, "", e, ""):
        raise RuntimeError("mask wiring failed")
    return e


def build_master(name, v_from_uv):
    """v_from_uv False: floors from world height, bays from mesh u (walls). True: both from mesh uv (flat fields)."""
    path = MAT + "/" + name
    if eal.does_asset_exist(path):
        m = unreal.load_asset(path)
        mel.delete_all_material_expressions(m)
    else:
        m = tools.create_asset(name, MAT, unreal.Material, unreal.MaterialFactoryNew())
    uv = mel.create_material_expression(m, unreal.MaterialExpressionTextureCoordinate, -1500, -200)
    u = mask(m, uv, "r", -1300, -200)
    if v_from_uv:
        zm = mask(m, uv, "g", -1300, 0)
        nz = const(m, 0.0, -1300, 650)
    else:
        wp = mel.create_material_expression(m, unreal.MaterialExpressionWorldPosition, -1500, 0)
        z = mask(m, wp, "b", -1300, 0)
        zm = mel.create_material_expression(m, unreal.MaterialExpressionMultiply, -1150, 0)
        mel.connect_material_expressions(z, "", zm, "A")
        mel.connect_material_expressions(const(m, 0.01, -1300, 120), "", zm, "B")
        nz = mask(m, mel.create_material_expression(m, unreal.MaterialExpressionVertexNormalWS, -1500, 650), "b", -1300, 650)
    cust = mel.create_material_expression(m, unreal.MaterialExpressionCustom, -900, -100)
    cust.set_editor_property("code", CODE)
    cust.set_editor_property("output_type", unreal.CustomMaterialOutputType.CMOT_FLOAT4)
    names = ["U", "Z", "Bay", "Floor", "WinW", "WinH", "NZ", "Z0", "BlindFrac", "SolidFrac", "Group"]
    ins = []
    for n in names:
        ci = unreal.CustomInput()
        ci.set_editor_property("input_name", n)
        ins.append(ci)
    cust.set_editor_property("inputs", ins)
    srcs = {"U": u, "Z": zm, "NZ": nz}
    for k, (n, key) in enumerate((("Bay", "bay"), ("Floor", "floor"), ("WinW", "win_w"), ("WinH", "win_h"), ("Z0", "z0"),
                                  ("BlindFrac", "blind"), ("SolidFrac", "solid"), ("Group", "group"))):
        srcs[n] = scalar(m, n, DEFAULT[key], -1300, 250 + 90 * k)
    for n in names:
        if not mel.connect_material_expressions(srcs[n], "", cust, n):
            raise RuntimeError("custom input %s not connected" % n)
    win, blind = mask(m, cust, "r", -650, -150), mask(m, cust, "g", -650, 0)
    wall = vec(m, "Wall", (0.3, 0.3, 0.3), -650, -450)
    glass = vec(m, "Glass", (0.012, 0.018, 0.024), -650, -700)
    shade = vec(m, "Blind", (0.42, 0.40, 0.35), -650, -950)
    pane = lerp(m, glass, shade, blind, -400, -800)
    colour = lerp(m, wall, pane, win, -200, -500)
    mel.connect_material_property(colour, "", unreal.MaterialProperty.MP_BASE_COLOR)
    pane_rough = lerp(m, scalar(m, "GlassRoughness", 0.06, -650, 200), const(m, 0.7, -650, 280), blind, -400, 200)
    rough = lerp(m, scalar(m, "WallRoughness", 0.8, -650, 380), pane_rough, win, -200, 250)
    mel.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    pane_spec = lerp(m, const(m, 1.0, -650, 500), const(m, 0.3, -650, 580), blind, -400, 500)
    spec = lerp(m, const(m, 0.35, -650, 660), pane_spec, win, -200, 550)
    mel.connect_material_property(spec, "", unreal.MaterialProperty.MP_SPECULAR)
    pane_metal = lerp(m, scalar(m, "GlassMetallic", 0.0, -650, 840), const(m, 0.0, -650, 920), blind, -400, 860)
    metal = lerp(m, scalar(m, "WallMetallic", 0.0, -650, 760), pane_metal, win, -200, 780)
    mel.connect_material_property(metal, "", unreal.MaterialProperty.MP_METALLIC)
    mel.recompile_material(m)
    return m


def build_instances(master, table):
    n = 0
    for name, spec in table.items():
        p = dict(DEFAULT, **spec)
        path = "%s/MI_%s" % (MAT, name)
        mi = unreal.load_asset(path) if eal.does_asset_exist(path) else tools.create_asset(
            "MI_" + name, MAT, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(mi, master)
        for k, key in (("Wall", "wall"), ("Glass", "glass"), ("Blind", "blind_rgb")):
            rgb = p[key]
            mel.set_material_instance_vector_parameter_value(mi, k, unreal.LinearColor(lin(rgb[0]), lin(rgb[1]), lin(rgb[2]), 1.0))
        for k, key in (("Bay", "bay"), ("Floor", "floor"), ("WinW", "win_w"), ("WinH", "win_h"), ("WallRoughness", "rough"),
                       ("WallMetallic", "metal"), ("Z0", "z0"), ("BlindFrac", "blind"), ("SolidFrac", "solid"),
                       ("Group", "group"), ("GlassMetallic", "glass_metal"), ("GlassRoughness", "glass_rough")):
            mel.set_material_instance_scalar_parameter_value(mi, k, float(p[key]))
        mel.update_material_instance(mi)
        n += 1
    return n


count = build_instances(build_master("M_Facade", False), FACADES) + build_instances(build_master("M_Panels", True), PANELS)
eal.save_directory(MAT)
print("M_Facade and M_Panels built; %d instances" % count)
print("ACCEPT" if count == len(FACADES) + len(PANELS) else "FAIL")
