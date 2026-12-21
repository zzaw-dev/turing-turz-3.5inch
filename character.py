#!/usr/bin/env python3
"""Sprite renderer for the TURZX 3.5" panel: a small speaking character.

Rendered at 480x320 (landscape), same geometry as the dashboard so the panel
keeps its orientation.  Everything is drawn procedurally with PIL, no assets:
a mint blob with two glowing antennae, eyes that blink, a mouth whose height
follows the TTS amplitude, plus a status label and a wrapped subtitle.

The main loop in monitor.py diffs consecutive frames and only sends the
changed rectangles, so an idle frame costs ~1 KiB and even a blink stays in
the low kilobytes -- well inside the ~120 KB/s USB budget.
"""

import math
import os

from PIL import Image, ImageDraw, ImageFont

WIDTH = 480
HEIGHT = 320

# Sprite box on screen (128x128), centred horizontally.
SPRITE_SIZE = 128
SPRITE_X = (WIDTH - SPRITE_SIZE) // 2
SPRITE_Y = 18

STATES = ("idle", "listening", "thinking", "speaking")

ACCENT = {
    "idle": (95, 227, 192),       # teal
    "listening": (108, 196, 255),  # blue
    "thinking": (255, 200, 102),  # amber
    "speaking": (155, 226, 127),  # green
}

LABEL_CS = {
    "idle": "SPÍM",
    "listening": "POSLOUCHÁM",
    "thinking": "PŘEMÝŠLÍM",
    "speaking": "MLUVÍM",
}

FONT_CANDIDATES = (
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)

BODY = (214, 244, 233)
BODY_EDGE = (120, 190, 175)
INK = (22, 33, 43)
CHEEK = (255, 150, 165)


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


class CharacterRenderer:
    def __init__(self, width=WIDTH, height=HEIGHT):
        self.width = width
        self.height = height
        self._font_text = _load_font(22)
        self._font_label = _load_font(13)
        self._font_hint = _load_font(11)
        self._bg = self._make_background()
        self._sprites = {}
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

    def _sprite(self, state, blink, mouth, pulse):
        """Draw (or fetch) one 128x128 sprite variant."""
        key = (state, blink, mouth, pulse)
        cached = self._sprites.get(key)
        if cached is not None:
            return cached

        s = 4  # supersampling factor for smooth edges
        size = SPRITE_SIZE * s
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        accent = ACCENT.get(state, ACCENT["idle"])

        def sc(*vals):
            return [int(v * s) for v in vals]

        # ---- antennae (drawn first, behind the body) --------------------
        glow = 0.45 + 0.55 * (pulse / 5.0)
        ball = _lerp(
            tuple(int(c * 0.65) for c in accent),
            accent,
            glow,
        )
        for (x0, y0, x1, y1) in ((48, 44, 40, 20), (80, 44, 88, 20)):
            d.line(sc(x0, y0, x1, y1), fill=_lerp(BODY_EDGE, accent, 0.35), width=3 * s)
            r = 5
            cx, cy = x1, y1
            d.ellipse(sc(cx - r, cy - r, cx + r, cy + r), fill=ball)
            if glow > 0.7 and state in ("listening", "thinking", "speaking"):
                rr = r + 3
                d.ellipse(
                    sc(cx - rr, cy - rr, cx + rr, cy + rr),
                    outline=_lerp(tuple(int(c * 0.5) for c in accent), accent, 0.5),
                    width=s,
                )

        # ---- body -------------------------------------------------------
        d.rounded_rectangle(
            sc(26, 30, 102, 118),
            radius=38 * s,
            fill=BODY,
            outline=BODY_EDGE,
            width=2 * s,
        )
        # little feet
        for fx in (44, 84):
            d.ellipse(sc(fx - 10, 112, fx + 10, 126), fill=BODY, outline=BODY_EDGE, width=2 * s)

        # ---- cheeks -----------------------------------------------------
        for cx in (44, 84):
            d.ellipse(sc(cx - 7, 82, cx + 7, 92), fill=_lerp(BODY, CHEEK, 0.55))

        # ---- eyes -------------------------------------------------------
        eye_y = 66
        for ex in (54, 74):
            if blink:
                d.line(sc(ex - 7, eye_y, ex + 7, eye_y), fill=INK, width=3 * s)
            else:
                d.ellipse(sc(ex - 6, eye_y - 9, ex + 6, eye_y + 9), fill=INK)
                d.ellipse(sc(ex - 2, eye_y - 6, ex + 2, eye_y - 2), fill=(255, 255, 255))

        # ---- mouth ------------------------------------------------------
        if mouth <= 0:
            d.arc(sc(56, 86, 72, 100), start=15, end=165, fill=INK, width=3 * s)
        else:
            hw = 5 + min(mouth, 2)       # 6..7 px half-width at 1x
            hh = 1.5 + mouth * 1.6       # 3..10 px half-height at 1x
            d.ellipse(sc(64 - hw, 94 - hh, 64 + hw, 94 + hh), fill=INK)
            d.ellipse(sc(64 - hw * 0.45, 94 + hh * 0.15,
                         64 + hw * 0.45, 94 + hh * 0.85), fill=(220, 90, 110))

        resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)
        img = img.resize((SPRITE_SIZE, SPRITE_SIZE), resample)
        if len(self._sprites) > 240:
            self._sprites.clear()
        self._sprites[key] = img
        return img

    # --------------------------------------------------------------- drawing
    @staticmethod
    def _wrap(text, font, max_width, max_lines=4):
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

    def render(self, state="idle", level=0, text="", t=0.0):
        """Build one 480x320 frame.

        state : idle | listening | thinking | speaking
        level : 0..255 audio amplitude, drives the mouth while speaking
        text  : subtitle text
        t     : seconds since character mode started (drives animation)
        """
        if state not in STATES:
            state = "idle"
        level = max(0, min(255, int(level)))
        text = (text or "").strip()

        blink = (t % 3.4) > 3.28
        if state == "speaking":
            mouth = min(5, max(0, level // 45 + 1)) if level > 8 else 0
        elif state == "listening":
            mouth = 1 if level > 40 else 0
            blink = False
        elif state == "thinking":
            mouth = 1
            blink = False
        else:
            mouth = 0

        pulse = 0 if state == "idle" else int((t * 6) % 6)
        if state == "idle":
            pulse = int((t * 1.5) % 6)

        fkey = (state, blink, mouth, pulse, text, round(t, 2) if state == "thinking" else 0)
        # thinking dots change 4x/s; quantise the clock so the cache hits
        if state == "thinking":
            fkey = (state, blink, mouth, pulse, text, int(t * 4) % 4)
        cached = self._frame_cache.get(fkey)
        if cached is not None:
            return cached

        img = self._bg.copy()
        sprite = self._sprite(state, blink, mouth, pulse)
        img.paste(sprite, (SPRITE_X, SPRITE_Y), sprite)

        d = ImageDraw.Draw(img)
        accent = ACCENT[state]

        # status label, top-left, with animated dots for thinking
        label = LABEL_CS.get(state, "")
        if state == "thinking":
            label += "." * (int(t * 4) % 4)
        d.text((14, 12), label, fill=accent, font=self._font_label, anchor="la")

        # subtle divider under the sprite
        d.line([(24, 158), (self.width - 24, 158)], fill=(34, 48, 66), width=1)

        # subtitle
        if text:
            lines = self._wrap(text, self._font_text, self.width - 44, max_lines=4)
            line_h = 28
            total = line_h * len(lines)
            y0 = 168 + max(0, (HEIGHT - 168 - 22 - total) // 2)
            for i, line in enumerate(lines):
                d.text((self.width // 2, y0 + i * line_h + line_h // 2), line,
                       fill=(236, 242, 250), font=self._font_text, anchor="mm")

        d.text((self.width // 2, self.height - 12), "klávesa = zpět na přehled",
               fill=(70, 88, 110), font=self._font_hint, anchor="mm")

        if len(self._frame_cache) > 64:
            self._frame_cache.clear()
        self._frame_cache[fkey] = img
        return img


if __name__ == "__main__":
    # Offline preview: python3 character.py out_dir
    import sys

    out = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(out, exist_ok=True)
    r = CharacterRenderer()
    samples = [
        ("idle", 0, "", 0.5),
        ("idle", 0, "", 3.3),
        ("listening", 120, "", 0.6),
        ("thinking", 0, "", 1.1),
        ("speaking", 190, "Ahoj, jsem tvoje malá postavička na displeji.", 0.4),
        ("speaking", 60, "Jak ti můžu pomoct?", 0.9),
    ]
    for i, (st, lv, tx, t) in enumerate(samples):
        p = os.path.join(out, f"char_{i}_{st}.png")
        r.render(st, lv, tx, t).save(p)
        print(p)
