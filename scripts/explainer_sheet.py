"""Gera a folha de personagens/objetos TecSimples para aprovação visual (data/previews/)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw  # noqa: E402

from backend.app.render.explainer.characters import CHARACTERS, draw_character  # noqa: E402
from backend.app.render.explainer.props import PROPS, label_tag  # noqa: E402
from backend.app.render.explainer.style import (  # noqa: E402
    PALETTES, WHITE, YELLOW, background, floor_shadow, font, text_with_stroke,
)

OUT = Path("data/previews/tecsimples")
OUT.mkdir(parents=True, exist_ok=True)


def sheet(palette_name: str) -> Image.Image:
    pal = PALETTES[palette_name]
    W, H = 2400, 1500
    img = background(W, H, pal)
    d = ImageDraw.Draw(img)
    text_with_stroke(d, (W // 2, 60), f"TecSimples — personagens (fundo: {palette_name})", 52)

    poses = {"hacker": "sneaky", "policial": "point", "dev": "wave", "usuario": "worried",
             "usuaria": "think", "chefe": "shrug", "robo": "cheer"}
    x = 180
    for name in CHARACTERS:
        floor_shadow(img, x, 620, 260, 50, pal)
        ch = draw_character(name, poses[name], height=470)
        img.alpha_composite(ch, (x - ch.width // 2, 620 - ch.height + 12))
        text_with_stroke(d, (x, 680), name.upper(), 34, weight="ExtraBold")
        x += 340

    x, y = 120, 820
    for name, fn in PROPS.items():
        p = fn(150)
        img.alpha_composite(p, (x - p.width // 2, y))
        text_with_stroke(d, (x, y + 175), name.replace("_", " "), 22, weight="SemiBold", stroke_width=3)
        x += 240
        if x > W - 80:
            x, y = 120, y + 230

    tag = label_tag("ADMIN")
    img.alpha_composite(tag, (W - 520, 1270))
    text_with_stroke(d, (300, 1360), "COMO", 86, anchor="lm")
    w_como = d.textlength("COMO ", font=font(86))
    text_with_stroke(d, (300 + w_como, 1360), "ADMINISTRADOR.", 86, fill=YELLOW, anchor="lm")
    return img


def frame_mock(palette_name: str) -> Image.Image:
    """Um quadro 1080x1920 como ficaria no vídeo."""
    pal = PALETTES[palette_name]
    img = background(1080, 1920, pal)
    d = ImageDraw.Draw(img)
    text_with_stroke(d, (540, 120), "@tecsimples", 40, weight="ExtraBold", stroke_width=4)
    floor_shadow(img, 540, 1180, 820, 130, pal)
    hacker = draw_character("hacker", "sneaky", height=600)
    img.alpha_composite(hacker, (150, 1180 - hacker.height + 15))
    srv = PROPS["servidor"](420)
    img.alpha_composite(srv, (560, 1180 - srv.height + 30))
    lk = PROPS["cadeado_aberto"](200)
    img.alpha_composite(lk, (680, 420))
    tag = label_tag("SENHA", size=60)
    img.alpha_composite(tag, (140, 430))
    text_with_stroke(d, (540, 1450), "ROUBOU A", 104)
    text_with_stroke(d, (540, 1580), "SENHA.", 104, fill=YELLOW)
    return img


if __name__ == "__main__":
    for name in PALETTES:
        sheet(name).convert("RGB").save(OUT / f"folha_{name}.png")
    mocks = [frame_mock(n).resize((540, 960)) for n in PALETTES]
    row = Image.new("RGB", (540 * len(mocks) + 20 * (len(mocks) - 1), 960), (0, 0, 0))
    for i, m in enumerate(mocks):
        row.paste(m.convert("RGB"), (i * 560, 0))
    row.save(OUT / "quadros_paletas.png")
    print("ok", OUT)
