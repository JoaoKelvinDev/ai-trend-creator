"""Personagens TecSimples: bonecos flat com contorno, articulados para animação.

Cada personagem é montado por partes (pernas, tronco, braços com cotovelo, cabeça), em
coordenadas de um quadro base de 400x620 com os pés em (200, 600). Poses mudam ângulos dos
braços; o motor de animação interpola poses e aplica balanço/escala.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from PIL import Image, ImageDraw

from backend.app.render.explainer.style import (
    OUTLINE, SKIN_DARK, SKIN_LIGHT, SKIN_MED, WHITE, YELLOW, finish, font,
)

BASE_W, BASE_H = 600, 640
OX, OY = 100, 20  # margem para braços abertos/levantados
FEET = (200, 600)
LINE = 7  # espessura do contorno no quadro base


@dataclass(frozen=True)
class Look:
    skin: tuple = SKIN_LIGHT
    hair: str = "short"            # short | curly | long | bald | none
    hair_color: tuple = (60, 40, 30, 255)
    top: tuple = (90, 160, 230, 255)
    pants: tuple = (50, 60, 90, 255)
    shoes: tuple = (40, 40, 50, 255)
    hood: tuple | None = None       # cor do capuz (hacker)
    mask: bool = False              # máscara de ladrão nos olhos
    cap: tuple | None = None        # boné/quepe
    glasses: bool = False
    badge: bool = False             # distintivo (policial)
    tie: tuple | None = None
    chest_text: str | None = None   # ex.: "{}"
    robot: bool = False


@dataclass(frozen=True)
class Pose:
    """Ângulos em graus a partir do braço reto para baixo; positivo = para fora do corpo."""
    left: tuple[float, float] = (12, 8)    # (ombro, cotovelo)
    right: tuple[float, float] = (12, 8)
    expression: str = "smile"              # smile | neutral | worried | surprised | grin
    lean: float = 0.0                      # inclinação do corpo em graus


POSES = {
    "idle": Pose(),
    "wave": Pose(right=(160, -35), expression="grin"),
    "point": Pose(right=(95, -5), expression="smile"),
    "think": Pose(right=(-10, -160), expression="neutral"),
    "shrug": Pose(left=(70, -95), right=(70, -95), expression="neutral"),
    "cheer": Pose(left=(165, 0), right=(165, 0), expression="grin"),
    "worried": Pose(left=(25, -150), right=(25, -150), expression="worried"),
    "surprised": Pose(left=(40, -60), right=(40, -60), expression="surprised"),
    "sneaky": Pose(left=(35, -70), right=(60, -40), expression="neutral", lean=-4),
}

CHARACTERS: dict[str, Look] = {
    "hacker": Look(skin=SKIN_LIGHT, hair="none", top=(45, 45, 55, 255), pants=(40, 40, 48, 255),
                   shoes=(239, 83, 80, 255), hood=(45, 45, 55, 255), mask=True),
    "policial": Look(skin=SKIN_MED, hair="short", top=(52, 110, 220, 255), pants=(35, 45, 80, 255),
                     cap=(35, 60, 140, 255), badge=True),
    "dev": Look(skin=SKIN_LIGHT, hair="curly", hair_color=(90, 55, 30, 255), top=(76, 175, 110, 255),
                pants=(55, 75, 130, 255), glasses=True, chest_text="{ }"),
    "usuario": Look(skin=SKIN_DARK, hair="short", hair_color=(25, 20, 20, 255), top=(255, 167, 38, 255),
                    pants=(60, 70, 100, 255)),
    "usuaria": Look(skin=SKIN_MED, hair="long", hair_color=(70, 40, 25, 255), top=(236, 64, 122, 255),
                    pants=(50, 55, 85, 255)),
    "chefe": Look(skin=SKIN_LIGHT, hair="bald", top=(60, 64, 80, 255), pants=(45, 48, 60, 255),
                  tie=(229, 57, 53, 255), glasses=True),
    "robo": Look(robot=True, top=(170, 180, 195, 255), pants=(130, 140, 155, 255), shoes=(90, 100, 115, 255)),
}


def _pt(xy, k):
    return ((xy[0] + OX) * k, (xy[1] + OY) * k)


def _box(x0, y0, x1, y1, k):
    return ((x0 + OX) * k, (y0 + OY) * k, (x1 + OX) * k, (y1 + OY) * k)


def _arm_points(shoulder, angles, side, upper=82, fore=78):
    s_ang, e_ang = angles
    sign = 1 if side == "right" else -1
    a1 = math.radians(s_ang)
    elbow = (shoulder[0] + sign * upper * math.sin(a1), shoulder[1] + upper * math.cos(a1))
    a2 = math.radians(s_ang + e_ang)
    hand = (elbow[0] + sign * fore * math.sin(a2), elbow[1] + fore * math.cos(a2))
    return elbow, hand


def _thick_line(d, pts, width, color, k):
    """Segmento com contorno e pontas arredondadas."""
    pts_k = [_pt(p, k) for p in pts]
    outer = (width + 2 * LINE) * k
    d.line(pts_k, fill=OUTLINE, width=int(outer), joint="curve")
    for p in pts_k:
        r = outer / 2
        d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=OUTLINE)
    d.line(pts_k, fill=color, width=int(width * k), joint="curve")
    for p in pts_k[1:-1]:
        r = width * k / 2
        d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=color)


def _circle(d, c, r, fill, k, outline=True):
    box = (c[0] - r, c[1] - r, c[0] + r, c[1] + r)
    d.ellipse(_box(*box, k), fill=fill, outline=OUTLINE if outline else None, width=int(LINE * k) if outline else 0)


def _rrect(d, box, radius, fill, k, outline=True):
    d.rounded_rectangle(_box(*box, k), radius=radius * k, fill=fill,
                        outline=OUTLINE if outline else None, width=int(LINE * k) if outline else 0)


def _face(d, c, look: Look, expression: str, k):
    cx, cy = c
    if look.mask:
        _rrect(d, (cx - 58, cy - 26, cx + 58, cy + 6), 14, (25, 25, 32, 255), k, outline=False)
        for ex in (-24, 24):
            _circle(d, (cx + ex, cy - 10), 11, WHITE, k, outline=False)
            _circle(d, (cx + ex + 2, cy - 9), 5, OUTLINE, k, outline=False)
    else:
        for ex in (-24, 24):
            d.ellipse(_box(cx + ex - 7, cy - 18, cx + ex + 7, cy + 2, k), fill=OUTLINE)
            d.ellipse(_box(cx + ex - 2, cy - 15, cx + ex + 3, cy - 10, k), fill=WHITE)
        if expression == "worried":
            for ex, tilt in ((-24, 6), (24, -6)):
                d.line([_pt((cx + ex - 12, cy - 30 - tilt), k), _pt((cx + ex + 12, cy - 30 + tilt), k)],
                       fill=OUTLINE, width=int(5 * k))
    if look.glasses:
        for ex in (-24, 24):
            d.ellipse(_box(cx + ex - 19, cy - 26, cx + ex + 19, cy + 10, k), outline=OUTLINE, width=int(5 * k))
        d.line([_pt((cx - 5, cy - 9), k), _pt((cx + 5, cy - 9), k)], fill=OUTLINE, width=int(5 * k))
    my = cy + 28
    if expression in ("smile", "grin"):
        box = _box(cx - 22, my - 16, cx + 22, my + 14, k)
        if expression == "grin":
            d.chord(box, 0, 180, fill=OUTLINE)
            d.chord(_box(cx - 16, my - 2, cx + 16, my + 10, k), 0, 180, fill=(239, 83, 80, 255))
        else:
            d.arc(box, 20, 160, fill=OUTLINE, width=int(6 * k))
    elif expression == "worried":
        d.arc(_box(cx - 18, my, cx + 18, my + 22, k), 200, 340, fill=OUTLINE, width=int(6 * k))
    elif expression == "surprised":
        d.ellipse(_box(cx - 10, my - 6, cx + 10, my + 16, k), fill=OUTLINE)
    else:
        d.line([_pt((cx - 16, my + 2), k), _pt((cx + 16, my + 2), k)], fill=OUTLINE, width=int(6 * k))


def _head(d, look: Look, expression: str, k, c=(200, 190)):
    cx, cy = c
    if look.robot:
        d.line([_pt((cx, cy - 78), k), _pt((cx, cy - 112), k)], fill=OUTLINE, width=int(7 * k))
        _circle(d, (cx, cy - 118), 13, (239, 83, 80, 255), k)
        _rrect(d, (cx - 80, cy - 78, cx + 80, cy + 70), 34, (190, 200, 212, 255), k)
        _rrect(d, (cx - 60, cy - 52, cx + 60, cy + 44), 22, (30, 40, 60, 255), k, outline=False)
        for ex in (-25, 25):
            _circle(d, (cx + ex, cy - 12), 13, (80, 220, 255, 255), k, outline=False)
        d.arc(_box(cx - 24, cy + 2, cx + 24, cy + 30, k), 20, 160, fill=(80, 220, 255, 255), width=int(6 * k))
        return
    if look.hood:
        _circle(d, (cx, cy + 4), 96, look.hood, k)
    if look.hair == "long":
        _rrect(d, (cx - 86, cy - 60, cx + 86, cy + 95), 60, look.hair_color, k)
    face_r = 66 if look.hood else 78
    _circle(d, c, face_r, look.skin, k)
    if look.hair == "short":
        d.chord(_box(cx - 78, cy - 80, cx + 78, cy + 40, k), 185, 355, fill=look.hair_color,
                outline=OUTLINE, width=int(LINE * k))
    elif look.hair == "curly":
        for dx, dy in ((-55, -45), (-25, -68), (10, -74), (45, -60), (65, -32), (-68, -15)):
            _circle(d, (cx + dx, cy + dy), 30, look.hair_color, k)
    elif look.hair == "long":
        d.chord(_box(cx - 80, cy - 82, cx + 80, cy + 30, k), 180, 360, fill=look.hair_color,
                outline=OUTLINE, width=int(LINE * k))
    if look.cap:
        _rrect(d, (cx - 72, cy - 98, cx + 72, cy - 40), 18, look.cap, k)
        _rrect(d, (cx - 84, cy - 50, cx + 84, cy - 30), 8, (25, 35, 70, 255), k)
        _star(d, (cx, cy - 70), 13, YELLOW, k)
    _face(d, c, look, expression, k)


def _star(d, c, r, color, k):
    pts = []
    for i in range(10):
        ang = math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pts.append(_pt((c[0] + rr * math.cos(ang), c[1] - rr * math.sin(ang)), k))
    d.polygon(pts, fill=color, outline=OUTLINE)


def draw_character(name: str, pose: str | Pose = "idle", *, height: int = 560, flip: bool = False) -> Image.Image:
    """Renderiza o personagem (RGBA, fundo transparente) com altura final aproximada `height`."""
    look = CHARACTERS[name]
    p = POSES[pose] if isinstance(pose, str) else pose
    k = 2 * height / 560  # supersampling 2x
    img = Image.new("RGBA", (int(BASE_W * k), int(BASE_H * k)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Pernas e sapatos
    for x0 in (158, 206):
        _rrect(d, (x0, 450, x0 + 36, 585), 14, look.pants, k)
        _rrect(d, (x0 - 10, 568, x0 + 46, 600), 14, look.shoes, k)
    # Braços (atrás do tronco quando caídos ficam visíveis pelas laterais)
    shoulders = {"left": (138, 300), "right": (262, 300)}
    arm_pts = {}
    for side in ("left", "right"):
        elbow, hand = _arm_points(shoulders[side], getattr(p, side), side)
        arm_pts[side] = (shoulders[side], elbow, hand)
    skin = (190, 200, 212, 255) if look.robot else look.skin
    for side in ("left", "right"):
        s_, e_, h_ = arm_pts[side]
        _thick_line(d, [s_, e_, h_], 30, look.top, k)
        _circle(d, h_, 19, skin, k)
    # Tronco
    _rrect(d, (126, 268, 274, 470), 44, look.top, k)
    if look.hood:
        _rrect(d, (160, 380, 240, 430), 14, tuple(max(0, c - 12) for c in look.top[:3]) + (255,), k)
    if look.tie:
        d.polygon([_pt((200, 275), k), _pt((186, 300), k), _pt((200, 400), k), _pt((214, 300), k)],
                  fill=look.tie, outline=OUTLINE)
    if look.badge:
        _star(d, (238, 320), 16, YELLOW, k)
    if look.chest_text:
        d.text(_pt((200, 360), k), look.chest_text, font=font(int(48 * k), "Black"), fill=WHITE,
               anchor="mm", stroke_width=int(4 * k), stroke_fill=OUTLINE)
    if look.robot:
        _rrect(d, (165, 320, 235, 380), 12, (30, 40, 60, 255), k)
        _circle(d, (200, 350), 12, (80, 220, 255, 255), k, outline=False)
    # Antebraço por cima do tronco quando a mão fica na frente do corpo
    for side in ("left", "right"):
        s_, e_, h_ = arm_pts[side]
        if 140 < h_[0] < 260 and 250 < h_[1] < 470:
            _thick_line(d, [e_, h_], 30, look.top, k)
            _circle(d, h_, 19, skin, k)
    _head(d, look, p.expression, k)

    if p.lean:
        img = img.rotate(p.lean, resample=Image.BICUBIC, center=_pt(FEET, k))
    img = finish(img, 2)
    return img.transpose(Image.FLIP_LEFT_RIGHT) if flip else img
