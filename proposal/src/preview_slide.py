"""Approximate raster preview of the proposal slide, drawn from the .pptx itself.

PowerPoint is the reference renderer; this is a layout check (overlap, overflow, unplanned wraps)
and a quick image for sharing. It reads every shape back out of the file and draws it with the
same font files, honouring soft line breaks and exact line spacing.

    python3 preview_slide.py [deck.pptx] [out.png]
"""
import io
import pathlib
import sys

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn
from pptx.util import Emu

ROOT = pathlib.Path(__file__).resolve().parent.parent
DFONTS = pathlib.Path("/Applications/Microsoft PowerPoint.app/Contents/Resources/DFonts")
DPI = 200
FONT_FILES = {
    ("Palatino Linotype", False, False): "pala.ttf", ("Palatino Linotype", True, False): "palab.ttf",
    ("Palatino Linotype", False, True): "palai.ttf", ("Palatino Linotype", True, True): "palabi.ttf",
}
SUB_SCALE = 0.66
_cache = {}


def font(name, bold, italic, pt):
    key = (name, bool(bold), bool(italic), round(pt * 8))
    if key not in _cache:
        f = FONT_FILES.get((name, bool(bold), bool(italic)), "pala.ttf")
        _cache[key] = ImageFont.truetype(str(DFONTS / f), max(1, int(round(pt * DPI / 72.0))))
    return _cache[key]


def px(emu):
    return Emu(emu).inches * DPI


def run_style(r):
    rpr = r.find(qn("a:rPr"))
    get = (lambda k, d=None: rpr.get(k, d)) if rpr is not None else (lambda k, d=None: d)
    latin = rpr.find(qn("a:latin")) if rpr is not None else None
    fill = rpr.find(qn("a:solidFill") + "/" + qn("a:srgbClr")) if rpr is not None else None
    return dict(size=int(get("sz", "1800")) / 100.0, bold=get("b") == "1", italic=get("i") == "1",
                shift=int(get("baseline", "0")) / 100000.0, name=latin.get("typeface") if latin is not None else "",
                color="#" + (fill.get("val") if fill is not None else "000000"))


def draw_text(d, shape, warn):
    tf = shape.text_frame
    x0, y0, w, h = px(shape.left), px(shape.top), px(shape.width), px(shape.height)
    lines = []                                    # (tokens, pitch px, alignment)
    for p in tf.paragraphs:
        ppr = p._p.find(qn("a:pPr"))
        spc = ppr.find(qn("a:lnSpc") + "/" + qn("a:spcPts")) if ppr is not None else None
        algn = ppr.get("algn", "l") if ppr is not None else "l"
        cur, cur_w, out, size_seen = [], 0.0, [], 12.0
        for child in p._p:
            if child.tag == qn("a:br"):
                out.append(cur); cur, cur_w = [], 0.0
                continue
            if child.tag != qn("a:r"):
                continue
            st = run_style(child)
            size_seen = max(size_seen, st["size"]) if cur or out else st["size"]
            fnt = font(st["name"], st["bold"], st["italic"], st["size"] * (SUB_SCALE if st["shift"] else 1.0))
            string = child.find(qn("a:t")).text or ""
            for part in string.replace(" ", " \u0000").split("\u0000"):
                if not part:
                    continue
                shown = part.replace(" ", " ")
                tw = d.textlength(shown, font=fnt)
                if cur and cur_w + d.textlength(shown.rstrip(), font=fnt) > w + 0.5:
                    out.append(cur); cur, cur_w = [], 0.0
                    warn.append("unplanned wrap in: %r" % tf.text[:50])
                cur.append((shown, fnt, st)); cur_w += tw
        out.append(cur)
        pitch = (int(spc.get("val")) / 100.0 if spc is not None else 1.2 * size_seen) * DPI / 72.0
        lines += [(ln, pitch, algn) for ln in out]
    total = sum(l[1] for l in lines)
    if total > h + 0.03 * DPI:
        warn.append("text overflows its box by %.2f in: %r" % ((total - h) / DPI, tf.text[:50]))
    y = y0
    for ln, pitch, algn in lines:
        lw = sum(d.textlength(t[0], font=t[1]) for t in ln)
        if ln:
            lw -= d.textlength(ln[-1][0], font=ln[-1][1]) - d.textlength(ln[-1][0].rstrip(), font=ln[-1][1])
        x = x0 + ((w - lw) / 2 if algn == "ctr" else (w - lw) if algn == "r" else 0.0)
        base = y + 0.78 * pitch                   # baseline of a line with exact spacing
        for string, fnt, st in ln:
            d.text((x, base - st["shift"] * st["size"] * DPI / 72.0), string, font=fnt, fill=st["color"], anchor="ls")
            x += d.textlength(string, font=fnt)
        y += pitch


def render(deck, out):
    prs = Presentation(str(deck))
    slide = prs.slides[0]
    W, H = int(px(prs.slide_width)), int(px(prs.slide_height))
    img = Image.new("RGB", (W, H), "#" + str(slide.background.fill.fore_color.rgb))
    d = ImageDraw.Draw(img)
    warn = []
    for sh in slide.shapes:
        box = [px(sh.left), px(sh.top), px(sh.left + sh.width), px(sh.top + sh.height)]
        if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
            im = Image.open(io.BytesIO(sh.image.blob)).convert("RGBA")
            im = im.resize((int(round(box[2] - box[0])), int(round(box[3] - box[1]))), Image.LANCZOS)
            img.paste(im, (int(round(box[0])), int(round(box[1]))), im)
        elif sh.shape_type == MSO_SHAPE_TYPE.LINE:
            d.line([px(sh.begin_x), px(sh.begin_y), px(sh.end_x), px(sh.end_y)], fill="#" + str(sh.line.color.rgb),
                   width=max(1, int(round(sh.line.width.pt * DPI / 72.0))))
        elif sh.has_text_frame:
            draw_text(d, sh, warn)
    img.save(out)
    print("wrote", out, img.size)
    for w_ in warn:
        print("WARNING:", w_)


if __name__ == "__main__":
    deck = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "FinalProjectProposal_Willer_Okafor.pptx"
    out = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "figures" / "slide_preview.png"
    render(deck, out)
