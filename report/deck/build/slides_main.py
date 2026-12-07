"""The thirteen main slides. Colours: red is the missing person (and a failed test), blue is the drone and its
planner (and a passed test), black and grey are everything else."""
import math
import pathlib

import deck_lib as d
from common import (BLACK, BLUE, CENTER, D, DECK, FULL, GEN, GRAY, HEAD_Y, INK, LEFT, LIGHT, MID, MIDDLE, PALE_BLUE, RED, RIGHT,
                    SANS, WHITE, X0, arrow_right, bar, chip, curve, eq, n, oval, pic, poly)
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches

SIM = DECK.parent.parent / "sim"
RUN = D["run"]["name"]
VIDEO = SIM / "ue" / "renders" / "video" / (RUN + ".mp4")
STILLS = SIM / "ue" / "renders" / "video" / "stills_v2"


def pct(p, digits=1):
    return ("%.*f" % (digits, 100 * p)).rstrip("0").rstrip(".") + "%" if digits else "%.0f%%" % (100 * p)


# ---------------------------------------------------------------- 1: title

def slide_title(prs):
    s = d.title_slide(prs, "Finding One Face in a Crowd", "An information-driven drone search for a missing person")
    d.text(s.shapes, 1.0, 4.85, 11.33, 0.40, "Matt Willer, Johnpaul Okafor", size=18, bold=True, align=CENTER)
    d.text(s.shapes, 1.0, 5.28, 11.33, 0.36, "CEE/MAE 5810 and ECE 5240, Robot Perception, December 2026", size=15, italic=True, color=RED, align=CENTER)
    d.notes(s, "Hi everyone. Our project is about a drone that has to find one missing person in a crowd of people walking "
               "around the south end of Roosevelt Island. All it gets is a map and one reference photo. Our approach was to take"
               " two neural networks, a person detector and a face recognition network, and treat them the way this course "
               "treats any other sensor. We wrote a measurement model for each one, worked out what those models tell us about "
               "the search, built a planner on top of them, and tested all of it in a rendered simulation. I should say up front"
               " that every face you'll see is synthetic, so nobody in these images is a real person.")
    return s


# ---------------------------------------------------------------- 2: the problem

def slide_problem(prs):
    s = d.content_slide(prs, "See Everyone, or Recognise One",
                        "From the air, one frame cannot both search an island and read a face: two cameras, and a choice of "
                        "where to look")
    sh = s.shapes
    d.header_bar(sh, X0, HEAD_Y, 7.55, "Wide Camera: Shows Where People Are")
    d.header_bar(sh, 8.10, HEAD_Y, 4.94, "Zoom Camera: Shows Who a Person Is")

    W = D["wide"]
    wx, wy, ww = X0, 1.90, 4.60
    wh = ww * W["frame_px"][1] / W["frame_px"][0]
    pic(sh, "wide.jpg", wx, wy, w=ww, frame=MID)
    cx, cy, cs = 5.25, 1.90, 2.59
    pic(sh, "wide_person.png", cx, cy, w=cs, frame=RED)
    bx = wx + W["crop_centre"][0] / W["frame_px"][0] * ww
    by = wy + W["crop_centre"][1] / W["frame_px"][1] * wh
    d.line(sh, bx + 0.06, by - 0.08, cx, cy, color=RED, width=1.0)
    d.line(sh, bx + 0.06, by + 0.08, cx, cy + cs, color=RED, width=1.0)
    d.text(sh, cx, cy + cs + 0.05, cs, 0.50,
           ["One detected person, enlarged:",
            [("%.0f pixels tall" % W["box_h_px"], {"bold": True, "color": RED, "italic": False})]], size=12, italic=True, color=GRAY,
           align=CENTER)
    d.text(sh, wx, wy + wh + 0.08, ww, 0.30, "One wide frame (%s pixels across) from 30 m up" % format(W["frame_px"][0], ","), size=12, italic=True,
           color=GRAY)
    d.text(sh, wx, 5.86, 7.55, 0.70,
           [[("At 200 m a person is ", {}), (n("boxwide") + " pixels", {"bold": True, "color": RED, "font": SANS}),
             (" tall and the eyes are ", {}), (n("eyeswide") + " pixels", {"bold": True, "color": RED, "font": SANS}),
             (" apart: enough to find a person, never enough to tell who", {})]], size=15)

    zx, zs = 8.10, 2.35
    pic(sh, "zoom_match.jpg", zx, 1.90, w=zs, frame=MID)
    pic(sh, "reference.jpg", zx + zs + 0.24, 1.90, w=zs, frame=MID)
    L = D["looks"]["match"]
    d.text(sh, zx, 1.90 + zs + 0.05, zs, 0.28, "one zoom look, from %.0f m" % L["range_m"], size=12, italic=True, color=GRAY, align=CENTER)
    d.text(sh, zx + zs + 0.24, 1.90 + zs + 0.05, zs, 0.28, "the reference photo", size=12, italic=True, color=GRAY, align=CENTER)
    d.text(sh, zx, 4.72, 4.94, 1.10,
           [[("The zoom frame covers ", {}), ("3.1 m by 2.3 m", {"bold": True, "color": BLUE, "font": SANS}), (" at 50 m", {})],
            [("At 16 pixels between the eyes a %s-megapixel frame shows at most " % n("megapixels").split(".")[0], {}),
             (n("areasixteen") + " m²", {"bold": True, "color": BLUE, "font": SANS}),
             (" of a %s m² search area" % n("searcharea"), {})]], size=14, spacing=6)
    d.rect(sh, 8.10, 5.95, 4.94, 0.86, fill=LIGHT)
    d.text(sh, 8.22, 5.98, 2.0, 0.26, "The pixel budget", size=11, italic=True, color=GRAY)
    eq(sh, "budget", 8.10, 6.22, scale=1.15, w=4.94)
    d.source(sh, "Source: report Section 3.5 (pixel budget) and Section 2.2 (cameras). Images: one wide frame (the detector’s boxes in red) and one zoom look of the "
                 "rendered search shown later")
    d.notes(s, "So why is this hard? On the left is one frame from the wide camera. It covers a whole lawn and the detector has "
               "boxed the people in it, so it's good for working out where people are. But they're tiny. At 200 metres a person "
               "is about 12 pixels tall and their eyes are less than half a pixel apart, so we can find them but we can't tell "
               "who they are. The zoom camera on the right has the opposite problem. It can read a face, but it only sees a "
               "patch about three metres wide. A better camera doesn't get you out of this, because with a fixed number of "
               "pixels, the more you put on a face, the less ground you see. That's the inequality at the bottom. So the drone "
               "carries both cameras, and what it really has to decide is who to go and look at, and where to look from.")
    return s


# ---------------------------------------------------------------- 3: the face cone

def slide_cone(prs):
    s = d.content_slide(prs, "A Face Reads Only From the Front",
                        "The score falls as the camera moves round the head, so a look pays only inside a cone that moves with "
                        "the person")
    sh = s.shapes
    d.header_bar(sh, X0, HEAD_Y, 7.55, "One Person From Four Directions, and What the Face Network Scores")
    d.header_bar(sh, 8.10, HEAD_Y, 4.94, "Where a Look Is Worth Taking, Seen From Above")

    P = D["pose"]
    size, gap = 1.62, (7.55 - 4 * 1.62) / 3
    for i, shown in enumerate(P["shown"]):
        x = X0 + i * (size + gap)
        pic(sh, "yaw_%03d.jpg" % shown["yaw"], x, 1.84, w=size, frame=MID)
        d.text(sh, x, 1.84 + size + 0.02, size, 0.24, "camera %d° off the face" % shown["yaw"], size=11, italic=True, color=GRAY, align=CENTER)
        if shown["z_this_person"] is None:
            d.text(sh, x, 1.84 + size + 0.24, size, 0.36, "no face found", size=17, bold=True, color=RED, align=CENTER, font=SANS)
        else:
            d.text(sh, x, 1.84 + size + 0.24, size, 0.36, [[("z = ", {"font": d.SERIF, "italic": True, "bold": False}),
                                                            ("%.1f" % shown["z_this_person"], {})]], size=17, bold=True, align=CENTER, font=SANS)

    d.text(sh, X0, 4.07, 7.55, 0.26, "z: this person’s score against the reference photo, in units of the spread of strangers’ scores",
           size=10.5, italic=True, color=GRAY, align=CENTER)
    p = d.Plot(sh, 1.10, 4.62, 6.40, 1.65, xlim=(0, 155), ylim=(0, 12))
    p.axes(xticks=[0, 30, 60, 90, 120, 150], yticks=[0, 4, 8, 12], xlabel="Angle between the camera and where the face points, degrees",
           ylabel="Separation d′")
    d.line(sh, p.px(0), p.py(3), p.px(155), p.py(3), color=RED, width=1.25, dash=True)
    d.text(sh, p.px(155) - 1.75, p.py(3) - 0.27, 1.75, 0.24, "a look needs d′ of 3", size=11, italic=True, color=RED, align=RIGHT)
    curve(sh, p, P["law_x"], P["law_y"], color=BLUE, width=2.25)
    for y, m, found in zip(P["yaws"], P["measured"], P["face_found"]):
        if m is not None and found >= 0.1:                # at 150 degrees a face is found in 2% of renders: no point drawn
            p.point(y, max(m, 0.0), color=BLACK, r=0.065)
    d.text(sh, p.px(62), p.py(11.6), 3.6, 0.50, [[("●", {"font": SANS}), (" measured, mean of %d people" % P["people"], {})],
                                                 [("━", {"font": SANS, "color": BLUE}), (" fitted sensor law", {"color": BLUE})]],
           size=11, italic=True)

    cs = 2.35
    for i, (key, name, col) in enumerate((("midday", "Midday, calm air", BLUE), ("dusk_wind", "Dusk, wind 10 m/s", RED))):
        x = 8.10 + i * (cs + 0.24)
        d.text(sh, x, 1.84, cs, 0.28, name, size=13, bold=True, align=CENTER)
        pic(sh, "cone_%s.png" % key, x, 2.12, w=cs)
        d.text(sh, x, 2.12 + cs + 0.02, cs, 0.40, format(round(D["cone"][key]["area_m2"], -2), ",") + " m²", size=22, bold=True, color=col,
               align=CENTER, font=SANS)
        d.text(sh, x, 2.12 + cs + 0.44, cs, 0.26, "of hover points worth a look", size=11, italic=True, color=GRAY, align=CENTER)
    ky = 5.42
    d.line(sh, 8.16, ky + 0.13, 8.50, ky + 0.13, color=RED, width=2.25, arrow=True)
    d.text(sh, 8.60, ky, 4.4, 0.26, "the person, walking at 1.4 m/s", size=11.5)
    d.line(sh, 8.16, ky + 0.43, 8.50, ky + 0.43, color=BLACK, width=2.25)
    d.text(sh, 8.60, ky + 0.30, 4.4, 0.26, "separation d′ = 3: a look pays inside this line", size=11.5)
    d.line(sh, 8.16, ky + 0.73, 8.50, ky + 0.73, color=GRAY, width=1.25, dash=True)
    d.text(sh, 8.60, ky + 0.60, 4.4, 0.26, "no hover within 30 m, no look beyond 150 m", size=11.5)
    d.rect(sh, 8.16, ky + 0.96, 0.34, 0.16, fill=BLUE)
    d.text(sh, 8.60, ky + 0.90, 4.4, 0.26, "darker: one look tells more (up to 0.5 nats)", size=11.5)
    d.source(sh, "Source: campaign A, %s scored renders of %d people (here camera 20° up, eyes 24 or more pixels apart; at 150° a face "
                 "is found in %.0f%% of renders). Cones: report Fig. 2, drone 20 m up"
             % (n("fitrows"), P["people"], 100 * P["face_found"][-1]))
    d.notes(s, "This is the main physical idea in the project. Along the top are four renders of the same synthetic person as "
               "the camera moves around their head. Under each one is the score the face network gives against the reference "
               "photo, in units of how much strangers' scores spread out. Face-on it's about 11, which is a very clear match. By"
               " 105 degrees it's down to about 4, and from behind the network can't find a face at all. The plot shows the same"
               " thing averaged over all 29 people we rendered, with the sensor model we fitted drawn as the line. What that "
               "means for the drone is on the right. If you shade every hover point where a look is worth taking, you get a cone"
               " in front of the person's face, and it moves with them as they walk. At midday in calm air that cone is big. At "
               "dusk in a 10 metre per second wind it shrinks to about a twenty-fifth of the size.")
    return s


# ---------------------------------------------------------------- 4: the loop

def slide_loop(prs):
    s = d.content_slide(prs, "Detect, Fly to the Front, Look, Update",
                        "The wide camera finds people, the planner buys the most information per second, each look updates the belief")
    sh = s.shapes
    d.header_bar(sh, X0, HEAD_Y, FULL, "One Cycle of the Search, Repeated Until One Answer Passes 99%")
    cw, gap, top = 2.35, 0.25, 1.92
    xs = [X0 + i * (cw + gap) for i in range(5)]
    names = ["Wide camera + detector", "Belief", "Planner", "Quadrotor", "Zoom camera + face network"]
    says = ["where people are", "who is who, and where", "where to fly and look", "flies there, in wind", "who a person is"]
    models = ["a law for the probability of a box", "Bayes’ rule, people moving as Markov chains", "information roadmap: entropy reduction per second",
              "Newton–Euler dynamics, cascaded control", "a law for the score z, separation d′"]
    ih = 1.76
    for i, x in enumerate(xs):
        oval(sh, x, top, str(i + 1), w=0.46, h=0.36, size=14)
        d.text(sh, x + 0.52, top + 0.02, cw - 0.52, 0.34, names[i], size=12.5, bold=True, anchor=MIDDLE)
        d.rect(sh, x, top + 0.46, cw, ih, fill=None, line=MID, width=0.75)
        d.text(sh, x, top + 0.46 + ih + 0.06, cw, 0.30, says[i], size=13, bold=True, color=(RED if i in (0, 4) else BLUE if i in (2, 3) else BLACK),
               align=CENTER)
        d.text(sh, x, top + 0.46 + ih + 0.36, cw, 0.50, models[i], size=11, italic=True, color=GRAY, align=CENTER)
        if i < 4:
            arrow_right(sh, x + cw + 0.02, top + 0.46 + ih / 2 - 0.13, w=0.21, h=0.26)
    iy = top + 0.46
    pic(sh, "wide.jpg", xs[0], iy, w=cw)
    # belief: the hypotheses as bars (the state after the fourth look at the missing person in the search shown later)
    Bf = D["belief"]
    rows = [("not on the island", Bf["pi0"], BLACK), ("not yet seen", Bf["unseen"], GRAY), ("tracked person", Bf["tracks"][0], RED)]
    assert len(Bf["tracks"]) == 1 and abs(sum(v for _, v, _ in rows) - 1.0) < 0.002, Bf
    d.text(sh, xs[1], iy + ih - 0.30, cw, 0.24, "at %.0f s of the search shown later" % Bf["t"], size=9.5, italic=True, color=GRAY, align=CENTER)
    for j, (lab, val, col) in enumerate(rows):
        y = iy + 0.16 + j * 0.42
        d.text(sh, xs[1] + 0.06, y, 1.18, 0.28, lab, size=10.5, anchor=MIDDLE)
        bar(sh, xs[1] + 1.22, y + 0.04, 0.66, 0.20, val, color=col)
        d.text(sh, xs[1] + 1.88, y, 0.46, 0.28, "%.0f%%" % (100 * val) if val >= 0.01 else "<1%", size=10.5, bold=True, color=col, font=SANS,
               anchor=MIDDLE, align=RIGHT, margin=0.02)
    eq(sh, "rate", xs[2], iy, scale=0.78, w=cw, h_box=ih)
    pic(sh, "cone_midday.png", xs[3] + (cw - ih) / 2 + 0.03, iy + 0.03, w=ih - 0.06)
    hx = xs[3] + (cw - ih) / 2
    poly(sh, [(hx + 0.18, iy + 1.55), (hx + 0.55, iy + 1.18), (hx + 1.02, iy + 1.28), (hx + 1.36, iy + 0.90)], color=BLACK, width=1.5, dash=True)
    d.rect(sh, hx + 1.30, iy + 0.83, 0.13, 0.13, fill=BLACK, shape=MSO_SHAPE.OVAL)
    half = (cw - 0.06) / 2
    pic(sh, "zoom_match.jpg", xs[4], iy + (ih - half) / 2, w=half)
    pic(sh, "reference.jpg", xs[4] + half + 0.06, iy + (ih - half) / 2, w=half)
    d.text(sh, xs[4], iy + (ih - half) / 2 + half + 0.02, half, 0.22, "look", size=10, italic=True, color=GRAY, align=CENTER)
    d.text(sh, xs[4] + half + 0.06, iy + (ih - half) / 2 + half + 0.02, half, 0.22, "photo", size=10, italic=True, color=GRAY, align=CENTER)
    # the return path: a look feeds the belief
    ry = top + 0.46 + ih + 0.98
    d.line(sh, xs[4] + cw / 2, ry - 0.10, xs[4] + cw / 2, ry + 0.16, color=BLACK, width=1.5)
    d.line(sh, xs[1] + cw / 2, ry + 0.16, xs[4] + cw / 2, ry + 0.16, color=BLACK, width=1.5)
    d.line(sh, xs[1] + cw / 2, ry + 0.16, xs[1] + cw / 2, ry - 0.10, color=BLACK, width=1.5, arrow=True)
    d.line(sh, xs[0] + cw / 2, ry - 0.10, xs[0] + cw / 2, ry + 0.16, color=BLACK, width=1.5)
    d.line(sh, xs[0] + cw / 2, ry + 0.16, xs[1] + cw / 2, ry + 0.16, color=BLACK, width=1.5)
    d.text(sh, xs[2], ry + 0.19, cw * 2 + gap, 0.26, "each detection and each score updates the belief", size=11.5, italic=True, align=CENTER)
    # how it ends
    ey = 6.10
    d.text(sh, X0, ey, 1.6, 0.56, "The search ends when", size=13, bold=True, anchor=MIDDLE)
    ends = [("one person reaches 99%: named", RED, WHITE), ("“not on the island” reaches 99%", BLACK, WHITE), ("30 minutes pass: undecided", LIGHT, INK)]
    ew = (FULL - 1.75 - 2 * 0.2) / 3
    for i, (lab, fill, col) in enumerate(ends):
        d.box_text(sh, X0 + 1.75 + i * (ew + 0.2), ey + 0.06, ew, 0.44, lab, fill=fill, color=col, size=13, bold=True)
    d.source(sh, "Source: report Section 2 (Fig. 1). Step 3 maximises information per second over roadmap paths that may end in one look; "
                 "the same code runs with sensors drawn from the laws and with rendered frames")
    d.notes(s, "Here's how the whole search fits together. It's a cycle of five steps that keeps repeating. First, the wide "
               "camera and the detector tell us where people are. Second, we keep a belief about the missing person, with three "
               "possibilities: they're one of the people we're tracking, they're someone we haven't seen yet, or they aren't on "
               "the island at all. The bars show that belief late in the search you're about to see. Third, the planner picks "
               "the flight path that should teach us the most per second. Formally that's the largest expected drop in entropy "
               "per second, and in practice it usually means flying around to the front of somebody's face. Fourth, the "
               "quadrotor model flies that path, wind included. And fifth, the zoom camera takes a look, the face network scores"
               " it, and we update the belief with Bayes' rule. We stop when one answer reaches 99 percent, which can be a "
               "specific person or “not on the island”. If neither happens in 30 minutes, the search is undecided.")
    return s


# ---------------------------------------------------------------- 5: the two sensor laws

def _phi(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def slide_sensors(prs):
    s = d.content_slide(prs, "Two Neural Networks as Two Sensors",
                        "Each network gets a measurement law with a named term per dependence, fitted to %s face renders and %s "
                        "wide frames" % (n("fitrows"), n("fitdetframes")))
    sh = s.shapes
    pw = 6.25
    xl, xr = X0, X0 + pw + 0.25
    d.header_bar(sh, xl, HEAD_Y, pw, "Person Detector (YOLOX) as a Detection Sensor")
    d.header_bar(sh, xr, HEAD_Y, pw, "Face Network (ArcFace) as an Identification Sensor")
    eq(sh, "pd", xl, 1.86, scale=1.0, w=pw, h_box=0.62)
    eq(sh, "dprime", xr, 1.86, scale=1.0, w=pw, h_box=0.62)

    # left: P_D against the person's height in pixels
    p = d.Plot(sh, xl + 0.85, 2.78, 2.55, 1.62, xlim=(0, 30), ylim=(0, 1))
    p.axes(xticks=[0, 10, 20, 30], yticks=[0, 0.5, 1], xlabel="Person’s height in the frame, pixels", ylabel="P(detected)", size=9.5)
    h50, ah = float(n("hfifty")), float(n("ah"))
    hs = [0.5 + 0.25 * i for i in range(119)]
    curve(sh, p, hs, [_phi(ah * math.log(h / h50)) for h in hs], color=BLACK, width=2.25)
    d.line(sh, p.px(h50), p.py(0), p.px(h50), p.py(0.5), color=RED, width=1.0, dash=True)
    d.line(sh, p.px(0), p.py(0.5), p.px(h50), p.py(0.5), color=RED, width=1.0, dash=True)
    d.text(sh, p.px(h50) + 0.08, p.py(0.5) + 0.02, 1.6, 0.44, ["half are found at", [("%s pixels" % n("hfifty"), {"bold": True, "italic": False, "font": SANS})]],
           size=10.5, italic=True, color=RED)
    tx = xl + 3.72
    d.text(sh, tx, 2.66, 2.5, 0.26, "What each term carries", size=12, bold=True)
    for j, (sym, what) in enumerate((("h", "size: range, elevation, share in view"), ("C", "contrast left after fog"), ("dusk", "less light"))):
        chip(sh, tx, 2.98 + j * 0.50, 0.52, sym, fill=BLACK, color=WHITE, bold=True, h=0.38)
        d.text(sh, tx + 0.60, 2.98 + j * 0.50, 1.95, 0.38, what, size=11, anchor=MIDDLE)

    # right: the two score distributions, d' apart
    q = d.Plot(sh, xr + 0.55, 2.78, 3.0, 1.62, xlim=(-3.5, 10), ylim=(0, 1.15))
    d.line(sh, q.x, q.y + q.h, q.x + q.w, q.y + q.h, color=BLACK, width=1.0)
    for t in (0, 3, 6, 9):
        d.line(sh, q.px(t), q.y + q.h, q.px(t), q.y + q.h + 0.05, width=0.75)
        d.text(sh, q.px(t) - 0.3, q.y + q.h + 0.06, 0.6, 0.22, str(t), size=9.5, bold=True, align=CENTER)
    d.text(sh, q.x, q.y + q.h + 0.30, q.w, 0.26, "Score z, in units of the strangers’ spread", size=10.5, italic=True, align=CENTER)
    zs = [-3.5 + 0.1 * i for i in range(136)]
    dm = 6.0
    curve(sh, q, zs, [math.exp(-0.5 * z * z) for z in zs], color=GRAY, width=2.0)
    curve(sh, q, zs, [math.exp(-0.5 * (z - dm) ** 2) for z in zs], color=RED, width=2.25)
    d.text(sh, q.px(0) - 0.6, q.py(1.0) - 0.26, 1.2, 0.24, "a stranger", size=10.5, italic=True, color=GRAY, align=CENTER)
    d.text(sh, q.px(dm) - 0.9, q.py(1.0) - 0.26, 1.8, 0.24, "the missing person", size=10.5, italic=True, color=RED, align=CENTER)
    d.line(sh, q.px(0), q.py(0.42), q.px(dm), q.py(0.42), color=BLACK, width=1.25, arrow=True)
    d.text(sh, q.px(dm / 2) - 0.4, q.py(0.42) - 0.27, 0.8, 0.24, "d′", size=12, italic=True, bold=True, align=CENTER)
    tx = xr + 3.72
    d.text(sh, tx, 2.66, 2.5, 0.26, "What each factor carries", size=12, bold=True)
    for j, (sym, what) in enumerate((("res", "eye pixels: range, smear from motion and wind"), ("pose", "angle and height off the face"),
                                     ("C, light", "fog, dusk, sun direction"), ("walk", "a walking person"))):
        chip(sh, tx, 2.98 + j * 0.42, 0.74, sym, fill=BLACK, color=WHITE, bold=True, h=0.34, size=10)
        d.text(sh, tx + 0.80, 2.98 + j * 0.42, 1.75, 0.34, what, size=10.5, anchor=MIDDLE)

    # the tests, set before the campaigns were run
    vy = 5.06
    d.line(sh, xl, vy - 0.12, xl + pw, vy - 0.12, color=MID, width=0.75)
    d.line(sh, xr, vy - 0.12, xr + pw, vy - 0.12, color=MID, width=0.75)
    d.box_text(sh, xl, vy, 1.45, 0.92, [[(n("fitdetcellsok"), {"size": 26}), (" of " + n("fitdetcells"), {"size": 13})], [("cells within 0.1", {"size": 10.5, "bold": False})]],
               fill=RED, color=WHITE, bold=True, font=SANS)
    d.text(sh, xl + 1.58, vy, pw - 1.58, 0.92,
           [[("Fails our 90% test. ", {"bold": True, "color": RED}),
             ("Right in %s of the %s cells where it says under 0.1 or over 0.9, but the people of one frame are found or missed together. "
              "In the searches it is too hopeful: at 10 pixels %.0f%% are found where it says %.0f%%"
              % (n("fitdetsureok"), n("fitdetsure"), 100 * float(n("detsearchten")), 100 * float(n("detlawten"))), {})]], size=12, anchor=MIDDLE)
    d.box_text(sh, xr, vy, 1.45, 0.92, [[(n("fitfacecellsok"), {"size": 26}), (" of " + n("fitfacecells"), {"size": 13})], [("cells within 20%", {"size": 10.5, "bold": False})]],
               fill=BLUE, color=WHITE, bold=True, font=SANS)
    d.text(sh, xr + 1.58, vy, pw - 1.58, 0.92,
           [[("Passes. ", {"bold": True, "color": BLUE}),
             ("The renders changed the law twice: identity survives past profile (usable to about 105°), and resolution follows the "
              "size of the head. Faces lose little to fog, so fog limits the search through detection", {})]], size=12, anchor=MIDDLE)
    d.text(sh, X0, 6.16, FULL, 0.56,
           [[("One look cannot decide: ", {"bold": True}),
             ("%s%% of looks are modelled as garbage (wrong head, corrupted frame), which caps what any single score can prove"
              % ("%g" % (100 * float(n("epsout")))), {})]], size=13, align=CENTER, anchor=MIDDLE)
    d.source(sh, "Source: sim/data/sensor_fit.json, report Sections 2.3, 2.4 and 5.1. Campaign A: %s scored face renders; campaign B: %s "
                 "people in %s wide frames. Both acceptance tests were set before the renders were made"
             % (n("fitrows"), n("fitdetrows").replace("2757", "2,757"), n("fitdetframes")))
    d.notes(s, "Now for the two networks themselves. Both are pretrained and we didn't retrain either one. We treat each as a "
               "sensor and give it a measurement model. On the left is the detector, YOLOX. Its model is a detection probability"
               " that depends on how tall the person is in pixels, how much contrast is left after fog, and whether it's dusk. "
               "On the right is the face network, ArcFace. Its model is a Gaussian score. Strangers score around zero, the "
               "missing person scores higher by an amount we call d-prime, and d-prime is a product of factors for resolution, "
               "pose, fog, light and walking. We fitted both to rendered images, and we wrote down a pass or fail test for each "
               "before making the renders. The face model passes, with 284 of 288 cells inside 20 percent. The detection model "
               "doesn't pass, and we'd rather say that plainly. It handles the clearly easy and clearly hard cases, but in "
               "between, the people in one frame tend to be found or missed together, and a separate probability per person "
               "can't capture that. One more thing: we assume 2 percent of looks are garbage, like the wrong head or a corrupted"
               " frame. That matters on the next slide.")
    return s


# ---------------------------------------------------------------- 6: the analysis

def slide_theory(prs):
    s = d.content_slide(prs, "What the Models Imply",
                        "From the models alone: where a look works, how many looks it takes, and how many people any policy must "
                        "examine")
    sh = s.shapes
    d.header_bar(sh, X0, HEAD_Y, FULL, "Four Results Derived From the Models, Each Checked Against the Simulation Code")
    rows = [
        ("A look pays only inside a cone of known reach",
         "the cone is star-shaped about the face; wind and light enter through A, walking speed through B", "reach",
         "%s m → %s m" % (n("reachresmiddaycalm"), n("reachresduskwind")), "midday in calm air, then dusk in 10 m/s wind", BLUE, 0.95),
        ("One look can never decide: at least two are needed",
         "garbage looks cap every score’s likelihood ratio at %s, whatever the separation" % n("lmax"), "kmin",
         "K = %s" % n("kmin"), "the planner takes %s on average" % n("lookstargetsixteen"), BLUE, 0.80),
        ("Any policy must examine about half the crowd",
         "the wide camera shows where people are, not who; p is the share of searches that name the person", "order",
         "%s of 16" % n("leastpeoplesixteen"), "the planner examines %s" % n("peoplesixteen"), BLUE, 0.95),
        ("At dusk there is a wind it can fly in but not identify in",
         "from the closest legal hover point the separation falls below 3 for anybody who walks", "wind",
         "%.0f to %.0f m/s" % (float(n("wtrue")), float(n("vtop"))), "no legal look, yet within the flight envelope", RED, 0.80),
    ]
    y, rh = 1.90, 1.18
    for i, (claim, why, name, value, label, col, sc) in enumerate(rows):
        oval(sh, X0, y + 0.30, "%02d" % (i + 1))
        d.text(sh, 1.12, y + 0.14, 5.25, 0.36, claim, size=15, bold=True)
        d.text(sh, 1.12, y + 0.52, 5.25, 0.50, why, size=11.5, italic=True, color=GRAY)
        eq(sh, name, 6.55, y, scale=sc, w=3.55, h_box=rh - 0.06)
        d.text(sh, 10.25, y + 0.14, 2.79, 0.42, value, size=21, bold=True, color=col, font=SANS, align=CENTER)
        d.text(sh, 10.25, y + 0.58, 2.79, 0.44, label, size=11, italic=True, color=GRAY, align=CENTER)
        d.line(sh, X0, y + rh - 0.04, X0 + FULL, y + rh - 0.04, color=MID, width=0.75)
        y += rh
    d.source(sh, "Source: report Section 3 (Propositions 1 to 3, proofs in Appendix A). Reach is the closed form without haze; the exact "
                 "reach at midday is %s m" % n("reachmiddaycalm"))
    d.notes(s, "Once we have the sensor models, we can work some things out on paper before running any searches. This is the "
               "analysis part of the project, and there are four results. The first is the cone from two slides ago. We get a "
               "formula for how far it reaches, and that reach goes from about 750 metres at midday in calm air down to 66 "
               "metres at dusk in wind. The second is that one look is never enough. Because some looks are garbage, a single "
               "score can only raise the odds by a factor of about 500, and a newly detected person starts under 3 percent. So "
               "naming someone takes at least two looks, and our planner averages 2.3. The third is a lower bound for any search"
               " strategy at all. The wide camera shows where people are but not who they are, so on average you have to examine"
               " about half the crowd. For 16 people that's 8.3, and our planner examines 9.1. The fourth surprised us a little."
               " At dusk there's a range of wind, about 17 to 23 metres per second, where the drone can still fly but can't "
               "identify anyone who's walking. We checked each formula against the simulation code.")
    return s


# ---------------------------------------------------------------- 7: one search

def _z(v):
    return ("z = %.1f" % v).replace("-", "−")


def slide_search(prs):
    R, L = D["run"]["result"], D["looks"]
    s = d.content_slide(prs, "One Search, Start to Finish",
                        "Unreal renders each frame and the two networks score it: the missing person is named after %.0f s and %d looks"
                        % (R["time"], R["looks"]))
    sh = s.shapes
    d.header_bar(sh, X0, HEAD_Y, FULL, "One Rendered Search, a Trial Before the Ten Planned Ones: %d People Walking, Midday, Calm Air" % R["n"])
    cw, gap, ih = 3.0, 0.25, 2.25
    xs = [X0 + i * (cw + gap) for i in range(4)]
    tl = D["run"]["target_looks"]
    heads = [("%.0f s" % D["wide"]["t"], "Detect"), ("%.0f s" % L["stranger"]["t"], "Rule out a stranger"),
             ("%.0f s" % L["noface"]["t"], "No face, no evidence"), ("%.0f s" % tl[0]["t"], "Five looks in %.0f s" % (tl[-1]["t"] - tl[0]["t"]))]
    for x, (when, what) in zip(xs, heads):
        d.box_text(sh, x, 1.88, 0.72, 0.32, when, fill=BLACK, color=WHITE, size=12, bold=True, font=SANS)
        d.text(sh, x + 0.80, 1.88, cw - 0.80, 0.32, what, size=13.5, bold=True, anchor=MIDDLE)
    iy = 2.30
    pic(sh, "wide.jpg", xs[0], iy, w=cw, frame=MID)
    marks = [(_z(L["stranger"]["z"]), BLACK), ("no score", BLACK), (_z(tl[0]["z"]), RED)]
    for x, name, (lab, fill) in zip(xs[1:], ("zoom_stranger.jpg", "zoom_noface.jpg", "zoom_match.jpg"), marks):
        pic(sh, name, x, iy, w=ih, frame=(RED if "match" in name else MID))
        d.box_text(sh, x, iy + ih - 0.34, 1.02, 0.34, lab, fill=fill, color=WHITE, size=13, bold=True, font=SANS)
    cy = iy + ih + 0.10
    d.text(sh, xs[0], cy, cw, 0.80, [[("The detector boxes %d people. " % D["wide"]["boxes"], {"bold": True}),
                                      ("Each becomes a track that starts at %.1f%%" % (100 * D["wide"]["prior_track"]), {})]], size=12)
    d.text(sh, xs[1], cy, cw, 0.80, [[("Ruled out. ", {"bold": True}),
                                      ("A match would score about %.0f. This person’s probability falls from %.1f%% to %.2f%%"
                                       % (L["stranger"]["d_model"], 100 * L["stranger"]["weight_before"], 100 * L["stranger"]["weight_after"]), {})]],
           size=12)
    d.text(sh, xs[2], cy, cw, 0.80, [[("Leaves hide the head. ", {"bold": True}),
                                      ("From %.0f m no face is found, so the belief does not move" % L["noface"]["range_m"], {})]], size=12)
    # the probability of that person: before the first look, then after each of the five
    bx, bw, by0, bh = xs[3], 0.44, cy + 0.04, 1.00
    d.line(sh, bx, by0 + bh, bx + cw, by0 + bh, color=BLACK, width=1.0)
    d.line(sh, bx, by0 + bh * (1 - 0.99), bx + cw, by0 + bh * (1 - 0.99), color=RED, width=1.0, dash=True)
    steps = [tl[0]["weight_before"]] + [t["weight_after"] for t in tl]
    for j, v in enumerate(steps):
        x = bx + 0.06 + j * (bw + 0.05)
        last = j == len(steps) - 1
        d.rect(sh, x, by0 + bh * (1 - v), bw, max(bh * v, 0.015), fill=(RED if last else GRAY))
        d.text(sh, x - 0.06, by0 + bh + 0.02, bw + 0.12, 0.22, "%.0f%%" % (100 * v) if v < 0.985 else "99%", size=10, bold=True, font=SANS,
               align=CENTER, color=(RED if last else INK), margin=0)
    d.text(sh, bx, by0 + bh + 0.26, cw, 0.44, [[("Named at %.0f s. " % R["time"], {"bold": True, "color": RED}),
                                               ("That person’s probability before, then after each look", {})]], size=12)
    # the whole search on one line
    ty = 6.42
    x0, x1 = X0 + 1.55, xs[2] + cw
    d.text(sh, X0, ty - 0.30, 1.5, 0.58, ["All %d looks" % R["looks"], [("on a time line", {"size": 10.5, "bold": False, "italic": True, "color": GRAY})]],
           size=12, bold=True, anchor=MIDDLE)
    d.line(sh, x0, ty, x1, ty, color=BLACK, width=1.0)
    span = R["time"]
    for lk in D["all_looks"]:
        x = x0 + (x1 - x0) * lk["t"] / span
        col = RED if lk["target"] else GRAY
        if lk["scored"]:
            d.rect(sh, x - 0.03, ty - 0.20, 0.06, 0.40, fill=col)
        else:
            d.rect(sh, x - 0.03, ty - 0.20, 0.06, 0.40, fill=WHITE, line=GRAY, width=1.0)
    d.text(sh, x0 - 0.3, ty + 0.22, 0.6, 0.22, "0 s", size=10, align=CENTER, font=SANS)
    d.text(sh, x1 - 0.4, ty + 0.22, 0.8, 0.22, "%.0f s" % span, size=10, align=CENTER, font=SANS)
    d.text(sh, x0 + 0.4, ty + 0.22, x1 - x0 - 0.8, 0.24,
           [[("▮", {"color": GRAY, "font": SANS}), (" a stranger    ", {}), ("▯", {"color": GRAY, "font": SANS}), (" no face found    ", {}),
             ("▮", {"color": RED, "font": SANS}), (" the missing person (first detected at %.0f s, first looked at %.0f s)" % (R["t_seen"], R["t_look"]), {})]],
           size=10.5, italic=True, align=CENTER)
    d.source(sh, "Source: run %s (sim/data/closed_loop/). A trial search before the ten planned ones; faster than 94%% of the model’s "
                 "own searches on this crowd" % RUN)
    d.notes(s, "Let's walk through one actual search, with Unreal rendering every frame and the two real networks processing "
               "them. This was a trial run before our ten planned searches, and it's a fast one. Two seconds in, the detector "
               "has boxed three people, and each becomes a track at about 3 percent. At 64 seconds the drone has flown around to"
               " the front of one of them. The score is about minus one, where a match would give around eight, so that person "
               "is pretty much ruled out. At 148 seconds leaves are hiding the person's head, the network finds no face, and the"
               " belief doesn't move. The missing person was actually detected at 10 seconds, but the drone didn't get around to"
               " looking at them until 211. Then it takes five looks in 13 seconds and the probability climbs from 6 percent to "
               "99. Notice that the third look drops it from 74 to 65, because that score came back low. That's “one look is "
               "never enough” showing up in practice.")
    return s


# ---------------------------------------------------------------- 8: the video

def slide_video(prs):
    s = d.content_slide(prs, "The Search on the Operator’s Screen",
                        "Every image is a frame the networks processed; every number is from the run log; the drone is simulated, not drawn")
    sh = s.shapes
    w, h = 9.72, 5.47
    x, y = (13.333 - w) / 2, 1.34
    posters = sorted(STILLS.glob("*.png")) if STILLS.exists() else []
    poster = next((p for p in posters if "match" in p.name), posters[len(posters) // 2] if posters else None)
    if VIDEO.exists():
        sh.add_movie(str(VIDEO), Inches(x), Inches(y), Inches(w), Inches(h), poster_frame_image=str(poster) if poster else None,
                     mime_type="video/mp4")
    elif poster is not None:
        sh.add_picture(str(poster), Inches(x), Inches(y), Inches(w), Inches(h))
    else:
        d.box_text(sh, x, y, w, h, "video: sim/ue/renders/video/%s.mp4" % RUN, fill=LIGHT, size=14, italic=True, color=GRAY)
    d.source(sh, "Source: sim/video/compose.py on the trial search of the last slide (not one of the ten planned). Map: OpenStreetMap and "
                 "lidar. Frames: Unreal Engine renders through the camera model")
    d.notes(s, "This is the video of that same search. It's 224 seconds squeezed into about two and a half minutes, so the "
               "flying is sped up and we pause on each look. A quick guide before I hit play. The strip along the top tells you "
               "which step the drone is in. On the left is the map with the drone's path, the people it's tracking, and the "
               "belief as bars. The grey rings and the red mark show where everyone really is, and the drone never gets to see "
               "those. In the middle is the wide camera with the detector's boxes, plus an enlarged view of whoever the drone is"
               " heading towards. At the bottom is the latest zoom look next to the reference photo, with its score plotted "
               "against the curves for a stranger and for a match. Watch for the drone flying around to the front of a person "
               "before each look.")
    return s


# ---------------------------------------------------------------- 9: against the baselines

def slide_planners(prs):
    s = d.content_slide(prs, "The Planner Against Simpler Rules",
                        "It names the person in %s%% of searches where they are present (median %s s); simpler rules rarely or never reach “not here”"
                        % (n("expnamedbase"), n("expmedianbase")))
    sh = s.shapes
    d.header_bar(sh, X0, HEAD_Y, 7.55, "Right Person Named by Time t, %s Crowds of 16 With the Person There" % n("exppresentbase"))
    d.header_bar(sh, 8.10, HEAD_Y, 4.94, "Says “Not on the Island” When the Person Is Absent")
    p = d.Plot(sh, 1.15, 1.98, 6.45, 3.72, xlim=(0, 1800), ylim=(0, 100))
    p.axes(xticks=[0, 300, 600, 900, 1200, 1500, 1800], yticks=[0, 25, 50, 75, 100], xlabel="Time since launch, s", ylabel="Searches, %", grid=True)
    style = {"route": (MID, 2.0, False), "nearest": (BLACK, 2.0, False), "nopredict": (BLUE, 1.25, True), "info": (BLUE, 2.75, False)}
    for key in ("route", "nearest", "nopredict", "info"):
        c = D["cdf"][key]
        col, wd, dash = style[key]
        xs, ys, k = [0.0], [0.0], 0
        for t in c["t"]:
            k += 1
            xs += [t, t]
            ys += [100.0 * (k - 1) / c["n"], 100.0 * k / c["n"]]
        xs.append(1800.0)
        ys.append(100.0 * k / c["n"])
        curve(sh, p, xs, ys, color=col, width=wd, dash=dash)
    lx, ly = p.px(820), p.py(47)
    legend = [("Information planner", BLUE, 2.75, False, n("expnamedbase"), n("expmedianbase")),
              ("same, no motion prediction", BLUE, 1.25, True, n("expnamednopredict"), n("expmediannopredict")),
              ("Nearest person first", BLACK, 2.0, False, n("expnamednearest"), n("expmediannearest")),
              ("Fixed lawnmower route", MID, 2.0, False, n("expnamedroute"), n("expmedianroute"))]
    d.rect(sh, lx - 0.08, ly - 0.36, 4.02, 1.86, fill=WHITE)
    d.text(sh, lx + 2.32, ly - 0.32, 0.8, 0.26, "named", size=10.5, italic=True, color=GRAY, align=RIGHT)
    d.text(sh, lx + 3.10, ly - 0.32, 0.8, 0.26, "median", size=10.5, italic=True, color=GRAY, align=RIGHT)
    for j, (name, col, wd, dash, share, med) in enumerate(legend):
        y = ly + j * 0.37
        d.line(sh, lx, y + 0.14, lx + 0.34, y + 0.14, color=col, width=wd, dash=dash)
        d.text(sh, lx + 0.40, y, 2.1, 0.28, name, size=11.5, bold=(j == 0), color=(BLUE if j < 2 else BLACK), anchor=MIDDLE)
        d.text(sh, lx + 2.32, y, 0.8, 0.28, share + "%", size=12, bold=True, font=SANS, align=RIGHT, anchor=MIDDLE, color=(BLUE if j < 2 else BLACK))
        d.text(sh, lx + 3.10, y, 0.8, 0.28, med + " s", size=12, bold=True, font=SANS, align=RIGHT, anchor=MIDDLE, color=(BLUE if j < 2 else BLACK))

    absent = int(n("exprunsbase")) - int(n("exppresentbase"))
    rows = [("Information planner", float(n("expabsentbase")), BLUE), ("Fixed lawnmower route", float(n("expabsentroute")), BLACK),
            ("Nearest person first", float(n("expabsentnearest")), BLACK)]
    y = 2.02
    for name, v, col in rows:
        d.text(sh, 8.10, y, 3.4, 0.28, name, size=13, bold=True, color=col)
        bar(sh, 8.10, y + 0.32, 3.55, 0.44, v / 100.0, color=col)
        d.text(sh, 11.72, y + 0.26, 1.32, 0.56, "%.0f%%" % v, size=24, bold=True, color=col, font=SANS, anchor=MIDDLE, align=RIGHT)
        y += 1.02
    d.text(sh, 8.10, y - 0.04, 4.94, 0.26, "share of the %d crowds without the person, within 30 minutes" % absent, size=11, italic=True, color=GRAY)
    d.rect(sh, 8.10, y + 0.38, 4.94, 1.10, fill=LIGHT)
    d.text(sh, 8.22, y + 0.40, 4.70, 1.06,
           [[("Too sure of it: ", {"bold": True, "color": RED}),
             ("of the %s times the planner says “not on the island”, the person is there %s times (%s%%, where the 99%% rule allows 1%%)"
              % (n("expsaidabsentbase"), n("expwrongabsentbase"), n("expsaidabsentwrongpctbase")), {})]], size=12.5, anchor=MIDDLE)
    d.text(sh, X0, 6.42, 7.55, 0.28, "Where both name the person, it is sooner than nearest-first in %s%% of crowds and than the route in %s%% (sign tests, p < 0.001)"
           % (n("pairsoonerpctnearest"), n("pairsoonerpctroute")), size=10, italic=True, color=GRAY, align=CENTER)
    d.source(sh, "Source: sim/data/experiments/ (sensors drawn from the fitted laws), %s random crowds of 16 per planner, midday, calm, clear. "
                 "A wrong person is named in %s of %s searches over all conditions"
             % (n("exprunsbase"), n("expwrongtotal"), n("exprunstotal").replace("4800", "4,800")))
    d.notes(s, "So how well does it work? We ran 300 random crowds of 16 people for each planner. These are the fast "
               "simulations, where sensor readings are drawn from our fitted models and nothing is rendered. When the person is "
               "there, our planner names them 97.5 percent of the time, with a median just under five minutes. The two simpler "
               "strategies, going to the nearest person first and flying a fixed lawnmower route, name them about 90 percent of "
               "the time and take three to four minutes longer. The bigger difference is on the right, in the 59 crowds where "
               "the person isn't there. Our planner covers the island and looks at everybody, so it reaches “not on the island” "
               "every time. The fixed route gets there in 8 percent of those crowds and nearest-first never does. There is a "
               "catch, though. The planner is too confident in that answer. Of the 65 times it said “not on the island”, the "
               "person was actually there 6 times. That's 9 percent, where a 99 percent stopping rule should allow 1. Also, "
               "turning off motion prediction only costs about 16 seconds, because at midday the cone is wide enough that aiming"
               " at where the face is now usually works.")
    return s


# ---------------------------------------------------------------- 10: conditions

def slide_conditions(prs):
    s = d.content_slide(prs, "What Hurts the Search, and Why",
                        "Wind alone costs 10 to 25 s, fog and dusk about 80 s each; dusk with 10 m/s wind breaks the search, as the cone predicts")
    sh = s.shapes
    d.header_bar(sh, X0, HEAD_Y, 7.05, "Extra Time to Name the Person on the Same Crowds, Median and 95% Interval")
    d.header_bar(sh, 7.60, HEAD_Y, 5.44, "Named, and “Not Here” Reached, % of Searches")
    rows = [("Wind 5 m/s", "windfive", BLACK), ("Wind 10 m/s", "windten", BLACK), ("Visibility 1 km", "haze", BLACK),
            ("Visibility 300 m", "fog", BLACK), ("Dusk", "dusk", BLACK), ("Dusk, wind 10 m/s", "duskwind", RED)]
    p = d.Plot(sh, 2.45, 2.00, 4.60, 3.90, xlim=(-50, 800), ylim=(0, len(rows)))
    d.line(sh, p.x, p.y + p.h, p.x + p.w, p.y + p.h, color=BLACK, width=1.0)
    for t in (0, 200, 400, 600, 800):
        d.line(sh, p.px(t), p.y + p.h, p.px(t), p.y + p.h + 0.05, width=0.75)
        d.text(sh, p.px(t) - 0.4, p.y + p.h + 0.06, 0.8, 0.22, "%+d" % t if t else "0", size=10, bold=True, align=CENTER)
    d.line(sh, p.px(0), p.y, p.px(0), p.y + p.h, color=MID, width=1.0, dash=True)
    d.text(sh, p.x, p.y + p.h + 0.30, p.w, 0.26, "Seconds more than at midday in calm, clear air", size=11, italic=True, align=CENTER)
    for j, (name, key, col) in enumerate(rows):
        yy = len(rows) - 0.5 - j
        m, lo, hi = float(n("pairextra" + key)), float(n("pairextralo" + key)), float(n("pairextrahi" + key))
        d.text(sh, X0, p.py(yy) - 0.16, 2.05, 0.32, name, size=12.5, bold=True, color=col, align=RIGHT, anchor=MIDDLE)
        p.whisker(m, yy, xerr=(lo, hi), color=(col if col == RED else GRAY), width=1.75)
        p.point(m, yy, color=col, r=0.085)
        d.text(sh, p.px(hi) + 0.10, p.py(yy) - 0.15, 1.1, 0.30, "%+.0f s" % m, size=13, bold=True, color=col, font=SANS, anchor=MIDDLE)
    d.text(sh, X0, 6.42, 7.05, 0.50,
           "Each condition changes the base (16 people, midday, calm, clear) and is compared with it crowd by crowd", size=10.5,
           italic=True, color=GRAY, align=CENTER)

    x0 = 7.60
    cols = [("named", 2.32), ("“not here” reached", 2.32)]
    lw = 5.44 - sum(w for _, w in cols)
    d.text(sh, x0 + lw, 1.84, cols[0][1], 0.26, cols[0][0], size=11, italic=True, color=GRAY, align=CENTER)
    d.text(sh, x0 + lw + cols[0][1], 1.84, cols[1][1], 0.26, cols[1][0], size=11, italic=True, color=GRAY, align=CENTER)
    crows = [("Base", "base"), ("Dusk", "dusk"), ("Dusk, wind 10", "duskwind"), ("32 people", "thirtytwo"), ("64 people", "sixtyfour")]
    y = 2.14
    for name, key in crows:
        named, here = float(n("expnamed" + key)), float(n("expabsent" + key))
        d.text(sh, x0, y, lw, 0.42, name, size=11.5, bold=True, anchor=MIDDLE, margin=0.02)
        for k, v in enumerate((named, here)):
            bxx = x0 + lw + k * cols[0][1] + 0.10
            col = RED if v < 70 else (BLUE if key == "base" else BLACK)
            bar(sh, bxx, y + 0.09, 1.35, 0.24, v / 100.0, color=col)
            d.text(sh, bxx + 1.38, y, 0.80, 0.42, ("%.1f%%" % v) if (k == 0) else ("%.0f%%" % v), size=12, bold=True, color=col, font=SANS,
                   anchor=MIDDLE, align=RIGHT, margin=0.02)
        y += 0.50
    d.rect(sh, x0, y + 0.14, 5.44, 1.86, fill=LIGHT)
    d.text(sh, x0 + 0.14, y + 0.18, 5.16, 1.78,
           [[("Why dusk with wind breaks. ", {"bold": True, "color": RED}),
             ("A long exposure in a shaking frame smears the eyes: the best legal look has d′ = %s where a look needs 3, and the "
              "cone shrinks from %s to %s m²" % (n("bestdduskwind"), n("areamiddaycalm"), n("areaduskwind").replace("1200", "1,200")), {})],
            [("Why large crowds break “not here”. ", {"bold": True, "color": RED}),
             ("The belief forgets whom it has examined, so with 32 or more people it cannot show in 30 minutes that everybody has been "
              "looked at", {})]], size=12, spacing=7, anchor=MIDDLE)
    d.source(sh, "Source: sim/data/experiments/, report Table 4. %s searches per condition; extra time over the crowds in which both name the "
                 "person (bootstrap). “Not here”: of the crowds without the person" % n("exprunsbase"))
    d.notes(s, "Next we looked at what makes the search harder. Every condition runs on the same 300 crowds as the base case, so"
               " we can compare crowd by crowd. Wind by itself costs very little, 10 to 25 seconds. It slows the drone down, but"
               " at midday it doesn't really change the cone. Thick fog and dusk each add about 80 seconds, for different "
               "reasons. Fog cuts the distance at which the detector finds people, and dusk shortens the reach of the cone. Put "
               "dusk together with a 10 metre per second wind and the search falls apart, which is what the analysis predicted. "
               "The camera needs a long exposure while the drone is being shaken, so the eyes smear, and the person gets named "
               "in fewer than half the searches. The table also shows bigger crowds. With 32 people the drone still names the "
               "person about 97 percent of the time, but it almost never gets to “not here”. Our belief doesn't remember who it "
               "has already examined, so it can't show in 30 minutes that everyone has been checked.")
    return s


# ---------------------------------------------------------------- 11: the rendered tier

def slide_rendered(prs):
    s = d.content_slide(prs, "Rendered Searches: %s of %s Right" % (n("loopright"), n("loopruns")),
                        "No wrong person named, one wrong “not on the island”, and times above the model’s median in %s of %s searches"
                        % (n("loopabovemedian"), n("loopplaced")))
    sh = s.shapes
    d.header_bar(sh, X0, HEAD_Y, 7.75, "Time to the Answer: Rendered Search (Dot) on %s Model Searches of the Same Crowd (Bar)" % n("loopdraws"), size=12)
    d.header_bar(sh, 8.30, HEAD_Y, 4.74, "What the Logs Explain")
    rows = D["loop"]
    p = d.Plot(sh, 3.00, 1.92, 4.90, 3.95, xlim=(0, 1500), ylim=(0, len(rows)))
    d.line(sh, p.x, p.y + p.h, p.x + p.w, p.y + p.h, color=BLACK, width=1.0)
    for t in (0, 300, 600, 900, 1200, 1500):
        d.line(sh, p.px(t), p.y + p.h, p.px(t), p.y + p.h + 0.05, width=0.75)
        d.text(sh, p.px(t) - 0.4, p.y + p.h + 0.06, 0.8, 0.22, str(t), size=10, bold=True, align=CENTER)
    d.text(sh, p.x, p.y + p.h + 0.30, p.w, 0.26, "Time to the answer, s", size=11, italic=True, align=CENTER)
    for j, r in enumerate(rows):
        yy = len(rows) - 0.5 - j
        what = "dusk" if r["light"] == "dusk" else ("visibility 1 km" if r["visibility"] < 5000 else "midday")
        lab = [("Crowd %d" % r["seed"], {"bold": True}), (", " + what + ("" if r["present"] else ", absent"), {})]
        d.text(sh, X0, p.py(yy) - 0.15, 2.61, 0.30, [lab], size=11, align=RIGHT, anchor=MIDDLE)
        if r["outcome"] == "right" and r["py_p10"] is not None:
            d.rect(sh, p.px(r["py_p10"]), p.py(yy) - 0.075, p.px(min(r["py_p90"], 1500)) - p.px(r["py_p10"]), 0.15, fill=MID)
            d.line(sh, p.px(r["py_p50"]), p.py(yy) - 0.13, p.px(r["py_p50"]), p.py(yy) + 0.13, color=BLACK, width=2.0)
        p.point(r["time"], yy, color=RED, r=0.095, hollow=(r["outcome"] != "right"))
        if r["outcome"] != "right":
            d.text(sh, p.px(r["time"]) + 0.14, p.py(yy) - 0.15, 2.0, 0.30, "wrong: “not here”", size=11, italic=True, color=RED, anchor=MIDDLE)
    d.text(sh, X0, 6.56, 7.75, 0.28,
           [[("●", {"color": RED, "font": SANS}), (" rendered search    ", {}), ("○", {"color": RED, "font": SANS}), (" wrong answer    ", {}),
             ("▬", {"color": MID, "font": SANS}), (" middle 80% of the model’s searches that end right    ", {}), ("┃", {"font": SANS}), (" their median", {})]],
           size=10.5, italic=True, align=CENTER)

    x0, w = 8.30, 4.74
    items = [("Crowd %s, wrong." % n("loopwrongseed"),
              "The missing person was in %s wide frames, mostly behind trees (%s detections where the law expects %s), and was never "
              "looked at. The model makes the same error on this crowd in %s of %s searches"
              % (n("loopwrongframes"), n("loopwrongdetected"), n("loopwronglaw"), n("loopwrongsame"), n("loopdraws")), RED),
             ("Crowd 7, slowest.", "The first look, at 104 s, took the person to 80%; the track was then dropped and the drone came back "
                                   "21 minutes later", RED),
             ("Slower overall.", "A median of %s times the model’s median. A score far above what the law promises counts for little: in "
                                 "crowd 8 the person scored 7.0 where the law said 3.7, and it took seven looks" % n("looptimeratio"), BLACK),
             ("As modelled.", "The detector finds %s%% as many people as the law expects; strangers score a mean of %s with spread %s over %s "
                              "looks; a face is found in %s of %s looks"
              % (n("loopdetshare"), n("loopstrangerz"), n("loopstrangersd"), n("loopstrangerlooks"), n("loopfaces"), n("looplooks")), BLUE)]
    y = 1.90
    for head, body, col in items:
        d.text(sh, x0, y, w, 1.06, [[(head + " ", {"bold": True, "color": col}), (body, {})]], size=12)
        d.line(sh, x0, y + 1.10, x0 + w, y + 1.10, color=MID, width=0.75)
        y += 1.20
    d.source(sh, "Source: sim/data/closed_loop/ (ten planned searches, Unreal Engine and both networks in the loop, 16 people), report Fig. 5. "
                 "%s of the %s that end right lie inside the model’s middle 80%%"
             % (n("loopinside"), n("loopplaced")))
    d.notes(s, "Everything on the last two slides tests the planner against its own sensor models, so the obvious worry is "
               "whether those models are right. To check, we ran ten full searches where Unreal renders every frame and the real"
               " networks process them. Each dot is one of those searches, and the bar behind it is where the middle 80 percent "
               "of the model's searches on the same crowd finish. The good news is that nine of the ten end with the right "
               "answer and the drone never names the wrong person. The less good news is that they're slower than the model "
               "says, typically by about one and a half times, and only five of the nine correct ones land inside the bar. Our "
               "target was all ten, so we missed it. The logs explain part of this. In crowd 4, the one wrong answer, the "
               "missing person spent most of the search behind trees and the drone never got a look at them. In crowd 7 the "
               "drone reached 80 percent on the right person with its first look, then lost the track and didn't come back for "
               "21 minutes. What did match is at the bottom: the detector finds 92 percent as many people as the model expects, "
               "and strangers' scores look the way the model says.")
    return s


# ---------------------------------------------------------------- 12: what is measured

def slide_measured(prs):
    s = d.content_slide(prs, "Measured, Modelled, Assumed",
                        "The sensor laws and ten searches rest on rendered images; the headline rates come from the fitted laws")
    sh = s.shapes
    cw, gap = 4.08, 0.255
    cols = [
        ("Rendered Images, Real Networks", BLUE,
         [(n("fitrows"), "face renders scored by the face network (29 people)"),
          (n("fitdetrows").replace("2757", "2,757"), "people in %s wide frames run through the detector" % n("fitdetframes")),
          ("10", "full searches: %s zoom looks, and a person in a wide frame %s times" % (n("looplooks"), n("loopdetframes"))),
          (n("sightagree") + "%", "of %s sight lines agree between the Python world and the render" % n("sightpairs").replace("2000", "2,000"))]),
        ("Simulated From the Fitted Laws", BLACK,
         [(n("exprunstotal").replace("4800", "4,800"), "searches: every rate and time on the two results slides"),
          ("16", "conditions of 300 random crowds each"),
          ("5 ms", "quadrotor dynamics with wind and gusts, flown in every search"),
          ("Markov", "people walk the mapped paths; the drone knows the statistics, not the routes")]),
        ("Assumed, Not Measured", RED,
         [("1 and 8 ms", "exposure times, and the shake of the line of sight: they decide how hard dusk and wind are"),
          (n("gwalk"), "score factor for a walking person; the planned searches measure %s" % n("fitwalkfactor")),
          ("%g%%" % (100 * float(n("epsout"))), "share of looks that are garbage"),
          ("0", "real drones, cameras or people: synthetic faces are the best case for a face network")]),
    ]
    for i, (head, col, items) in enumerate(cols):
        x = X0 + i * (cw + gap)
        d.header_bar(sh, x, HEAD_Y, cw, head)
        y = 1.92
        for big, small in items:
            d.text(sh, x, y, 1.42, 0.92, big, size=(20 if len(big) < 7 else 15), bold=True, color=col, font=SANS, align=RIGHT, anchor=MIDDLE, margin=0.02)
            d.text(sh, x + 1.54, y, cw - 1.54, 0.92, small, size=12, anchor=MIDDLE)
            d.line(sh, x, y + 1.00, x + cw, y + 1.00, color=MID, width=0.75)
            y += 1.08
    d.text(sh, X0, 6.32, FULL, 0.56,
           [[("The map and the two networks are real ", {"bold": True}),
             ("(OpenStreetMap and the city’s lidar; pretrained YOLOX and ArcFace, unchanged). ", {}),
             ("The drone, cameras, people and faces are simulated: ", {"bold": True}),
             ("the rendered tier is the study’s check on itself", {})]],
           size=13, align=CENTER, anchor=MIDDLE)
    d.source(sh, "Source: report Sections 4 and 5.4, sim/data/. Drag is set from the aircraft’s listed top speed; the ground is flat; "
                 "the drone guesses 30 people on the island and a prior of 0.2 that the person is not there")
    d.notes(s, "Since so much of this project is simulation, we wanted one slide that's clear about what each number rests on. "
               "The left column is the strongest evidence: rendered images run through the real pretrained networks. That's the "
               "face renders and wide frames we fitted the sensor models to, plus the ten full searches. The middle column is "
               "simulated from the fitted models. That's the 4,800 searches behind every rate and time on the two results "
               "slides, and they tell you how good the belief and planner are if the sensor models are right. The right column "
               "is what we simply assumed. The ones that matter most are the exposure times and the camera shake, because they "
               "decide how bad dusk and wind are. And to be clear about what's real: the map is real, and the two networks are "
               "the real pretrained ones. The drone, the cameras, the people and the faces are all simulated. We never flew a "
               "real drone or used a real photograph, and synthetic faces are probably the easiest case for a face network.")
    return s


# ---------------------------------------------------------------- 13: summary

def slide_summary(prs):
    s = d.content_slide(prs, "Finds the Person; “Not Here” Is the Weak Answer",
                        "A drone that plans where a face can be read finds one person in a walking crowd; its “not on the island” is less reliable")
    sh = s.shapes
    d.header_bar(sh, X0, HEAD_Y, 6.85, "What We Found")
    d.header_bar(sh, 7.40, HEAD_Y, 5.64, "Three Planners, 16 People")
    items = [
        [("Two networks became two sensor laws with a named term per dependence. The face law passes its test (", {}),
         ("%s of %s" % (n("fitfacecellsok"), n("fitfacecells")), {"bold": True, "color": BLUE, "font": SANS}), ("); the detection law does not (", {}),
         ("%s of %s" % (n("fitdetcellsok"), n("fitdetcells")), {"bold": True, "color": RED, "font": SANS}), (")", {})],
        [("The laws give closed forms: a face cone with a reach, at least ", {}), ("2 looks", {"bold": True, "color": BLUE, "font": SANS}),
         (" to name a person, at least ", {}), ("half the crowd", {"bold": True, "color": BLUE, "font": SANS}), (" examined by any policy", {})],
        [("The planner names the person in ", {}), (n("expnamedbase") + "%", {"bold": True, "color": BLUE, "font": SANS}),
         (" of simulated searches with the person there; with rendered frames ", {}), ("%s of %s" % (n("loopright"), n("loopruns")), {"bold": True, "color": BLUE, "font": SANS}),
         (" end right, ", {}), (n("looptimeratio") + " times", {"bold": True, "color": RED, "font": SANS}), (" slower than modelled", {})],
        [("“Not on the island” is the weak answer: wrong ", {}), (n("expsaidabsentwrongpctbase") + "%", {"bold": True, "color": RED, "font": SANS}),
         (" of the times it is given, and out of reach with 32 people or more", {})],
    ]
    y = 1.92
    for i, runs in enumerate(items):
        oval(sh, X0, y + 0.32, "%02d" % (i + 1))
        d.text(sh, 1.12, y + 0.04, 6.02, 1.02, [runs], size=14, anchor=MIDDLE)
        d.line(sh, X0, y + 1.14, X0 + 6.85, y + 1.14, color=MID, width=0.75)
        y += 1.22

    rows = [("Information planner", "base", BLUE), ("Nearest person first", "nearest", BLACK), ("Fixed lawnmower route", "route", BLACK)]
    x0 = 7.40
    heads = ["named", "median time", "“not here” reached"]
    cx = [x0 + 2.10, x0 + 3.28, x0 + 4.46]
    for h, x in zip(heads, cx):
        d.text(sh, x, 1.86, 1.18, 0.44, h, size=10.5, italic=True, color=GRAY, align=CENTER, anchor=MIDDLE)
    y = 2.36
    for name, key, col in rows:
        d.text(sh, x0, y, 2.08, 0.86, name, size=13, bold=True, color=col, anchor=MIDDLE)
        vals = [n("expnamed" + key) + "%", n("expmedian" + key) + " s", n("expabsent" + key) + "%"]
        for v, x in zip(vals, cx):
            d.box_text(sh, x + 0.05, y + 0.08, 1.08, 0.70, v, fill=(PALE_BLUE if col == BLUE else LIGHT), color=col, size=17, bold=True, font=SANS)
        y += 0.94
    d.rect(sh, x0, y + 0.18, 5.64, 1.50, fill=LIGHT)
    d.text(sh, x0 + 0.14, y + 0.20, 5.36, 1.46,
           [[("Next: ", {"bold": True}),
             ("memory of who has been examined and of where people can hide; a campaign of walking people under a search’s angles "
              "and light; real photographs in place of synthetic faces", {})]], size=12.5, anchor=MIDDLE)
    d.source(sh, "Source: report Sections 5 and 6. Planner comparison: %s random crowds of 16 per planner, Python tier, midday, calm, clear"
             % n("exprunsbase"))
    d.notes(s, "To wrap up, there are four things we'd like you to take away. First, we turned two neural networks into two "
               "sensor models. The face model passes the test we set for it and the detection model doesn't. Second, those "
               "models give us closed-form results: the cone in front of the face, at least two looks to name someone, and about"
               " half the crowd examined by any strategy. Third, the planner built on that names the person in 97.5 percent of "
               "simulated searches and beats the two simpler strategies. With fully rendered frames, nine of ten searches end "
               "right, although about one and a half times slower than the model predicts. And fourth, the weak spot is “not on "
               "the island”. The drone is wrong 9 percent of the times it gives that answer, and with 32 or more people it can't"
               " reach it at all. So that's what we'd fix next, starting with a belief that remembers who it has already "
               "examined. After that we'd want to test on real photographs. Thanks, and we're happy to take questions.")
    return s


SLIDES = [slide_title, slide_problem, slide_cone, slide_loop, slide_sensors, slide_theory, slide_search, slide_video, slide_planners,
          slide_conditions, slide_rendered, slide_measured, slide_summary]
