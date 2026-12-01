"""Textures that are drawn rather than photographed. Writes sim/geo/out/tex/.

    leaves.png   leaf atlas for tree crowns (RGBA). A dense, opaque cluster of leaves in the middle that thins out
                 to separate leaves at the edge, so a card shows a ragged, see-through outline. The colour channel
                 is a neutral leaf lightness; the foliage material multiplies it by each tree's tint.

Usage:  .venv/bin/python geo/make_textures.py
"""
import pathlib

import cv2
import numpy as np

OUT = pathlib.Path(__file__).resolve().parent / "out" / "tex"


def leaves(size=512, n=900, seed=3):
    rng = np.random.default_rng(seed)
    rgb = np.full((size, size, 3), 150, np.uint8)                    # mean leaf tone under the transparent parts
    alpha = np.zeros((size, size), np.uint8)
    c = size / 2.0
    r = np.abs(rng.normal(0.0, 0.21 * size, n))
    r = np.clip(r, 0.0, 0.47 * size)
    th = rng.uniform(0.0, 2.0 * np.pi, n)
    order = np.argsort(-r)                                            # outer leaves first, centre on top
    for k in order:
        x, y = c + r[k] * np.cos(th[k]), c + r[k] * np.sin(th[k])
        L = rng.uniform(0.050, 0.085) * size
        ax = (int(L / 2), int(L / 2 * rng.uniform(0.38, 0.55)))
        tone = int(np.clip(rng.normal(150, 28), 85, 225))
        ang = float(rng.uniform(0.0, 180.0))
        cv2.ellipse(rgb, (int(x), int(y)), ax, ang, 0, 360, (tone, tone, tone), -1, cv2.LINE_AA)
        cv2.ellipse(alpha, (int(x), int(y)), ax, ang, 0, 360, 255, -1, cv2.LINE_AA)
        dx, dy = np.cos(np.radians(ang)) * ax[0], np.sin(np.radians(ang)) * ax[0]     # midrib, a little darker
        cv2.line(rgb, (int(x - dx), int(y - dy)), (int(x + dx), int(y + dy)), (tone - 22,) * 3, 1, cv2.LINE_AA)
    cv2.circle(alpha, (int(c), int(c)), int(0.10 * size), 255, -1)    # the core samples the centre: keep it opaque
    return np.dstack([rgb, alpha])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    img = leaves()
    cv2.imwrite(str(OUT / "leaves.png"), img)
    print("leaves.png %s, coverage %.2f" % (img.shape, (img[..., 3] > 127).mean()))


if __name__ == "__main__":
    main()
