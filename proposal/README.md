# Final project proposal: Finding One Face in a Crowd

| File | What it is |
| --- | --- |
| `FinalProjectProposal_Willer_Okafor.pptx` | The one-slide proposal, set like the one-pager (Palatino Linotype, LaTeX equations, one numbered figure). Text is native and editable. |
| `onepager.pdf`, `onepager.tex` | The one-page idea and mathematical overview. |
| `overleaf_onepager.zip` | Upload to Overleaf: the `.tex` plus `figures/fig_overview.pdf`. |
| `figures/slide_preview.png` | Approximate raster of the slide (drawn by `src/preview_slide.py`, not by PowerPoint). |
| `example-one-slides/` | Classmates' proposal slides, used as the style reference. |

## Rebuild

```
cd src
python3 fetch_osm.py            # optional: the map data is already cached in ../data
python3 run_mc.py 300           # Monte Carlo of the three policies -> ../data/prototype_mc.json
python3 make_figures.py all     # figures (default snapshot: scenario 74, step 7)
python3 make_equations.py       # the slide's two display equations; needs pdflatex and pdftocairo
python3 make_slide.py           # needs python-pptx
python3 preview_slide.py        # optional layout check -> ../figures/slide_preview.png
cd .. && pdflatex onepager.tex && pdflatex onepager.tex
```

Needs numpy, scipy, matplotlib, pillow, requests and python-pptx.

## Editing the slide in PowerPoint

- Body lines end in soft line breaks (Shift+Enter) and the text boxes are a little wider than the column.
  This keeps the line count the same in every viewer. After rewording a paragraph, move its breaks by hand,
  or change the text in `src/make_slide.py` and rebuild.
- The two display equations are images. Their LaTeX source is in `src/make_equations.py` and in each
  image's alt text.
- For posting, File > Export > PDF from PowerPoint gives a copy that looks the same everywhere.

## What is real and what is assumed

- Real: island outline, building footprints, roof heights and walkways (OpenStreetMap, cached in `data/`).
  Bloomberg Center, Tata Innovation Center and a few others have no height tag and use approximate heights (`src/world.py`).
- Assumed: every sensor parameter in `src/facecone.py` (`Params`). They are placeholders until measured on Unreal renders with the real CNN.
- The prototype is 2-D and kinematic: one flight altitude (10 m), no wind on the path, trees ignored, pedestrians replay Markov walks on the walkway graph.
