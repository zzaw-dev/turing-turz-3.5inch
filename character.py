#!/usr/bin/env python3
"""Sprite renderer for the TURZX 3.5" panel: Íris, the messenger mascot.

The art is assets/hermes_mascot.png: white ink with alpha on transparent, built
from the black-on-white emblem source by assets/make_mascot.py.  She sits on
the left of the 480x320 landscape frame; the right column carries her name, the
status label, the wrapped subtitle, a waveform driven by `level` and a hint.

Two views, both head close-ups at one scale:
  side   the drawn 3/4 profile (assets/hermes_mascot.png) - idle, listening
  front  a dedicated front-facing line-art portrait (assets/iris_front.png,
         generated with Z-Image Turbo and converted by assets/make_front.py)
         - thinking, speaking

Expression animation is applied to the view's master before posing:
  * blink: the eye(s) are squashed (half 0.58, closed 0.16); happy closes them
    into an upward arc;
  * mouth: the closed line is swapped for a white outline whose shape follows
    the expression (open 1..3 sized by speech level, smile, big smile, small/big
    "o", frown, gritted teeth);
  * blush: two pink cheek ovals;
  * mood decals (accent colour, drawn over the frame): anger vein, exclamation
    marks, twinkling stars.
Moods (naštvání / překvapení / udivení / radost / nadšení) override the eyes,
mouth, blush, decal and UI accent colour; `mood neutral` returns to normal.

A blink or mouth change only dirties the few pixels of that feature, so the
animation is cheap on the ~120 KB/s USB link; only a state (pose) change
redraws the art (~68 KiB, ~0.6 s).
"""

import math
import os

from PIL import Image, ImageDraw, ImageFont

WIDTH = 480
HEIGHT = 320

ASSET_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "assets", "hermes_mascot.png")
FRONT_ASSET_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "assets", "iris_front.png")

# left art area (x0, y0, x1, y1) and its centre -- kept compact on purpose:
# a ~164x212 sprite is ~68 KiB per full redraw (~0.6 s at ~120 KiB/s).
AREA_X0, AREA_Y0, AREA_X1, AREA_Y1 = 4, 6, 176, 310
AREA_CX = (AREA_X0 + AREA_X1) // 2
AREA_CY = (AREA_Y0 + AREA_Y1) // 2

# Right text column
COL_X0, COL_X1 = 184, 474
COL_CX = (COL_X0 + COL_X1) // 2

GLOW_STEP = {"idle": 0.45, "speaking": 0.30, "listening": 0.30, "thinking": 0.25}
BAR_STEP = 0.22
EXPR_STEP = 0.12          # blink / mouth clock
DECAL_STEP = 0.25         # mood decal clock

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

# ---- geometry in master pixels ---------------------------------------------
# side 3/4 view (assets/hermes_mascot.png, 474x600)
SIDE_EYE = (259, 170, 297, 202)
SIDE_MOUTH_BOX = (289, 236, 314, 252)
SIDE_MOUTH_C = (301, 245)
SIDE_CHEEKS = [(272, 214, 9, 5)]
SIDE_EAR = (181.5, 176.0)
SIDE_CROP = (118, 28, 348, 315)      # head close-up
SIDE_BUST = (118, 28, 348, 342)      # head + collar
# front view (assets/iris_front.png, 647x600)
FRONT_EYE_L = (210, 236, 286, 302)
FRONT_EYE_R = (352, 236, 430, 302)
FRONT_MOUTH_BOX = (292, 344, 345, 366)
FRONT_MOUTH_C = (318, 354)
FRONT_CHEEKS = [(226, 330, 16, 8), (415, 330, 16, 8)]
FRONT_EAR_L = (169, 261)              # her right ear cup (viewer's left)
FRONT_CROP = (118, 8, 522, 510)       # head close-up (wings out of frame)

VIEW_FEATURES = {
    "side":  dict(eyes=[SIDE_EYE], mouth_box=SIDE_MOUTH_BOX, mouth_c=SIDE_MOUTH_C,
                  cheeks=SIDE_CHEEKS, mouth_scale=1.0),
    "front": dict(eyes=[FRONT_EYE_L, FRONT_EYE_R], mouth_box=FRONT_MOUTH_BOX,
                  mouth_c=FRONT_MOUTH_C, cheeks=FRONT_CHEEKS, mouth_scale=1.8),
}

# view pose: crop box in that view's master, panel size limits, vertical nudge
VIEW_POSES = {
    "side":  dict(max_h=212, max_w=164),
    "front": dict(max_h=212, max_w=164),
}

# state -> pose spec (view, crop, mirror, rotation, glow anchor in view coords)
STATE_POSE = {
    "idle":      dict(view="side",  box=SIDE_CROP,  flip=False, rot=0.0, anchor=SIDE_EAR),
    "listening": dict(view="side",  box=SIDE_CROP,  flip=False, rot=4.0, anchor=SIDE_EAR),
    "thinking":  dict(view="front", box=FRONT_CROP, flip=False, rot=0.0, anchor=FRONT_EAR_L, max_h=198),
    "speaking":  dict(view="front", box=FRONT_CROP, flip=False, rot=0.0, anchor=FRONT_MOUTH_C),
}

BLINK_SQUASH = {"half": 0.58, "closed": 0.16}
BLINK_CYCLE = {"idle": 3.6, "listening": 4.6, "thinking": 2.8, "speaking": 3.0}

# mood table: eye/mouth overrides, blush, decal, accent colour
MOODS = {
    "neutral":   dict(eye=None,    mouth=None,       blush=False, decal=None,
                      accent=None),
    "angry":     dict(eye="half",  mouth="teeth",    blush=False, decal="vein",
                      accent=(255, 96, 96)),
    "surprised": dict(eye="open",  mouth="o_big",    blush=False, decal="exclaim",
                      accent=(255, 210, 90)),
    "wonder":    dict(eye="open",  mouth="o_small",  blush=False, decal="stars1",
                      accent=(180, 155, 255)),
    "joy":       dict(eye="happy", mouth="smile",    blush=True,  decal="stars2",
                      accent=(255, 150, 200)),
    "excited":   dict(eye="happy", mouth="smile_big", blush=True, decal="stars4",
                      accent=(255, 180, 70)),
}
MOOD_NAMES = tuple(MOODS.keys())

STAR_LAYOUT = {
    "stars1": [(0.16, 0.20, 5, 0.0), (0.86, 0.30, 4, 1.5)],
    "stars2": [(0.14, 0.18, 5, 0.0), (0.88, 0.22, 6, 1.1), (0.80, 0.72, 4, 2.2)],
    "stars4": [(0.14, 0.18, 5, 0.0), (0.88, 0.22, 6, 1.1), (0.80, 0.72, 4, 2.2),
               (0.10, 0.52, 5, 0.7), (0.92, 0.56, 4, 1.9)],
}

FONT_CANDIDATES = (
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)

WHITE = (255, 255, 255, 255)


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
        self._font_name = _load_font(16)
        self._font_text = _load_font(20)
        self._font_label = _load_font(12)
        self._font_hint = _load_font(10)
        self._bg = self._make_background()
        self._masters = {"side": Image.open(ASSET_PATH).convert("RGBA"),
                         "front": Image.open(FRONT_ASSET_PATH).convert("RGBA")}
        self._variants = {}
        self._poses = {}
        self._glow_r = 34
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

    # ------------------------------------------------------------- expressions
    def _draw_mouth(self, d, mode, cx, cy, k=1.0):
        w = max(2, int(round(2.5 * k)))
        if mode.startswith("open"):
            n = int(mode[4:])
            hw = (5.5 + n * 1.2) * k
            hh = (1.0 + n * 2.2) * k
            d.ellipse([cx - hw, cy - hh, cx + hw, cy + hh],
                      outline=WHITE, width=w)
        elif mode == "smile":
            d.arc([cx - 8 * k, cy - 7 * k, cx + 8 * k, cy + 5 * k], start=20,
                  end=160, fill=WHITE, width=w + 1)
        elif mode == "smile_big":
            d.arc([cx - 10 * k, cy - 9 * k, cx + 10 * k, cy + 7 * k], start=15,
                  end=165, fill=WHITE, width=w + 1)
        elif mode == "o_small":
            d.ellipse([cx - 4 * k, cy - 4 * k, cx + 4 * k, cy + 4 * k],
                      outline=WHITE, width=w)
        elif mode == "o_big":
            d.ellipse([cx - 6 * k, cy - 7 * k, cx + 6 * k, cy + 7 * k],
                      outline=WHITE, width=w + 1)
        elif mode == "frown":
            d.arc([cx - 8 * k, cy - 1 * k, cx + 8 * k, cy + 11 * k], start=200,
                  end=340, fill=WHITE, width=w + 1)
        elif mode == "teeth":
            d.rounded_rectangle([cx - 8 * k, cy - 3 * k, cx + 8 * k, cy + 3 * k],
                                radius=max(1, int(round(2 * k))), outline=WHITE,
                                width=w)
            for fx in (0.0, -0.5, 0.5):
                d.line([(cx + fx * 8 * k, cy - 3 * k), (cx + fx * 8 * k, cy + 3 * k)],
                       fill=WHITE, width=max(1, int(round(1.5 * k))))

    def _variant(self, view, eye, mouth, blush):
        """View master with the expression applied (cached)."""
        key = (view, eye, mouth, blush)
        img = self._variants.get(key)
        if img is not None:
            return img
        img = self._masters[view].copy()
        feat = VIEW_FEATURES[view]
        d = ImageDraw.Draw(img)

        for (x0, y0, x1, y1) in feat["eyes"]:
            if eye in BLINK_SQUASH:
                patch = img.crop((x0, y0, x1, y1))
                img.paste(Image.new("RGBA", patch.size, (0, 0, 0, 0)), (x0, y0))
                ph = max(2, int(round(patch.height * BLINK_SQUASH[eye])))
                small = patch.resize((patch.width, ph), _resample("LANCZOS", 1))
                cy = (y0 + y1) // 2
                img.paste(small, (x0, cy - ph // 2), small)
                d = ImageDraw.Draw(img)
            elif eye == "happy":
                img.paste(Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0)),
                          (x0, y0))
                d = ImageDraw.Draw(img)
                cy = (y0 + y1) // 2
                eh = y1 - y0
                ew = x1 - x0
                ry = max(7, int(round(eh * 0.23)))
                d.arc([x0 + ew * 0.07, cy - ry, x1 - ew * 0.07, cy + ry],
                      start=200, end=340, fill=WHITE,
                      width=max(3, int(round(eh * 0.085))))

        if mouth and mouth != "line":
            mx0, my0, mx1, my1 = feat["mouth_box"]
            img.paste(Image.new("RGBA", (mx1 - mx0, my1 - my0), (0, 0, 0, 0)),
                      (mx0, my0))
            d = ImageDraw.Draw(img)
            self._draw_mouth(d, mouth, *feat["mouth_c"], k=feat.get("mouth_scale", 1.0))

        if blush:
            d = ImageDraw.Draw(img)
            for (cx, cy, hw, hh) in feat["cheeks"]:
                d.ellipse([cx - hw, cy - hh, cx + hw, cy + hh],
                          fill=(255, 160, 185, 185))

        if len(self._variants) > 14:
            self._variants.pop(next(iter(self._variants)))
        self._variants[key] = img
        return img

    def _pose(self, state, eye="open", mouth="line", blush=False):
        """Build (or fetch) the posed sprite, glow centre and sprite box."""
        key = (state, eye, mouth, blush)
        cached = self._poses.get(key)
        if cached is not None:
            return cached
        spec = STATE_POSE[state]
        base = VIEW_POSES[spec["view"]]
        img = self._variant(spec["view"], eye, mouth, blush)
        ax, ay = spec["anchor"]
        bx0, by0, bx1, by1 = spec["box"]
        img = img.crop((bx0, by0, bx1, by1))
        ax -= bx0
        ay -= by0
        if spec["flip"]:
            img = img.transpose(Image.FLIP_LEFT_RIGHT)
            ax = img.width - ax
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
        max_h = spec.get("max_h", base["max_h"])
        scale = min(max_h / h, base["max_w"] / w)
        nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
        img = img.resize((nw, nh), _resample("LANCZOS", 1))
        ax *= scale
        ay *= scale
        px0 = AREA_CX - nw // 2
        py0 = AREA_CY - nh // 2
        result = (img, px0, py0, (int(round(px0 + ax)), int(round(py0 + ay))),
                  (px0, py0, nw, nh))
        if len(self._poses) > 24:
            self._poses.pop(next(iter(self._poses)))
        self._poses[key] = result
        return result

    @staticmethod
    def _expression(state, t, level_q, mood):
        """Eye / mouth / blush for this moment (quantised clock)."""
        m = MOODS.get(mood, MOODS["neutral"])
        if m["eye"] is not None:
            return m["eye"], m["mouth"] or "line", m["blush"]
        te = int(t / EXPR_STEP) * EXPR_STEP
        cycle = BLINK_CYCLE[state]
        phase = te % cycle
        if state == "thinking":
            eye = "half"
            if phase > cycle - 0.24:
                eye = "closed"
        elif phase > cycle - 0.24:
            eye = "closed"
        elif phase > cycle - 0.36:
            eye = "half"
        else:
            eye = "open"
        mouth = "line"
        if state == "speaking" and level_q >= 24:
            mouth = "open1" if level_q < 96 else ("open2" if level_q < 168 else "open3")
        return eye, mouth, False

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

    def _draw_glow(self, img, state, center, tq, level, accent):
        cx, cy = center
        R = self._glow_r
        cx = max(R, min(self.width - R, cx))
        cy = max(R, min(self.height - R, cy))
        ov = Image.new("RGBA", (2 * R, 2 * R), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        a = accent

        def ring(radius):
            return (R - radius, R - radius, R + radius, R + radius)

        if state == "idle":
            ph = 0.5 + 0.5 * math.sin(tq * 2.0)
            rr = 17 + 2 * ph
            d.ellipse(ring(rr), outline=a + (int(18 + 55 * ph),), width=2)
        elif state == "listening":
            for k in range(2):
                p = (tq * 1.1 + k * 0.5) % 1.0
                rr = 16 + p * 11
                alpha = int(160 * (1 - p))
                if alpha > 8:
                    d.ellipse(ring(rr), outline=a + (alpha,), width=2)
        elif state == "thinking":
            rr = 17
            d.ellipse(ring(rr), outline=a + (52,), width=1)
            ang = tq * 5.0
            px = R + rr * math.cos(ang)
            py = R + rr * math.sin(ang)
            d.ellipse((px - 3, py - 3, px + 3, py + 3), fill=a + (240,))
        else:  # speaking
            lv = max(0, min(255, level)) / 255.0
            rr = 15 + 4 * lv
            d.ellipse(ring(rr), outline=a + (int(80 + 140 * lv),), width=2)

        img.paste(ov, (cx - R, cy - R), ov)

    def _draw_decal(self, img, decal, box, td, accent):
        """Mood symbol overlays (accent colour): vein, exclamation, stars."""
        if not decal:
            return
        x0, y0, w, h = box
        d = ImageDraw.Draw(img)

        if decal == "vein":
            cx, cy = x0 + w - 16, y0 + 24
            pulse = 0.5 + 0.5 * math.sin(td * 8.0)
            r = 7 + 2 * pulse
            alpha = int(190 + 60 * pulse)
            for sx, sy, a0, a1 in ((-1, -1, 0, 90), (1, -1, 90, 180),
                                   (1, 1, 180, 270), (-1, 1, 270, 360)):
                bx, by = cx + sx * 4, cy + sy * 4
                d.arc([bx - r, by - r, bx + r, by + r], start=a0, end=a1,
                      fill=accent + (alpha,), width=2)
        elif decal == "exclaim":
            pulse = 0.5 + 0.5 * math.sin(td * 9.0)
            dy = -1 if pulse > 0.5 else 0
            for fx in (0.13, 0.87):
                cx = x0 + int(w * fx)
                cy = y0 + 12 + dy
                d.line([(cx, cy), (cx, cy + 9)], fill=accent + (240,), width=3)
                d.ellipse([cx - 2, cy + 13, cx + 2, cy + 17],
                          fill=accent + (240,))
        elif decal in STAR_LAYOUT:
            for (fx, fy, size, phase) in STAR_LAYOUT[decal]:
                k = 0.5 + 0.5 * math.sin(td * 5.0 + phase)
                r = max(2.0, size * (0.55 + 0.75 * k))
                alpha = int(110 + 130 * k)
                cx = x0 + fx * w
                cy = y0 + fy * h
                q = r * 0.28
                pts = [(cx, cy - r), (cx + q, cy - q), (cx + r, cy),
                       (cx + q, cy + q), (cx, cy + r), (cx - q, cy + q),
                       (cx - r, cy), (cx - q, cy - q)]
                d.polygon(pts, fill=accent + (alpha,))

    def _draw_bars(self, img, state, tqb, level, accent):
        n, bw, gap = 12, 7, 7
        base_y = 288
        max_h = 26
        total = n * bw + (n - 1) * gap
        x0 = COL_CX - total // 2
        d = ImageDraw.Draw(img)
        a = accent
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

    def render(self, state="idle", level=0, text="", t=0.0, mood="neutral"):
        """Build one 480x320 frame.

        state : idle | listening | thinking | speaking
        level : 0..255 audio amplitude (waveform/VU / mouth / speech ring)
        text  : subtitle text
        t     : seconds since character mode started (drives animation)
        mood  : neutral | angry | surprised | wonder | joy | excited
        """
        if state not in STATES:
            state = "idle"
        if mood not in MOODS:
            mood = "neutral"
        level = max(0, min(255, int(level)))
        text = (text or "").strip()

        gstep = GLOW_STEP[state]
        qg = int(t / gstep)
        qb = int(t / BAR_STEP)
        qd = int(t / DECAL_STEP)
        lq = (level // 24) * 24 if state in ("speaking", "listening") else 0
        eye, mouth, blush = self._expression(state, t, lq, mood)
        m = MOODS[mood]
        accent = m["accent"] or ACCENT.get(state, ACCENT["idle"])
        key = (state, eye, mouth, blush, lq, text, qg, qb, qd, mood)
        cached = self._frame_cache.get(key)
        if cached is not None:
            return cached

        img = self._bg.copy()
        sprite, px0, py0, glow_at, box = self._pose(state, eye, mouth, blush)
        img.paste(sprite, (px0, py0), sprite)
        self._draw_glow(img, state, glow_at, qg * gstep, lq, accent)
        self._draw_decal(img, m["decal"], box, qd * DECAL_STEP, accent)

        d = ImageDraw.Draw(img)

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
            lines = self._wrap(text, self._font_text, COL_X1 - COL_X0 - 8, max_lines=6)
            line_h = 27
            total_h = line_h * len(lines)
            y0 = 54 + max(0, (176 - total_h) // 2)
            for i, line in enumerate(lines):
                d.text((COL_CX, y0 + i * line_h + line_h // 2), line,
                       fill=(236, 242, 250), font=self._font_text, anchor="mm")

        self._draw_bars(img, state, qb * BAR_STEP, lq, accent)

        d.text((COL_CX, 307), "SUPER+SHIFT+V = mluvit",
               fill=(70, 88, 110), font=self._font_hint, anchor="mm")

        if len(self._frame_cache) > 6:
            self._frame_cache.clear()
        self._frame_cache[key] = img
        return img


if __name__ == "__main__":
    # Offline preview: python3 character.py out_dir [mood]
    import sys

    out = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(out, exist_ok=True)
    r = CharacterRenderer()
    samples = [
        ("idle", 0, "", 0.5, "neutral"),
        ("listening", 120, "", 0.6, "neutral"),
        ("thinking", 0, "", 1.1, "neutral"),
        ("speaking", 200, "Ahoj, jsem Íris a bydlím v displeji.", 0.4, "neutral"),
        ("speaking", 60, "Jak ti můžu pomoct?", 1.0, "neutral"),
    ]
    for mood in ("angry", "surprised", "wonder", "joy", "excited"):
        samples.append(("speaking", 120, "", 0.5, mood))
        samples.append(("idle", 0, "", 0.5, mood))
    for i, (st, lv, tx, t, mood) in enumerate(samples):
        p = os.path.join(out, f"char_{i:02d}_{st}_{mood}.png")
        r.render(st, lv, tx, t, mood=mood).save(p)
        print(p)
