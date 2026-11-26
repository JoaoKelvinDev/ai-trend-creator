"""Etapa 10A/10B: biblioteca visual e motor de animação TecSimples."""

import subprocess
import wave
from pathlib import Path

import pytest

from backend.app.render.explainer.characters import POSES, ROLES, draw_character, feet_offset, make_look
from backend.app.render.explainer.engine import (
    Actor, LabelItem, PropItem, Scene, W, H, estimate_word_times, render_scene_frame, render_video,
)
from backend.app.render.explainer.props import PROPS
from backend.app.render.explainer.scenarios import SCENARIOS, render_scenario


def test_make_look_is_deterministic_and_varies_by_seed():
    assert make_look("usuario", 3) == make_look("usuario", 3)
    looks = {make_look("usuario", s) for s in range(8)}
    assert len(looks) > 4


@pytest.mark.parametrize("role", ROLES)
def test_every_role_renders_with_feet_inside_image(role):
    img = draw_character(role, "wave", height=300, seed=1)
    fx, fy = feet_offset(img)
    assert 0 < fx < img.width and 0 < fy < img.height
    assert img.getbbox() is not None


def test_all_poses_and_props_render():
    for pose in POSES:
        assert draw_character("dev", pose, height=200).getbbox()
    for name, fn in PROPS.items():
        assert fn(120).getbbox(), name


def test_all_scenarios_render_full_frame():
    for name in SCENARIOS:
        img, floor = render_scenario(name, 1)
        assert img.size == (W, H) and 1000 < floor < H


def test_estimate_word_times_covers_duration_in_order():
    words = estimate_word_times("Seu telefone toca agora.", 2000)
    assert [w for w, _, _ in words] == ["Seu", "telefone", "toca", "agora."]
    assert words[0][1] == 0 and abs(words[-1][2] - 2000) <= 1
    assert all(a < b for _, a, b in words)


def _scene(**kw):
    scene = Scene("estudio", "Teste rápido do motor.", actors=[Actor("dev", 1, 0.3, "wave", enter="walk_left"),
                                                             Actor("robo", 2, 0.7, "idle", flip=True, speaking=True)],
                  props=[PropItem("cadeado", 0.5, 0.3, 160, 0.0, "pop", "shake")],
                  labels=[LabelItem("SENHA", 0.3, 0.2, 0.0)], **kw)
    scene.duration_ms = 1000
    scene.words = estimate_word_times(scene.narration, 900)
    return scene


@pytest.mark.parametrize("camera", ["wide", "push_in", "close:1", "pan"])
def test_scene_frame_has_video_size_for_every_camera(camera):
    frame = render_scene_frame(_scene(camera=camera, follow_card=True), 600)
    assert frame.size == (W, H)


def test_render_video_produces_playable_mp4(tmp_path):
    audio = tmp_path / "voz.wav"
    with wave.open(str(audio), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(b"\x00\x00" * 22050 * 2)
    scenes = [_scene(), _scene(transition="slide")]
    out = render_video(scenes, audio, tmp_path / "teste.mp4")
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
         "-of", "csv=p=0", out.as_posix()], capture_output=True, text=True, check=True,
    )
    assert probe.stdout.strip() == "1080,1920"
