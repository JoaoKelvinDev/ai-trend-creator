"""Identidade visual TecSimples: paletas, fontes e helpers de desenho (Pillow).

Tudo é desenhado em código (licença própria do projeto). Fonte: Poppins (SIL OFL 1.1),
arquivos em ./fonts com OFL.txt.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONTS_DIR = Path(__file__).parent / "fonts"

OUTLINE = (27, 27, 47, 255)       # contorno escuro (quase preto azulado)
WHITE = (255, 255, 255, 255)
YELLOW = (255, 210, 63, 255)      # destaque principal
RED = (239, 83, 80, 255)
GREEN = (102, 187, 106, 255)
BLUE = (66, 133, 244, 255)
SKIN_LIGHT = (247, 206, 170, 255)
SKIN_MED = (222, 170, 125, 255)
SKIN_DARK = (150, 100, 70, 255)


@dataclass(frozen=True)
class Palette:
    name: str
    background: tuple[int, int, int, int]
    dots: tuple[int, int, int, int]
    floor: tuple[int, int, int, int]
    accent: tuple[int, int, int, int] = YELLOW


PALETTES = {
    "roxo": Palette("roxo", (43, 29, 92, 255), (64, 48, 122, 255), (61, 45, 120, 255)),
    "petroleo": Palette("petroleo", (14, 58, 70, 255), (26, 80, 94, 255), (22, 76, 90, 255)),
    "grafite": Palette("grafite", (34, 38, 48, 255), (50, 56, 70, 255), (48, 54, 68, 255)),
    "marinho": Palette("marinho", (28, 44, 92, 255), (42, 60, 115, 255), (40, 58, 112, 255)),
}


@lru_cache(maxsize=32)
def font(size: int, weight: str = "Black") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS_DIR / f"Poppins-{weight}.ttf"), size)


def background(width: int, height: int, palette: Palette, *, dot_step: int = 46) -> Image.Image:
    """Fundo liso com grade de pontinhos discretos."""
    img = Image.new("RGBA", (width, height), palette.background)
    d = ImageDraw.Draw(img)
    r = 3
    for y in range(dot_step // 2, height, dot_step):
        for x in range(dot_step // 2, width, dot_step):
            d.ellipse((x - r, y - r, x + r, y + r), fill=palette.dots)
    return img


def floor_shadow(img: Image.Image, cx: int, cy: int, w: int, h: int, palette: Palette) -> None:
    ImageDraw.Draw(img).ellipse((cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2), fill=palette.floor)


def text_with_stroke(
    draw: ImageDraw.ImageDraw, xy: tuple[float, float], text: str, size: int, *,
    fill=WHITE, stroke=OUTLINE, stroke_width: int | None = None, anchor: str = "mm", weight: str = "Black",
) -> None:
    draw.text(
        xy, text, font=font(size, weight), fill=fill, anchor=anchor,
        stroke_width=stroke_width if stroke_width is not None else max(2, size // 9),
        stroke_fill=stroke,
    )


def supersampled(width: int, height: int, factor: int = 2):
    """Cria camada RGBA em resolução maior (antialias ao reduzir com `finish`)."""
    return Image.new("RGBA", (width * factor, height * factor), (0, 0, 0, 0)), factor


def finish(layer: Image.Image, factor: int) -> Image.Image:
    if factor == 1:
        return layer
    return layer.resize((layer.width // factor, layer.height // factor), Image.LANCZOS)
