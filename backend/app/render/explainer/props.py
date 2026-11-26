"""Objetos e etiquetas TecSimples (flat com contorno), desenhados em código."""

from __future__ import annotations

import math

from PIL import Image, ImageDraw

from backend.app.render.explainer.style import OUTLINE, WHITE, YELLOW, finish, font

LINE = 7
GRAY = (176, 186, 200, 255)
DARK = (34, 40, 58, 255)
CYAN = (80, 220, 255, 255)
RED = (239, 83, 80, 255)
GREEN = (102, 187, 106, 255)
ORANGE = (255, 167, 38, 255)


def _canvas(size: int):
    k = 2 * size / 300
    img = Image.new("RGBA", (int(300 * k), int(300 * k)), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img), k


def _b(box, k):
    return tuple(v * k for v in box)


def _rr(d, box, r, fill, k, outline=True):
    d.rounded_rectangle(_b(box, k), radius=r * k, fill=fill, outline=OUTLINE if outline else None,
                        width=int(LINE * k) if outline else 0)


def _el(d, box, fill, k, outline=True):
    d.ellipse(_b(box, k), fill=fill, outline=OUTLINE if outline else None, width=int(LINE * k) if outline else 0)


def lock(size=220, opened=False):
    img, d, k = _canvas(size)
    shift = -40 if opened else 0
    d.arc(_b((95 + shift * 0, 30 + shift, 205, 160 + shift), k), 180, 360, fill=OUTLINE, width=int(34 * k))
    d.arc(_b((95, 30 + shift, 205, 160 + shift), k), 180, 360, fill=GRAY, width=int(20 * k))
    for x in (95, 205):
        if opened and x == 205:
            continue
        d.line(_b((x, 95 + shift, x, 140), k), fill=OUTLINE, width=int(34 * k))
        d.line(_b((x, 95 + shift, x, 140), k), fill=GRAY, width=int(20 * k))
    _rr(d, (60, 130, 240, 280), 26, YELLOW, k)
    _el(d, (135, 180, 165, 210), OUTLINE, k, outline=False)
    d.rectangle(_b((144, 200, 156, 240), k), fill=OUTLINE)
    return finish(img, 2)


def server(size=260, label="SISTEMA"):
    img, d, k = _canvas(size)
    _rr(d, (50, 20, 250, 290), 18, (120, 135, 160, 255), k)
    _rr(d, (70, 70, 230, 270), 10, DARK, k, outline=False)
    _rr(d, (85, 32, 215, 62), 8, YELLOW, k)
    d.text(_b((150, 47), k), label, font=font(int(19 * k), "ExtraBold"), fill=OUTLINE, anchor="mm")
    for row in range(3):
        for col in range(3):
            x, y = 88 + col * 48, 200 + row * 0
            if row == 0:
                _rr(d, (x, 205, x + 36, 222), 4, YELLOW, k, outline=False)
                _rr(d, (x, 235, x + 36, 252), 4, YELLOW, k, outline=False)
    for i, c in enumerate((GREEN, CYAN, RED)):
        _el(d, (90 + i * 26, 90, 106 + i * 26, 106), c, k, outline=False)
    return finish(img, 2)


def database(size=240):
    img, d, k = _canvas(size)
    for i, y in enumerate((190, 130, 70)):
        _rr(d, (60, y, 240, y + 70), 6, (66, 133, 244, 255), k)
        _el(d, (60, y + 45, 240, y + 95), (66, 133, 244, 255), k)
        _el(d, (60, y - 22, 240, y + 22), (110, 165, 250, 255), k)
    return finish(img, 2)


def laptop(size=260):
    img, d, k = _canvas(size)
    _rr(d, (60, 50, 240, 190), 14, DARK, k)
    _rr(d, (75, 63, 225, 177), 6, (40, 90, 150, 255), k, outline=False)
    for i, w in enumerate((90, 60, 110, 70)):
        d.rounded_rectangle(_b((88, 78 + i * 22, 88 + w, 88 + i * 22), k), radius=4 * k,
                            fill=(CYAN, YELLOW, GREEN, WHITE)[i])
    d.polygon([_b((40, 200), k)[0:2], _b((260, 200), k)[0:2], _b((240, 180), k)[0:2], _b((60, 180), k)[0:2]],
              fill=GRAY, outline=OUTLINE)
    _rr(d, (30, 196, 270, 218), 8, GRAY, k)
    return finish(img, 2)


def phone(size=220):
    img, d, k = _canvas(size)
    _rr(d, (95, 25, 205, 275), 22, DARK, k)
    _rr(d, (108, 50, 192, 245), 8, (40, 90, 150, 255), k, outline=False)
    _rr(d, (118, 70, 182, 110), 8, GREEN, k, outline=False)
    _rr(d, (118, 125, 170, 150), 6, WHITE, k, outline=False)
    return finish(img, 2)


def shield(size=230, ok=True):
    img, d, k = _canvas(size)
    pts = [(150, 25), (255, 65), (245, 170), (150, 280), (55, 170), (45, 65)]
    d.polygon([(x * k, y * k) for x, y in pts], fill=GREEN if ok else RED, outline=OUTLINE, width=int(LINE * k))
    if ok:
        d.line([(105 * k, 150 * k), (140 * k, 190 * k), (205 * k, 110 * k)], fill=WHITE, width=int(22 * k), joint="curve")
    else:
        d.line([(110 * k, 110 * k), (190 * k, 200 * k)], fill=WHITE, width=int(22 * k))
        d.line([(190 * k, 110 * k), (110 * k, 200 * k)], fill=WHITE, width=int(22 * k))
    return finish(img, 2)


def key(size=220):
    img, d, k = _canvas(size)
    d.line(_b((140, 150, 265, 150), k), fill=OUTLINE, width=int(36 * k))
    d.line(_b((140, 150, 262, 150), k), fill=YELLOW, width=int(22 * k))
    for x in (225, 255):
        d.rectangle(_b((x - 8, 150, x + 8, 190), k), fill=YELLOW, outline=OUTLINE, width=int(LINE * k))
    _el(d, (40, 90, 160, 210), YELLOW, k)
    _el(d, (80, 130, 120, 170), (0, 0, 0, 0), k)
    return finish(img, 2)


def envelope(size=230, alert=False):
    img, d, k = _canvas(size)
    _rr(d, (40, 80, 260, 230), 12, WHITE, k)
    d.line([(46 * k, 88 * k), (150 * k, 165 * k), (254 * k, 88 * k)], fill=OUTLINE, width=int(LINE * k), joint="curve")
    if alert:
        _el(d, (205, 45, 275, 115), RED, k)
        d.text(_b((240, 80), k), "!", font=font(int(46 * k), "Black"), fill=WHITE, anchor="mm")
    return finish(img, 2)


def bug(size=220):
    img, d, k = _canvas(size)
    for side in (-1, 1):
        for i, y in enumerate((130, 170, 210)):
            d.line([(150 * k, y * k), ((150 + side * 110) * k, (y - 25 + i * 20) * k)], fill=OUTLINE, width=int(10 * k))
    _el(d, (90, 90, 210, 250), RED, k)
    d.line(_b((150, 110, 150, 248), k), fill=OUTLINE, width=int(LINE * k))
    _el(d, (110, 45, 190, 115), DARK, k)
    for x in (130, 170):
        _el(d, (x - 9, 70, x + 9, 88), WHITE, k, outline=False)
    return finish(img, 2)


def cloud(size=260):
    img, d, k = _canvas(size)
    for box in ((40, 120, 140, 220), (90, 70, 210, 190), (160, 110, 260, 210)):
        _el(d, box, WHITE, k)
    for box in ((47, 127, 133, 213), (97, 77, 203, 183), (167, 117, 253, 203)):
        _el(d, box, WHITE, k, outline=False)
    d.rectangle(_b((90, 150, 210, 212), k), fill=WHITE)
    d.line(_b((88, 213, 212, 213), k), fill=OUTLINE, width=int(LINE * k))
    return finish(img, 2)


def money(size=230):
    img, d, k = _canvas(size)
    _rr(d, (30, 85, 270, 215), 14, GREEN, k)
    _el(d, (115, 115, 185, 185), (70, 150, 80, 255), k)
    d.text(_b((150, 150), k), "$", font=font(int(56 * k), "Black"), fill=WHITE, anchor="mm")
    return finish(img, 2)


def warning(size=230):
    img, d, k = _canvas(size)
    d.polygon([(150 * k, 30 * k), (275 * k, 255 * k), (25 * k, 255 * k)], fill=YELLOW, outline=OUTLINE, width=int(LINE * k))
    d.text(_b((150, 175), k), "!", font=font(int(120 * k), "Black"), fill=OUTLINE, anchor="mm")
    return finish(img, 2)


def chart(size=240, up=True):
    img, d, k = _canvas(size)
    _rr(d, (35, 40, 265, 260), 16, WHITE, k)
    vals = (60, 95, 80, 140, 175) if up else (175, 140, 150, 95, 60)
    for i, v in enumerate(vals):
        x = 62 + i * 40
        _rr(d, (x, 235 - v, x + 26, 235), 5, (66, 133, 244, 255) if up else RED, k, outline=False)
    return finish(img, 2)


def ai_chip(size=230):
    img, d, k = _canvas(size)
    for i in range(4):
        o = 85 + i * 40
        for a, b in (((o, 25), (o, 70)), ((o, 230), (o, 275)), ((25, o), (70, o)), ((230, o), (275, o))):
            d.line([(a[0] * k, a[1] * k), (b[0] * k, b[1] * k)], fill=OUTLINE, width=int(12 * k))
    _rr(d, (65, 65, 235, 235), 22, (126, 87, 194, 255), k)
    d.text(_b((150, 152), k), "IA", font=font(int(72 * k), "Black"), fill=WHITE, anchor="mm")
    return finish(img, 2)


def label_tag(text: str, *, size: int = 54, fill=YELLOW, color=OUTLINE, tilt: float = -4.0) -> Image.Image:
    """Plaquinha de texto (palavra-chave), levemente inclinada."""
    k = 2
    f = font(size * k, "Black")
    tw, th = f.getbbox(text)[2:]
    pad_x, pad_y = 26 * k, 14 * k
    w, h = tw + 2 * pad_x, th + 2 * pad_y
    img = Image.new("RGBA", (w + 20 * k, h + 20 * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((10 * k, 10 * k, 10 * k + w, 10 * k + h), radius=18 * k, fill=fill,
                        outline=OUTLINE, width=LINE * k)
    d.text((10 * k + w / 2, 10 * k + h / 2), text, font=f, fill=color, anchor="mm")
    img = img.rotate(tilt, resample=Image.BICUBIC, expand=True)
    return finish(img, 2)


PROPS = {
    "cadeado": lock, "cadeado_aberto": lambda size=220: lock(size, opened=True), "servidor": server,
    "banco_de_dados": database, "notebook": laptop, "celular": phone, "escudo": shield,
    "escudo_falha": lambda size=230: shield(size, ok=False), "chave": key, "email": envelope,
    "email_alerta": lambda size=230: envelope(size, alert=True), "bug": bug, "nuvem": cloud,
    "dinheiro": money, "alerta": warning, "grafico_alta": chart, "grafico_queda": lambda size=240: chart(size, up=False),
    "chip_ia": ai_chip,
}
