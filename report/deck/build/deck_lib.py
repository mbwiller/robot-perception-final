"""Drawing helpers for the deck. Everything is a native PowerPoint shape, so slides stay editable.

Units are inches on a 13.333 x 7.5 slide. Colours: black for the model and neutral marks, Cornell Tech red
for the attacker and attack success, blue (used sparingly) for the user.
"""
from __future__ import annotations

from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "template.pptx"

RED = RGBColor(0xAB, 0x16, 0x2C)
BLACK = RGBColor(0, 0, 0)
INK = RGBColor(0x2C, 0x2C, 0x2C)
GRAY = RGBColor(0x76, 0x71, 0x71)
MID = RGBColor(0xBF, 0xBF, 0xBF)
LIGHT = RGBColor(0xF2, 0xF2, 0xF2)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
BLUE = RGBColor(0x00, 0x70, 0xC0)
PINK = RGBColor(0xF7, 0xE3, 0xE6)  # red at about 12% on white, for highlighted text backgrounds

SERIF = "Playfair Display"
SANS = "Source Sans Pro"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
LEFT, CENTER, RIGHT = PP_ALIGN.LEFT, PP_ALIGN.CENTER, PP_ALIGN.RIGHT
TOP, MIDDLE, BOTTOM = MSO_ANCHOR.TOP, MSO_ANCHOR.MIDDLE, MSO_ANCHOR.BOTTOM


def open_deck() -> Presentation:
    return Presentation(str(TEMPLATE))


def _layout(prs, name):
    return next(l for l in prs.slide_layouts if l.name == name)


def title_slide(prs, title, subtitle):
    slide = prs.slides.add_slide(_layout(prs, "Title"))
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == 0:
            ph.text_frame.text = title
        elif ph.placeholder_format.idx == 1:
            ph.text_frame.text = subtitle
    return slide


def content_slide(prs, title, takeaway):
    slide = prs.slides.add_slide(_layout(prs, "Content"))
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == 0:
            ph.text_frame.text = title
        elif ph.placeholder_format.idx == 13:
            ph.text_frame.text = takeaway
    return slide


def divider_slide(prs, title):
    slide = prs.slides.add_slide(_layout(prs, "Divider"))
    slide.shapes.title.text_frame.text = title
    return slide


def notes(slide, script: str) -> None:
    slide.notes_slide.notes_text_frame.text = script


# ---------------------------------------------------------------- text

def _apply(run, *, size=None, bold=None, italic=None, color=None, font=None, underline=None):
    f = run.font
    if size is not None:
        f.size = Pt(size)
    if bold is not None:
        f.bold = bold
    if italic is not None:
        f.italic = italic
    if underline is not None:
        f.underline = underline
    if color is not None:
        f.color.rgb = color
    f.name = font or SERIF


def text(shapes, x, y, w, h, content, *, size=12, bold=False, italic=False, color=BLACK, font=SERIF,
         align=LEFT, anchor=TOP, margin=0.04, spacing=None, line=None):
    """A text box. `content` is a string, or a list of paragraphs, each a string or a list of runs.

    A run is a string or a (string, {size, bold, italic, color, font}) pair that overrides the defaults.
    """
    box = shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    _fill_frame(box.text_frame, content, size=size, bold=bold, italic=italic, color=color, font=font,
                align=align, anchor=anchor, margin=margin, spacing=spacing, line=line)
    return box


def _fill_frame(tf, content, *, size, bold, italic, color, font, align, anchor, margin, spacing=None, line=None):
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(min(margin, 0.03))
    paragraphs = [content] if isinstance(content, str) else content
    for i, para in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        if spacing is not None and i > 0:
            p.space_before = Pt(spacing)
        if line is not None:
            p.line_spacing = line
        runs = [para] if isinstance(para, str) else para
        for item in runs:
            txt, fmt = (item, {}) if isinstance(item, str) else item
            r = p.add_run()
            r.text = txt
            _apply(r, **{"size": size, "bold": bold, "italic": italic, "color": color, "font": font, **fmt})


def _plain(shape):
    shape.shadow.inherit = False
    return shape


def rect(shapes, x, y, w, h, *, fill=None, line=None, width=1.0, dash=False, shape=MSO_SHAPE.RECTANGLE):
    s = _plain(shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h)))
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(width)
        if dash:
            s.line.dash_style = MSO_LINE.DASH
    return s


def box_text(shapes, x, y, w, h, content, *, fill=None, line=None, width=1.0, dash=False, shape=MSO_SHAPE.RECTANGLE,
             size=12, bold=False, italic=False, color=BLACK, font=SERIF, align=CENTER, anchor=MIDDLE, margin=0.08,
             spacing=None):
    s = rect(shapes, x, y, w, h, fill=fill, line=line, width=width, dash=dash, shape=shape)
    _fill_frame(s.text_frame, content, size=size, bold=bold, italic=italic, color=color, font=font, align=align,
                anchor=anchor, margin=margin, spacing=spacing)
    return s


def header_bar(shapes, x, y, w, label, *, h=0.34, size=13):
    """The black panel header of the reference deck."""
    return box_text(shapes, x, y, w, h, label, fill=BLACK, color=WHITE, bold=True, size=size)


def number(shapes, x, y, label, *, w=0.62, h=0.44, size=17):
    """The red outlined oval with an italic numeral."""
    return box_text(shapes, x, y, w, h, label, line=RED, width=1.5, shape=MSO_SHAPE.OVAL, color=RED, italic=True,
                    bold=True, size=size, margin=0)


def line(shapes, x1, y1, x2, y2, *, color=BLACK, width=1.0, dash=False, arrow=False):
    c = shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = color
    c.line.width = Pt(width)
    if dash:
        c.line.dash_style = MSO_LINE.DASH
    if arrow:
        ln = c.line._get_or_add_ln()
        etree.SubElement(ln, "{%s}tailEnd" % A, type="triangle", w="med", len="med")
    return c


def source(shapes, content, *, x=0.29, y=7.02, w=11.5):
    return text(shapes, x, y, w, 0.26, content, size=9, italic=True, color=GRAY)


# ---------------------------------------------------------------- plots drawn from shapes

class Plot:
    """A small x-y plot drawn with shapes: `x`, `y`, `w`, `h` give the plot area in inches."""

    def __init__(self, shapes, x, y, w, h, xlim, ylim):
        self.s, self.x, self.y, self.w, self.h = shapes, x, y, w, h
        self.xlim, self.ylim = xlim, ylim

    def px(self, v):
        return self.x + (v - self.xlim[0]) / (self.xlim[1] - self.xlim[0]) * self.w

    def py(self, v):
        return self.y + self.h - (v - self.ylim[0]) / (self.ylim[1] - self.ylim[0]) * self.h

    def axes(self, xticks, yticks, *, xlabel=None, ylabel=None, fmt="{:g}", size=10, grid=False):
        s = self.s
        line(s, self.x, self.y + self.h, self.x + self.w, self.y + self.h, color=BLACK, width=1.0)
        line(s, self.x, self.y, self.x, self.y + self.h, color=BLACK, width=1.0)
        for t in xticks:
            line(s, self.px(t), self.y + self.h, self.px(t), self.y + self.h + 0.05, width=0.75)
            text(s, self.px(t) - 0.4, self.y + self.h + 0.06, 0.8, 0.22, fmt.format(t), size=size, align=CENTER,
                 bold=True)
        for t in yticks:
            if grid and t != self.ylim[0]:
                line(s, self.x, self.py(t), self.x + self.w, self.py(t), color=LIGHT, width=0.75)
            line(s, self.x - 0.05, self.py(t), self.x, self.py(t), width=0.75)
            text(s, self.x - 0.62, self.py(t) - 0.11, 0.55, 0.22, fmt.format(t), size=size, align=RIGHT, bold=True)
        if xlabel:
            text(s, self.x, self.y + self.h + 0.30, self.w, 0.26, xlabel, size=size + 1, align=CENTER, italic=True)
        if ylabel:
            box = text(s, self.x - 0.62 - self.h / 2 - 0.02, self.y + self.h / 2 - 0.13, self.h, 0.26, ylabel,
                       size=size + 1, align=CENTER, italic=True)
            box.rotation = -90

    def whisker(self, x, y, *, xerr=None, yerr=None, color=GRAY, width=1.0):
        if xerr:
            line(self.s, self.px(xerr[0]), self.py(y), self.px(xerr[1]), self.py(y), color=color, width=width)
        if yerr:
            line(self.s, self.px(x), self.py(yerr[0]), self.px(x), self.py(yerr[1]), color=color, width=width)

    def point(self, x, y, *, color=BLACK, r=0.09, hollow=False, shape=MSO_SHAPE.OVAL):
        return rect(self.s, self.px(x) - r, self.py(y) - r, 2 * r, 2 * r, fill=None if hollow else color,
                    line=color, width=1.5, shape=shape)

    def arrow(self, x1, y1, x2, y2, *, color=BLACK, width=1.75, dash=False, gap=0.14):
        """An arrow between two data points, stopping short of both markers."""
        ax, ay, bx, by = self.px(x1), self.py(y1), self.px(x2), self.py(y2)
        d = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
        ux, uy = (bx - ax) / d, (by - ay) / d
        return line(self.s, ax + ux * gap, ay + uy * gap, bx - ux * gap, by - uy * gap, color=color, width=width,
                    dash=dash, arrow=True)
