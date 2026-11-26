"""Folhas de aprovação visual TecSimples (data/previews/tecsimples/).

- elenco.png: cada papel em 3 variações (sementes diferentes) e poses
- cenarios.png: os cenários com dois personagens em cena, como quadros de vídeo
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw  # noqa: E402

from backend.app.render.explainer.characters import ROLES, draw_character, feet_offset  # noqa: E402
from backend.app.render.explainer.props import PROPS, label_tag  # noqa: E402
from backend.app.render.explainer.scenarios import SCENARIOS, render_scenario  # noqa: E402
from backend.app.render.explainer.style import PALETTES, YELLOW, background, font, text_with_stroke  # noqa: E402

OUT = Path("data/previews/tecsimples")
OUT.mkdir(parents=True, exist_ok=True)

POSE_CYCLE = ["idle", "wave", "point", "think", "worried", "cheer", "sneaky", "surprised",
              "explain", "angry", "shrug", "walk", "sad", "typing", "point_up"]


def place(img, ch, x, floor_y):
    fx, fy = feet_offset(ch)
    img.alpha_composite(ch, (int(x - fx), int(floor_y - fy)))


def cast_sheet() -> Image.Image:
    cols, rows = len(ROLES), 3
    cw, rh = 300, 520
    img = background(cols * cw, rows * rh + 120, PALETTES["roxo"])
    d = ImageDraw.Draw(img)
    text_with_stroke(d, (img.width // 2, 60), "TecSimples — elenco (cada papel, 3 variações)", 48)
    for col, role in enumerate(ROLES):
        for row in range(rows):
            pose = POSE_CYCLE[(col * 3 + row) % len(POSE_CYCLE)]
            ch = draw_character(role, pose, height=380, seed=row + 1)
            place(img, ch, col * cw + cw // 2, 120 + row * rh + 430)
        text_with_stroke(d, (col * cw + cw // 2, 120 + rows * rh - 40), role.upper(), 30, weight="ExtraBold")
    return img


def scenario_frame(name: str, variant: int, roles, poses, caption) -> Image.Image:
    bg, floor_y = render_scenario(name, variant)
    img = bg.copy()
    d = ImageDraw.Draw(img)
    for i, (role, pose) in enumerate(zip(roles, poses)):
        ch = draw_character(role, pose, height=560, seed=variant * 7 + i, flip=(i == 1))
        place(img, ch, 300 + i * 480, floor_y)
    text_with_stroke(d, (540, 110), "@tecsimples", 40, weight="ExtraBold", stroke_width=4)
    words = caption.split()
    f = font(100)
    total = d.textlength(" ".join(words), font=f)
    x = 540 - total / 2
    for i, w in enumerate(words):
        fill = YELLOW if i == len(words) - 1 else (255, 255, 255, 255)
        text_with_stroke(d, (x, 1560), w, 100, fill=fill, anchor="lm")
        x += d.textlength(w + " ", font=f)
    return img


SCENES = [
    ("escritorio", ["chefe", "dev"], ["shrug", "explain"], "EXPLICA DE NOVO?"),
    ("sala", ["idoso", "golpista"], ["worried", "sneaky"], "LIGAÇÃO DO BANCO"),
    ("quarto_gamer", ["estudante", "hacker"], ["surprised", "typing"], "CONTA ROUBADA"),
    ("cidade", ["usuario", "robo"], ["walk", "wave"], "A IA CHEGOU"),
    ("banco", ["atendente", "usuario"], ["explain", "think"], "PIX AGENDADO"),
    ("data_center", ["especialista", "hacker"], ["point", "sneaky"], "O SERVIDOR CAIU"),
    ("escola", ["dev", "estudante"], ["point_up", "think"], "SENHA FORTE"),
    ("loja", ["golpista", "usuario"], ["sneaky", "surprised"], "PROMOÇÃO FALSA"),
    ("delegacia", ["detetive", "policial"], ["think", "point"], "A PISTA"),
    ("cafe", ["usuario", "hacker"], ["typing", "sneaky"], "WI-FI GRÁTIS?"),
    ("estudio", ["robo", "dev"], ["cheer", "wave"], "ENTENDEU?"),
]


if __name__ == "__main__":
    cast_sheet().convert("RGB").save(OUT / "elenco.png")
    frames = [scenario_frame(n, v, r, p, c).resize((360, 640)) for v, (n, r, p, c) in enumerate(SCENES, start=1)]
    cols = 6
    rows = (len(frames) + cols - 1) // cols
    grid = Image.new("RGB", (cols * 370, rows * 650), (0, 0, 0))
    for i, f in enumerate(frames):
        grid.paste(f.convert("RGB"), ((i % cols) * 370, (i // cols) * 650))
    grid.save(OUT / "cenarios.png")
    big = scenario_frame(*SCENES[1][:1], 1, SCENES[1][1], SCENES[1][2], SCENES[1][3])
    tag = label_tag("GOLPE", size=64)
    big.alpha_composite(tag, (620, 420))
    big.convert("RGB").save(OUT / "quadro_exemplo.png")
    print("ok", OUT)
