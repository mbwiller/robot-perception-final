"""Typeset the slide's display equations with LaTeX (mathpazo, as in the one-pager).

    python3 make_equations.py        ->  ../figures/eq_sensor.png, ../figures/eq_planner.png

Each equation is set on a page as wide as the slide's text column, so the image spans the column
and its number sits flush right. Needs pdflatex and pdftocairo (poppler).
"""
import pathlib
import subprocess
import tempfile

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIG = ROOT / "figures"
COLUMN_IN = 6.10          # width of the slide's text column (make_slide.py imports this)
BODY_PT = 13.0            # slide body size; LaTeX sets 10 pt, so the image is scaled by BODY_PT / 10
DPI = 600                 # resolution of the image at its size on the slide

EQUATIONS = {
    "eq_sensor": (1, r"z\mid X\sim\mathcal N\big(d'_j\,\mathbf 1\{X=j\},\,1\big),\qquad "
                     r"d'_j=d'_{\max}\,g_{\rm res}(n_e)\,g_{\rm pose}(\alpha,\varepsilon)\,\tau(r)\,\nu"),
    "eq_planner": (2, r"(j^\star,\mathbf x^\star)=\arg\max_{j,\ \mathbf x}\ "
                      r"\frac{\mathbb E\big[R_j(\mathbf x)\big]}{T(\mathbf x)+t_d}"),
}

TEMPLATE = r"""\documentclass[10pt]{article}
\usepackage[paperwidth=%(w).4fin,paperheight=1.2in,margin=0pt]{geometry}
\usepackage[T1]{fontenc}
\usepackage[sc]{mathpazo}
\usepackage{amsmath,amssymb}
\pagestyle{empty}\setlength{\parindent}{0pt}
\begin{document}
\vspace*{\fill}
\begin{equation}\tag{%(n)d}
%(body)s
\end{equation}
\vspace*{\fill}
\end{document}
"""


def render(name, number, body):
    scale = BODY_PT / 10.0
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        (tmp / "eq.tex").write_text(TEMPLATE % dict(w=COLUMN_IN / scale, n=number, body=body))
        log = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "eq.tex"], cwd=tmp,
                             capture_output=True, text=True)
        if log.returncode or "Overfull" in log.stdout:
            raise RuntimeError("LaTeX problem in %s:\n%s" % (name, log.stdout[-1500:]))
        subprocess.run(["pdftocairo", "-png", "-transp", "-singlefile", "-r", str(int(DPI * scale)), "eq.pdf", "eq"],
                       cwd=tmp, check=True)
        im = Image.open(tmp / "eq.png").convert("RGBA")
    left, top, right, bottom = im.getchannel("A").getbbox()
    pad = int(0.02 * DPI)
    im = im.crop((0, max(0, top - pad), im.width, min(im.height, bottom + pad)))   # keep the full column width
    im.save(FIG / (name + ".png"), dpi=(im.width / COLUMN_IN,) * 2)
    print("%s.png  %d x %d px  = %.2f x %.2f in  (ink spans %.2f to %.2f in)" % (
        name, im.width, im.height, COLUMN_IN, im.height * COLUMN_IN / im.width,
        left * COLUMN_IN / im.width, right * COLUMN_IN / im.width))


if __name__ == "__main__":
    for name, (number, body) in EQUATIONS.items():
        render(name, number, body)
