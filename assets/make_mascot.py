#!/usr/bin/env python3
"""Build assets/hermes_mascot.png from the black-on-white emblem source.

Usage: python3 assets/make_mascot.py /path/to/emblem_source.png [preview_out_dir]

Turns the emblem into panel art:
  * ink (dark pixels) becomes alpha, RGB stays white so the renderer can paste
    it on the dark panel background,
  * the big Debian swirl behind the head and the spiral medallion at the
    bottom are cut out (flood fill from a seed inside the spiral; the bottom
    medallion is replaced with an "I" monogram ring + terminal),
  * the spiral in the headphone cup becomes a speaker-driver (ring + dot),
  * the shield caption "NOUS HERMES" is replaced by her name, "IRIS".

All coordinates below are in source pixels (1024x1024).
"""
import os
import sys
from collections import deque

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "hermes_mascot.png")

FONT_CANDIDATES = (
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)


def _font(size):
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _flood(ink, seed, allowed):
    """8-connected flood fill inside ink & allowed; returns boolean mask."""
    H, W = ink.shape
    seen = np.zeros_like(ink)
    sx, sy = seed
    if not (ink[sy, sx] and allowed[sy, sx]):
        raise SystemExit(f"flood seed {seed} is not ink/allowed")
    dq = deque([(sy, sx)])
    seen[sy, sx] = True
    while dq:
        y, x = dq.popleft()
        for dy in (-1, 0, 1):
            y2 = y + dy
            if y2 < 0 or y2 >= H:
                continue
            for dx in (-1, 0, 1):
                x2 = x + dx
                if 0 <= x2 < W and allowed[y2, x2] and not seen[y2, x2]:
                    seen[y2, x2] = True
                    dq.append((y2, x2))
    return seen


def _components(mask):
    """Label 8-connected components; returns list of (size, bbox, yx_mask)."""
    H, W = mask.shape
    lab = np.zeros(mask.shape, dtype=np.int32)
    out = []
    cur = 0
    for y0 in range(H):
        for x0 in np.where(mask[y0] & (lab[y0] == 0))[0]:
            cur += 1
            dq = deque([(y0, x0)])
            lab[y0, x0] = cur
            n = 0
            minx = maxx = x0
            miny = maxy = y0
            while dq:
                y, x = dq.popleft()
                n += 1
                if x < minx: minx = x
                if x > maxx: maxx = x
                if y < miny: miny = y
                if y > maxy: maxy = y
                for dy in (-1, 0, 1):
                    y2 = y + dy
                    if y2 < 0 or y2 >= H:
                        continue
                    for dx in (-1, 0, 1):
                        x2 = x + dx
                        if 0 <= x2 < W and mask[y2, x2] and not lab[y2, x2]:
                            lab[y2, x2] = cur
                            dq.append((y2, x2))
            out.append((n, (minx, miny, maxx, maxy), cur))
    return out, lab


def build_ink(gray: np.ndarray) -> np.ndarray:
    """Return the panel art as an L-mode 'alpha' image (255 = ink)."""
    ink = gray < 128
    H, W = ink.shape
    yy, xx = np.mgrid[0:H, 0:W]

    # 1. big Debian swirl behind the head: connected to the figure, so flood it
    #    inside a corridor that excludes hair (left of x=655 below y=190) and
    #    the hair strand hanging under the tail (x<705, y>562).
    allowed = ((xx >= 655) | ((yy <= 190) & (xx >= 428))) & ~((xx < 705) & (yy > 562))
    swirl = _flood(ink, (765, 350), ink & allowed)
    ink &= ~swirl

    # 1b. drop small detached specks the swirl cut leaves near the crown
    comps, lab = _components(ink)
    for n, (x0, y0, x1, y1), cid in comps:
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        if n < 400 and 560 <= cx <= 720 and 140 <= cy <= 250:
            ink &= lab != cid

    # 2. bottom spiral medallion: a standalone component, flood it whole
    medallion = _flood(ink, (508, 900), ink)
    ink &= ~medallion

    out = Image.fromarray(np.where(ink, 255, 0).astype(np.uint8), "L")
    d = ImageDraw.Draw(out)

    # 3. headphone ear cup: fill the spiral disc, then a speaker-driver motif
    ec = (424, 351)
    d.ellipse([ec[0] - 31, ec[1] - 31, ec[0] + 31, ec[1] + 31], fill=255)
    d.ellipse([ec[0] - 17, ec[1] - 17, ec[0] + 17, ec[1] + 17], outline=0, width=5)
    d.ellipse([ec[0] - 5, ec[1] - 5, ec[0] + 5, ec[1] + 5], fill=0)

    # 4. bottom medallion replacement: ring + "Í" monogram + terminal stem
    mc = (509, 899)
    d.ellipse([mc[0] - 56, mc[1] - 56, mc[0] + 56, mc[1] + 56], outline=255, width=10)
    f = _font(62)
    d.text((mc[0], mc[1] + 4), "Í", fill=255, font=f, anchor="mm")
    d.line([(mc[0], mc[1] + 54), (mc[0], 982)], fill=255, width=9)
    d.ellipse([mc[0] - 17, 985, mc[0] + 17, 1019], outline=255, width=9)

    # 5. shield caption: blank out NOUS / HERMES, write the name ÍRIS
    d.rectangle([344, 632, 452, 682], fill=255)
    f2 = _font(29)
    d.text((397, 655), "ÍRIS", fill=0, font=f2, anchor="mm")

    return out


def main(src_path: str, preview_dir=None):
    gray = np.asarray(Image.open(src_path).convert("L"), dtype=np.uint8)
    alpha = np.asarray(build_ink(gray))

    ys, xs = np.where(alpha > 100)
    m = 3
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
    rgba.save(OUT, optimize=True)
    print(f"{OUT}: {nw}x{nh} from bbox x{x0}..{x1} y{y0}..{y1} ({os.path.getsize(OUT)} bytes)")

    if preview_dir:
        os.makedirs(preview_dir, exist_ok=True)
        rgb = Image.new("RGB", (w, h), (12, 18, 30))
        white = Image.new("RGB", (w, h), (240, 246, 250))
        rgb.paste(white, (0, 0), Image.fromarray(alpha[y0:y1 + 1, x0:x1 + 1], "L"))
        p = os.path.join(preview_dir, "mascot_preview_dark.png")
        rgb.save(p)
        print(p)


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None)
