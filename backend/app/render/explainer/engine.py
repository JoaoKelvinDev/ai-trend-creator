"""Motor de animação TecSimples (Etapa 10B).

Um vídeo é uma lista de `Scene`. Cada cena tem cenário, atores (papel + semente + pose ao longo
do tempo + entrada + ações), objetos, etiquetas, enquadramento de câmera e transição de entrada.
Os quadros são compostos com Pillow e enviados crus ao FFmpeg (stdin), junto com a narração.

Animações disponíveis
- entrada de ator: none | walk_left | walk_right | pop
- ação de ator (lista de (instante 0..1, pose)), boca mexendo quando é o narrador da cena
- objetos: entrada pop | drop | slide; efeito contínuo none | shake | pulse | float | spin
- câmera: wide | push_in | close:<índice do ator> | pan
- transição: cut | slide | flash | zoom
"""

from __future__ import annotations

import math
import subprocess
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

from backend.app.render.explainer.characters import POSES, Pose, draw_character, feet_offset, make_look
from backend.app.render.explainer.props import PROPS, label_tag
from backend.app.render.explainer.scenarios import render_scenario
from backend.app.render.explainer.style import OUTLINE, RED, WHITE, YELLOW, font, text_with_stroke

W, H, FPS = 1080, 1920, 30
ACTOR_HEIGHT = 720
CAPTION_Y = 1560
HANDLE = "@tecsimples"


# ── Especificação ────────────────────────────────────────────────────────────

@dataclass
class Actor:
    role: str
    seed: int = 0
    x: float = 0.3                      # posição horizontal (0..1) dos pés
    pose: str = "idle"
    actions: list[tuple[float, str]] = field(default_factory=list)  # (instante 0..1, pose)
    enter: str = "none"                 # none | walk_left | walk_right | pop
    flip: bool = False                  # olhar para a esquerda
    speaking: bool = False              # boca mexe durante a cena
    scale: float = 1.0


@dataclass
class PropItem:
    name: str
    x: float = 0.5
    y: float = 0.35                     # centro (0..1)
    size: int = 220
    at: float = 0.1                     # instante de entrada (0..1)
    enter: str = "pop"                  # pop | drop | slide
    effect: str = "none"                # none | shake | pulse | float | spin


@dataclass
class LabelItem:
    text: str
    x: float = 0.25
    y: float = 0.25
    at: float = 0.2
    size: int = 60
    tilt: float = -4.0


@dataclass
class Scene:
    scenario: str
    narration: str
    actors: list[Actor] = field(default_factory=list)
    props: list[PropItem] = field(default_factory=list)
    labels: list[LabelItem] = field(default_factory=list)
    variant: int = 0
    camera: str = "wide"
    transition: str = "cut"
    follow_card: bool = False
    duration_ms: int = 0                # preenchido a partir da narração
    words: list[tuple[str, int, int]] = field(default_factory=list)  # (palavra, início, fim) relativos


# ── Utilidades de animação ───────────────────────────────────────────────────

def ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def ease_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def estimate_word_times(text: str, duration_ms: int) -> list[tuple[str, int, int]]:
    """Tempo provisório por palavra, proporcional ao tamanho (10D troca por faster-whisper)."""
    words = text.split()
    if not words:
        return []
    weights = [len(w.strip(".,!?;:")) + 2 for w in words]
    total = sum(weights)
    t, out = 0.0, []
    for w, wt in zip(words, weights):
        dur = duration_ms * wt / total
        out.append((w, int(t), int(t + dur)))
        t += dur
    return out


@lru_cache(maxsize=256)
def _actor_sprite(role: str, seed: int, pose_key: str, expression: str | None, legs: str | None,
                  flip: bool, height: int) -> Image.Image:
    pose = POSES[pose_key]
    if expression or legs:
        pose = replace(pose, expression=expression or pose.expression, legs=legs or pose.legs)
    return draw_character(make_look(role, seed), pose, height=height, flip=flip)


@lru_cache(maxsize=128)
def _prop_sprite(name: str, size: int) -> Image.Image:
    return PROPS[name](size)


@lru_cache(maxsize=128)
def _label_sprite(text: str, size: int, tilt: float) -> Image.Image:
    return label_tag(text, size=size, tilt=tilt)


@lru_cache(maxsize=32)
def _background(name: str, variant: int) -> tuple[Image.Image, int]:
    return render_scenario(name, variant)


def _paste_scaled(frame: Image.Image, sprite: Image.Image, anchor: tuple[float, float],
                  anchor_in_sprite: tuple[float, float], scale: float = 1.0, angle: float = 0.0) -> None:
    if scale <= 0.01:
        return
    spr = sprite
    ax, ay = anchor_in_sprite
    if abs(scale - 1.0) > 0.01:
        spr = sprite.resize((max(1, int(sprite.width * scale)), max(1, int(sprite.height * scale))), Image.BILINEAR)
        ax, ay = ax * scale, ay * scale
    if abs(angle) > 0.3:
        w0, h0 = spr.size
        spr = spr.rotate(angle, resample=Image.BILINEAR, expand=True)
        ax += (spr.width - w0) / 2
        ay += (spr.height - h0) / 2
    _paste_clipped(frame, spr, int(anchor[0] - ax), int(anchor[1] - ay))


def _paste_clipped(frame: Image.Image, spr: Image.Image, x: int, y: int) -> None:
    """alpha_composite não aceita posição negativa: recorta o sprite antes."""
    sx, sy = max(0, -x), max(0, -y)
    if sx >= spr.width or sy >= spr.height:
        return
    part = spr.crop((sx, sy, spr.width, spr.height))
    dx, dy = max(0, x), max(0, y)
    if dx >= frame.width or dy >= frame.height:
        return
    part = part.crop((0, 0, min(part.width, frame.width - dx), min(part.height, frame.height - dy)))
    frame.alpha_composite(part, (dx, dy))


# ── Composição de uma cena ───────────────────────────────────────────────────

def _actor_pose_at(actor: Actor, t: float) -> str:
    pose = actor.pose
    for at, p in sorted(actor.actions):
        if t >= at:
            pose = p
    return pose


def _draw_actor(frame: Image.Image, actor: Actor, idx: int, t: float, ms: int, floor_y: int) -> tuple[float, float]:
    height = int(ACTOR_HEIGHT * actor.scale)
    target_x = actor.x * W
    x, y_off, scale = target_x, 0.0, 1.0
    legs = None
    enter_dur = 700
    if actor.enter in ("walk_left", "walk_right") and ms < enter_dur:
        p = ease_out(ms / enter_dur)
        start = -250 if actor.enter == "walk_left" else W + 250
        x = start + (target_x - start) * p
        legs = "walk" if (ms // 140) % 2 == 0 else "stand"
        y_off = -abs(math.sin(ms / 140 * math.pi)) * 14
    elif actor.enter == "pop":
        scale = ease_out_back(ms / 350)
    pose_key = _actor_pose_at(actor, t)
    expression = None
    if actor.speaking and legs is None:
        expression = "surprised" if (ms // 110) % 3 == 1 else None
    # Balanço de "respiração"
    y_off += math.sin(ms / 1000 * 2 * math.pi * 0.7 + idx * 1.7) * 4
    sprite = _actor_sprite(actor.role, actor.seed, pose_key, expression, legs, actor.flip, height)
    fx, fy = feet_offset(sprite)
    _paste_scaled(frame, sprite, (x, floor_y + y_off), (fx, fy), scale)
    head_y = floor_y - height * 0.72
    return x, head_y


def _draw_prop(frame: Image.Image, prop: PropItem, t: float, ms: int, scene_ms: int) -> None:
    start_ms = prop.at * scene_ms
    local = ms - start_ms
    if local < 0:
        return
    spr = _prop_sprite(prop.name, prop.size)
    cx, cy = prop.x * W, prop.y * H
    scale, angle = 1.0, 0.0
    if prop.enter == "pop":
        scale = ease_out_back(local / 350)
    elif prop.enter == "drop":
        p = ease_out_back(local / 500)
        cy = -200 + (cy + 200) * p
    elif prop.enter == "slide":
        p = ease_out(local / 450)
        cx = W + 200 + (cx - W - 200) * p
    if prop.effect == "shake" and local > 350:
        cx += math.sin(local / 30) * 7
        angle = math.sin(local / 45) * 4
    elif prop.effect == "pulse":
        scale *= 1 + 0.06 * math.sin(local / 1000 * 2 * math.pi * 1.5)
    elif prop.effect == "float":
        cy += math.sin(local / 1000 * 2 * math.pi * 0.6) * 14
    elif prop.effect == "spin":
        angle = (local / 1000) * 90
    _paste_scaled(frame, spr, (cx, cy), (spr.width / 2, spr.height / 2), scale, angle)


def _draw_label(frame: Image.Image, label: LabelItem, ms: int, scene_ms: int) -> None:
    local = ms - label.at * scene_ms
    if local < 0:
        return
    spr = _label_sprite(label.text, label.size, label.tilt)
    _paste_scaled(frame, spr, (label.x * W, label.y * H), (spr.width / 2, spr.height / 2), ease_out_back(local / 300))


def _follow_card(frame: Image.Image, ms: int, scene_ms: int) -> None:
    local = ms - 0.15 * scene_ms
    if local < 0:
        return
    s = ease_out_back(local / 400)
    card = _card_sprite()
    _paste_scaled(frame, card, (W / 2, 520), (card.width / 2, card.height / 2), s)


@lru_cache(maxsize=1)
def _card_sprite() -> Image.Image:
    k = 2
    img = Image.new("RGBA", (760 * k, 300 * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8 * k, 8 * k, 752 * k, 292 * k), radius=36 * k, fill=WHITE, outline=OUTLINE, width=7 * k)
    d.text((380 * k, 105 * k), HANDLE, font=font(70 * k), fill=OUTLINE, anchor="mm")
    d.rounded_rectangle((230 * k, 170 * k, 530 * k, 255 * k), radius=22 * k, fill=RED, outline=OUTLINE, width=6 * k)
    d.text((380 * k, 213 * k), "SEGUIR", font=font(46 * k), fill=WHITE, anchor="mm")
    return img.resize((760, 300), Image.LANCZOS)


def _apply_camera(frame: Image.Image, camera: str, t: float, focus: list[tuple[float, float]]) -> Image.Image:
    zoom, cx, cy = 1.0, W / 2, H / 2
    if camera == "push_in":
        zoom = 1.0 + 0.12 * ease_out(t)
        cy = H * 0.55
    elif camera.startswith("close:"):
        idx = int(camera.split(":")[1])
        if idx < len(focus):
            fx, fy = focus[idx]
            p = ease_out(min(1.0, t * 3))
            zoom = 1.0 + 0.35 * p
            cx = W / 2 + (fx - W / 2) * p
            cy = H / 2 + (fy + 140 - H / 2) * p
    elif camera == "pan":
        zoom = 1.12
        cx = W / 2 + (t - 0.5) * 120
        cy = H * 0.52
    if zoom <= 1.001:
        return frame
    cw, ch = W / zoom, H / zoom
    x0 = min(max(cx - cw / 2, 0), W - cw)
    y0 = min(max(cy - ch / 2, 0), H - ch)
    return frame.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W, H), Image.BILINEAR)


def _draw_caption(frame: Image.Image, words: list[tuple[str, int, int]], ms: int) -> None:
    """Legenda palavra a palavra: grupo de até 3 palavras, a palavra falada em amarelo."""
    if not words:
        return
    current = next((i for i, (_, a, b) in enumerate(words) if a <= ms < b), None)
    if current is None:
        current = len(words) - 1 if ms >= words[-1][2] else 0
    start = (current // 3) * 3
    group = words[start:start + 3]
    d = ImageDraw.Draw(frame)
    size = 96
    f = font(size)
    texts = [w.upper() for w, _, _ in group]
    widths = [d.textlength(tx, font=f) for tx in texts]
    space = d.textlength(" ", font=f)
    total = sum(widths) + space * (len(texts) - 1)
    if total > W - 80:  # quebra se não couber
        size = int(size * (W - 80) / total)
        f = font(size)
        widths = [d.textlength(tx, font=f) for tx in texts]
        space = d.textlength(" ", font=f)
        total = sum(widths) + space * (len(texts) - 1)
    x = (W - total) / 2
    for i, (tx, wd) in enumerate(zip(texts, widths)):
        fill = YELLOW if start + i == current else WHITE
        text_with_stroke(d, (x, CAPTION_Y), tx, size, fill=fill, anchor="lm")
        x += wd + space


def render_scene_frame(scene: Scene, ms: int) -> Image.Image:
    bg, floor_y = _background(scene.scenario, scene.variant)
    frame = bg.copy()
    t = ms / max(1, scene.duration_ms)
    for prop in scene.props:
        if prop.y > 0.55:  # objetos "no chão" ficam atrás dos atores
            _draw_prop(frame, prop, t, ms, scene.duration_ms)
    focus = [_draw_actor(frame, a, i, t, ms, floor_y) for i, a in enumerate(scene.actors)]
    for prop in scene.props:
        if prop.y <= 0.55:
            _draw_prop(frame, prop, t, ms, scene.duration_ms)
    frame = _apply_camera(frame, scene.camera, t, focus)
    # Etiquetas e cartão ficam fora da câmera: sempre inteiros e legíveis
    for label in scene.labels:
        _draw_label(frame, label, ms, scene.duration_ms)
    if scene.follow_card:
        _follow_card(frame, ms, scene.duration_ms)
    d = ImageDraw.Draw(frame)
    text_with_stroke(d, (W / 2, 110), HANDLE, 40, weight="ExtraBold", stroke_width=4)
    _draw_caption(frame, scene.words, ms)
    return frame


def _transition(prev: Image.Image, cur: Image.Image, kind: str, p: float) -> Image.Image:
    if kind == "slide":
        e = ease_out(p)
        out = Image.new("RGBA", (W, H))
        out.paste(prev, (int(-W * e), 0))
        out.paste(cur, (int(W - W * e), 0))
        return out
    if kind == "flash":
        white = Image.new("RGBA", (W, H), (255, 255, 255, 255))
        return Image.blend(white, cur, min(1.0, p * 1.2))
    if kind == "zoom":
        z = 1 + 0.35 * p
        cw, ch = W / z, H / z
        big = prev.crop((int((W - cw) / 2), int((H - ch) / 2), int((W + cw) / 2), int((H + ch) / 2))).resize((W, H), Image.BILINEAR)
        return Image.blend(big, cur, p)
    return cur


TRANSITION_MS = 260


def render_video(scenes: list[Scene], audio_path: Path, output_path: Path, *, crf: int = 20) -> Path:
    """Renderiza todas as cenas e muxa com a narração (MP4 H.264/AAC 1080x1920)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", audio_path.as_posix(),
        "-map", "0:v", "-map", "1:a",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart",
        output_path.as_posix(),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    prev_last: Image.Image | None = None
    try:
        for scene in scenes:
            frames = max(1, round(scene.duration_ms / 1000 * FPS))
            last = None
            for f in range(frames):
                ms = int(f * 1000 / FPS)
                frame = render_scene_frame(scene, ms)
                if prev_last is not None and scene.transition != "cut" and ms < TRANSITION_MS:
                    frame = _transition(prev_last, frame, scene.transition, ms / TRANSITION_MS)
                proc.stdin.write(frame.convert("RGB").tobytes())
                last = frame
            prev_last = last
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode("utf-8", "replace")
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg falhou: {err[-2000:]}")
    return output_path
