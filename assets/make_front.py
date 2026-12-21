#!/usr/bin/env python3
"""Build assets/iris_front.png from a black-on-white front-view line-art source.

Usage: python3 assets/make_front.py /path/to/front_view.png [out.png]

Same treatment as make_mascot.py: ink (dark pixels) becomes alpha, RGB stays
white so the renderer can paste it on the dark panel background, cropped to its
bounding box and scaled to 600 px tall.
"""
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "iris_front.png")


def main(src_path: str, out_path: str = OUT):
    gray = np.asarray(Image.open(src_path).convert("L"), dtype=np.uint8)
    alpha = (255 - gray).astype(np.uint8)
    ys, xs = np.where(alpha > 100)
    m = 4
    x0, y0 = max(0, xs.min() - m), max(0, ys.min() - m)
    x1, y1 = min(alpha.shape[1] - 1, xs.max() + m), min(alpha.shape[0] - 1, ys.max() + m)
    crop = Image.fromarray(alpha[y0:y1 + 1, x0:x1 + 1], "L")
    w, h = crop.size
    nh = 600
    nw = int(round(w * nh / h))
    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)
    crop = crop.resize((nw, nh), resample)
    rgba = Image.new("RGBA", (nw, nh), (255, 255, 255, 0))
    rgba.putalpha(crop)
    rgba.save(out_path, optimize=True)
    print(f"{out_path}: {nw}x{nh} from bbox x{x0}..{x1} y{y0}..{y1} ({os.path.getsize(out_path)} bytes)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else OUT)
