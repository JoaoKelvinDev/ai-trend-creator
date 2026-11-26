"""Etapa 10B: três vídeos de teste com formatos de história diferentes.

Uso: python scripts/explainer_demo.py [golpe|investigacao|leigo|todos]
Saída: data/previews/tecsimples/demo_<nome>.mp4

As histórias aqui são escritas à mão para testar o motor; na 10C o "diretor" (LLM) gera
essas cenas a partir das tendências do dia.
"""

from __future__ import annotations

import asyncio
import sys
import time
import wave
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.providers.factory import get_provider_factory  # noqa: E402
from backend.app.providers.speech.base import SpeechSpec  # noqa: E402
from backend.app.render.explainer.engine import (  # noqa: E402
    Actor, LabelItem, PropItem, Scene, estimate_word_times, render_video,
)

OUT = Path("data/previews/tecsimples")
GAP_MS = 180
TAIL_MS = 1200


sys.path.insert(0, str(Path(__file__).resolve().parent))
from explainer_stories import STORIES  # noqa: E402



def _wav_ms(path: Path) -> int:
    with wave.open(str(path), "rb") as w:
        return int(w.getnframes() / w.getframerate() * 1000)


def _concat(parts: list[tuple[Path, int]], out: Path) -> None:
    """Junta os WAVs das cenas, completando cada uma com silêncio até a duração da cena."""
    with wave.open(str(parts[0][0]), "rb") as first:
        params = first.getparams()
    with wave.open(str(out), "wb") as dst:
        dst.setparams(params)
        for path, total_ms in parts:
            with wave.open(str(path), "rb") as src:
                data = src.readframes(src.getnframes())
            frames_total = int(params.framerate * total_ms / 1000)
            pad = max(0, frames_total - len(data) // (params.sampwidth * params.nchannels))
            dst.writeframes(data + b"\x00" * pad * params.sampwidth * params.nchannels)


async def build(name: str) -> Path:
    started = time.perf_counter()
    scenes = STORIES[name]()
    speech = get_provider_factory().get_speech_provider()
    parts = []
    for i, scene in enumerate(scenes):
        result = await speech.synthesize(SpeechSpec(text=scene.narration, voice="default"))
        voice_ms = _wav_ms(result.audio_path)
        scene.duration_ms = voice_ms + (TAIL_MS if i == len(scenes) - 1 else GAP_MS)
        scene.words = estimate_word_times(scene.narration, voice_ms)
        parts.append((result.audio_path, scene.duration_ms))
    OUT.mkdir(parents=True, exist_ok=True)
    audio = OUT / f"demo_{name}.wav"
    _concat(parts, audio)
    video = render_video(scenes, audio, OUT / f"demo_{name}.mp4")
    total = sum(s.duration_ms for s in scenes) / 1000
    print(f"{name}: {video} ({total:.1f}s de vídeo, {len(scenes)} cenas) em {time.perf_counter() - started:.0f}s")
    return video


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "todos"
    names = list(STORIES) if which == "todos" else [which]
    for n in names:
        asyncio.run(build(n))
