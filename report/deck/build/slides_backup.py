"""The backup slides, after the "Appendix" divider: the tables and equations behind the main slides."""
import deck_lib as d
from common import (BLACK, BLUE, CENTER, D, FULL, GRAY, HEAD_Y, INK, LEFT, LIGHT, MID, MIDDLE, RED, RIGHT, SANS, X0, eq, n, oval, table)


def _f(v, fmt="%.0f", none="–"):
    return none if v is None else fmt % v


# ---------------------------------------------------------------- every condition

CONDITIONS = [("size_16", "16 people, midday, calm, clear (base)"), ("size_08", "8 people"), ("size_32", "32 people"), ("size_64", "64 people"),
              ("wind_05", "Wind 5 m/s"), ("wind_10", "Wind 10 m/s"), ("visibility_01000", "Visibility 1 km"),
              ("visibility_00300", "Visibility 300 m"), ("dusk", "Dusk"), ("dusk_wind_10", "Dusk, wind 10 m/s"),
              ("planner_nopredict", "No motion prediction"), ("planner_nearest", "Nearest person first"), ("planner_route", "Fixed lawnmower route"),
              ("planner_nopredict_32", "No motion prediction, 32 people"), ("planner_nearest_32", "Nearest person first, 32 people"),
              ("planner_route_32", "Fixed lawnmower route, 32 people")]


def slide_conditions_table(prs):
    s = d.content_slide(prs, "Backup: Every Condition", "Sixteen conditions of 300 random crowds each, sensors drawn from the fitted laws")
    sh = s.shapes
    E = D["experiments"]
    rows = []
    for key, name in CONDITIONS:
        e = E[key]
        base = key == "size_16"
        bad = {"color": RED, "bold": True}
        row = [(name, {"color": BLUE} if base else {}),
               ("%.1f" % (100 * e["right"]), {"bold": base}),
               ("%.1f" % (100 * e["named"]), bad if e["named"] < 0.7 else {"bold": base}),
               _f(e["median_there"]),
               ("%.0f" % (100 * e["said_absent"]), bad if e["said_absent"] < 0.7 else {"bold": base}),
               _f(e["median_away"]),
               (str(e["wrong_person"]), bad if e["wrong_person"] else {}),
               (str(e["wrong_absent"]), bad if e["wrong_absent"] else {}),
               "%.0f" % (100 * e["undecided"]),
               "%.1f" % e["mean_looks"]]
        rows.append(row)
    table(sh, X0, HEAD_Y, [3.39] + [1.04] * 9,
          ["Condition", "Right, %", "Named, %", "Median, s", "“Not here”, %", "Median, s", "Wrong person", "Wrong “not here”", "Undecided, %", "Looks"],
          rows, row_h=0.285, size=11, head_size=10)
    d.text(sh, X0, 6.36, FULL, 0.50,
           "Right: share of all 300 searches that end with the right answer. Named: of the crowds with the person there. “Not here”: of the crowds "
           "without the person. Wrong person and wrong “not here”: number of searches. Medians over the searches that end right. Rows other than "
           "the sizes use 16 people unless they say 32.", size=10.5, italic=True, color=GRAY)
    d.source(sh, "Source: sim/data/experiments/, report Table 4")
    return s


# ---------------------------------------------------------------- the ten rendered searches

def slide_loop_table(prs):
    s = d.content_slide(prs, "Backup: The Ten Rendered Searches", "Each planned search with the renderer in the loop, against %s model searches of the "
                                                                  "same crowd" % n("loopdraws"))
    sh = s.shapes
    rows, inside = [], 0
    for r in D["loop"]:
        cond = "dusk" if r["light"] == "dusk" else ("visibility 1 km" if r["visibility"] < 5000 else "midday, clear")
        right = r["outcome"] == "right"
        ins = right and r["py_p10"] is not None and r["py_p10"] <= r["time"] <= r["py_p90"]
        inside += bool(ins)
        rows.append(["Crowd %d" % r["seed"], (cond, {"font": d.SERIF}), ("there" if r["present"] else "absent", {"font": d.SERIF}),
                     ("right" if right else "wrong: “not here”", {"font": d.SERIF, "color": (INK if right else RED), "bold": not right}),
                     "%.0f" % r["time"], str(r["looks"]), "%d of %d" % (r["py_right"], r["py_n"]), _f(r["py_p50"]),
                     "%s to %s" % (_f(r["py_p10"]), _f(r["py_p90"])),
                     ("–" if not right else ("yes" if ins else "no"), {"color": (BLUE if ins else RED if right else INK), "bold": True})])
    assert inside == int(n("loopinside")), inside
    table(sh, X0, HEAD_Y, [1.25, 1.75, 0.95, 1.85, 1.0, 0.85, 1.35, 1.35, 1.45, 0.95],
          ["Search", "Conditions", "Person", "Answer", "Time, s", "Looks", "Model right", "Model median, s", "Model 10 to 90%, s", "Inside"],
          rows, row_h=0.40, size=12, aligns=[LEFT, LEFT, LEFT, LEFT, RIGHT, RIGHT, RIGHT, RIGHT, RIGHT, RIGHT], head_size=10.5)
    d.text(sh, X0, 5.92, FULL, 0.80,
           [[("How they were run. ", {"bold": True}),
             ("Unreal Engine renders a wide frame every 0.5 s of simulated time and every zoom look; the detector and the face network process them; "
              "belief, planner and quadrotor are the same code as in the model searches. %s hours of computing on the second machine. The model’s "
              "times are over its searches that end right." % n("loophours"), {})]], size=12)
    d.source(sh, "Source: sim/data/closed_loop/ and report/figures/loop_python.json, report Table 6")
    return s


# ---------------------------------------------------------------- the belief and the bounds

def slide_bounds(prs):
    s = d.content_slide(prs, "Backup: One Look, and the Bounds", "A capped likelihood ratio gives the least number of looks; an ordering argument gives the "
                                                               "least number of people")
    sh = s.shapes
    d.header_bar(sh, X0, HEAD_Y, 6.25, "What One Score Does to the Belief")
    d.header_bar(sh, 6.79, HEAD_Y, 6.25, "Lower Bounds Against the Planner, by Crowd Size")
    eq(sh, "lr", X0, 1.90, scale=1.05, w=6.25, h_box=0.70)
    d.text(sh, X0, 2.68, 6.25, 0.56, "the likelihood ratio of a score z: a match has mean d′, a stranger mean 0, and a share η of looks are garbage "
                                     "with a flat density q", size=11.5, italic=True, color=GRAY, align=CENTER)
    eq(sh, "bayes", X0, 3.36, scale=1.05, w=6.25, h_box=0.40)
    d.text(sh, X0, 3.80, 6.25, 0.30, "then every hypothesis is renormalised", size=11.5, italic=True, color=GRAY, align=CENTER)
    y = 4.34
    for i, runs in enumerate((
            [("However large z is, the ratio stays under ", {}), ("ℓ = %s" % n("lmax"), {"bold": True, "color": BLUE, "font": SANS})],
            [("A new track must multiply its odds by about ", {}), ("%d" % round(99 / D["look"]["new_track_odds"], -1), {"bold": True, "color": BLUE, "font": SANS}),
             (" to reach 99%, so one look cannot name anybody", {})],
            [("Two looks can: ", {}), ("K = %s" % n("kmin"), {"bold": True, "color": BLUE, "font": SANS}),
             ("; the planner uses %s at the missing person" % n("lookstargetsixteen"), {})])):
        oval(sh, X0, y + 0.07, "%02d" % (i + 1))
        d.text(sh, 1.12, y, 5.42, 0.52, [runs], size=13, anchor=MIDDLE)
        y += 0.64

    T = D["time"]
    rows = []
    for size in ("8", "16", "32", "64"):
        t = T["sizes"][size]
        rows.append(["%s people" % size, "%.1f" % t["least_people_expected"], "%.1f" % t["mean_people_looked"],
                     "%.0f" % T["looking_bound_s"][size], "%.0f" % t["mean_time"]])
    table(sh, 6.79, 1.92, [1.65, 1.15, 1.15, 1.15, 1.15], ["Crowd", "People, bound", "People, planner", "Mean time, bound, s", "Mean time, planner, s"],
          rows, row_h=0.42, size=13, head_size=10)
    eq(sh, "order", 6.79, 4.10, scale=0.95, w=6.25, h_box=0.60)
    d.text(sh, 6.79, 4.84, 6.25, 1.60,
           [[("In people the planner is close to the bound; in time it is far above it. ", {"bold": True}),
             ("The time bound charges only for the looks themselves. It charges nothing for flying from one person’s cone to the next, for people "
              "seen from behind, or for the %s%% of sight lines that trees and buildings block" % n("sightblocked"), {})]], size=12.5)
    d.source(sh, "Source: report Sections 3.2 and 3.3 (Propositions 2 and 3, Table 3), report/figures/analysis.json. Planner columns: means over the "
                 "searches that name the person, midday, calm, clear")
    return s


# ---------------------------------------------------------------- smear, wind and the cone

CONES = [("middaycalm", "Midday, calm"), ("middaywind", "Midday, wind 10 m/s"), ("haze", "Visibility 1 km"), ("fog", "Visibility 300 m"),
         ("duskcalm", "Dusk, calm"), ("duskwindfive", "Dusk, wind 5 m/s"), ("duskwind", "Dusk, wind 10 m/s")]


def slide_smear(prs):
    s = d.content_slide(prs, "Backup: Smear, Wind and the Cone", "Exposure time and the shake of the line of sight set how far a face can be read")
    sh = s.shapes
    d.header_bar(sh, X0, HEAD_Y, 6.25, "Eye Pixels After Motion Smear, and Hover in Wind")
    d.header_bar(sh, 6.79, HEAD_Y, 6.25, "The Cone in Each Condition, Drone at 20 m, Person Walking")
    eq(sh, "ne", X0, 1.92, scale=0.92, w=6.25, h_box=0.76)
    d.text(sh, X0 + 0.2, 2.78, 5.85, 0.90,
           "n: pixels between the eyes (63 mm apart) at range r. ι: angle of one pixel. t: exposure time, 1 ms at midday and 8 ms at dusk. ω: shake "
           "rate of the line of sight, growing with wind. v: speed of camera and face across the line of sight. k = %s: a pixel of smear counts "
           "half a pixel" % n("kblur"), size=11.5, italic=True, color=GRAY)
    eq(sh, "tilt", X0, 3.92, scale=0.92, w=3.0, h_box=0.80)
    d.text(sh, X0 + 3.0, 3.92, 3.25, 0.80,
           [[("Hover tilt in a steady wind: ", {}), ("%s° at 5 m/s, %s° at 10 m/s" % (n("tiltfive"), n("tiltten")), {"bold": True, "color": BLUE, "font": SANS})]],
           size=13, anchor=MIDDLE)
    eq(sh, "wind", X0, 4.92, scale=0.80, w=6.25, h_box=0.70)
    lim = D["cone_table"]["dusk_wind_limits"]
    assert abs(lim["look_certain_below"] - lim["from_code_clear"]) < 0.01, lim
    d.text(sh, X0 + 0.2, 5.72, 5.85, 1.00,
           [[("The wind above which no legal look reaches d′ = 3 at dusk: ", {}),
             ("%.1f m/s in closed form for clear air (the code agrees), %.1f m/s from the code at 10 km visibility"
              % (lim["look_certain_below"], lim["from_code_10km"]), {"bold": True, "color": RED, "font": SANS}),
             ("; the aircraft’s top speed is %.0f m/s" % float(n("vtop")), {})]], size=12.5)
    rows = []
    for key, name in CONES:
        c = D["cone_table"][key]
        weak = c["best_legal_d"] < 4.0
        rows.append([(name, {"color": RED} if weak else {}), _f(c["reach_resolution_m"]), _f(c["reach_exact_m"]),
                     ("%.1f" % c["best_legal_d"], {"color": RED, "bold": True} if weak else {}), format(int(round(c["area_m2"], -2)), ",")])
    table(sh, 6.79, 1.92, [2.25, 1.0, 1.0, 1.0, 1.0], ["Condition", "Reach, closed form, m", "Reach, exact, m", "Best legal d′", "Cone area, m²"],
          rows, row_h=0.42, size=12.5, head_size=9.5, head_h=0.50)
    d.text(sh, 6.79, 5.50, 6.25, 1.10,
           "Reach: the farthest range, face-on, at which d′ is still 3. The closed form leaves haze out; the exact reach is solved numerically. A look "
           "is legal between 30 m and 150 m. Best legal d′: the largest separation from any legal hover point (a look needs 3). Area: the hover "
           "points with d′ of at least 3.", size=11.5, italic=True, color=GRAY)
    d.source(sh, "Source: report Sections 2.4, 3.1 and 3.4 (Proposition 1), report/figures/analysis.json")
    return s


# ---------------------------------------------------------------- fits and checks

def slide_checks(prs):
    s = d.content_slide(prs, "Backup: Fitted Numbers and Checks", "What the renders fixed in the two sensor laws, and what was verified before the searches")
    sh = s.shapes
    d.header_bar(sh, X0, HEAD_Y, 6.25, "Fitted to the Renders")
    d.header_bar(sh, 6.79, HEAD_Y, 6.25, "Checked")
    fits = [(n("dmax"), "largest separation d′: face-on, close, standing, lit as in the reference photo"),
            (n("sigmaalpha") + "° and " + n("sigmaeps") + "°", "width of the fall-off in angle round the head and in height above it"),
            (n("alphamax") + "°", "angle off the face beyond which the law gives no separation"),
            (n("af"), "exponent of the fog contrast in the face law: faces lose little to fog"),
            (n("hfifty") + " pixels", "person’s height at which the detector finds half; slope %s" % n("ah")),
            (n("fitscatter"), "spread of single looks about the law, where the law assumes 1")]
    y = 1.90
    for big, small in fits:
        d.text(sh, X0, y, 1.85, 0.62, big, size=(17 if len(big) < 8 else 13), bold=True, color=BLUE, font=SANS, align=RIGHT, anchor=MIDDLE, margin=0.02)
        d.text(sh, X0 + 1.98, y, 4.27, 0.62, small, size=12, anchor=MIDDLE)
        d.line(sh, X0, y + 0.68, X0 + 6.25, y + 0.68, color=MID, width=0.75)
        y += 0.74
    checks = [("Sight lines.", "The Python world and the render agree on whether a face is visible in %s%% of %s random drone and face pairs"
               % (n("sightagree"), n("sightpairs").replace("2000", "2,000"))),
              ("Projection.", "A person is a median of %s pixel from where the camera model puts them in the rendered wide frame; 90%% within %s "
                              "pixels" % (n("pixmedian"), n("pixninety"))),
              ("Fog and light.", "The face law is within 20%% of the measured separation at %s of %s points over three visibilities and dusk; "
                                 "the render’s fog is within 9%% of the visibility asked for" % (n("fogpointsok"), n("fogpoints"))),
              ("One look, image by image.", "From a cell with d′ of at least 3 a look multiplies the right person’s odds by more than 100 in %s%% of "
                                            "looks and lowers them in %s%%; it raises a stranger’s odds in %s%%"
               % (n("fitrightstrong"), n("fitrightagainst"), n("fitstrangerfor"))),
              ("Closed forms.", "Reach, wind limit, least looks and least people are recomputed from the simulation code by the script that writes "
                                "the report’s numbers")]
    y = 1.90
    for head, body in checks:
        d.text(sh, 6.79, y, 6.25, 0.82, [[(head + " ", {"bold": True}), (body, {})]], size=12, anchor=MIDDLE)
        d.line(sh, 6.79, y + 0.86, 13.04, y + 0.86, color=MID, width=0.75)
        y += 0.90
    d.source(sh, "Source: sim/data/sensor_fit.json, report Sections 4 and 5.1, report/src/ (the scripts that write numbers.tex)")
    return s


# ---------------------------------------------------------------- limits

def slide_limits(prs):
    s = d.content_slide(prs, "Backup: Limits", "What this study cannot claim")
    sh = s.shapes
    d.header_bar(sh, X0, HEAD_Y, FULL, "Six Limits of the Evidence")
    items = [("Synthetic faces are the best case.", "29 rendered people, and the reference photo is rendered from the same model as the person. "
                                                    "Real photographs would probably score lower"),
             ("The detection law fails its test.", "%s of %s cells within 0.1. People in one frame are found or missed together, which a "
                                                   "per-person law cannot hold" % (n("fitdetcellsok"), n("fitdetcells"))),
             ("Dusk and wind rest on assumed numbers.", "Exposure times of 1 and 8 ms and the shake of the line of sight were set, not measured; "
                                                        "they decide where the hard corner lies"),
             ("“Not on the island” is overconfident.", "Wrong %s%% of the times it is given at 16 people; the belief keeps no memory of whom it "
                                                       "has examined or of where people can hide" % n("expsaidabsentwrongpctbase")),
             ("Ten rendered searches.", "They are slower than the model by a factor of %s and only %s of %s fall inside its middle 80%%; ten "
                                        "cannot test rates" % (n("looptimeratio"), n("loopinside"), n("loopplaced"))),
             ("No real aircraft, camera or person.", "Flat ground, drag from a listed top speed, a walking factor set at %s and later measured at %s"
              % (n("gwalk"), n("fitwalkfactor")))]
    cw = (FULL - 0.35) / 2
    for i, (head, body) in enumerate(items):
        x = X0 + (i % 2) * (cw + 0.35)
        y = 1.98 + (i // 2) * 1.58
        oval(sh, x, y + 0.22, "%02d" % (i + 1))
        d.text(sh, x + 0.86, y, cw - 0.86, 0.36, head, size=15, bold=True)
        d.text(sh, x + 0.86, y + 0.40, cw - 0.86, 0.90, body, size=12.5)
        d.line(sh, x, y + 1.42, x + cw, y + 1.42, color=MID, width=0.75)
    d.source(sh, "Source: report Sections 5.4 and 6")
    return s


BACKUP = [slide_conditions_table, slide_loop_table, slide_bounds, slide_smear, slide_checks, slide_limits]
