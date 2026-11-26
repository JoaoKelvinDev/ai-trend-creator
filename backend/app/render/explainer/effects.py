"""Reações sobre a cabeça dos personagens (estilo cartoon): !, ?, suor, raiva, estrelas, ideia..."""

from __future__ import annotations

import math
from functools import lru_cache

from PIL import Image, ImageDraw

from backend.app.render.explainer.style import OUTLINE, WHITE, YELLOW, finish, font

RED = (239, 83, 80, 255)
BLUE = (100, 181, 246, 255)
PINK = (236, 64, 122, 255)

# Reação automática quando o personagem assume a expressão
EXPRESSION_EMOTE = {
    "surprised": "exclamacao", "worried": "suor", "angry": "raiva", "laugh": "estrelas",
    "grin": None, "sad": "suor", "sly": None, "neutral": None,
}
POSE_EMOTE = {"think": "interrogacao", "cheer": "estrelas", "facepalm": "suor", "wink": "coracao"}


def _canvas(size):
    k = 2
    img = Image.new("RGBA", (size * k, size * k), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img), k


@lru_cache(maxsize=32)
def emote(name: str, size: int = 120) -> Image.Image:
    img, d, k = _canvas(size)
    s = size * k
    lw = max(4, size // 18) * k
    if name in ("exclamacao", "interrogacao"):
        txt = "!" if name == "exclamacao" else "?"
        d.ellipse((s * 0.1, s * 0.05, s * 0.9, s * 0.85), fill=WHITE, outline=OUTLINE, width=lw)
        d.polygon([(s * 0.35, s * 0.75), (s * 0.3, s * 0.98), (s * 0.55, s * 0.8)], fill=WHITE, outline=OUTLINE)
        d.text((s * 0.5, s * 0.45), txt, font=font(int(s * 0.55)), fill=RED if txt == "!" else OUTLINE, anchor="mm")
    elif name == "suor":
        pts = [(s * 0.5, s * 0.05)]
        for i in range(21):
            a = math.pi * i / 20
            pts.append((s * 0.5 + math.cos(a) * s * 0.28, s * 0.62 + math.sin(a) * s * 0.28))
        d.polygon(pts, fill=BLUE, outline=OUTLINE, width=lw)
        d.ellipse((s * 0.36, s * 0.55, s * 0.46, s * 0.7), fill=WHITE)
    elif name == "raiva":
        for a in range(4):
            ang = math.radians(45 + a * 90)
            cx, cy = s / 2 + math.cos(ang) * s * 0.18, s / 2 + math.sin(ang) * s * 0.18
            d.arc((cx - s * 0.2, cy - s * 0.2, cx + s * 0.2, cy + s * 0.2), math.degrees(ang) + 90, math.degrees(ang) + 270,
                  fill=RED, width=int(lw * 1.6))
    elif name == "estrelas":
        for (cx, cy, r) in ((0.3, 0.35, 0.22), (0.72, 0.25, 0.15), (0.68, 0.7, 0.18)):
            pts = []
            for i in range(10):
                a = math.pi / 2 + i * math.pi / 5
                rr = r * s if i % 2 == 0 else r * s * 0.45
                pts.append((cx * s + rr * math.cos(a), cy * s - rr * math.sin(a)))
            d.polygon(pts, fill=YELLOW, outline=OUTLINE, width=max(2, lw // 2))
    elif name == "ideia":
        d.ellipse((s * 0.22, s * 0.05, s * 0.78, s * 0.6), fill=YELLOW, outline=OUTLINE, width=lw)
        d.rectangle((s * 0.36, s * 0.58, s * 0.64, s * 0.8), fill=(176, 186, 200, 255), outline=OUTLINE, width=lw)
        for a in (-60, -30, 0, 30, 60):
            r = math.radians(a - 90)
            d.line([(s / 2 + math.cos(r) * s * 0.36, s * 0.32 + math.sin(r) * s * 0.36),
                    (s / 2 + math.cos(r) * s * 0.48, s * 0.32 + math.sin(r) * s * 0.48)], fill=YELLOW, width=lw)
    elif name == "coracao":
        d.ellipse((s * 0.12, s * 0.15, s * 0.52, s * 0.55), fill=PINK, outline=OUTLINE, width=lw)
        d.ellipse((s * 0.48, s * 0.15, s * 0.88, s * 0.55), fill=PINK, outline=OUTLINE, width=lw)
        d.polygon([(s * 0.14, s * 0.42), (s * 0.86, s * 0.42), (s * 0.5, s * 0.9)], fill=PINK, outline=OUTLINE)
        d.rectangle((s * 0.2, s * 0.3, s * 0.8, s * 0.45), fill=PINK)
    elif name == "zzz":
        for i, (x, y, z) in enumerate(((0.25, 0.75, 0.3), (0.5, 0.45, 0.24), (0.72, 0.2, 0.18))):
            d.text((x * s, y * s), "Z", font=font(int(z * s * 1.6)), fill=WHITE, anchor="mm",
                   stroke_width=lw // 2, stroke_fill=OUTLINE)
    elif name == "dinheiro":
        d.text((s / 2, s / 2), "$", font=font(int(s * 0.8)), fill=(102, 187, 106, 255), anchor="mm",
               stroke_width=lw, stroke_fill=OUTLINE)
    return finish(img, k)


EMOTES = ("exclamacao", "interrogacao", "suor", "raiva", "estrelas", "ideia", "coracao", "zzz", "dinheiro")
