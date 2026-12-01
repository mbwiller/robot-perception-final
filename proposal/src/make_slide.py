"""Build the one-slide proposal (16:9) with python-pptx, in the style of the one-pager.

    python3 make_slide.py            ->  ../FinalProjectProposal_Willer_Okafor.pptx

Needs python-pptx, pillow and the images written by make_figures.py (fig_slide.png) and
make_equations.py (eq_sensor.png, eq_planner.png). Numbers in the caption come from
figures/snapshot_meta.json.

Text is native and editable. Body lines are broken here, with the real font metrics, and stored as
soft line breaks in boxes a little wider than the column, with exact line spacing. The slide then
has the same line count in any viewer, so the equations and figure cannot be overrun by a re-wrap.
After editing a paragraph in PowerPoint, move its line breaks by hand (Shift+Enter).

Markup in the text below:  *italic*   _{subscript}   ~ (non-breaking space)
"""
import json
import pathlib

from PIL import Image, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from make_equations import BODY_PT, COLUMN_IN, EQUATIONS
from make_figures import SLIDE_FIG_W

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIG = ROOT / "figures"
OUT = ROOT / "FinalProjectProposal_Willer_Okafor.pptx"

FONT = "Palatino Linotype"                       # ships with Office on macOS and Windows
PANOSE = "02040502050505030304"
INK, GREY, ACCENT = "1A1A1A", "555555", "B31B1B"   # accent: the one-pager's heading colour

TITLE = "Finding One Face in a Crowd"
SUBTITLE = "Information-driven drone search for a missing person over Roosevelt Island"
AUTHORS = "Matthew Willer and Johnpaul Okafor"
COURSE = "CEE/MAE 5810 and ECE 5240 Robot Perception, Cornell Tech"
KIND = "Final project proposal, November 20, 2026"

# (heading, text) or ("eq", image name). Equation numbers are set in make_equations.py.
BODY = (
    ("Objective: classification.",
     "A drone tracks *N* pedestrians on the Cornell Tech campus and must decide which of them, if any, is a "
     "missing person, in the least time and with a bounded false-identification rate."),
    ("Robot and targets.",
     "A quadrotor with a zoom camera flies among buildings that block its path and view. Pedestrians follow "
     "a Markov motion model."),
    ("Sensor.",
     "The face-recognition CNN is the sensor. Its match score *z* for pedestrian *j* separates the missing "
     "person from a stranger by *d\u2032_{j}*:"),
    ("eq", "eq_sensor"),
    (None,
     "Here *n_{e}* is the number of pixels between the eyes, (*\u03b1*, *\u03b5*) the yaw and pitch of the view off "
     "the face, *\u03c4* the fog transmission and *\u03bd* the visible fraction. Wind, light and fog set the reach "
     "of a useful look (Fig.~1b)."),
    ("Active perception.",
     "Bayes\u2019 rule updates the belief over identities after each look. The next look maximizes expected "
     "entropy reduction *R_{j}* per unit time,"),
    ("eq", "eq_planner"),
    (None,
     "where *T* is the flight time and *t_{d}* the dwell, over the milestones of an information roadmap~[1]. "
     "A sequential test ends the search."),
    ("Analysis and evaluation.",
     "We will derive the reach of a useful look in closed form and a lower bound on the evidence any search "
     "must collect~[2], then test in an Unreal Engine~5 model of the island with a synthetic crowd and a "
     "pretrained face CNN~[3], against nearest-first and fixed-route search."),
)

CAPTION = ("Preliminary 2-D prototype on real campus geometry (map~\u00a9~OpenStreetMap), sensor parameters "
           "assumed. (a)~One planning step; shading shows the expected information of a look from each point. "
           "(b)~Edge of the region where *d\u2032*~\u2265~2 in three conditions. (c)~Medians: %d~s (ours), %d~s (nearest "
           "first), %d~s (fixed route).")

REFERENCES = ("[1]~S.~Ferrari and T.~A.~Wettergren, *Information-Driven Planning and Control*, MIT Press, 2021.~~~ "
              "[2]~A.~Wald, *Ann. Math. Statist.*~16, 1945.~~~ "
              "[3]~J.~Deng et al., \u201cArcFace,\u201d *CVPR*, 2019.")


# ---- text measurement and line breaking ------------------------------------------------------------
_FONT_DIRS = (pathlib.Path("/Applications/Microsoft PowerPoint.app/Contents/Resources/DFonts"),
              pathlib.Path("C:/Windows/Fonts"))
_FILES = {(False, False): "pala.ttf", (True, False): "palab.ttf", (False, True): "palai.ttf",
          (True, True): "palabi.ttf"}
_PX = 40.0                                        # measure at 40 px per point
_fonts = {}
SUB_SCALE = 0.66                                  # PowerPoint draws sub- and superscripts at about 2/3 size


def _font(bold, italic):
    key = (bool(bold), bool(italic))
    if key not in _fonts:
        for d in _FONT_DIRS:
            if (d / _FILES[key]).exists():
                _fonts[key] = ImageFont.truetype(str(d / _FILES[key]), int(100 * _PX))
                break
        else:
            raise SystemExit("Palatino Linotype not found; it ships with Microsoft Office.")
    return _fonts[key]


def width_pt(string, size, bold=False, italic=False, sub=False):
    """Advance width of a string in points."""
    return _font(bold, italic).getlength(string.replace("\u00a0", " ")) / (100 * _PX) * size * (SUB_SCALE if sub else 1.0)


def parse(markup, **base):
    """Markup -> list of (char, style). Style keys: bold, italic, sub, color."""
    out, italic, sub, i = [], False, False, 0
    while i < len(markup):
        c = markup[i]
        if c == "*":
            italic = not italic
        elif markup.startswith("_{", i):
            sub, i = True, i + 1
        elif c == "}" and sub:
            sub = False
        else:
            out.append(("\u00a0" if c == "~" else c, dict(base, italic=italic, sub=sub)))
        i += 1
    return out


def break_lines(chars, size, max_pt):
    """Greedy line breaking at spaces. Returns lines, each a list of (string, style) runs, and their widths."""
    words, cur = [], []
    for ch, st in chars:
        if ch == " ":
            if cur:
                words.append(cur)
            cur = []
        else:
            cur.append((ch, st))
    if cur:
        words.append(cur)

    def runs_of(word):
        runs = []
        for ch, st in word:
            if runs and runs[-1][1] == st:
                runs[-1][0] += ch
            else:
                runs.append([ch, st])
        return runs

    def w_of(runs):
        return sum(width_pt(s, size, st.get("bold"), st.get("italic"), st.get("sub")) for s, st in runs)

    space = width_pt(" ", size)
    lines, widths, line, lw = [], [], [], 0.0
    for word in words:
        runs = runs_of(word)
        ww = w_of(runs)
        if line and lw + space + ww > max_pt:
            lines.append(line); widths.append(lw)
            line, lw = [], 0.0
        if line:
            plain = dict(line[-1][1], bold=False, sub=False) if line[-1][1].get("bold") else dict(line[-1][1], sub=False)
            line.append([" ", plain]); lw += space
        line.extend(runs); lw += ww
    if line:
        lines.append(line); widths.append(lw)
    merged = []
    for line in lines:
        m = []
        for s, st in line:
            if m and m[-1][1] == st:
                m[-1][0] += s
            else:
                m.append([s, st])
        merged.append(m)
    return merged, widths


# ---- drawing helpers -------------------------------------------------------------------------------
def rgb(h):
    return RGBColor.from_string(h)


def add_run(p, string, size, color=INK, bold=False, italic=False, sub=False):
    r = p.add_run()
    r.text = string
    f = r.font
    f.name, f.size, f.bold, f.italic = FONT, Pt(size), bool(bold), bool(italic)
    f.color.rgb = rgb(color)
    rpr = r._r.get_or_add_rPr()
    if sub:
        rpr.set("baseline", "-25000")
    latin = rpr.find(qn("a:latin"))
    latin.set("panose", PANOSE); latin.set("pitchFamily", "18"); latin.set("charset", "0")
    return r


def textbox(slide, x, y, w, h, anchor=MSO_ANCHOR.TOP):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    return box, tf


def line_of_text(slide, x, y, w, string, size, color=INK, bold=False, italic=False, align="left", pitch=None):
    """One unbroken line (title, author block)."""
    pitch = pitch or round(1.2 * size, 1)
    box, tf = textbox(slide, x, y, w, pitch / 72.0)
    p = tf.paragraphs[0]
    p.alignment = {"left": PP_ALIGN.LEFT, "right": PP_ALIGN.RIGHT, "center": PP_ALIGN.CENTER}[align]
    p.line_spacing = Pt(pitch)
    add_run(p, string, size, color, bold, italic)
    if width_pt(string, size, bold, italic) > w * 72.0:
        print("WARNING: %r is wider than its box" % string[:40])
    return pitch / 72.0


def paragraph(slide, x, y, w, heading, markup, size, pitch, slack=0.35, color=INK, report=None):
    """A paragraph broken to width w, stored with soft breaks in a box `slack` inches wider. Returns its height."""
    chars = []
    if heading:
        chars += [(c, dict(bold=True, italic=False, sub=False, color=ACCENT)) for c in heading] + \
                 [(" ", dict(bold=False, italic=False, sub=False))]
    chars += parse(markup, bold=False)
    lines, widths = break_lines(chars, size, w * 72.0 * 0.985)
    h = len(lines) * pitch / 72.0
    box, tf = textbox(slide, x, y, w + slack, h)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    p.line_spacing = Pt(pitch)
    for k, line in enumerate(lines):
        if k:
            p.add_line_break()
        for string, st in line:
            add_run(p, string, size, st.get("color", color), st.get("bold"), st.get("italic"), st.get("sub"))
    if report is not None:
        report.append((heading or markup[:28], len(lines), max(widths) / (w * 72.0)))
    return h


def picture(slide, name, x, y, w, alt):
    path = FIG / (name + ".png")
    pic = slide.shapes.add_picture(str(path), Inches(x), Inches(y), width=Inches(w))
    pic._element.nvPicPr.cNvPr.set("descr", alt)
    with Image.open(path) as im:
        return w * im.height / im.width


def rule(slide, x1, x2, y, color, width):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y), Inches(x2), Inches(y))
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(width)


# ---- the slide -------------------------------------------------------------------------------------
def build():
    meta = json.loads((FIG / "snapshot_meta.json").read_text())
    mc = meta["mc"]
    med = tuple(round(mc[k]["median"]) for k in ("info", "nearest", "patrol"))
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = rgb("FFFFFF")
    L, R = 0.55, 12.783
    report = []

    # header: title and subtitle on the left, authors and course on the right, one rule
    line_of_text(s, L, 0.36, 7.4, TITLE, 28, bold=True)
    line_of_text(s, L, 0.90, 7.6, SUBTITLE, 15.5, color=GREY)
    bx = 8.0
    line_of_text(s, bx, 0.42, R - bx, AUTHORS, 14, align="right")
    line_of_text(s, bx, 0.70, R - bx, COURSE, 11, color=GREY, align="right")
    line_of_text(s, bx, 0.91, R - bx, KIND, 11, color=GREY, align="right")
    rule(s, L, R, 1.30, INK, 0.75)

    # left column: the text, with the two display equations
    top, pitch, par_gap, eq_gap = 1.50, 15.0, 0.135, 0.05
    y = top
    for k, (head, content) in enumerate(BODY):
        if head == "eq":
            number, tex = EQUATIONS[content]
            y += eq_gap
            y += picture(s, content, L, y, COLUMN_IN, "Equation (%d), in LaTeX: %s" % (number, tex))
            y += eq_gap
            continue
        if head and k:
            y += par_gap
        y += paragraph(s, L, y, COLUMN_IN, head, content, BODY_PT, pitch, report=report)
    text_bottom = y

    # right column: Fig. 1 and its caption
    fx = R - SLIDE_FIG_W
    fh = picture(s, "fig_slide", fx, top, SLIDE_FIG_W,
                 "Figure 1. (a) Map of the Cornell Tech campus on Roosevelt Island. A drone has flown past six "
                 "pedestrians and ruled them out; shaded regions ahead of the others show where a look at the face "
                 "is informative, cut off by buildings; a dashed path leads the drone in front of the missing "
                 "person. (b) Side view of the region ahead of a face where a look is useful: it reaches about "
                 "90 m in nominal conditions, 170 m when calm and bright, 50 m when gusty or dim. (c) Fraction of "
                 "300 random crowds identified against time for three search policies.")
    cy = top + fh + 0.06
    ch = paragraph(s, fx, cy, SLIDE_FIG_W, "Figure 1.", CAPTION % med, 10, 12.4, slack=0.0, report=report)
    fig_bottom = cy + ch

    # footer: references
    rule(s, L, R, 6.98, "9A9A9A", 0.5)
    paragraph(s, L, 7.045, R - L, None, REFERENCES, 9, 11.0, slack=0.0, color=GREY, report=report)

    for name, n, fill in report:
        print("%-28s %d lines, widest %.1f%% of the column" % (name, n, 100 * fill))
    print("text column ends at %.2f in, figure and caption at %.2f in (footer rule at 6.98 in)" % (text_bottom, fig_bottom))
    if max(text_bottom, fig_bottom) > 6.92:
        print("WARNING: content runs into the footer")

    s.notes_slide.notes_text_frame.text = (
        "Objective: classification. Which of N tracked pedestrians, if any, is the missing person, in the least "
        "time and at a bounded false-identification rate.\n"
        "Idea: treat the face-recognition CNN as a sensor with a measurement model. A look is informative only "
        "from a region ahead of the face (enough pixels between the eyes, not too steep, line of sight). The "
        "planner flies to collect expected entropy reduction per unit time and predicts where each face will be.\n"
        "Course links: probabilistic sensor model and Bayes rule (ch. 9), expected entropy reduction (ch. 14), "
        "treasure hunt problem and information roadmap (ch. 24), Markov motion model (ch. 8).\n"
        "Figure 1: a 2-D kinematic prototype on real OpenStreetMap geometry of the Cornell Tech campus. One "
        "altitude (10 m), no wind, trees ignored, sensor parameters assumed.\n"
        "Prototype result: %d random crowds of %d. Median time to identify %d s (ours), %d s (nearest person "
        "first), %d s (fixed route). Found within 15 min: %d%%, %d%%, %d%%. No false identification.\n"
        "All faces are synthetic characters." % (
            mc["n"], meta["n_peds"], *med, round(100 * mc["info"]["found"]), round(100 * mc["nearest"]["found"]),
            round(100 * mc["patrol"]["found"])))
    prs.core_properties.title = TITLE
    prs.core_properties.author = AUTHORS
    prs.core_properties.subject = "Robot Perception final project proposal"
    prs.save(OUT)
    print("wrote", OUT)


if __name__ == "__main__":
    build()
