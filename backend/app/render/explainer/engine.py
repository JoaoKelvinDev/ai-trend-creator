"""Motor de animação TecSimples (Etapa 10B).

Um vídeo é uma lista de `Scene`. Cada cena tem cenário, atores (papel + semente + pose ao longo
do tempo + entrada + deslocamentos + reações), objetos, etiquetas, câmera, impactos e transição.
Quadros compostos com Pillow e enviados crus ao FFmpeg (stdin), junto com a narração.

Animação dos personagens
- piscar (fase própria por ator), balanço do corpo, troca de pose suave (interpolação);
- quem está falando gesticula (alterna gestos) e mexe a boca;
- comemorar = pulinhos; andar pela cena (`moves`) com passos e virada de lado;
- reações sobre a cabeça automáticas pela expressão/pose (!, ?, suor, raiva, estrelas...) ou
  explícitas (`emotes`).
Câmera: wide | push_in | close:<ator> | pan, com tremida nos instantes de `impacts`.
Transições: cut | slide | flash | zoom.
"""

from __future__ import annotations

import math
import subprocess
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

from backend.app.render.explainer.characters import (
    POSES, TALK_GESTURES, Look, Pose, draw_character, feet_offset, head_top_offset, interpolate_pose, make_look,
)
from backend.app.render.explainer.effects import EXPRESSION_EMOTE, POSE_EMOTE, emote
from backend.app.render.explainer.props import PROPS, label_tag
from backend.app.render.explainer.scenarios import render_scenario
from backend.app.render.explainer.style import OUTLINE, RED, WHITE, YELLOW, font, text_with_stroke

W, H, FPS = 1080, 1920, 30
ACTOR_HEIGHT = 720
CAPTION_Y = 1560
HANDLE = "@tecsimples"
POSE_TWEEN_MS = 220
GESTURE_MS = 750
WALK_MS = 650
EMOTE_MS = 1300
TALKABLE = {"idle", "explain", "point", "hands_hips"}


# ── Especificação ────────────────────────────────────────────────────────────

@dataclass
class Actor:
    role: str
    seed: int = 0
    x: float = 0.3
    pose: str = "idle"
    actions: list[tuple[float, str]] = field(default_factory=list)   # (instante 0..1, pose)
    enter: str = "none"                  # none | walk_left | walk_right | pop
    flip: bool = False
    speaking: bool = False
    scale: float = 1.0
    moves: list[tuple[float, float]] = field(default_factory=list)   # (instante 0..1, novo x)
    emotes: list[tuple[float, str]] = field(default_factory=list)    # (instante 0..1, reação)
    auto_emotes: bool = True


@dataclass
class PropItem:
    name: str
    x: float = 0.5
    y: float = 0.35
    size: int = 220
    at: float = 0.1
    enter: str = "pop"                   # pop | drop | slide
    effect: str = "none"                 # none | shake | pulse | float | spin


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
    impacts: list[float] = field(default_factory=list)             # instantes (0..1) de tremida
    follow_card: bool = False
    duration_ms: int = 0
    words: list[tuple[str, int, int]] = field(default_factory=list)


# ── Utilidades ───────────────────────────────────────────────────────────────

def ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def ease_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 3 * t * t - 2 * t * t * t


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


@lru_cache(maxsize=220)
def _sprite(look: Look, pose: Pose, flip: bool, height: int, blink: bool) -> Image.Image:
    return draw_character(look, pose, height=height, flip=flip, blink=blink)


@lru_cache(maxsize=64)
def _look(role: str, seed: int) -> Look:
    return make_look(role, seed)


@lru_cache(maxsize=128)
def _prop_sprite(name: str, size: int) -> Image.Image:
    return PROPS[name](size)


@lru_cache(maxsize=128)
def _label_sprite(text: str, size: int, tilt: float) -> Image.Image:
    return label_tag(text, size=size, tilt=tilt)


@lru_cache(maxsize=32)
def _background(name: str, variant: int) -> tuple[Image.Image, int]:
    return render_scenario(name, variant)


def _paste(frame: Image.Image, sprite: Image.Image, anchor, anchor_in_sprite, scale: float = 1.0, angle: float = 0.0):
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
    x, y = int(anchor[0] - ax), int(anchor[1] - ay)
    sx, sy = max(0, -x), max(0, -y)
    if sx >= spr.width or sy >= spr.height or x >= frame.width or y >= frame.height:
        return
    part = spr.crop((sx, sy, min(spr.width, sx + frame.width - max(0, x)), min(spr.height, sy + frame.height - max(0, y))))
    frame.alpha_composite(part, (max(0, x), max(0, y)))


# ── Atores ───────────────────────────────────────────────────────────────────

def _timeline_pose(actor: Actor, ms: int, scene_ms: int) -> tuple[str, str | None, int]:
    """(pose atual, pose anterior, ms desde a troca)."""
    events = sorted((int(t * scene_ms), p) for t, p in actor.actions)
    cur, prev, since = actor.pose, None, ms
    for at, p in events:
        if ms >= at:
            prev, cur, since = cur, p, ms - at
    return cur, prev, since


def _position(actor: Actor, ms: int, scene_ms: int) -> tuple[float, bool, int | None]:
    """(x atual em px, andando?, direção -1/1 ou None)."""
    x = actor.x * W
    if actor.enter in ("walk_left", "walk_right") and ms < WALK_MS + 200:
        start = -260 if actor.enter == "walk_left" else W + 260
        p = ease_out(ms / (WALK_MS + 200))
        return start + (x - start) * p, ms < WALK_MS + 100, (1 if actor.enter == "walk_left" else -1)
    for t, nx in sorted(actor.moves):
        at = t * scene_ms
        target = nx * W
        if ms >= at + WALK_MS:
            x = target
        elif ms >= at:
            p = ease_in_out((ms - at) / WALK_MS)
            return x + (target - x) * p, True, (1 if target > x else -1)
    return x, False, None


def _actor_state(actor: Actor, idx: int, ms: int, scene_ms: int):
    """Pose final do quadro + flags de animação."""
    pose_key, prev_key, since = _timeline_pose(actor, ms, scene_ms)
    pose = POSES[pose_key]
    if actor.speaking and pose_key in TALKABLE:
        # Fala: alterna gestos com transição suave
        local_ms = ms + idx * 300
        slot = local_ms // GESTURE_MS
        g_cur = POSES[TALK_GESTURES[slot % len(TALK_GESTURES)]]
        g_prev = POSES[TALK_GESTURES[(slot - 1) % len(TALK_GESTURES)]]
        local = local_ms % GESTURE_MS
        pose = interpolate_pose(g_prev, g_cur, local / POSE_TWEEN_MS) if local < POSE_TWEEN_MS else g_cur
    elif prev_key is not None and since < POSE_TWEEN_MS:
        pose = interpolate_pose(POSES[prev_key], pose, since / POSE_TWEEN_MS)
    if actor.speaking and (ms // 120) % 2 == 1 and pose.expression not in ("laugh", "surprised"):
        pose = replace(pose, expression="talk")
    sway = round(math.sin(ms / 1000 * 2 * math.pi * 0.45 + idx * 2.1) * 2)
    pose = replace(pose, lean=pose.lean + sway)
    blink = (ms + idx * 1370) % 3300 < 120
    return pose_key, pose, since, blink


def _draw_actor(frame: Image.Image, actor: Actor, idx: int, ms: int, scene_ms: int, floor_y: int):
    height = int(ACTOR_HEIGHT * actor.scale)
    look = _look(actor.role, actor.seed)
    x, walking, direction = _position(actor, ms, scene_ms)
    pose_key, pose, since, blink = _actor_state(actor, idx, ms, scene_ms)
    flip = actor.flip
    y_off, scale = 0.0, 1.0
    if walking:
        pose = replace(pose, legs="walk" if (ms // 160) % 2 == 0 else "walk2", lean=0)
        y_off = -abs(math.sin(ms / 160 * math.pi)) * 12
        if direction is not None:
            flip = direction < 0
    if actor.enter == "pop":
        scale = ease_out_back(ms / 380)
    if pose.legs == "jump" and not walking:
        y_off -= abs(math.sin(ms / 1000 * math.pi * 2.6)) * 38
    if since < 160 and not walking and pose_key != actor.pose:
        scale *= 1 + 0.035 * math.sin(since / 160 * math.pi)
    y_off += math.sin(ms / 1000 * 2 * math.pi * 0.7 + idx * 1.7) * 3
    sprite = _sprite(look, pose, flip, height, blink)
    fx, fy = feet_offset(sprite)
    _paste(frame, sprite, (x, floor_y + y_off), (fx, fy), scale)
    hx, hy = head_top_offset(sprite, look)
    head = (x + (hx - fx) * scale, floor_y + y_off + (hy - fy) * scale)
    return head, pose_key, since


def _draw_emotes(frame: Image.Image, actor: Actor, head, pose_key: str, since: int, ms: int, scene_ms: int):
    shown = []
    if actor.auto_emotes and since < EMOTE_MS:
        name = POSE_EMOTE.get(pose_key) or EXPRESSION_EMOTE.get(POSES[pose_key].expression)
        if name:
            shown.append((name, since))
    for t, name in actor.emotes:
        local = ms - t * scene_ms
        if 0 <= local < EMOTE_MS:
            shown.append((name, local))
    for i, (name, local) in enumerate(shown[:2]):
        spr = emote(name, 120)
        s = ease_out_back(local / 300)
        rise = -local / EMOTE_MS * 40
        side = 80 if i == 0 else -80
        _paste(frame, spr, (head[0] + side, head[1] + rise), (spr.width / 2, spr.height), s, math.sin(local / 120) * 6)


# ── Objetos, etiquetas, cartão ───────────────────────────────────────────────

def _draw_prop(frame: Image.Image, prop: PropItem, ms: int, scene_ms: int) -> None:
    local = ms - prop.at * scene_ms
    if local < 0:
        return
    spr = _prop_sprite(prop.name, prop.size)
    cx, cy = prop.x * W, prop.y * H
    scale, angle = 1.0, 0.0
    if prop.enter == "pop":
        scale = ease_out_back(local / 350)
    elif prop.enter == "drop":
        cy = -200 + (cy + 200) * ease_out_back(local / 500)
    elif prop.enter == "slide":
        cx = W + 200 + (cx - W - 200) * ease_out(local / 450)
    if prop.effect == "shake" and local > 350:
        cx += math.sin(local / 30) * 7
        angle = math.sin(local / 45) * 4
    elif prop.effect == "pulse":
        scale *= 1 + 0.06 * math.sin(local / 1000 * 2 * math.pi * 1.5)
    elif prop.effect == "float":
        cy += math.sin(local / 1000 * 2 * math.pi * 0.6) * 14
    elif prop.effect == "spin":
        angle = (local / 1000) * 90
    _paste(frame, spr, (cx, cy), (spr.width / 2, spr.height / 2), scale, angle)


def _draw_label(frame: Image.Image, label: LabelItem, ms: int, scene_ms: int) -> None:
    local = ms - label.at * scene_ms
    if local < 0:
        return
    spr = _label_sprite(label.text, label.size, label.tilt)
    wobble = math.sin(local / 1000 * 2 * math.pi * 0.8) * 1.5
    _paste(frame, spr, (label.x * W, label.y * H), (spr.width / 2, spr.height / 2), ease_out_back(local / 300), wobble)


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


def _follow_card(frame: Image.Image, ms: int, scene_ms: int) -> None:
    local = ms - 0.15 * scene_ms
    if local < 0:
        return
    card = _card_sprite()
    pulse = 1 + 0.03 * math.sin(local / 1000 * 2 * math.pi * 1.2) if local > 400 else 1
    _paste(frame, card, (W / 2, 520), (card.width / 2, card.height / 2), ease_out_back(local / 400) * pulse)


# ── Câmera e legenda ─────────────────────────────────────────────────────────

def _apply_camera(frame: Image.Image, scene: Scene, ms: int, heads: list) -> Image.Image:
    t = ms / max(1, scene.duration_ms)
    camera = scene.camera
    zoom, cx, cy = 1.0, W / 2, H / 2
    if camera == "push_in":
        zoom = 1.0 + 0.12 * ease_out(t)
        cy = H * 0.55
    elif camera.startswith("close:"):
        idx = int(camera.split(":")[1])
        if idx < len(heads):
            hx, hy = heads[idx]
            p = ease_out(min(1.0, t * 3))
            zoom = 1.0 + 0.35 * p
            cx = W / 2 + (hx - W / 2) * p
            cy = H / 2 + (hy + 300 - H / 2) * p
    elif camera == "pan":
        zoom = 1.12
        cx = W / 2 + (t - 0.5) * 120
        cy = H * 0.52
    shake_x = shake_y = 0.0
    for it in scene.impacts:
        local = ms - it * scene.duration_ms
        if 0 <= local < 320:
            amp = 16 * (1 - local / 320)
            shake_x += math.sin(local / 18) * amp
            shake_y += math.cos(local / 23) * amp
            zoom = max(zoom, 1.04)
    if zoom <= 1.001:
        return frame
    cw, ch = W / zoom, H / zoom
    x0 = min(max(cx - cw / 2 + shake_x, 0), W - cw)
    y0 = min(max(cy - ch / 2 + shake_y, 0), H - ch)
    return frame.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W, H), Image.BILINEAR)


def _draw_caption(frame: Image.Image, words: list[tuple[str, int, int]], ms: int) -> None:
    """Legenda palavra a palavra: grupo de até 3 palavras; a palavra falada em amarelo, com "pop"."""
    if not words:
        return
    current = next((i for i, (_, a, b) in enumerate(words) if a <= ms < b), None)
    if current is None:
        current = len(words) - 1 if ms >= words[-1][2] else 0
    start = (current // 3) * 3
    group = words[start:start + 3]
    d = ImageDraw.Draw(frame)
    base = 96
    texts = [w.upper() for w, _, _ in group]
    pop = ease_out_back(min(1.0, max(0.0, (ms - words[current][1]) / 140)))
    sizes = [int(base * (1 + 0.12 * pop)) if start + i == current else base for i in range(len(texts))]
    widths = [d.textlength(tx, font=font(sz)) for tx, sz in zip(texts, sizes)]
    space = d.textlength(" ", font=font(base))
    total = sum(widths) + space * (len(texts) - 1)
    if total > W - 80:
        f = (W - 80) / total
        sizes = [max(20, int(s * f)) for s in sizes]
        widths = [w * f for w in widths]
        space *= f
        total = W - 80
    x = (W - total) / 2
    for i, (tx, wd, sz) in enumerate(zip(texts, widths, sizes)):
        fill = YELLOW if start + i == current else WHITE
        text_with_stroke(d, (x, CAPTION_Y), tx, sz, fill=fill, anchor="lm")
        x += wd + space


def render_scene_frame(scene: Scene, ms: int) -> Image.Image:
    bg, floor_y = _background(scene.scenario, scene.variant)
    frame = bg.copy()
    for prop in scene.props:
        if prop.y > 0.55:
            _draw_prop(frame, prop, ms, scene.duration_ms)
    states = [_draw_actor(frame, a, i, ms, scene.duration_ms, floor_y) for i, a in enumerate(scene.actors)]
    for prop in scene.props:
        if prop.y <= 0.55:
            _draw_prop(frame, prop, ms, scene.duration_ms)
    for actor, (head, pose_key, since) in zip(scene.actors, states):
        _draw_emotes(frame, actor, head, pose_key, since, ms, scene.duration_ms)
    frame = _apply_camera(frame, scene, ms, [s[0] for s in states])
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
        return Image.blend(Image.new("RGBA", (W, H), (255, 255, 255, 255)), cur, min(1.0, p * 1.2))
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
