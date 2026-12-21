#!/usr/bin/env python3
"""Build assets/hermes_mascot.png from the black-on-white emblem source.

Usage: python3 assets/make_mascot.py /path/to/emblem_source.png

Ink (dark pixels) becomes alpha, the emblem is cropped to its bounding box and
scaled to 600 px tall; the RGB stays white so the renderer can paste it on the
dark panel background (RGB565 handles white-on-dark crisply, no greys needed).
"""
import os
import sys

import numpy as np
from PIL import Image

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hermes_mascot.png")


def main(src_path: str):
    im = Image.open(src_path).convert("L")
    ink = 255 - np.asarray(im, dtype=np.uint8)
    ys, xs = np.where(ink > 100)
    m = 3
    x0, y0 = max(0, xs.min() - m), max(0, ys.min() - m)
    x1, y1 = min(ink.shape[1] - 1, xs.max() + m), min(ink.shape[0] - 1, ys.max() + m)
    alpha = Image.fromarray(ink[y0:y1 + 1, x0:x1 + 1], "L")
    w, h = alpha.size
    nh = 600
    nw = int(round(w * nh / h))
    alpha = alpha.resize((nw, nh), Image.LANCZOS)
    rgba = Image.new("RGBA", (nw, nh), (255, 255, 255, 0))
    rgba.putalpha(alpha)
    rgba.save(OUT, optimize=True)
    print(f"{OUT}: {nw}x{nh} from bbox x{x0}..{x1} y{y0}..{y1} ({os.path.getsize(OUT)} bytes)")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
