"""Personagens TecSimples — estilo "minimalist 2D cartoon": cabeça grande, corpo pequeno,
membros finos, contorno grosso, cores chapadas.

Os personagens são montados por partes num quadro base (pés em FEET) e articulados:
poses mudam ângulos de ombro/cotovelo, expressão e inclinação. `make_look(role, seed)` gera
variações (pele, cabelo, roupa) para cada papel, para que cada vídeo tenha um elenco diferente.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace

from PIL import Image, ImageDraw

from backend.app.render.explainer.style import OUTLINE, WHITE, YELLOW, finish, font

BASE_W, BASE_H = 600, 700
OX, OY = 100, 40            # margem para braços levantados/abertos
FEET = (200, 640)           # pés no quadro base (sem margem)
LINE = 6                    # contorno
LIMB = 13                   # espessura de braços/pernas
HEAD_C = (200, 250)
HEAD_R = 108

SKINS = [(255, 224, 196, 255), (247, 206, 170, 255), (222, 170, 125, 255),
         (176, 122, 84, 255), (122, 82, 56, 255)]
HAIR_COLORS = [(35, 28, 26, 255), (70, 45, 30, 255), (120, 75, 40, 255), (200, 150, 70, 255),
               (225, 225, 225, 255), (200, 70, 60, 255)]
TOPS = [(66, 133, 244, 255), (239, 83, 80, 255), (102, 187, 106, 255), (255, 167, 38, 255),
        (171, 71, 188, 255), (38, 198, 218, 255), (236, 64, 122, 255), (255, 213, 79, 255),
        (141, 110, 99, 255), (120, 144, 156, 255)]
PANTS = [(48, 58, 90, 255), (60, 60, 70, 255), (90, 70, 55, 255), (40, 80, 120, 255), (70, 90, 70, 255)]
SHOES = [(40, 40, 50, 255), (239, 83, 80, 255), (250, 250, 250, 255), (90, 60, 40, 255)]


@dataclass(frozen=True)
class Look:
    skin: tuple = SKINS[1]
    hair: str = "short"            # short | curly | long | bun | spiky | bald | none | ponytail
    hair_color: tuple = HAIR_COLORS[1]
    top: tuple = TOPS[0]
    pants: tuple = PANTS[0]
    shoes: tuple = SHOES[0]
    hood: tuple | None = None
    mask: bool = False
    cap: str | None = None          # police | baseball | beanie
    cap_color: tuple = (35, 60, 140, 255)
    glasses: str | None = None      # round | sun
    badge: bool = False
    tie: tuple | None = None
    chest_text: str | None = None
    beard: bool = False
    blush: bool = False
    robot: bool = False


@dataclass(frozen=True)
class Pose:
    """Ângulos em graus a partir do braço reto para baixo; positivo = para fora do corpo."""
    left: tuple[float, float] = (14, 10)
    right: tuple[float, float] = (14, 10)
    expression: str = "smile"   # smile | grin | neutral | worried | surprised | angry | sad | sly
    lean: float = 0.0
    legs: str = "stand"         # stand | walk | jump


POSES = {
    "idle": Pose(),
    "wave": Pose(right=(160, -30), expression="grin"),
    "point": Pose(right=(92, -4), expression="smile"),
    "point_up": Pose(right=(170, 0), expression="smile"),
    "think": Pose(right=(-15, -155), expression="neutral"),
    "shrug": Pose(left=(75, -100), right=(75, -100), expression="neutral"),
    "cheer": Pose(left=(165, 5), right=(165, 5), expression="grin", legs="jump"),
    "worried": Pose(left=(30, -150), right=(30, -150), expression="worried"),
    "surprised": Pose(left=(120, -40), right=(120, -40), expression="surprised"),
    "sneaky": Pose(left=(40, -80), right=(70, -50), expression="sly", lean=-5),
    "angry": Pose(left=(25, -120), right=(25, -120), expression="angry"),
    "sad": Pose(left=(5, 5), right=(5, 5), expression="sad", lean=3),
    "walk": Pose(left=(-25, 10), right=(25, 10), expression="smile", legs="walk"),
    "explain": Pose(left=(14, 10), right=(60, -70), expression="smile"),
    "typing": Pose(left=(55, -95), right=(55, -95), expression="neutral"),
}


# ── Papéis e geração de visuais ──────────────────────────────────────────────

ROLES = ("hacker", "golpista", "policial", "detetive", "dev", "especialista", "chefe",
         "usuario", "idoso", "estudante", "atendente", "robo")


def make_look(role: str, seed: int = 0) -> Look:
    """Gera um visual para o papel; a mesma semente gera sempre o mesmo personagem."""
    rnd = random.Random(f"{role}:{seed}")
    base = Look(
        skin=rnd.choice(SKINS),
        hair=rnd.choice(["short", "curly", "long", "bun", "spiky", "ponytail", "short"]),
        hair_color=rnd.choice(HAIR_COLORS[:4] + [HAIR_COLORS[5]]),
        top=rnd.choice(TOPS),
        pants=rnd.choice(PANTS),
        shoes=rnd.choice(SHOES),
        blush=rnd.random() < 0.3,
    )
    if role == "hacker":
        hood = rnd.choice([(45, 45, 55, 255), (40, 55, 45, 255), (60, 40, 70, 255)])
        return replace(base, hood=hood, top=hood, mask=True, hair="none", pants=(40, 40, 48, 255),
                       shoes=rnd.choice([(239, 83, 80, 255), (102, 187, 106, 255), (38, 198, 218, 255)]))
    if role == "golpista":
        return replace(base, glasses="sun", cap=rnd.choice(["baseball", "beanie"]),
                       cap_color=rnd.choice([(30, 30, 35, 255), (120, 30, 40, 255)]),
                       top=rnd.choice([(60, 60, 70, 255), (120, 30, 40, 255), (80, 70, 50, 255)]))
    if role == "policial":
        return replace(base, cap="police", cap_color=(35, 60, 140, 255), top=(52, 110, 220, 255),
                       pants=(35, 45, 80, 255), badge=True, hair="short")
    if role == "detetive":
        return replace(base, cap="beanie", cap_color=(120, 95, 70, 255), top=(160, 130, 90, 255),
                       glasses=rnd.choice([None, "round"]))
    if role == "dev":
        return replace(base, glasses="round", chest_text=rnd.choice(["{ }", "</>", "01"]),
                       top=rnd.choice([(102, 187, 106, 255), (38, 50, 56, 255), (66, 133, 244, 255)]))
    if role == "especialista":
        return replace(base, glasses=rnd.choice([None, "round"]), top=(250, 250, 250, 255),
                       tie=rnd.choice([(66, 133, 244, 255), (239, 83, 80, 255)]))
    if role == "chefe":
        return replace(base, hair=rnd.choice(["bald", "short"]), top=(60, 64, 80, 255),
                       pants=(45, 48, 60, 255), tie=(229, 57, 53, 255), beard=rnd.random() < 0.4)
    if role == "idoso":
        return replace(base, hair=rnd.choice(["bald", "short", "bun"]), hair_color=HAIR_COLORS[4],
                       glasses="round", top=rnd.choice([(141, 110, 99, 255), (171, 71, 188, 255), (120, 144, 156, 255)]))
    if role == "estudante":
        return replace(base, cap=rnd.choice([None, "baseball"]), cap_color=rnd.choice(TOPS))
    if role == "atendente":
        return replace(base, top=(38, 198, 218, 255), chest_text="?")
    if role == "robo":
        return Look(robot=True, top=(175, 185, 200, 255), pants=(140, 150, 165, 255), shoes=(95, 105, 120, 255))
    return base  # usuario


# ── Desenho ──────────────────────────────────────────────────────────────────

def _pt(xy, k):
    return ((xy[0] + OX) * k, (xy[1] + OY) * k)


def _box(x0, y0, x1, y1, k):
    return ((x0 + OX) * k, (y0 + OY) * k, (x1 + OX) * k, (y1 + OY) * k)


def _circle(d, c, r, fill, k, outline=True):
    d.ellipse(_box(c[0] - r, c[1] - r, c[0] + r, c[1] + r, k), fill=fill,
              outline=OUTLINE if outline else None, width=int(LINE * k) if outline else 0)


def _rrect(d, box, radius, fill, k, outline=True):
    d.rounded_rectangle(_box(*box, k), radius=radius * k, fill=fill,
                        outline=OUTLINE if outline else None, width=int(LINE * k) if outline else 0)


def _limb(d, pts, color, k, width=LIMB):
    """Membro fino com contorno e pontas arredondadas."""
    pk = [_pt(p, k) for p in pts]
    outer = (width + 2 * LINE) * k
    d.line(pk, fill=OUTLINE, width=int(outer), joint="curve")
    for p in pk:
        d.ellipse((p[0] - outer / 2, p[1] - outer / 2, p[0] + outer / 2, p[1] + outer / 2), fill=OUTLINE)
    d.line(pk, fill=color, width=int(width * k), joint="curve")
    for p in pk:
        r = width * k / 2
        d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=color)


def _arm(shoulder, angles, side, upper=66, fore=62):
    s_ang, e_ang = angles
    sign = 1 if side == "right" else -1
    a1 = math.radians(s_ang)
    elbow = (shoulder[0] + sign * upper * math.sin(a1), shoulder[1] + upper * math.cos(a1))
    a2 = math.radians(s_ang + e_ang)
    return elbow, (elbow[0] + sign * fore * math.sin(a2), elbow[1] + fore * math.cos(a2))


def _star(d, c, r, color, k):
    pts = []
    for i in range(10):
        ang = math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pts.append(_pt((c[0] + rr * math.cos(ang), c[1] - rr * math.sin(ang)), k))
    d.polygon(pts, fill=color, outline=OUTLINE)


def _face(d, look: Look, expression: str, k):
    cx, cy = HEAD_C
    R = HEAD_R
    ey = cy - 0.02 * R
    ex = 0.34 * R
    if look.mask:
        _rrect(d, (cx - 0.86 * R, ey - 0.3 * R, cx + 0.86 * R, ey + 0.16 * R), 18, (25, 25, 32, 255), k, outline=False)
        for s in (-1, 1):
            _circle(d, (cx + s * ex, ey - 0.07 * R), 0.15 * R, WHITE, k, outline=False)
            _circle(d, (cx + s * ex + 3, ey - 0.06 * R), 0.07 * R, OUTLINE, k, outline=False)
    elif look.glasses == "sun":
        for s in (-1, 1):
            _rrect(d, (cx + s * ex - 0.24 * R, ey - 0.2 * R, cx + s * ex + 0.24 * R, ey + 0.12 * R), 10,
                   (25, 25, 32, 255), k, outline=False)
        d.line([_pt((cx - 0.12 * R, ey - 0.08 * R), k), _pt((cx + 0.12 * R, ey - 0.08 * R), k)],
               fill=(25, 25, 32, 255), width=int(6 * k))
    else:
        for s in (-1, 1):
            if expression == "sly":
                d.chord(_box(cx + s * ex - 10, ey - 12, cx + s * ex + 10, ey + 10, k), 180, 360, fill=OUTLINE)
            else:
                d.ellipse(_box(cx + s * ex - 9, ey - 14, cx + s * ex + 9, ey + 10, k), fill=OUTLINE)
                d.ellipse(_box(cx + s * ex - 3, ey - 10, cx + s * ex + 3, ey - 4, k), fill=WHITE)
        if look.glasses == "round":
            for s in (-1, 1):
                d.ellipse(_box(cx + s * ex - 24, ey - 24, cx + s * ex + 24, ey + 20, k), outline=OUTLINE, width=int(5 * k))
            d.line([_pt((cx - ex + 24, ey - 4), k), _pt((cx + ex - 24, ey - 4), k)], fill=OUTLINE, width=int(5 * k))
    # Sobrancelhas
    if expression in ("worried", "angry", "sad") and not look.mask:
        for s in (-1, 1):
            inner = 8 if expression == "angry" else -8
            d.line([_pt((cx + s * (ex - 16), ey - 34 + inner), k), _pt((cx + s * (ex + 16), ey - 34 - inner), k)],
                   fill=OUTLINE, width=int(6 * k))
    if look.blush and not look.mask:
        for s in (-1, 1):
            _circle(d, (cx + s * 0.55 * R, cy + 0.25 * R), 0.1 * R, (255, 138, 128, 140), k, outline=False)
    if look.beard:
        d.chord(_box(cx - 0.7 * R, cy + 0.05 * R, cx + 0.7 * R, cy + 0.95 * R, k), 0, 180,
                fill=look.hair_color if look.hair != "bald" else (90, 70, 60, 255))
    my = cy + 0.4 * R
    if expression == "grin":
        d.chord(_box(cx - 28, my - 18, cx + 28, my + 22, k), 0, 180, fill=OUTLINE)
        d.chord(_box(cx - 18, my + 2, cx + 18, my + 18, k), 0, 180, fill=(239, 83, 80, 255))
    elif expression in ("smile", "sly"):
        d.arc(_box(cx - 24, my - 16, cx + 24, my + 14, k), 20, 160, fill=OUTLINE, width=int(6 * k))
    elif expression in ("worried", "sad"):
        d.arc(_box(cx - 20, my + 2, cx + 20, my + 26, k), 200, 340, fill=OUTLINE, width=int(6 * k))
    elif expression == "surprised":
        d.ellipse(_box(cx - 12, my - 6, cx + 12, my + 20, k), fill=OUTLINE)
    elif expression == "angry":
        d.line([_pt((cx - 20, my + 8), k), _pt((cx + 20, my + 4), k)], fill=OUTLINE, width=int(6 * k))
    else:
        d.line([_pt((cx - 18, my + 4), k), _pt((cx + 18, my + 4), k)], fill=OUTLINE, width=int(6 * k))


def _head(d, look: Look, expression: str, k):
    cx, cy = HEAD_C
    R = HEAD_R
    if look.robot:
        d.line([_pt((cx, cy - R), k), _pt((cx, cy - R - 38), k)], fill=OUTLINE, width=int(7 * k))
        _circle(d, (cx, cy - R - 44), 14, (239, 83, 80, 255), k)
        _rrect(d, (cx - R, cy - R + 8, cx + R, cy + R - 10), 40, (195, 205, 218, 255), k)
        _rrect(d, (cx - R + 24, cy - R + 34, cx + R - 24, cy + R - 36), 26, (30, 40, 60, 255), k, outline=False)
        for s in (-1, 1):
            _circle(d, (cx + s * 34, cy - 12), 15, (80, 220, 255, 255), k, outline=False)
        d.arc(_box(cx - 28, cy + 4, cx + 28, cy + 36, k), 20, 160, fill=(80, 220, 255, 255), width=int(7 * k))
        return
    if look.hood:
        _circle(d, (cx, cy + 6), R + 20, look.hood, k)
    if look.hair in ("long", "ponytail") and not look.hood:
        _rrect(d, (cx - R - 8, cy - 40, cx + R + 8, cy + R + 30), 70, look.hair_color, k)
    if look.hair == "bun":
        _circle(d, (cx, cy - R - 10), 34, look.hair_color, k)
    if look.hair == "spiky" and not look.hood:
        pts = []
        for i in range(9):
            ang = math.pi + i * math.pi / 8
            rr = R * (1.22 if i % 2 else 0.98)
            pts.append(_pt((cx + rr * math.cos(ang), cy - 0.08 * R + rr * math.sin(ang)), k))
        pts.append(_pt((cx + R, cy), k))
        pts.append(_pt((cx - R, cy), k))
        d.polygon(pts, fill=look.hair_color, outline=OUTLINE, width=int(LINE * k))
    face_r = R - 14 if look.hood else R
    _circle(d, (cx, cy), face_r, look.skin, k)
    hc = look.hair_color
    if look.hair in ("short", "long", "ponytail", "bun"):
        d.chord(_box(cx - R, cy - R, cx + R, cy + 0.45 * R, k), 185, 355, fill=hc, outline=OUTLINE, width=int(LINE * k))
    elif look.hair == "curly":
        for dx, dy in ((-0.75, -0.55), (-0.38, -0.85), (0.05, -0.95), (0.45, -0.82), (0.8, -0.45), (-0.9, -0.15)):
            _circle(d, (cx + dx * R, cy + dy * R), 0.36 * R, hc, k)
    if look.cap == "police":
        _rrect(d, (cx - 0.85 * R, cy - 1.15 * R, cx + 0.85 * R, cy - 0.48 * R), 20, look.cap_color, k)
        _rrect(d, (cx - R, cy - 0.6 * R, cx + R, cy - 0.38 * R), 10, (25, 35, 70, 255), k)
        _star(d, (cx, cy - 0.83 * R), 15, YELLOW, k)
    elif look.cap == "baseball":
        d.chord(_box(cx - R, cy - 1.12 * R, cx + R, cy + 0.2 * R, k), 180, 360, fill=look.cap_color,
                outline=OUTLINE, width=int(LINE * k))
        _rrect(d, (cx - 0.1 * R, cy - 0.52 * R, cx + 1.35 * R, cy - 0.36 * R), 10, look.cap_color, k)
    elif look.cap == "beanie":
        d.chord(_box(cx - R, cy - 1.2 * R, cx + R, cy + 0.15 * R, k), 180, 360, fill=look.cap_color,
                outline=OUTLINE, width=int(LINE * k))
        _rrect(d, (cx - R, cy - 0.58 * R, cx + R, cy - 0.36 * R), 10, look.cap_color, k)
    _face(d, look, expression, k)


def draw_character(look: Look | str, pose: str | Pose = "idle", *, height: int = 560,
                   flip: bool = False, seed: int = 0) -> Image.Image:
    """Renderiza o personagem (RGBA transparente). Os pés ficam em `feet_offset(img)`."""
    if isinstance(look, str):
        look = make_look(look, seed)
    p = POSES[pose] if isinstance(pose, str) else pose
    k = 2 * height / 600
    img = Image.new("RGBA", (int(BASE_W * k), int(BASE_H * k)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Pernas
    hips = ((186, 468), (214, 468))
    if p.legs == "walk":
        feet = ((160, 628), (236, 628))
    elif p.legs == "jump":
        feet = ((170, 600), (230, 600))
    else:
        feet = ((182, 628), (218, 628))
    for hip, foot in zip(hips, feet):
        _limb(d, [hip, foot], look.pants, k, width=LIMB + 2)
    for s, foot in zip((-1, 1), feet):
        _rrect(d, (foot[0] - 22 + s * 6, foot[1] - 12, foot[0] + 22 + s * 6, foot[1] + 12), 12, look.shoes, k)

    # Braços (atrás do tronco); antebraço volta por cima se a mão estiver na frente
    shoulders = {"left": (172, 382), "right": (228, 382)}
    arms = {s: (shoulders[s], *_arm(shoulders[s], getattr(p, s), s)) for s in shoulders}
    skin = (195, 205, 218, 255) if look.robot else look.skin
    sleeve = look.top
    for side in ("left", "right"):
        sh, el, ha = arms[side]
        _limb(d, [sh, el, ha], sleeve, k)
        _circle(d, ha, 13, skin, k)

    # Tronco pequeno
    _rrect(d, (158, 355, 242, 478), 34, look.top, k)
    if look.hood:
        _rrect(d, (178, 425, 222, 455), 10, tuple(max(0, c - 14) for c in look.top[:3]) + (255,), k)
    if look.tie:
        d.polygon([_pt((200, 362), k), _pt((190, 378), k), _pt((200, 440), k), _pt((210, 378), k)],
                  fill=look.tie, outline=OUTLINE)
    if look.badge:
        _star(d, (224, 398), 12, YELLOW, k)
    if look.chest_text:
        d.text(_pt((200, 420), k), look.chest_text, font=font(int(30 * k), "Black"), fill=WHITE,
               anchor="mm", stroke_width=int(3 * k), stroke_fill=OUTLINE)
    if look.robot:
        _circle(d, (200, 418), 14, (80, 220, 255, 255), k)

    for side in ("left", "right"):
        sh, el, ha = arms[side]
        if 165 < ha[0] < 235 and 350 < ha[1] < 480:
            _limb(d, [el, ha], sleeve, k)
            _circle(d, ha, 13, skin, k)

    _head(d, look, p.expression, k)

    if p.lean:
        img = img.rotate(p.lean, resample=Image.BICUBIC, center=_pt(FEET, k))
    img = finish(img, 2)
    return img.transpose(Image.FLIP_LEFT_RIGHT) if flip else img


def feet_offset(img: Image.Image) -> tuple[int, int]:
    """Posição dos pés dentro da imagem retornada por draw_character."""
    sx = img.width / BASE_W
    sy = img.height / BASE_H
    return int((FEET[0] + OX) * sx), int((FEET[1] + OY) * sy)


# Compatibilidade com a folha anterior
CHARACTERS = {role: make_look(role, 0) for role in ROLES}
