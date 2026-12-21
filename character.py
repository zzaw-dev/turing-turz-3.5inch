#!/usr/bin/env python3
"""Sprite renderer for the TURZX 3.5" panel: Íris, the messenger mascot.

The art is assets/hermes_mascot.png: white ink with alpha on transparent, built
from the black-on-white emblem source by assets/make_mascot.py.  She sits on
the left of the 480x320 landscape frame; the right column carries her name, the
status label, the wrapped subtitle, a waveform driven by `level` and a hint.

Each interaction state shows her from a different angle by cropping/rotating
the master art (head close-up while listening, tilted full figure while
thinking, face-and-chest while speaking), with a glow effect anchored to a
feature of the drawing (headphone ear cup / mouth).

Animation is quantised on purpose: the USB link is ~120 KB/s and the frame loop
sends only changed rectangles, so glow rings tick every 0.25-0.45 s and the
waveform every 0.22 s.  Between ticks frames are identical and cost zero bytes.
A pose change redraws the whole left panel once (~145 KiB, ~1.2 s).
"""

import math
import os

from PIL import Image, ImageDraw, ImageFont

WIDTH = 480
HEIGHT = 320

ASSET_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "assets", "hermes_mascot.png")

# left art area (x0, y0, x1, y1) and its centre
AREA_X0, AREA_Y0, AREA_X1, AREA_Y1 = 4, 6, 244, 310
AREA_CX = (AREA_X0 + AREA_X1) // 2
AREA_CY = (AREA_Y0 + AREA_Y1) // 2

# Right text column
COL_X0, COL_X1 = 252, 474
COL_CX = (COL_X0 + COL_X1) // 2

GLOW_STEP = {"idle": 0.45, "speaking": 0.30, "listening": 0.30, "thinking": 0.25}
BAR_STEP = 0.22

STATES = ("idle", "listening", "thinking", "speaking")

NAME = "ÍRIS"

ACCENT = {
    "idle": (95, 227, 192),       # teal
    "listening": (108, 196, 255),  # blue
    "thinking": (255, 200, 102),  # amber
    "speaking": (155, 226, 127),  # green
}

LABEL_CS = {
    "idle": "PŘIPRAVEN",
    "listening": "POSLOUCHÁM",
    "thinking": "PŘEMÝŠLÍM",
    "speaking": "MLUVÍM",
}

# Anchors in master-asset pixels (474x600).
ANCHOR_EAR = (181.5, 176.0)    # headphone ear cup centre
ANCHOR_MOUTH = (305.0, 250.0)  # her mouth

# Per-state pose: optional crop box (master pixels), rotation (deg, PIL CCW),
# target size on the panel (fits both limits), and which anchor the glow
# effect follows.  Crops avoid the digit columns and the shield caption so no
# text is ever sliced by the frame edge.
POSES = {
    "idle":      dict(box=None,                 rot=0.0,  max_h=300, max_w=236, anchor=ANCHOR_EAR),
    "listening": dict(box=(130, 25, 340, 300),  rot=5.0,  max_h=300, max_w=236, anchor=ANCHOR_EAR),
    "thinking":  dict(box=None,                 rot=-8.0, max_h=282, max_w=236, anchor=ANCHOR_EAR),
    "speaking":  dict(box=(160, 60, 352, 350),  rot=-3.0, max_h=300, max_w=236, anchor=ANCHOR_MOUTH),
}

FONT_CANDIDATES = (
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)


def _find_font():
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return path
    return None


def _load_font(size):
    path = _find_font()
    if path:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    return ImageFont.load_default()


def _lerp(c1, c2, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


def _resample(name, fallback):
    return getattr(getattr(Image, "Resampling", Image), name, fallback)


class CharacterRenderer:
    def __init__(self, width=WIDTH, height=HEIGHT):
        self.width = width
        self.height = height
        self._font_name = _load_font(15)
        self._font_text = _load_font(18)
        self._font_label = _load_font(11)
        self._font_hint = _load_font(10)
        self._bg = self._make_background()
        self._master = Image.open(ASSET_PATH).convert("RGBA")
        self._poses = {}
        self._glow_r = 46
        self._frame_cache = {}

    # ---------------------------------------------------------------- helpers
    def _make_background(self):
        img = Image.new("RGB", (self.width, self.height))
        top = (10, 16, 28)
        bottom = (20, 29, 44)
        px = img.load()
        for y in range(self.height):
            row_color = _lerp(top, bottom, y / max(1, self.height - 1))
            for x in range(self.width):
                px[x, y] = row_color
        return img

    def _pose(self, state):
        """Build (or fetch) the posed sprite and its glow centre in frame px."""
        cached = self._poses.get(state)
        if cached is not None:
            return cached
        spec = POSES[state]
        img = self._master
        ax, ay = spec["anchor"]
        if spec["box"]:
            bx0, by0, bx1, by1 = spec["box"]
            img = img.crop((bx0, by0, bx1, by1))
            ax -= bx0
            ay -= by0
        ang = spec["rot"]
        if ang:
            w, h = img.size
            t = math.radians(ang)
            dx, dy = ax - w / 2.0, ay - h / 2.0
            img = img.rotate(ang, expand=True, resample=_resample("BICUBIC", 3),
                             fillcolor=(0, 0, 0, 0))
            nw, nh = img.size
            ax = nw / 2.0 + dx * math.cos(t) + dy * math.sin(t)
            ay = nh / 2.0 - dx * math.sin(t) + dy * math.cos(t)
        w, h = img.size
        scale = min(spec["max_h"] / h, spec["max_w"] / w)
        nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
        img = img.resize((nw, nh), _resample("LANCZOS", 1))
        ax *= scale
        ay *= scale
        px0 = AREA_CX - nw // 2
        py0 = AREA_CY - nh // 2
        result = (img, px0, py0, (int(round(px0 + ax)), int(round(py0 + ay))))
        self._poses[state] = result
        return result

    # --------------------------------------------------------------- drawing
    @staticmethod
    def _wrap(text, font, max_width, max_lines=7):
        words = text.split()
        lines, cur = [], ""
        for w in words:
            trial = (cur + " " + w).strip()
            if font.getlength(trial) <= max_width:
                cur = trial
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            while lines and font.getlength(lines[-1] + "…") > max_width:
                lines[-1] = lines[-1][:-1]
            lines[-1] = lines[-1].rstrip() + "…"
        return lines

    def _draw_glow(self, img, state, center, tq, level):
        cx, cy = center
        R = self._glow_r
        cx = max(R, min(self.width - R, cx))
        cy = max(R, min(self.height - R, cy))
        ov = Image.new("RGBA", (2 * R, 2 * R), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        a = ACCENT.get(state, ACCENT["idle"])

        def ring(radius):
            return (R - radius, R - radius, R + radius, R + radius)

        if state == "idle":
            ph = 0.5 + 0.5 * math.sin(tq * 2.0)
            rr = 24 + 3 * ph
            d.ellipse(ring(rr), outline=a + (int(18 + 55 * ph),), width=2)
        elif state == "listening":
            for k in range(2):
                p = (tq * 1.1 + k * 0.5) % 1.0
                rr = 22 + p * 16
                alpha = int(160 * (1 - p))
                if alpha > 8:
                    d.ellipse(ring(rr), outline=a + (alpha,), width=2)
        elif state == "thinking":
            rr = 24
            d.ellipse(ring(rr), outline=a + (52,), width=1)
            ang = tq * 5.0
            px = R + rr * math.cos(ang)
            py = R + rr * math.sin(ang)
            d.ellipse((px - 4, py - 4, px + 4, py + 4), fill=a + (240,))
        else:  # speaking
            lv = max(0, min(255, level)) / 255.0
            rr = 22 + 5 * lv
            d.ellipse(ring(rr), outline=a + (int(80 + 140 * lv),), width=2)

        img.paste(ov, (cx - R, cy - R), ov)

    def _draw_bars(self, img, state, tqb, level):
        n, bw, gap = 10, 6, 6
        base_y = 288
        max_h = 26
        total = n * bw + (n - 1) * gap
        x0 = COL_CX - total // 2
        d = ImageDraw.Draw(img)
        a = ACCENT.get(state, ACCENT["idle"])
        if state in ("speaking", "listening") and level > 4:
            amp = max(0, min(255, level)) / 255.0
            for i in range(n):
                jitter = abs(math.sin(i * 1.7 + tqb * 13.0 + i * 0.4))
                env = 0.35 + 0.65 * jitter
                h = int(max(3, amp * max_h * env))
                d.rounded_rectangle([x0 + i * (bw + gap), base_y - h,
                                     x0 + i * (bw + gap) + bw, base_y],
                                    radius=1, fill=a)
        else:
            dim = (46, 60, 80)
            for i in range(n):
                d.rounded_rectangle([x0 + i * (bw + gap), base_y - 3,
                                     x0 + i * (bw + gap) + bw, base_y],
                                    radius=1, fill=dim)

    def render(self, state="idle", level=0, text="", t=0.0):
        """Build one 480x320 frame.

        state : idle | listening | thinking | speaking
        level : 0..255 audio amplitude (waveform/VU / speech ring)
        text  : subtitle text
        t     : seconds since character mode started (drives animation)
        """
        if state not in STATES:
            state = "idle"
        level = max(0, min(255, int(level)))
        text = (text or "").strip()

        gstep = GLOW_STEP[state]
        qg = int(t / gstep)
        qb = int(t / BAR_STEP)
        lq = (level // 24) * 24 if state in ("speaking", "listening") else 0
        key = (state, lq, text, qg, qb)
        cached = self._frame_cache.get(key)
        if cached is not None:
            return cached

        img = self._bg.copy()
        sprite, px0, py0, glow_at = self._pose(state)
        img.paste(sprite, (px0, py0), sprite)
        self._draw_glow(img, state, glow_at, qg * gstep, lq)

        d = ImageDraw.Draw(img)
        accent = ACCENT.get(state, ACCENT["idle"])

        # column divider
        d.line([(COL_X0 - 4, 14), (COL_X0 - 4, 300)], fill=(30, 44, 62), width=1)

        # her name + status label
        d.text((COL_X0 + 4, 10), NAME, fill=accent, font=self._font_name, anchor="la")
        label = "● " + LABEL_CS.get(state, "")
        if state == "thinking":
            label += "." * (qb % 4)
        d.text((COL_X0 + 4, 31), label, fill=accent, font=self._font_label, anchor="la")

        # subtitle, vertically centred in the column
        if text:
            lines = self._wrap(text, self._font_text, COL_X1 - COL_X0 - 8, max_lines=7)
            line_h = 25
            total_h = line_h * len(lines)
            y0 = 52 + max(0, (178 - total_h) // 2)
            for i, line in enumerate(lines):
                d.text((COL_CX, y0 + i * line_h + line_h // 2), line,
                       fill=(236, 242, 250), font=self._font_text, anchor="mm")

        self._draw_bars(img, state, qb * BAR_STEP, lq)

        d.text((COL_CX, 307), "SUPER+SHIFT+V = přehled",
               fill=(70, 88, 110), font=self._font_hint, anchor="mm")

        if len(self._frame_cache) > 6:
            self._frame_cache.clear()
        self._frame_cache[key] = img
        return img


if __name__ == "__main__":
    # Offline preview: python3 character.py out_dir
    import sys

    out = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(out, exist_ok=True)
    r = CharacterRenderer()
    samples = [
        ("idle", 0, "", 0.5),
        ("listening", 120, "", 0.6),
        ("thinking", 0, "", 1.1),
        ("speaking", 190, "Ahoj, jsem Íris a bydlím v displeji.", 0.4),
        ("speaking", 60, "Jak ti můžu pomoct?", 1.0),
    ]
    for i, (st, lv, tx, t) in enumerate(samples):
        p = os.path.join(out, f"char_{i}_{st}.png")
        r.render(st, lv, tx, t).save(p)
        print(p)
