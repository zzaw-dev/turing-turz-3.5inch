#!/usr/bin/env python3
"""Sprite renderer for the TURZX 3.5" panel: Íris, the messenger mascot.

The art is a set of white-line-art-on-black panels (assets/iris_*.png), split
from an expression sheet by assets/make_panels.py: one drawing per emotion plus
thoughtful / talking / smiling.  Every panel is a head-and-shoulders bust at the
same scale, so switching panels never changes the framing.

State -> panel (mood neutral):
  idle, listening   smiling (side)
  thinking          thoughtful, hand on chin (side)
  speaking          talking, open mouth (side)
Mood -> panel (overrides the state while set):
  angry      gritted teeth, glare (front)
  surprised  wide eyes, small "o" (front)
  wonder     shocked / astonished (front)
  joy        smiling (side)
  love       blushing + heart (front)
  excited    raised fists + sparkles (front)

The renderer adds the accents on top: a glow ring anchored on the headphone ear
cup (or on the mouth while speaking), a waveform in the right column, the name,
status label and wrapped subtitle.  Moods also recolour the accent (name,
label, ring, bars).  Only dirty rectangles are sent to the panel (~68 KiB for
a panel swap, a few KiB per animation tick).
"""

import math
import os

from PIL import Image, ImageDraw, ImageFont

WIDTH = 480
HEIGHT = 320
ASSET_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")

# left art area (x0, y0, x1, y1) and its centre -- kept compact on purpose:
# a ~164x212 sprite is ~68 KiB per full redraw (~0.6 s at ~120 KiB/s).
AREA_X0, AREA_Y0, AREA_X1, AREA_Y1 = 4, 6, 176, 310
AREA_CX = (AREA_X0 + AREA_X1) // 2
AREA_CY = (AREA_Y0 + AREA_Y1) // 2
SPRITE_MAX_H = 212
SPRITE_MAX_W = 164

# Right text column
COL_X0, COL_X1 = 184, 474
COL_CX = (COL_X0 + COL_X1) // 2

GLOW_STEP = {"idle": 0.45, "speaking": 0.30, "listening": 0.30, "thinking": 0.25,
             "mood": 0.30}
BAR_STEP = 0.22

STATES = ("idle", "listening", "thinking", "speaking")

NAME = "ÍRIS"

ACCENT = {
    "idle": (95, 227, 192),        # teal
    "listening": (108, 196, 255),  # blue
    "thinking": (255, 200, 102),   # amber
    "speaking": (155, 226, 127),   # green
}

LABEL_CS = {
    "idle": "PŘIPRAVEN",
    "listening": "POSLOUCHÁM",
    "thinking": "PŘEMÝŠLÍM",
    "speaking": "MLUVÍM",
}

# panel name -> asset file + anchors as fractions of the sprite image
PANELS = {
    "side_joy":        dict(file="iris_side_joy.png",        ear=(0.43, 0.40), mouth=(0.80, 0.56)),
    "side_thought":    dict(file="iris_side_thought.png",    ear=(0.21, 0.385)),
    "side_talk":       dict(file="iris_side_talk.png",       ear=(0.43, 0.425), mouth=(0.80, 0.59)),
    "front_angry":     dict(file="iris_front_angry.png",     ear=(0.195, 0.40)),
    "front_surprised": dict(file="iris_front_surprised.png", ear=(0.20, 0.40)),
    "front_shocked":   dict(file="iris_front_shocked.png",   ear=(0.20, 0.40)),
    "front_love":      dict(file="iris_front_love.png",      ear=(0.20, 0.40)),
    "front_excited":   dict(file="iris_front_excited.png",   ear=(0.20, 0.40)),
}

STATE_PANEL = {"idle": "side_joy", "listening": "side_joy",
               "thinking": "side_thought", "speaking": "side_talk"}

MOOD_PANEL = {"neutral": None, "angry": "front_angry", "surprised": "front_surprised",
              "wonder": "front_shocked", "joy": "side_joy", "love": "front_love",
              "excited": "front_excited"}
MOOD_NAMES = tuple(MOOD_PANEL.keys())
MOOD_ACCENT = {"angry": (255, 96, 96), "surprised": (255, 210, 90),
               "wonder": (180, 155, 255), "joy": (255, 150, 200),
               "love": (255, 130, 190), "excited": (255, 180, 70)}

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
        self._font_name = _load_font(16)
        self._font_text = _load_font(20)
        self._font_label = _load_font(12)
        self._font_hint = _load_font(10)
        self._bg = self._make_background()
        self._sprites = {}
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

    def _sprite(self, name):
        """Scaled panel sprite placed in the art area: (img, x0, y0, w, h)."""
        cached = self._sprites.get(name)
        if cached is not None:
            return cached
        src = Image.open(os.path.join(ASSET_DIR, PANELS[name]["file"])).convert("RGBA")
        w, h = src.size
        scale = min(SPRITE_MAX_H / h, SPRITE_MAX_W / w)
        nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
        img = src.resize((nw, nh), _resample("LANCZOS", 1))
        result = (img, AREA_CX - nw // 2, AREA_CY - nh // 2, nw, nh)
        self._sprites[name] = result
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

    def _draw_glow(self, img, style, center, tq, level, accent):
        cx, cy = int(round(center[0])), int(round(center[1]))
        R = self._glow_r
        cx = max(R, min(self.width - R, cx))
        cy = max(R, min(self.height - R, cy))
        ov = Image.new("RGBA", (2 * R, 2 * R), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        a = accent

        def ring(radius):
            return (R - radius, R - radius, R + radius, R + radius)

        if style == "idle":
            ph = 0.5 + 0.5 * math.sin(tq * 2.0)
            rr = 17 + 2 * ph
            d.ellipse(ring(rr), outline=a + (int(18 + 55 * ph),), width=2)
        elif style == "listening":
            for k in range(2):
                p = (tq * 1.1 + k * 0.5) % 1.0
                rr = 16 + p * 11
                alpha = int(160 * (1 - p))
                if alpha > 8:
                    d.ellipse(ring(rr), outline=a + (alpha,), width=2)
        elif style == "thinking":
            rr = 17
            d.ellipse(ring(rr), outline=a + (52,), width=1)
            ang = tq * 5.0
            px = R + rr * math.cos(ang)
            py = R + rr * math.sin(ang)
            d.ellipse((px - 3, py - 3, px + 3, py + 3), fill=a + (240,))
        elif style == "mood":
            ph = 0.5 + 0.5 * math.sin(tq * 5.0)
            rr = 17 + 3 * ph
            d.ellipse(ring(rr), outline=a + (int(60 + 110 * ph),), width=2)
            rr2 = 24 + 3 * ph
            d.ellipse(ring(rr2), outline=a + (int(30 + 60 * ph),), width=1)
        else:  # speaking
            lv = max(0, min(255, level)) / 255.0
            rr = 15 + 4 * lv
            d.ellipse(ring(rr), outline=a + (int(80 + 140 * lv),), width=2)

        img.paste(ov, (cx - R, cy - R), ov)

    def _draw_bars(self, img, state, tqb, level, accent):
        n, bw, gap = 12, 7, 7
        base_y = 288
        max_h = 26
        total = n * bw + (n - 1) * gap
        x0 = COL_CX - total // 2
        d = ImageDraw.Draw(img)
        if state in ("speaking", "listening") and level > 4:
            amp = max(0, min(255, level)) / 255.0
            for i in range(n):
                jitter = abs(math.sin(i * 1.7 + tqb * 13.0 + i * 0.4))
                env = 0.35 + 0.65 * jitter
                h = int(max(3, amp * max_h * env))
                d.rounded_rectangle([x0 + i * (bw + gap), base_y - h,
                                     x0 + i * (bw + gap) + bw, base_y],
                                    radius=1, fill=accent)
        else:
            dim = (46, 60, 80)
            for i in range(n):
                d.rounded_rectangle([x0 + i * (bw + gap), base_y - 3,
                                     x0 + i * (bw + gap) + bw, base_y],
                                    radius=1, fill=dim)

    def render(self, state="idle", level=0, text="", t=0.0, mood="neutral"):
        """Build one 480x320 frame.

        state : idle | listening | thinking | speaking
        level : 0..255 audio amplitude (waveform / VU / speech ring)
        text  : subtitle text
        t     : seconds since character mode started (drives animation)
        mood  : neutral | angry | surprised | wonder | joy | love | excited
        """
        if state not in STATES:
            state = "idle"
        if mood not in MOOD_PANEL:
            mood = "neutral"
        level = max(0, min(255, int(level)))
        text = (text or "").strip()

        panel = MOOD_PANEL[mood] or STATE_PANEL[state]
        style = "mood" if mood != "neutral" else state
        accent = MOOD_ACCENT.get(mood) or ACCENT.get(state, ACCENT["idle"])

        gstep = GLOW_STEP[style]
        qg = int(t / gstep)
        qb = int(t / BAR_STEP)
        lq = (level // 24) * 24 if state in ("speaking", "listening") else 0
        key = (panel, style, lq, text, qg, qb)
        cached = self._frame_cache.get(key)
        if cached is not None:
            return cached

        img = self._bg.copy()
        sprite, px0, py0, sw, sh = self._sprite(panel)
        img.paste(sprite, (px0, py0), sprite)

        anchor = PANELS[panel]["ear"]
        if style == "speaking" and "mouth" in PANELS[panel]:
            anchor = PANELS[panel]["mouth"]
        glow_at = (px0 + anchor[0] * sw, py0 + anchor[1] * sh)
        self._draw_glow(img, style, glow_at, qg * gstep, lq, accent)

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
    # Offline preview: python3 character.py out_dir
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
    for mood in ("angry", "surprised", "wonder", "joy", "love", "excited"):
        samples.append(("speaking", 120, "", 0.5, mood))
        samples.append(("idle", 0, "", 0.5, mood))
    for i, (st, lv, tx, t, mood) in enumerate(samples):
        p = os.path.join(out, f"char_{i:02d}_{st}_{mood}.png")
        r.render(st, lv, tx, t, mood=mood).save(p)
        print(p)
