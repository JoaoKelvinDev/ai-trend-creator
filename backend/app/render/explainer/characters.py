"""Personagens TecSimples — estilo "minimalist 2D cartoon": cabeça grande, membros finos,
contorno grosso, cores chapadas.

Os personagens são montados por partes num quadro base (pés em FEET) e articulados. O corpo é
parametrizado (magro, regular, gordinho, alto, baixinho) e o visual (cabelo, roupa, acessórios)
é sorteado por papel + semente com `make_look`, mantendo a "persona" do papel (o hacker sempre
de capuz e máscara, o policial de quepe, o golpista de óculos escuros...).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace

from PIL import Image, ImageDraw

from backend.app.render.explainer.style import OUTLINE, WHITE, YELLOW, finish, font

BASE_W, BASE_H = 600, 720
OX, OY = 100, 40
FEET = (200, 640)
LINE = 6
LIMB = 13
GOLD = (255, 193, 7, 255)

SKINS = [(255, 224, 196, 255), (247, 206, 170, 255), (222, 170, 125, 255),
         (176, 122, 84, 255), (122, 82, 56, 255)]
HAIR_COLORS = [(35, 28, 26, 255), (70, 45, 30, 255), (120, 75, 40, 255), (200, 150, 70, 255),
               (225, 225, 225, 255), (200, 70, 60, 255), (120, 90, 200, 255), (60, 160, 200, 255)]
TOPS = [(66, 133, 244, 255), (239, 83, 80, 255), (102, 187, 106, 255), (255, 167, 38, 255),
        (171, 71, 188, 255), (38, 198, 218, 255), (236, 64, 122, 255), (255, 213, 79, 255),
        (141, 110, 99, 255), (120, 144, 156, 255), (250, 250, 250, 255), (55, 71, 79, 255)]
PANTS = [(48, 58, 90, 255), (60, 60, 70, 255), (90, 70, 55, 255), (40, 80, 120, 255),
         (70, 90, 70, 255), (150, 120, 90, 255)]
SHOES = [(40, 40, 50, 255), (239, 83, 80, 255), (250, 250, 250, 255), (90, 60, 40, 255), (255, 213, 79, 255)]
HAIRS = ["short", "curly", "long", "bun", "spiky", "ponytail", "afro", "mohawk", "pigtails", "sidepart", "bald"]


@dataclass(frozen=True)
class Look:
    skin: tuple = SKINS[1]
    hair: str = "short"
    hair_color: tuple = HAIR_COLORS[1]
    top: tuple = TOPS[0]
    top2: tuple | None = None        # jaqueta aberta por cima
    stripes: tuple | None = None     # cor das listras da camisa
    pants: tuple = PANTS[0]
    shoes: tuple = SHOES[0]
    body: str = "regular"            # slim | regular | round | tall | short
    hood: tuple | None = None
    mask: bool = False
    cap: str | None = None           # police | baseball | beanie
    cap_color: tuple = (35, 60, 140, 255)
    glasses: str | None = None       # round | sun | square
    badge: bool = False
    tie: tuple | None = None
    bowtie: tuple | None = None
    chest_text: str | None = None
    beard: bool = False
    mustache: bool = False
    blush: bool = False
    freckles: bool = False
    earrings: bool = False
    headphones: tuple | None = None
    scarf: tuple | None = None
    backpack: tuple | None = None
    robot: bool = False


@dataclass(frozen=True)
class Pose:
    """Ângulos em graus a partir do braço reto para baixo; positivo = para fora do corpo."""
    left: tuple[float, float] = (14, 10)
    right: tuple[float, float] = (14, 10)
    expression: str = "smile"   # smile grin neutral worried surprised angry sad sly laugh wink
    lean: float = 0.0
    legs: str = "stand"         # stand | walk | walk2 | jump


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
    "laugh": Pose(left=(40, -110), right=(40, -110), expression="laugh", lean=-3),
    "facepalm": Pose(left=(14, 10), right=(-20, -165), expression="sad"),
    "open_arms": Pose(left=(80, -10), right=(80, -10), expression="grin"),
    "stop": Pose(right=(100, -100), expression="angry"),
    "wink": Pose(right=(150, -60), expression="wink"),
    "hands_hips": Pose(left=(50, -120), right=(50, -120), expression="smile"),
    # gestos de fala (o motor alterna entre eles enquanto o personagem narra)
    "talk_a": Pose(left=(20, 5), right=(55, -60), expression="smile"),
    "talk_b": Pose(left=(50, -55), right=(25, 0), expression="smile"),
    "talk_c": Pose(left=(60, -40), right=(60, -40), expression="grin"),
    "talk_d": Pose(left=(14, 10), right=(85, -20), expression="smile"),
}

TALK_GESTURES = ("talk_a", "talk_b", "talk_c", "talk_d")


@dataclass(frozen=True)
class Geometry:
    head_c: tuple[float, float]
    head_r: float
    torso: tuple[float, float, float, float]
    torso_r: float
    shoulders: tuple[tuple[float, float], tuple[float, float]]
    hips: tuple[tuple[float, float], tuple[float, float]]
    upper: float
    fore: float


BODIES = {
    "regular": Geometry((200, 250), 108, (158, 355, 242, 478), 34, ((172, 382), (228, 382)), ((186, 468), (214, 468)), 66, 62),
    "slim": Geometry((200, 245), 102, (166, 352, 234, 480), 28, ((178, 378), (222, 378)), ((188, 470), (212, 470)), 68, 64),
    "round": Geometry((200, 252), 106, (140, 350, 260, 484), 58, ((157, 385), (243, 385)), ((180, 470), (220, 470)), 62, 58),
    "tall": Geometry((200, 200), 100, (160, 305, 240, 468), 34, ((174, 332), (226, 332)), ((186, 458), (214, 458)), 76, 70),
    "short": Geometry((200, 302), 116, (156, 408, 244, 498), 34, ((170, 432), (230, 432)), ((186, 490), (214, 490)), 56, 52),
}


# ── Papéis e geração de visuais ──────────────────────────────────────────────

ROLES = ("hacker", "golpista", "policial", "detetive", "dev", "especialista", "chefe",
         "usuario", "idoso", "estudante", "atendente", "reporter", "robo")


def make_look(role: str, seed: int = 0) -> Look:
    look = _make_look(role, seed)
    # Boné/touca sobre cabelo volumoso parece capuz: troca por cabelo curto.
    if look.cap and look.hair in ("afro", "mohawk", "pigtails", "spiky", "bun"):
        look = replace(look, hair="short")
    return look


def _make_look(role: str, seed: int = 0) -> Look:
    """Visual do papel; a mesma semente gera sempre o mesmo personagem, sementes diferentes variam."""
    rnd = random.Random(f"{role}:{seed}")
    chance = rnd.random
    top = rnd.choice(TOPS)
    base = Look(
        skin=rnd.choice(SKINS),
        hair=rnd.choice(HAIRS[:-1]),
        hair_color=rnd.choice(HAIR_COLORS[:4] + [HAIR_COLORS[5]] + ([rnd.choice(HAIR_COLORS[6:])] if chance() < 0.15 else [])),
        top=top,
        top2=rnd.choice([t for t in TOPS if t != top]) if chance() < 0.3 else None,
        stripes=rnd.choice([WHITE, (30, 30, 40, 255)]) if chance() < 0.2 else None,
        pants=rnd.choice(PANTS),
        shoes=rnd.choice(SHOES),
        body=rnd.choice(["regular", "regular", "slim", "round", "tall", "short"]),
        blush=chance() < 0.35,
        freckles=chance() < 0.2,
        earrings=chance() < 0.2,
        headphones=rnd.choice(TOPS) if chance() < 0.12 else None,
        scarf=rnd.choice(TOPS) if chance() < 0.12 else None,
        mustache=chance() < 0.12,
        glasses=rnd.choice([None, None, None, "round", "square"]),
    )
    if role == "hacker":
        hood = rnd.choice([(45, 45, 55, 255), (40, 55, 45, 255), (60, 40, 70, 255), (30, 40, 60, 255)])
        return replace(base, hood=hood, top=hood, top2=None, stripes=None, mask=True, hair="none", glasses=None,
                       pants=(40, 40, 48, 255), scarf=None, headphones=None, mustache=False,
                       shoes=rnd.choice([(239, 83, 80, 255), (102, 187, 106, 255), (38, 198, 218, 255), GOLD]),
                       backpack=(60, 60, 70, 255) if chance() < 0.3 else None)
    if role == "golpista":
        return replace(base, glasses="sun", cap=rnd.choice(["baseball", "beanie", None]), stripes=None,
                       cap_color=rnd.choice([(30, 30, 35, 255), (120, 30, 40, 255), (60, 60, 70, 255)]),
                       top=rnd.choice([(60, 60, 70, 255), (120, 30, 40, 255), (80, 70, 50, 255)]),
                       mustache=chance() < 0.4)
    if role == "policial":
        return replace(base, cap="police", cap_color=(35, 60, 140, 255), top=(52, 110, 220, 255), top2=None,
                       stripes=None, pants=(35, 45, 80, 255), badge=True, scarf=None, headphones=None,
                       hair=rnd.choice(["short", "bald", "bun"]))
    if role == "detetive":
        return replace(base, cap=rnd.choice(["beanie", None]), cap_color=(120, 95, 70, 255),
                       top=(160, 130, 90, 255), top2=(110, 85, 60, 255), stripes=None, scarf=(150, 40, 40, 255))
    if role == "dev":
        return replace(base, glasses=rnd.choice(["round", "square", None]), chest_text=rnd.choice(["{ }", "</>", "01", ">_"]),
                       top=rnd.choice([(102, 187, 106, 255), (38, 50, 56, 255), (66, 133, 244, 255), (171, 71, 188, 255)]),
                       stripes=None, headphones=rnd.choice(TOPS) if chance() < 0.4 else None)
    if role == "especialista":
        return replace(base, top=(250, 250, 250, 255), top2=rnd.choice([(55, 71, 79, 255), (48, 58, 90, 255), None]),
                       stripes=None, tie=rnd.choice([(66, 133, 244, 255), (239, 83, 80, 255), None]),
                       bowtie=None if chance() < 0.7 else (239, 83, 80, 255))
    if role == "chefe":
        return replace(base, hair=rnd.choice(["bald", "short", "sidepart"]), top=(60, 64, 80, 255), top2=None,
                       stripes=None, pants=(45, 48, 60, 255), tie=rnd.choice([(229, 57, 53, 255), GOLD, (66, 133, 244, 255)]),
                       beard=chance() < 0.4, body=rnd.choice(["round", "regular", "tall"]))
    if role == "idoso":
        return replace(base, hair=rnd.choice(["bald", "short", "bun", "sidepart"]), hair_color=HAIR_COLORS[4],
                       glasses="round", mustache=chance() < 0.4, body=rnd.choice(["short", "regular", "round"]),
                       top=rnd.choice([(141, 110, 99, 255), (171, 71, 188, 255), (120, 144, 156, 255)]),
                       scarf=rnd.choice(TOPS) if chance() < 0.3 else None)
    if role == "estudante":
        return replace(base, cap=rnd.choice([None, "baseball"]), cap_color=rnd.choice(TOPS),
                       backpack=rnd.choice(TOPS), body=rnd.choice(["short", "slim", "regular"]))
    if role == "atendente":
        return replace(base, top=(38, 198, 218, 255), top2=None, stripes=None, chest_text="?",
                       headphones=(55, 71, 79, 255))
    if role == "reporter":
        return replace(base, top=rnd.choice([(239, 83, 80, 255), (48, 58, 90, 255)]), top2=None, stripes=None,
                       tie=(250, 250, 250, 255) if chance() < 0.5 else None, earrings=chance() < 0.5)
    if role == "robo":
        return Look(robot=True, top=rnd.choice([(175, 185, 200, 255), (200, 205, 215, 255)]),
                    pants=(140, 150, 165, 255), shoes=(95, 105, 120, 255),
                    cap_color=rnd.choice([(80, 220, 255, 255), (102, 187, 106, 255), (255, 213, 79, 255)]))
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
    pk = [_pt(p, k) for p in pts]
    outer = (width + 2 * LINE) * k
    d.line(pk, fill=OUTLINE, width=int(outer), joint="curve")
    for p in pk:
        d.ellipse((p[0] - outer / 2, p[1] - outer / 2, p[0] + outer / 2, p[1] + outer / 2), fill=OUTLINE)
    d.line(pk, fill=color, width=int(width * k), joint="curve")
    for p in pk:
        r = width * k / 2
        d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=color)


def _arm(shoulder, angles, side, upper, fore):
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


def _eyes(d, look, cx, ey, ex, R, expression, blink, k):
    for s in (-1, 1):
        x = cx + s * ex
        closed = blink or expression == "laugh" or (expression == "wink" and s == 1)
        if closed:
            d.arc(_box(x - 11, ey - 10, x + 11, ey + 8, k), 200 if expression == "laugh" else 20,
                  340 if expression == "laugh" else 160, fill=OUTLINE, width=int(6 * k))
        elif expression == "sly":
            d.chord(_box(x - 10, ey - 12, x + 10, ey + 10, k), 180, 360, fill=OUTLINE)
        elif expression == "surprised":
            _circle(d, (x, ey - 2), 13, WHITE, k)
            _circle(d, (x, ey - 2), 6, OUTLINE, k, outline=False)
        else:
            d.ellipse(_box(x - 9, ey - 14, x + 9, ey + 10, k), fill=OUTLINE)
            d.ellipse(_box(x - 3, ey - 10, x + 3, ey - 4, k), fill=WHITE)
        if look.glasses == "round":
            d.ellipse(_box(x - 24, ey - 24, x + 24, ey + 20, k), outline=OUTLINE, width=int(5 * k))
        elif look.glasses == "square":
            d.rounded_rectangle(_box(x - 25, ey - 22, x + 25, ey + 18, k), radius=8 * k, outline=OUTLINE, width=int(5 * k))
    if look.glasses in ("round", "square"):
        d.line([_pt((cx - ex + 24, ey - 4), k), _pt((cx + ex - 24, ey - 4), k)], fill=OUTLINE, width=int(5 * k))


def _face(d, look: Look, g: Geometry, expression: str, blink: bool, k):
    cx, cy = g.head_c
    R = g.head_r
    ey = cy - 0.02 * R
    ex = 0.34 * R
    if look.mask:
        _rrect(d, (cx - 0.86 * R, ey - 0.3 * R, cx + 0.86 * R, ey + 0.16 * R), 18, (25, 25, 32, 255), k, outline=False)
        for s in (-1, 1):
            if blink:
                d.line([_pt((cx + s * ex - 12, ey - 0.07 * R), k), _pt((cx + s * ex + 12, ey - 0.07 * R), k)],
                       fill=WHITE, width=int(6 * k))
            else:
                _circle(d, (cx + s * ex, ey - 0.07 * R), 0.15 * R, WHITE, k, outline=False)
                _circle(d, (cx + s * ex + 3, ey - 0.06 * R), 0.07 * R, OUTLINE, k, outline=False)
    elif look.glasses == "sun":
        for s in (-1, 1):
            _rrect(d, (cx + s * ex - 0.24 * R, ey - 0.2 * R, cx + s * ex + 0.24 * R, ey + 0.12 * R), 10,
                   (25, 25, 32, 255), k, outline=False)
        d.line([_pt((cx - 0.12 * R, ey - 0.08 * R), k), _pt((cx + 0.12 * R, ey - 0.08 * R), k)],
               fill=(25, 25, 32, 255), width=int(6 * k))
    else:
        _eyes(d, look, cx, ey, ex, R, expression, blink, k)
    if expression in ("worried", "angry", "sad") and not look.mask:
        for s in (-1, 1):
            inner = 8 if expression == "angry" else -8
            d.line([_pt((cx + s * (ex - 16), ey - 34 + inner), k), _pt((cx + s * (ex + 16), ey - 34 - inner), k)],
                   fill=OUTLINE, width=int(6 * k))
    if look.blush and not look.mask:
        for s in (-1, 1):
            _circle(d, (cx + s * 0.55 * R, cy + 0.25 * R), 0.1 * R, (255, 138, 128, 140), k, outline=False)
    if look.freckles and not look.mask:
        for s in (-1, 1):
            for fx, fy in ((0.45, 0.16), (0.55, 0.22), (0.5, 0.1)):
                _circle(d, (cx + s * fx * R, cy + fy * R), 3, (150, 90, 60, 255), k, outline=False)
    if look.beard:
        d.chord(_box(cx - 0.7 * R, cy + 0.05 * R, cx + 0.7 * R, cy + 0.95 * R, k), 0, 180,
                fill=look.hair_color if look.hair not in ("bald", "none") else (90, 70, 60, 255))
    my = cy + 0.4 * R
    if look.mustache:
        hc = look.hair_color if look.hair not in ("bald", "none") else (60, 45, 35, 255)
        for s in (-1, 1):
            d.ellipse(_box(cx + s * 14 - 16, my - 22, cx + s * 14 + 16, my - 8, k), fill=hc)
    if expression in ("grin", "laugh"):
        d.chord(_box(cx - 28, my - 18, cx + 28, my + 24, k), 0, 180, fill=OUTLINE)
        d.chord(_box(cx - 18, my + 2, cx + 18, my + 20, k), 0, 180, fill=(239, 83, 80, 255))
    elif expression in ("smile", "sly", "wink"):
        d.arc(_box(cx - 24, my - 16, cx + 24, my + 14, k), 20, 160, fill=OUTLINE, width=int(6 * k))
    elif expression in ("worried", "sad"):
        d.arc(_box(cx - 20, my + 2, cx + 20, my + 26, k), 200, 340, fill=OUTLINE, width=int(6 * k))
    elif expression == "surprised":
        d.ellipse(_box(cx - 12, my - 6, cx + 12, my + 20, k), fill=OUTLINE)
    elif expression == "talk":
        d.ellipse(_box(cx - 16, my - 4, cx + 16, my + 18, k), fill=OUTLINE)
        d.chord(_box(cx - 10, my + 6, cx + 10, my + 16, k), 0, 180, fill=(239, 83, 80, 255))
    elif expression == "angry":
        d.line([_pt((cx - 20, my + 8), k), _pt((cx + 20, my + 4), k)], fill=OUTLINE, width=int(6 * k))
    else:
        d.line([_pt((cx - 18, my + 4), k), _pt((cx + 18, my + 4), k)], fill=OUTLINE, width=int(6 * k))


def _hair_back(d, look: Look, g: Geometry, k):
    cx, cy = g.head_c
    R = g.head_r
    hc = look.hair_color
    if look.hair == "afro":
        _circle(d, (cx, cy - 0.15 * R), 1.3 * R, hc, k)
    elif look.hair in ("long", "ponytail"):
        _rrect(d, (cx - R - 8, cy - 40, cx + R + 8, cy + R + 30), 70, hc, k)
    elif look.hair == "bun":
        _circle(d, (cx, cy - R - 10), 34, hc, k)
    elif look.hair == "pigtails":
        for s in (-1, 1):
            _circle(d, (cx + s * 1.05 * R, cy + 0.1 * R), 0.36 * R, hc, k)
    elif look.hair == "spiky":
        pts = []
        for i in range(9):
            ang = math.pi + i * math.pi / 8
            rr = R * (1.22 if i % 2 else 0.98)
            pts.append(_pt((cx + rr * math.cos(ang), cy - 0.08 * R + rr * math.sin(ang)), k))
        pts += [_pt((cx + R, cy), k), _pt((cx - R, cy), k)]
        d.polygon(pts, fill=hc, outline=OUTLINE, width=int(LINE * k))
    elif look.hair == "mohawk":
        pts = [_pt((cx - 0.25 * R, cy - 0.7 * R), k)]
        for i in range(5):
            x = cx - 0.25 * R + i * 0.125 * R
            pts += [_pt((x, cy - 1.3 * R + (i % 2) * 0.12 * R), k), _pt((x + 0.06 * R, cy - 0.85 * R), k)]
        pts.append(_pt((cx + 0.3 * R, cy - 0.7 * R), k))
        d.polygon(pts, fill=hc, outline=OUTLINE, width=int(LINE * k))


def _hair_front(d, look: Look, g: Geometry, k):
    cx, cy = g.head_c
    R = g.head_r
    hc = look.hair_color
    if look.hair in ("short", "long", "ponytail", "bun", "pigtails"):
        d.chord(_box(cx - R, cy - R, cx + R, cy + 0.45 * R, k), 185, 355, fill=hc, outline=OUTLINE, width=int(LINE * k))
    elif look.hair == "sidepart":
        d.chord(_box(cx - R, cy - R, cx + R, cy + 0.45 * R, k), 185, 355, fill=hc, outline=OUTLINE, width=int(LINE * k))
        d.pieslice(_box(cx - 0.9 * R, cy - 1.05 * R, cx + 0.3 * R, cy - 0.1 * R, k), 180, 300, fill=hc)
    elif look.hair == "curly":
        for dx, dy in ((-0.75, -0.55), (-0.38, -0.85), (0.05, -0.95), (0.45, -0.82), (0.8, -0.45), (-0.9, -0.15)):
            _circle(d, (cx + dx * R, cy + dy * R), 0.36 * R, hc, k)
    elif look.hair == "afro":
        d.chord(_box(cx - R, cy - R, cx + R, cy + 0.2 * R, k), 190, 350, fill=hc)


def _head(d, look: Look, g: Geometry, expression: str, blink: bool, k):
    cx, cy = g.head_c
    R = g.head_r
    if look.robot:
        d.line([_pt((cx, cy - R), k), _pt((cx, cy - R - 38), k)], fill=OUTLINE, width=int(7 * k))
        _circle(d, (cx, cy - R - 44), 14, (239, 83, 80, 255), k)
        _rrect(d, (cx - R, cy - R + 8, cx + R, cy + R - 10), 40, (195, 205, 218, 255), k)
        _rrect(d, (cx - R + 24, cy - R + 34, cx + R - 24, cy + R - 36), 26, (30, 40, 60, 255), k, outline=False)
        eye = look.cap_color
        for s in (-1, 1):
            if blink or expression in ("laugh",) or (expression == "wink" and s == 1):
                d.line([_pt((cx + s * 34 - 14, cy - 12), k), _pt((cx + s * 34 + 14, cy - 12), k)], fill=eye, width=int(7 * k))
            else:
                _circle(d, (cx + s * 34, cy - 12), 17 if expression == "surprised" else 15, eye, k, outline=False)
        if expression in ("worried", "sad"):
            d.arc(_box(cx - 24, cy + 18, cx + 24, cy + 44, k), 200, 340, fill=eye, width=int(7 * k))
        elif expression in ("surprised", "talk"):
            _circle(d, (cx, cy + 26), 11, eye, k, outline=False)
        else:
            d.arc(_box(cx - 28, cy + 4, cx + 28, cy + 36, k), 20, 160, fill=eye, width=int(7 * k))
        return
    if look.hood:
        _circle(d, (cx, cy + 6), R + 20, look.hood, k)
    else:
        _hair_back(d, look, g, k)
    if look.headphones:
        d.arc(_box(cx - R - 12, cy - R - 16, cx + R + 12, cy + R * 0.6, k), 190, 350, fill=OUTLINE, width=int(18 * k))
        d.arc(_box(cx - R - 12, cy - R - 16, cx + R + 12, cy + R * 0.6, k), 192, 348, fill=look.headphones, width=int(8 * k))
    face_r = R - 14 if look.hood else R
    _circle(d, (cx, cy), face_r, look.skin, k)
    if look.earrings and not look.hood:
        for s in (-1, 1):
            _circle(d, (cx + s * 0.98 * R, cy + 0.3 * R), 9, GOLD, k)
    if not look.hood:
        _hair_front(d, look, g, k)
    if look.headphones:
        for s in (-1, 1):
            _rrect(d, (cx + s * R - 20, cy - 30, cx + s * R + 20, cy + 34), 16, look.headphones, k)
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
    _face(d, look, g, expression, blink, k)


def _torso(d, look: Look, g: Geometry, k):
    x0, y0, x1, y1 = g.torso
    cx = (x0 + x1) / 2
    if look.backpack:
        _rrect(d, (x0 - 16, y0 + 18, x1 + 16, y1 - 6), 26, look.backpack, k)
    _rrect(d, g.torso, g.torso_r, look.top, k)
    if look.stripes:
        for y in range(int(y0 + 28), int(y1 - 10), 22):
            d.line([_pt((x0 + 8, y), k), _pt((x1 - 8, y), k)], fill=look.stripes, width=int(7 * k))
        _rrect(d, g.torso, g.torso_r, None, k)
    if look.top2:
        w = (x1 - x0) * 0.3
        for left in (True, False):
            bx = (x0, y0, x0 + w, y1) if left else (x1 - w, y0, x1, y1)
            d.rounded_rectangle(_box(*bx, k), radius=g.torso_r * k, fill=look.top2, outline=OUTLINE, width=int(LINE * k))
    if look.hood:
        _rrect(d, (cx - 22, y1 - 53, cx + 22, y1 - 23), 10, tuple(max(0, c - 14) for c in look.top[:3]) + (255,), k)
    if look.tie:
        d.polygon([_pt((cx, y0 + 7), k), _pt((cx - 10, y0 + 23), k), _pt((cx, y0 + 85), k), _pt((cx + 10, y0 + 23), k)],
                  fill=look.tie, outline=OUTLINE)
    if look.bowtie:
        d.polygon([_pt((cx, y0 + 16), k), _pt((cx - 22, y0 + 4), k), _pt((cx - 22, y0 + 28), k)], fill=look.bowtie, outline=OUTLINE)
        d.polygon([_pt((cx, y0 + 16), k), _pt((cx + 22, y0 + 4), k), _pt((cx + 22, y0 + 28), k)], fill=look.bowtie, outline=OUTLINE)
    if look.badge:
        _star(d, (x1 - 18, y0 + 43), 12, YELLOW, k)
    if look.chest_text:
        d.text(_pt((cx, (y0 + y1) / 2 + 4), k), look.chest_text, font=font(int(30 * k), "Black"), fill=WHITE,
               anchor="mm", stroke_width=int(3 * k), stroke_fill=OUTLINE)
    if look.robot:
        _circle(d, (cx, (y0 + y1) / 2), 14, look.cap_color, k)
    if look.scarf:
        _rrect(d, (x0 + 4, y0 - 8, x1 - 4, y0 + 22), 14, look.scarf, k)
        _rrect(d, (x1 - 34, y0 + 10, x1 - 12, y0 + 70), 8, look.scarf, k)


def draw_character(look: Look | str, pose: str | Pose = "idle", *, height: int = 560,
                   flip: bool = False, seed: int = 0, blink: bool = False) -> Image.Image:
    """Renderiza o personagem (RGBA transparente). Os pés ficam em `feet_offset(img)`."""
    if isinstance(look, str):
        look = make_look(look, seed)
    p = POSES[pose] if isinstance(pose, str) else pose
    g = BODIES["regular" if look.robot else look.body]
    k = 2 * height / 600
    img = Image.new("RGBA", (int(BASE_W * k), int(BASE_H * k)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Pernas
    lift = 30 if p.legs == "jump" else 0
    if p.legs == "walk":
        feet = ((160, 628), (236, 628))
    elif p.legs == "walk2":
        feet = ((176, 620), (220, 628))
    else:
        feet = ((182, 628 - lift), (218, 628 - lift))
    for hip, foot in zip(g.hips, feet):
        _limb(d, [hip, foot], look.pants, k, width=LIMB + (6 if look.body == "round" else 2))
    for s, foot in zip((-1, 1), feet):
        _rrect(d, (foot[0] - 22 + s * 6, foot[1] - 12, foot[0] + 22 + s * 6, foot[1] + 12), 12, look.shoes, k)

    # Braços atrás do tronco; antebraço volta por cima se a mão estiver na frente do corpo
    shoulders = {"left": g.shoulders[0], "right": g.shoulders[1]}
    arms = {s: (shoulders[s], *_arm(shoulders[s], getattr(p, s), s, g.upper, g.fore)) for s in shoulders}
    skin = (195, 205, 218, 255) if look.robot else look.skin
    sleeve = look.top2 or look.top
    for side in ("left", "right"):
        sh, el, ha = arms[side]
        _limb(d, [sh, el, ha], sleeve, k)
        _circle(d, ha, 13, skin, k)

    _torso(d, look, g, k)

    x0, y0, x1, y1 = g.torso
    for side in ("left", "right"):
        sh, el, ha = arms[side]
        if x0 + 6 < ha[0] < x1 - 6 and y0 - 5 < ha[1] < y1 + 2:
            _limb(d, [el, ha], sleeve, k)
            _circle(d, ha, 13, skin, k)

    _head(d, look, g, p.expression, blink, k)

    if p.lean:
        img = img.rotate(p.lean, resample=Image.BICUBIC, center=_pt(FEET, k))
    img = finish(img, 2)
    return img.transpose(Image.FLIP_LEFT_RIGHT) if flip else img


def head_top_offset(img: Image.Image, look: Look) -> tuple[int, int]:
    """Ponto acima da cabeça (para reações como '!' e '?')."""
    g = BODIES["regular" if look.robot else look.body]
    sx, sy = img.width / BASE_W, img.height / BASE_H
    return int((g.head_c[0] + OX) * sx), int((g.head_c[1] - g.head_r * 1.3 + OY) * sy)


def feet_offset(img: Image.Image) -> tuple[int, int]:
    sx, sy = img.width / BASE_W, img.height / BASE_H
    return int((FEET[0] + OX) * sx), int((FEET[1] + OY) * sy)


def interpolate_pose(a: Pose, b: Pose, t: float, step: float = 6.0) -> Pose:
    """Pose intermediária (ângulos quantizados para aproveitar o cache de sprites)."""
    def q(v):
        return round(v / step) * step
    lerp = lambda x, y: q(x + (y - x) * t)  # noqa: E731
    return Pose(
        left=(lerp(a.left[0], b.left[0]), lerp(a.left[1], b.left[1])),
        right=(lerp(a.right[0], b.right[0]), lerp(a.right[1], b.right[1])),
        expression=b.expression if t >= 0.5 else a.expression,
        lean=round(a.lean + (b.lean - a.lean) * t),
        legs=b.legs if t >= 0.5 else a.legs,
    )


CHARACTERS = {role: make_look(role, 0) for role in ROLES}
