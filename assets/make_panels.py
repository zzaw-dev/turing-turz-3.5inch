#!/usr/bin/env python3
"""Split the 4x2 expression sheet (white line art on black) into panel assets.

Usage: python3 assets/make_panels.py /path/to/sheet.png

Each cell is 384x512 in the 1536x1024 sheet; the illustration sits in the top
~448 px of the cell and a caption bar below it is dropped.  For this art the
ink is already white on black, so alpha = grey value (255 = ink), RGB = white --
the same RGBA format the renderer pastes on the dark panel background.
"""
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))

# (column, row, output name)  -- row 0 = top, row 1 = bottom of the sheet
CELLS = [
    (0, 0, "iris_front_angry"),
    (1, 0, "iris_front_surprised"),
    (2, 0, "iris_front_shocked"),
    (3, 0, "iris_side_joy"),
    (0, 1, "iris_front_excited"),
    (1, 1, "iris_front_love"),
    (2, 1, "iris_side_thought"),
    (3, 1, "iris_side_talk"),
]
CELL_W, CELL_H = 384, 512
ART_H = {0: 446, 1: 436}   # illustration rows per sheet row; caption starts below


def main(sheet_path: str):
    gray = np.asarray(Image.open(sheet_path).convert("L"), dtype=np.uint8)
    assert gray.shape[1] == CELL_W * 4 and gray.shape[0] == CELL_H * 2, gray.shape
    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)
    for col, row, name in CELLS:
        cell = gray[row * CELL_H: row * CELL_H + ART_H[row], col * CELL_W:(col + 1) * CELL_W]
        ys, xs = np.where(cell > 60)
        m = 4
        x0, y0 = max(0, xs.min() - m), max(0, ys.min() - m)
        x1, y1 = min(cell.shape[1] - 1, xs.max() + m), min(cell.shape[0] - 1, ys.max() + m)
        alpha = Image.fromarray(cell[y0:y1 + 1, x0:x1 + 1], "L")
        w, h = alpha.size
        nh = 600
        nw = int(round(w * nh / h))
        alpha = alpha.resize((nw, nh), resample)
        rgba = Image.new("RGBA", (nw, nh), (255, 255, 255, 0))
        rgba.putalpha(alpha)
        out = os.path.join(HERE, name + ".png")
        rgba.save(out, optimize=True)
        print(f"{name}: {nw}x{nh} from cell bbox x{x0}..{x1} y{y0}..{y1} ({os.path.getsize(out)//1024} KiB)")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
