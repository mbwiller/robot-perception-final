"""What every slide module of this deck shares: the numbers of the report, the generated assets, small drawing helpers.

Numbers are read from report/numbers.tex and report/numbers_report.tex (written by the report's scripts) and from
assets/gen/data.json (written by make_assets.py), so a slide shows what the report shows.
"""
import json
import pathlib
import re

from PIL import Image
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

import deck_lib as d
from deck_lib import BLACK, BLUE, CENTER, GRAY, INK, LEFT, LIGHT, MID, MIDDLE, RED, RIGHT, SANS, TOP, WHITE  # noqa: F401

HERE = pathlib.Path(__file__).resolve().parent
DECK = HERE.parent
REPORT = DECK.parent
GEN = DECK / "assets" / "gen"
PALE_BLUE = RGBColor(0xDC, 0xEA, 0xF6)
X0, FULL = 0.29, 12.75                       # left edge and full width of the content area [in]
HEAD_Y = 1.38                                # top of the black panel headers


def _numbers():
    out = {}
    for f in ("numbers.tex", "numbers_report.tex"):
        for k, v in re.findall(r"\\newcommand\{\\num(\w+)\}\{(.*)\}", (REPORT / f).read_text()):
            out[k] = v.replace("\\,", ",").replace("$", "").strip()
    return out


N = _numbers()
D = json.loads((GEN / "data.json").read_text())


def n(key):
    return N[key]


def pic(sh, name, x, y, w=None, h=None, frame=None):
    p = sh.add_picture(str(GEN / name), Inches(x), Inches(y), Inches(w) if w else None, Inches(h) if h else None)
    if frame is not None:
        p.line.color.rgb = frame
        p.line.width = Pt(0.75)
    return p


def eq(sh, name, x, y, scale=1.0, w=None, h_box=None):
    """A typeset equation. scale 1 is 12 pt. Centred in the width w and the height h_box when those are given."""
    wi, hi = Image.open(GEN / ("eq_%s.png" % name)).size
    wi, hi = wi / 600.0 * scale, hi / 600.0 * scale
    if w is not None:
        x += (w - wi) / 2
    if h_box is not None:
        y += (h_box - hi) / 2
    sh.add_picture(str(GEN / ("eq_%s.png" % name)), Inches(x), Inches(y), Inches(wi), Inches(hi))
    return wi, hi


def poly(sh, pts, *, color=BLACK, width=1.5, dash=False, close=False, fill=None):
    """A polyline (or a filled outline) through points given in inches."""
    fb = sh.build_freeform(Inches(pts[0][0]), Inches(pts[0][1]), scale=1.0)
    fb.add_line_segments([(Inches(x), Inches(y)) for x, y in pts[1:]], close=close)
    s = fb.convert_to_shape()
    s.shadow.inherit = False
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    if color is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = color
        s.line.width = Pt(width)
        if dash:
            s.line.dash_style = MSO_LINE.DASH
    return s


def curve(sh, plot, xs, ys, **kw):
    return poly(sh, [(plot.px(x), plot.py(y)) for x, y in zip(xs, ys)], **kw)


def chip(sh, x, y, w, label, *, fill=LIGHT, color=INK, size=11, h=0.30, bold=False):
    return d.box_text(sh, x, y, w, h, label, fill=fill, color=color, size=size, font=SANS, bold=bold, margin=0.06)


def bar(sh, x, y, w, h, share, *, color=BLACK, back=LIGHT):
    """A horizontal bar filled to `share` (0 to 1)."""
    d.rect(sh, x, y, w, h, fill=back)
    if share > 0:
        d.rect(sh, x, y, max(w * share, 0.02), h, fill=color)


def table(sh, x, y, widths, header, rows, *, row_h=0.30, size=11, head_h=0.34, aligns=None, head_size=11, bold_first=True):
    """A plain table in the deck's style: a black header row, then rows separated by thin grey rules."""
    aligns = aligns or [LEFT] + [RIGHT] * (len(widths) - 1)
    total = sum(widths)
    d.rect(sh, x, y, total, head_h, fill=BLACK)
    cx = x
    for wi, lab, al in zip(widths, header, aligns):
        d.text(sh, cx, y, wi, head_h, lab, size=head_size, bold=True, color=WHITE, align=al, anchor=MIDDLE, margin=0.08)
        cx += wi
    cy = y + head_h
    for row in rows:
        cx = x
        for j, (wi, cell, al) in enumerate(zip(widths, row, aligns)):
            fmt = {}
            if isinstance(cell, tuple):
                cell, fmt = cell
            kw = dict(size=size, align=al, anchor=MIDDLE, margin=0.08, bold=(bold_first and j == 0),
                      font=(d.SERIF if j == 0 else SANS), color=INK)
            kw.update(fmt)
            d.text(sh, cx, cy, wi, row_h, cell, **kw)
            cx += wi
        cy += row_h
        d.line(sh, x, cy, x + total, cy, color=MID, width=0.75)
    return cy


def oval(sh, x, y, label, **kw):
    return d.number(sh, x, y, label, **kw)


def arrow_right(sh, x, y, w=0.22, h=0.30, color=BLACK):
    return d.rect(sh, x, y, w, h, fill=color, shape=MSO_SHAPE.RIGHT_ARROW)
