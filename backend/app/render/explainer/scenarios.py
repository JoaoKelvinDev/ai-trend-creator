"""Cenários ilustrados TecSimples (1080x1920), flat com contorno, desenhados em código.

Cada cenário devolve (imagem RGBA, floor_y). Personagens pisam em floor_y; a faixa abaixo do
chão é lisa e escura o bastante para a legenda ficar legível. `variant` muda cores/detalhes
para o mesmo cenário não parecer idêntico em vídeos diferentes.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable

from PIL import Image, ImageDraw

from backend.app.render.explainer.style import OUTLINE, WHITE, YELLOW, finish, font

W, H = 1080, 1920
FLOOR_Y = 1330
K = 2  # supersampling
LINE = 6


@dataclass
class Canvas:
    img: Image.Image
    d: ImageDraw.ImageDraw
    rnd: random.Random

    def rect(self, box, fill, r=0, outline=True, width=LINE):
        b = tuple(v * K for v in box)
        if r:
            self.d.rounded_rectangle(b, radius=r * K, fill=fill, outline=OUTLINE if outline else None,
                                     width=width * K if outline else 0)
        else:
            self.d.rectangle(b, fill=fill, outline=OUTLINE if outline else None, width=width * K if outline else 0)

    def ellipse(self, box, fill, outline=True):
        self.d.ellipse(tuple(v * K for v in box), fill=fill, outline=OUTLINE if outline else None,
                       width=LINE * K if outline else 0)

    def line(self, pts, fill=OUTLINE, width=LINE):
        self.d.line([(x * K, y * K) for x, y in pts], fill=fill, width=width * K, joint="curve")

    def poly(self, pts, fill, outline=True):
        self.d.polygon([(x * K, y * K) for x, y in pts], fill=fill, outline=OUTLINE if outline else None,
                       width=LINE * K if outline else 0)

    def text(self, xy, txt, size, fill=OUTLINE, weight="Black"):
        self.d.text((xy[0] * K, xy[1] * K), txt, font=font(size * K, weight), fill=fill, anchor="mm")


def _new(wall, floor, variant: int) -> Canvas:
    img = Image.new("RGBA", (W * K, H * K), wall)
    c = Canvas(img, ImageDraw.Draw(img), random.Random(variant))
    c.rect((0, FLOOR_Y - 40, W, H), floor, outline=False)
    c.line([(0, FLOOR_Y - 40), (W, FLOOR_Y - 40)], width=8)
    return c


def _shade(color, amount):
    return tuple(max(0, min(255, v + amount)) for v in color[:3]) + (255,)


def _pick(rnd, options):
    return options[rnd.randrange(len(options))]


def _window(c: Canvas, x, y, w, h, sky, night=False):
    c.rect((x, y, x + w, y + h), sky, r=10)
    for i in range(5):
        bx = x + 20 + i * (w - 40) / 5
        bh = c.rnd.randint(int(h * 0.3), int(h * 0.75))
        c.rect((bx, y + h - bh, bx + (w - 40) / 5 - 8, y + h - 6), _shade(sky, -70), outline=False)
        for wy in range(int(y + h - bh + 14), int(y + h - 20), 30):
            c.rect((bx + 10, wy, bx + 22, wy + 12), YELLOW if night else _shade(sky, 40), outline=False)
    c.line([(x + w / 2, y), (x + w / 2, y + h)])
    c.line([(x, y + h / 2), (x + w, y + h / 2)])
    c.rect((x, y, x + w, y + h), None, r=10)


def _plant(c: Canvas, x, base_y):
    for dx, dy in ((-40, -150), (0, -190), (40, -150), (-20, -110), (25, -115)):
        c.ellipse((x + dx - 30, base_y + dy - 45, x + dx + 30, base_y + dy + 45), (76, 175, 80, 255))
    c.rect((x - 45, base_y - 90, x + 45, base_y), (210, 120, 80, 255), r=10)


def _monitor(c: Canvas, x, y, w=220, h=140, screen=(40, 90, 150, 255)):
    c.rect((x, y, x + w, y + h), (40, 44, 56, 255), r=12)
    c.rect((x + 14, y + 14, x + w - 14, y + h - 14), screen, r=6, outline=False)
    for i in range(3):
        c.rect((x + 28, y + 30 + i * 26, x + 28 + c.rnd.randint(60, w - 60), y + 42 + i * 26),
               _pick(c.rnd, [YELLOW, WHITE, (102, 187, 106, 255), (80, 220, 255, 255)]), r=4, outline=False)
    c.rect((x + w / 2 - 14, y + h, x + w / 2 + 14, y + h + 40), (60, 64, 80, 255))
    c.rect((x + w / 2 - 60, y + h + 36, x + w / 2 + 60, y + h + 52), (60, 64, 80, 255), r=6)


def _desk(c: Canvas, x0, x1, top_y, color=(161, 118, 84, 255)):
    c.rect((x0, top_y, x1, top_y + 36), color, r=8)
    for lx in (x0 + 30, x1 - 60):
        c.rect((lx, top_y + 36, lx + 30, FLOOR_Y - 40), _shade(color, -30))


# ── Cenários ─────────────────────────────────────────────────────────────────

def escritorio(variant=0):
    rnd = random.Random(variant)
    wall = _pick(rnd, [(206, 222, 238, 255), (232, 226, 214, 255), (214, 232, 220, 255)])
    c = _new(wall, (120, 130, 150, 255), variant)
    _window(c, 90, 260, 420, 420, (150, 200, 240, 255))
    c.ellipse((760, 260, 900, 400), WHITE)
    c.line([(830, 330), (830, 285)], width=8)
    c.line([(830, 330), (865, 345)], width=8)
    _desk(c, 560, 1040, 980)
    _monitor(c, 690, 790)
    _plant(c, 150, FLOOR_Y - 40)
    return c


def sala(variant=0):
    rnd = random.Random(variant)
    wall = _pick(rnd, [(250, 214, 165, 255), (244, 198, 190, 255), (205, 220, 196, 255)])
    c = _new(wall, (170, 120, 90, 255), variant)
    sofa = _pick(rnd, [(66, 133, 244, 255), (171, 71, 188, 255), (239, 83, 80, 255)])
    c.rect((80, 1000, 620, 1150), sofa, r=40)
    c.rect((60, 1080, 640, 1250), _shade(sofa, -25), r=30)
    c.rect((120, 1250, 150, 1290), OUTLINE, outline=False)
    c.rect((550, 1250, 580, 1290), OUTLINE, outline=False)
    c.rect((140, 380, 420, 600), (255, 245, 220, 255), r=8)
    c.poly([(170, 570), (260, 450), (330, 530), (390, 470), (400, 570)], (102, 187, 106, 255))
    c.rect((720, 820, 1020, 1000), (40, 44, 56, 255), r=14)
    c.rect((736, 836, 1004, 984), (60, 120, 190, 255), r=6, outline=False)
    c.rect((760, 1000, 980, 1280), (161, 118, 84, 255), r=10)
    c.line([(900, 560), (900, 800)], width=8)
    c.poly([(840, 560), (960, 560), (930, 470), (870, 470)], YELLOW)
    return c


def quarto_gamer(variant=0):
    rnd = random.Random(variant)
    wall = _pick(rnd, [(46, 30, 78, 255), (24, 36, 64, 255), (30, 30, 40, 255)])
    led = _pick(rnd, [(236, 64, 122, 255), (80, 220, 255, 255), (171, 71, 188, 255)])
    c = _new(wall, (55, 45, 80, 255), variant)
    c.rect((0, 200, W, 214), led, outline=False)
    for i, col in enumerate([(239, 83, 80, 255), (80, 220, 255, 255), YELLOW]):
        x = 110 + i * 170
        c.rect((x, 320, x + 130, 500), col, r=8)
        c.text((x + 65, 410), _pick(rnd, ["GG", "XP", "1UP", "WIN", "LVL"]), 40)
    _desk(c, 420, 1050, 1000, (40, 40, 52, 255))
    _monitor(c, 470, 780, 240, 150, (120, 60, 160, 255))
    _monitor(c, 760, 780, 240, 150, (30, 110, 130, 255))
    c.rect((560, 980, 900, 1000), (60, 60, 72, 255), r=6)
    return c


def cidade(variant=0):
    rnd = random.Random(variant)
    night = rnd.random() < 0.4
    sky = (30, 40, 90, 255) if night else _pick(rnd, [(140, 200, 240, 255), (255, 200, 150, 255)])
    c = _new(sky, (90, 95, 110, 255), variant)
    if night:
        c.ellipse((820, 180, 940, 300), (255, 245, 200, 255))
    else:
        c.ellipse((800, 160, 960, 320), YELLOW)
    x = 0
    while x < W:
        bw = rnd.randint(150, 240)
        bh = rnd.randint(450, 850)
        col = _pick(rnd, [(120, 144, 156, 255), (93, 64, 55, 255), (69, 90, 100, 255), (150, 120, 180, 255)])
        top = FLOOR_Y - 40 - bh
        c.rect((x, top, x + bw, FLOOR_Y - 40), col)
        for wy in range(top + 40, FLOOR_Y - 120, 70):
            for wx in range(x + 25, x + bw - 40, 55):
                lit = night and rnd.random() < 0.6
                c.rect((wx, wy, wx + 30, wy + 40), YELLOW if lit else _shade(col, 50), outline=False)
        x += bw + rnd.randint(0, 20)
    c.line([(960, FLOOR_Y - 40), (960, 760)], width=14)
    c.ellipse((920, 720, 1000, 790), YELLOW if night else WHITE)
    return c


def banco(variant=0):
    rnd = random.Random(variant)
    wall = _pick(rnd, [(198, 228, 220, 255), (220, 214, 240, 255)])
    c = _new(wall, (150, 160, 170, 255), variant)
    c.rect((240, 230, 840, 360), (38, 120, 110, 255), r=16)
    c.text((540, 295), "BANCO", 84, WHITE)
    c.rect((80, 900, 1000, 1290), (110, 90, 70, 255), r=12)
    for x in (130, 430, 730):
        c.rect((x, 520, x + 220, 900), (200, 230, 240, 200), r=10)
        c.rect((x + 40, 560, x + 180, 640), WHITE, r=8)
        c.text((x + 110, 600), "CAIXA", 28)
    return c


def data_center(variant=0):
    rnd = random.Random(variant)
    c = _new(_pick(rnd, [(18, 30, 54, 255), (22, 22, 34, 255)]), (40, 50, 70, 255), variant)
    for x in range(40, W, 210):
        c.rect((x, 300, x + 170, FLOOR_Y - 40), (60, 70, 90, 255), r=10)
        for y in range(330, FLOOR_Y - 80, 60):
            c.rect((x + 18, y, x + 152, y + 40), (35, 42, 58, 255), r=4, outline=False)
            for i in range(3):
                col = _pick(rnd, [(102, 187, 106, 255), (80, 220, 255, 255), (239, 83, 80, 255)])
                c.ellipse((x + 30 + i * 22, y + 14, x + 42 + i * 22, y + 26), col, outline=False)
    return c


def escola(variant=0):
    rnd = random.Random(variant)
    c = _new(_pick(rnd, [(255, 236, 179, 255), (200, 230, 201, 255)]), (161, 136, 127, 255), variant)
    c.rect((120, 300, 960, 800), (46, 94, 70, 255), r=10)
    c.rect((100, 280, 980, 820), None, r=14, width=14)
    for i, txt in enumerate(["01 + 01 = 10", "senha ≠ 123456", "IA = ?"]):
        c.text((540, 400 + i * 130), txt, 64, (240, 240, 240, 255), "SemiBold")
    _desk(c, 600, 1000, 1080, (161, 118, 84, 255))
    return c


def loja(variant=0):
    rnd = random.Random(variant)
    c = _new(_pick(rnd, [(255, 224, 178, 255), (225, 245, 254, 255)]), (176, 190, 197, 255), variant)
    for y in (360, 600, 840):
        c.rect((60, y + 160, 620, y + 180), (141, 110, 99, 255))
        x = 80
        while x < 590:
            bw = rnd.randint(50, 90)
            bh = rnd.randint(80, 150)
            c.rect((x, y + 160 - bh, x + bw, y + 160), _pick(rnd, [(239, 83, 80, 255), (66, 133, 244, 255),
                                                                     YELLOW, (102, 187, 106, 255)]), r=6)
            x += bw + 12
    c.rect((680, 1000, 1040, 1290), (66, 133, 244, 255), r=12)
    c.rect((760, 900, 940, 1000), (60, 64, 80, 255), r=10)
    c.rect((700, 240, 1020, 360), (239, 83, 80, 255), r=14)
    c.text((860, 300), "OFERTA", 58, WHITE)
    return c


def delegacia(variant=0):
    rnd = random.Random(variant)
    c = _new(_pick(rnd, [(176, 190, 197, 255), (207, 216, 220, 255)]), (96, 110, 120, 255), variant)
    c.rect((120, 260, 960, 820), (188, 140, 100, 255), r=10)
    pins = []
    for _ in range(6):
        x, y = rnd.randint(170, 850), rnd.randint(300, 700)
        c.rect((x, y, x + 110, y + 90), WHITE, r=4)
        c.ellipse((x + 40, y + 20, x + 70, y + 50), (120, 144, 156, 255), outline=False)
        pins.append((x + 55, y + 6))
    for a, b in zip(pins, pins[1:]):
        c.line([a, b], fill=(229, 57, 53, 255), width=5)
    for p in pins:
        c.ellipse((p[0] - 10, p[1] - 10, p[0] + 10, p[1] + 10), (229, 57, 53, 255))
    _desk(c, 560, 1040, 1060, (90, 100, 115, 255))
    return c


def cafe(variant=0):
    rnd = random.Random(variant)
    c = _new(_pick(rnd, [(215, 204, 200, 255), (255, 236, 210, 255)]), (121, 85, 72, 255), variant)
    c.rect((160, 280, 920, 620), (55, 60, 55, 255), r=14)
    c.text((540, 350), "CAFÉ", 70, WHITE)
    for i, item in enumerate(["EXPRESSO", "CAPPUCCINO", "WI-FI GRÁTIS"]):
        c.text((540, 440 + i * 60), item, 38, (230, 230, 230, 255), "SemiBold")
    for x in (150, 930):
        c.line([(x, 0), (x, 120)], width=5)
        c.poly([(x - 50, 160), (x + 50, 160), (x + 30, 110), (x - 30, 110)], YELLOW)
    c.rect((60, 1000, 1020, 1290), (141, 110, 99, 255), r=12)
    return c


def estudio(variant=0):
    """Fundo da marca: liso com pontinhos (para explicações sem lugar específico)."""
    rnd = random.Random(variant)
    bg = _pick(rnd, [(43, 29, 92, 255), (14, 58, 70, 255), (28, 44, 92, 255)])
    img = Image.new("RGBA", (W * K, H * K), bg)
    c = Canvas(img, ImageDraw.Draw(img), rnd)
    dots = _shade(bg, 22)
    for y in range(23, H, 46):
        for x in range(23, W, 46):
            c.ellipse((x - 3, y - 3, x + 3, y + 3), dots, outline=False)
    c.ellipse((140, FLOOR_Y - 60, 940, FLOOR_Y + 60), _shade(bg, 16), outline=False)
    return c


SCENARIOS: dict[str, Callable[[int], Canvas]] = {
    "escritorio": escritorio, "sala": sala, "quarto_gamer": quarto_gamer, "cidade": cidade,
    "banco": banco, "data_center": data_center, "escola": escola, "loja": loja,
    "delegacia": delegacia, "cafe": cafe, "estudio": estudio,
}


def render_scenario(name: str, variant: int = 0) -> tuple[Image.Image, int]:
    """Imagem 1080x1920 do cenário e a altura do chão onde os personagens pisam."""
    canvas = SCENARIOS[name](variant)
    # Faixa da legenda: escurece levemente a parte de baixo para contraste
    shade = Image.new("RGBA", canvas.img.size, (0, 0, 0, 0))
    ImageDraw.Draw(shade).rectangle((0, (FLOOR_Y + 60) * K, W * K, H * K), fill=(0, 0, 0, 70))
    canvas.img.alpha_composite(shade)
    return finish(canvas.img, K), FLOOR_Y
