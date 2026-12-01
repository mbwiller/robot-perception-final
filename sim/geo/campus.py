"""Cornell Tech campus: parametric models of the five buildings, built on their OSM footprints.

Massing and materials follow published photographs (aerials from the south and south-east, and street-level views
of each building). Roof heights and roof outlines of the Bloomberg Center, the Tata Innovation Center, The House and
the utility plant are measured from the 2017 city lidar (survey.py), relative to Tech Walk (Z_TECHWALK); the hotel
and the Verizon centre were built later, so their heights are estimates from photographs.

    Bloomberg Center   four storeys of bronze panel with ribbon windows under a flat photovoltaic canopy 24 m up;
                       glass ground floor; a cylinder at the plaza corner
    Tata Innovation    two glass wings, each under a flat photovoltaic canopy 31 m up, joined by a lower atrium;
    Center             glass ground floor set back under a bronze soffit; the south wing's tip lifted
    The House          26-storey slab in two parts with a dark reveal between them; roof at 77 m with bulkheads
                       and plant screens up to 87 m
    Graduate hotel     18-storey wedge with a curved white wall of vertical windows towards the campus, glass to
                       the north and at the tip, a glazed top floor under a sloping crown, lifted on a V column
    Verizon Executive  rounded square: glass ground floor set back, white bowl, two tiers of vertical fins, a
    Education Center   set-back glass penthouse with a sloping roof

Each builder returns the solids (polygon, top height) that stand for the building in the Python world."""
import math

import numpy as np
from shapely.geometry import Polygon

import meshkit as mk

B = "building"
Z_TECHWALK = 4.7          # survey elevation (m, NAVD88) of Tech Walk, which is the model's z = 0


def _ring(poly):
    from shapely.geometry.polygon import orient
    return np.asarray(orient(poly, 1.0).exterior.coords)[:-1]


def _near(ring, xy, tol=3.0):
    """Index of the ring vertex nearest to xy (the footprints are a fixed extract; this guards against edits)."""
    d = np.hypot(ring[:, 0] - xy[0], ring[:, 1] - xy[1])
    i = int(np.argmin(d))
    if d[i] > tol:
        raise ValueError("footprint vertex expected near %s is %.1f m away" % (xy, d[i]))
    return i


def _arc(ring, i, j):
    """Ring vertices from index i to j inclusive, walking forwards (CCW)."""
    n = len(ring)
    k = (j - i) % n
    return ring[[(i + t) % n for t in range(k + 1)]]


# ----------------------------------------------------------------------------------------------------------------
def bloomberg(S, fp):
    ring = _ring(fp)
    # The mapped outline is the canopy. Its river edge and its lawn edge are straight in aerial photographs, so the
    # outline is redrawn through its corner vertices (checked against the footprint) and the corners are rounded.
    # Canopy outline and height from the lidar: the lawn edge runs straight from the river side to the plaza corner
    # (the mapped footprint also takes in the terraces south-west of it), and the canopy is flat.
    corners = [(57.6, 23.2), (57.8, 35.2), (-49.5, 36.3), (-63.6, 26.0), (-64.0, 19.6), (-22.8, -16.6), (-20.4, -15.6),
               (38.0, 22.6)]
    canopy = mk.rounded(Polygon(corners), 3.0)
    body = canopy.buffer(-2.6, join_style=1)
    G, ROOF = 5.0, 18.9
    CP = (24.0, 0.0, 0.0)
    under = (CP[0] - 0.7, CP[1], CP[2])

    panel = S.mesh("campus_bloomberg_walls", "campus_bloomberg", B)
    glass = S.mesh("campus_glass_lobby", "campus_storefront", B)
    bronze = S.mesh("campus_bronze", "bronze", B)
    dark = S.mesh("campus_dark_metal", "dark_metal", B)
    roof = S.mesh("campus_roofs", "roof", B)
    edge = S.mesh("campus_champagne", "champagne", B)
    pv = S.mesh("campus_pv", "pv", B)

    mk.add_walls(glass, body.buffer(-1.2, join_style=1), 0.0, G)
    mk.add_flat(bronze, body, G, up=False)
    mk.add_walls(panel, body, G, ROOF)
    mk.add_flat(roof, body, ROOF)
    pent = body.buffer(-6.0, join_style=1)
    ptop = lambda xy: np.minimum(ROOF + 3.4, mk.zf(under)(xy) - 0.3)
    mk.add_walls(dark, pent, ROOF, ptop)
    mk.add_flat(dark, pent, ptop)
    # canopy slab: photovoltaic field inside a pale metal border
    field = canopy.buffer(-1.6, join_style=1)
    mk.add_walls(edge, canopy, under, CP)
    mk.add_flat(edge, canopy.difference(field), CP)
    mk.add_flat(pv, field, CP)
    mk.add_flat(S.mesh("campus_aluminium", "aluminium", B), canopy, under, up=False)
    for x, y in mk.resample_ring(body.buffer(-0.9, join_style=1), 9.0):
        top = float(mk.zf(under)(np.array([[x, y]]))[0])
        if top - ROOF > 0.4:
            mk.add_cylinder(dark, x, y, 0.22, ROOF, top, n=8, cap=False)
    # cylinder at the plaza corner: glass below, bronze above, up to the canopy
    c = np.array([-22.2, -10.4])
    ctop = float(mk.zf(under)(c[None])[0])
    mk.add_cylinder(S.mesh("campus_glass_dark", "glass_dark", B), c[0], c[1], 4.7, 0.0, 11.5, n=40, cap=False)
    mk.add_cylinder(bronze, c[0], c[1], 4.7, 11.5, ctop, n=40, cap=False)
    return [(canopy, mk.zmax(CP, canopy))]


# ----------------------------------------------------------------------------------------------------------------
def tata(S, fp):
    ring = _ring(fp)
    ix = {k: _near(ring, xy) for k, xy in dict(a=(-28.4, -41.0), b=(-45.8, -52.6), c=(-7.9, -85.2), d=(5.0, -76.6),
                                                 tip=(-66.0, -50.3), se=(-38.2, -90.6)).items()}
    north = Polygon(_arc(ring, ix["d"], ix["a"]))                 # wing towards the bridge, wide at the plaza
    south = Polygon(_arc(ring, ix["b"], ix["c"]))                 # wing towards the lawn, lifted at its west tip
    atrium = Polygon([ring[ix["a"]], ring[ix["b"]], ring[ix["c"]], ring[ix["d"]]])
    G = 5.2
    PN = PS = (30.5, 0.0, 0.0)                                     # lidar: both canopies are flat, 31.2 m up
    ATR = 27.6

    walls = S.mesh("campus_tata_walls", "campus_tata", B)
    glass = S.mesh("campus_glass_lobby", "campus_storefront", B)
    soffit = S.mesh("campus_soffit", "soffit_bronze", B)
    roof = S.mesh("campus_roofs", "roof", B)
    white = S.mesh("campus_white", "white_panel", B)
    pv = S.mesh("campus_pv", "pv", B)

    # the south wing's tip: its underside rises from G at a crease 18 m back to 10.5 m at the tip
    tipp = ring[ix["tip"]]
    d = ring[ix["c"]] - tipp
    d = d / np.linalg.norm(d)
    run, rise = 18.0, 5.3
    crease = tipp + run * d
    k = rise / run
    lift = (G + rise + k * float(tipp @ d), -k * d[0], -k * d[1])
    tip_zone = south.intersection(mk.half_plane(crease, -d))
    rest = south.intersection(mk.half_plane(crease, d))

    base = fp.buffer(-2.6, join_style=2).difference(mk.half_plane(crease + 2.0 * d, -d))
    mk.add_walls(glass, base, 0.0, G)
    for poly, top in ((north, PN), (rest, PS), (atrium, ATR)):
        mk.add_walls(walls, poly, G, top)
        mk.add_flat(soffit, poly, G, up=False)
    mk.add_walls(walls, tip_zone, lift, PS)
    mk.add_flat(soffit, tip_zone, lift, up=False)
    mk.add_flat(roof, atrium, ATR)
    for poly, top in ((north, PN), (south, PS)):                  # canopy: white slab with a photovoltaic field
        can = poly.buffer(2.0, join_style=2, mitre_limit=2.0)
        hi = (top[0] + 0.7, top[1], top[2])
        mk.add_walls(white, can, top, hi)
        mk.add_flat(white, can, top, up=False)
        field = can.buffer(-0.9, join_style=2)
        mk.add_flat(white, can.difference(field), hi)
        mk.add_flat(pv, field, hi, uv_rot=math.radians(-55.0))
    plant = [(Polygon([(-24.5, -80.0), (-27.5, -78.5), (-30.0, -68.6), (-26.4, -67.5), (-22.9, -64.0), (-19.1, -64.0),
                       (-15.5, -68.6), (-15.5, -71.4), (-20.5, -74.9), (-21.6, -80.0)]), 33.6),
             (Polygon([(-6.0, -61.0), (-6.0, -56.5), (-2.9, -55.0), (1.0, -55.6), (1.0, -58.5), (-3.1, -61.0)]), 33.0)]
    for poly, top in plant:                                        # roof plant enclosures (lidar)
        mk.add_walls(white, poly, 31.0, top)
        mk.add_flat(white, poly, top)
    return [(north.buffer(2.0, join_style=2), 31.2), (south.buffer(2.0, join_style=2), 31.2), (atrium, ATR)] + plant


# ----------------------------------------------------------------------------------------------------------------
def house(S, fp):
    ring = _ring(fp)
    jog = 0.5 * (ring[_near(ring, (45.7, -62.1))] + ring[_near(ring, (44.2, -63.3))])
    d = np.array([0.573, -0.819])                                  # long axis, west end to east end
    sv = lambda p: float(np.asarray(p) @ d)
    west = fp.intersection(mk.half_plane(jog - 1.3 * d, -d))
    east = fp.intersection(mk.half_plane(jog + 1.3 * d, d))
    slot = fp.buffer(-1.1, join_style=2).intersection(mk.half_plane(jog - 1.4 * d, d)).intersection(mk.half_plane(jog + 1.4 * d, -d))
    s_w = min(sv(p) for p in ring)
    s_e = max(sv(p) for p in ring)
    G = 4.6

    def along(z_a, s_a, z_b, s_b):
        k = (z_b - z_a) / (s_b - s_a)
        return (z_a - k * s_a, k * d[0], k * d[1])

    PW = PE = ROOF = 77.3                                           # lidar: main roof; taller volumes are added below
    walls = S.mesh("campus_house_walls", "campus_house", B)
    glass = S.mesh("campus_glass_lobby", "campus_storefront", B)
    dark = S.mesh("campus_dark_metal", "dark_metal", B)
    roof = S.mesh("campus_roofs", "roof", B)
    white = S.mesh("campus_white", "white_panel", B)
    mk.add_walls(glass, fp.buffer(-0.8, join_style=2), 0.0, G)
    mk.add_flat(white, fp, G, up=False)
    for poly, top in ((west, PW), (east, PE)):
        mk.add_walls(walls, poly, G, top)
        mk.add_flat(roof, poly, top)
    mk.add_walls(dark, slot, G, ROOF - 0.5)
    mk.add_flat(dark, slot, ROOF - 0.5)
    out = [(fp, ROOF)]
    vols = S.survey.massing(fp, base=Z_TECHWALK) if getattr(S, "survey", None) else None
    for poly, z0, z1 in vols or []:                                 # bulkheads and plant screens above the roof
        if z1 > ROOF + 1.0:
            mk.add_walls(white, poly, max(z0, ROOF), z1)
            mk.add_flat(roof, poly, z1)
            out.append((poly, z1))
    return out


# ----------------------------------------------------------------------------------------------------------------
def hotel(S, fp):
    ring = _ring(fp)
    i_tip0, i_tip1 = _near(ring, (80.3, 19.8)), _near(ring, (76.5, 21.4))
    i_s = _near(ring, (63.0, -22.7))
    i_ne = _near(ring, (80.6, -18.3))
    curve = _arc(ring, i_tip1, i_s)                                 # the curved wall towards the campus
    co = np.polyfit(curve[:, 1], curve[:, 0], 2)                    # x as a smooth function of y
    ys = np.linspace(curve[0, 1], curve[-1, 1], 22)
    curve = np.column_stack([np.polyval(co, ys), ys])
    east = _arc(ring, i_s, i_ne)                                    # east end
    north = _arc(ring, i_ne, i_tip1).copy()                         # face towards the bridge, and the narrow tip
    north[-1] = curve[0]
    body = Polygon(np.vstack([curve, east[1:], north[1:-1]]))
    ZB, BAR, CROWN0 = 8.6, 58.0, 62.0
    CR = (65.9, 0.0, 0.076)                                         # crown rises towards the tip

    white_w = S.mesh("campus_hotel_walls", "campus_hotel", B)
    glass_w = S.mesh("campus_hotel_glass", "campus_hotel_glass", B)
    white = S.mesh("campus_white", "white_panel", B)
    glass = S.mesh("campus_glass_lobby", "campus_storefront", B)
    roof = S.mesh("campus_roofs", "roof", B)
    mk.add_wall_path(white_w, np.vstack([curve, east[1:]]), ZB, BAR)
    mk.add_wall_path(glass_w, north, ZB, BAR)
    mk.add_walls(glass_w, body, BAR, CROWN0)                        # glazed top floor
    mk.add_walls(white, body, CROWN0, CR)
    mk.add_flat(roof, body, CR)
    mk.add_flat(white, body, ZB, up=False)
    lobby = body.buffer(-2.2, join_style=2).intersection(mk.half_plane((0.0, 11.0), (0.0, -1.0)))
    mk.add_walls(glass, lobby, 0.0, ZB)
    foot = np.array([77.6, 17.6, 0.0])                              # V column under the tip
    p1, p0 = ring[i_tip0], ring[(i_tip0 - 1) % len(ring)]
    for top in (curve[3], p1 + 0.2 * (p0 - p1)):
        t = np.array([0.85 * top[0] + 0.15 * foot[0], 0.85 * top[1] + 0.15 * foot[1], ZB])
        mk.add_beam(white, foot, t, 0.9, 0.6)
    return [(body, mk.zmax(CR, body))]


# ----------------------------------------------------------------------------------------------------------------
def verizon(S, fp):
    upper = mk.rounded(fp, 2.6, segs=8)
    ring = mk.resample_ring(upper, 0.75)
    nrm = mk.ring_normals(ring)
    inner = ring - 3.6 * nrm
    G, BOWL, FIN0, MID, FIN1, DECK = 5.2, 6.6, 7.5, 11.4, 15.5, 16.0

    glass = S.mesh("campus_glass_lobby", "campus_storefront", B)
    gdark = S.mesh("campus_glass_dark", "glass_dark", B)
    white = S.mesh("campus_white", "white_panel", B)
    roof = S.mesh("campus_roofs", "roof", B)
    alu = S.mesh("campus_fins_aluminium", "aluminium", B)
    cop = S.mesh("campus_fins_copper", "copper", B)

    mk.add_walls(glass, Polygon(inner), 0.0, G)
    n = len(ring)
    mk.add_loft(white, np.column_stack([inner, np.full(n, G)]), np.column_stack([ring, np.full(n, BOWL)]))
    mk.add_walls(white, upper, BOWL, FIN0)
    mk.add_walls(white, upper, MID - 0.15, MID + 0.15)
    mk.add_walls(white, upper, FIN1, DECK)
    back = upper.buffer(-0.75, join_style=1)
    mk.add_walls(gdark, back, FIN0, FIN1)
    step = np.hypot(*(np.roll(ring, -1, axis=0) - ring).T)
    s = np.concatenate([[0.0], np.cumsum(step)[:-1]])
    for tier, (z0, z1) in enumerate(((FIN0, MID - 0.15), (MID + 0.15, FIN1))):
        for p, nv, sp in zip(ring, nrm, s):
            mesh = cop if math.sin(2.0 * math.pi * sp / 57.0 + 2.4 * tier + 0.8) > 0.15 else alu
            c = p - 0.32 * nv
            mk.add_beam(mesh, (c[0], c[1], z0), (c[0], c[1], z1), 0.74, 0.09, side=(nv[0], nv[1], 0.0), caps=False)
    mk.add_flat(roof, upper, DECK)
    pent = mk.rounded(upper.buffer(-4.6, join_style=1), 1.5)
    c0 = np.asarray(upper.centroid.coords[0])
    PT = (20.7 - 0.17 * float(c0 @ np.array([-0.6, -0.8])), 0.17 * -0.6, 0.17 * -0.8)    # rises towards the Tata side
    mk.add_walls(gdark, pent, DECK, PT)
    mk.add_flat(white, pent, PT)
    return [(upper, DECK), (pent, mk.zmax(PT, pent))]


# ----------------------------------------------------------------------------------------------------------------
def utility_plant(S, fp):
    vols = S.survey.massing(fp, base=Z_TECHWALK) if getattr(S, "survey", None) else None
    vols = vols or [(fp, 0.0, 6.0)]
    for k, (poly, z0, z1) in enumerate(vols):
        mk.add_walls(S.mesh("campus_utility_walls", "campus_utility_plant", B), poly, z0, z1)
        above = vols[k + 1][0] if k + 1 < len(vols) else Polygon()
        mk.add_flat(S.mesh("campus_roofs", "roof", B), poly.difference(above), z1)
    return [(poly, z1) for poly, z0, z1 in vols]


BUILDERS = {"bloomberg": bloomberg, "tata": tata, "house": house, "hotel": hotel, "verizon": verizon,
            "utility_plant": utility_plant}


def build(S, footprints):
    """footprints: campus name -> shapely polygon. Returns [(campus name, polygon, top height)]."""
    out = []
    for name, fn in BUILDERS.items():
        if name in footprints:
            out += [(name, g, float(h)) for g, h in fn(S, footprints[name])]
    return out
