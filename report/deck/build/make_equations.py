"""Typeset the deck's equations with LaTeX, in the report's own notation and math font, as cropped PNGs.

    python make_equations.py        (needs pdflatex and pdftoppm on the PATH)

Writes report/deck/assets/gen/eq_<name>.png. common.eq places them by size, so the aspect ratio is kept.
The equations are those of report/sections/models.tex and analysis_body.tex.
"""
import pathlib
import subprocess
import tempfile

import cv2
import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "assets" / "gen"

EQ = {
    "budget": r"n_e^{\,2}\times\text{area in view}\;\le\;N_xN_y\,b_e^{\,2}",
    "pd": r"P_D=\Phi\Big(a_h\ln\frac{\nu\,h}{h_{50}}+a_C\ln C_{\rm rel}(r,V)-a_L\,\mathbf 1[\text{dusk}]\Big)",
    "dprime": r"d'=d'_{\max}\;g_{\rm res}(n_e)\;g_{\rm pose}(\alpha,\varepsilon)\;C_{\rm rel}(r,V)^{a_f}\;g_{\rm light}\;g_{\rm walk}",
    "ne": r"n_e=\frac{b_e}{\iota_{\rm eff}\,r},\qquad\iota_{\rm eff}^2=\iota^2+k_b^2\Big[(\omega t_e)^2+\Big(\frac{v_\perp t_e}{r}\Big)^2\Big]",
    "lr": r"\ell(z)=\frac{(1-\eta)\,\varphi(z-d')+\eta q}{(1-\eta)\,\varphi(z)+\eta q}",
    "bayes": r"\pi_j\;\leftarrow\;\pi_j\,\ell(z)",
    "rate": r"\max_{\mathcal P,\,j}\ \frac{I_{\rm wide}(\mathcal P)+P_{\rm aim}\,I\big(\pi_j,\,d'_j\big)}{T(\mathcal P)+t_{\rm slew}+t_d}",
    "reach": r"r_{\rm res}=\frac{1}{A}\sqrt{\Big(\frac{b_e}{n^*}\Big)^{2}-B^{2}}",
    "kmin": r"K_{\min}=\left\lceil\frac{\ln\!\big(99\,\bar N\,\pi_0/(1-\pi_0)\big)}{\ln\ell_{\max}}\right\rceil",
    "order": r"\mathrm E[\,\text{people looked at}\,]\;\ge\;\frac{p_sN+1}{2}",
    "wind": r"w_1=5\left[\frac{1}{k_b\,\omega_0\,t_e}\sqrt{\Big(\frac{b_e}{n^*\,r_{\min}}\Big)^{2}-\iota^{2}}-1\right]",
    "tilt": r"\tan\theta=\frac{\rho\,C_DS\,w^2}{2mg}",
}

DOC = r"""\documentclass[12pt]{article}
\usepackage[paperwidth=30cm,paperheight=8cm,margin=1cm]{geometry}
\usepackage[T1]{fontenc}\usepackage[sc]{mathpazo}\usepackage{amsmath,amssymb}
\pagestyle{empty}
\begin{document}
%s
\end{document}
"""


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        body = "\n\\newpage\n".join("\\noindent$\\displaystyle %s$" % e for e in EQ.values())
        (tmp / "eq.tex").write_text(DOC % body)
        subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "eq.tex"], cwd=tmp, check=True, capture_output=True)
        subprocess.run(["pdftoppm", "-r", "600", "-png", "eq.pdf", "pg"], cwd=tmp, check=True)
        pages = sorted(tmp.glob("pg-*.png"))
        assert len(pages) == len(EQ), (len(pages), len(EQ))
        for name, page in zip(EQ, pages):
            im = cv2.imread(str(page), cv2.IMREAD_GRAYSCALE)
            ys, xs = np.nonzero(im < 250)
            pad = 12
            crop = im[max(ys.min() - pad, 0):ys.max() + pad, max(xs.min() - pad, 0):xs.max() + pad]
            rgba = np.zeros(crop.shape + (4,), np.uint8)           # black ink, alpha from the darkness: sits on any fill
            rgba[..., 3] = 255 - crop
            cv2.imwrite(str(OUT / ("eq_%s.png" % name)), rgba)
            print("eq_%s.png  %d x %d" % (name, crop.shape[1], crop.shape[0]))


if __name__ == "__main__":
    main()
