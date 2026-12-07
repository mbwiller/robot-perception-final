"""Assemble the deck: the main slides, an "Appendix" divider, then the backup slides.

    ../../../sim/.venv/bin/python make_assets.py       # images and chart data from the renders and result files
    ../../../sim/.venv/bin/python make_equations.py    # the equations, typeset with LaTeX
    ../../../sim/.venv/bin/python build_deck.py        # writes ../Finding One Face in a Crowd.pptx
    ../tools/pptx_to_pdf.sh "../Finding One Face in a Crowd.pptx" "../Finding One Face in a Crowd.pdf"

Options: --no-video leaves the search video out of the file (a still is placed instead), which keeps it small.
Needs python-pptx (pip install python-pptx) and, for the PDF, Microsoft PowerPoint with the fonts Playfair Display
and Source Sans Pro. The build kit (deck_lib.py, template.pptx, pptx_to_pdf.sh) is the one of the reference deck.
"""
import argparse
import importlib
import pathlib

import deck_lib as d

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "Finding One Face in a Crowd.pptx"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-video", action="store_true")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    main_mod = importlib.import_module("slides_main")
    if a.no_video:
        main_mod.VIDEO = pathlib.Path("/nonexistent")
    prs = d.open_deck()
    for build in main_mod.SLIDES:
        build(prs)
    try:
        backup = importlib.import_module("slides_backup").BACKUP
    except ModuleNotFoundError:
        backup = []
    if backup:
        d.divider_slide(prs, "Appendix")
        for build in backup:
            build(prs)
    prs.save(a.out)
    print("%s  (%d slides + %d backup)" % (a.out, len(main_mod.SLIDES), len(backup)))


if __name__ == "__main__":
    main()
