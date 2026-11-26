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


def golpe() -> list[Scene]:
    """Formato: golpe passo a passo."""
    return [
        Scene("sala", "Seu telefone toca. É o banco dizendo que sua conta foi invadida.", variant=3,
              actors=[Actor("idoso", 4, 0.3, "idle", actions=[(0.45, "surprised")]),
                      Actor("golpista", 9, 0.75, "sneaky", enter="walk_right", flip=True)],
              props=[PropItem("celular", 0.5, 0.36, 200, 0.05, "pop", "shake")],
              labels=[LabelItem("URGENTE", 0.7, 0.2, 0.5)]),
        Scene("sala", "Do outro lado, uma voz calma pede para você confirmar seus dados.", variant=3,
              actors=[Actor("idoso", 4, 0.3, "think"), Actor("golpista", 9, 0.75, "explain", flip=True, speaking=True)],
              labels=[LabelItem("SEUS DADOS", 0.5, 0.22, 0.4)], camera="close:1", transition="cut"),
        Scene("sala", "Depois pede o código que chegou por mensagem. Parece seguro, né?", variant=3,
              actors=[Actor("idoso", 4, 0.3, "typing", actions=[(0.6, "shrug")]),
                      Actor("golpista", 9, 0.75, "sneaky", flip=True)],
              props=[PropItem("celular", 0.5, 0.38, 200, 0.05, "pop", "pulse")],
              labels=[LabelItem("CÓDIGO: 4821", 0.62, 0.24, 0.3, 54)], camera="push_in"),
        Scene("data_center", "Com esse código, o golpista entra na sua conta e faz um Pix em segundos.", variant=2,
              actors=[Actor("golpista", 9, 0.35, "typing", enter="pop", actions=[(0.6, "cheer")])],
              props=[PropItem("dinheiro", 0.72, 0.26, 200, 0.3, "drop", "float"),
                     PropItem("grafico_queda", 0.72, 0.45, 220, 0.6, "pop", "shake")],
              transition="slide"),
        Scene("banco", "Lembre: o banco nunca pede código, senha ou transferência por telefone.", variant=1,
              actors=[Actor("atendente", 2, 0.3, "explain", speaking=True), Actor("idoso", 4, 0.72, "worried", flip=True,
                                                                                actions=[(0.6, "idle")])],
              props=[PropItem("escudo", 0.5, 0.42, 200, 0.5, "pop", "pulse")],
              labels=[LabelItem("NUNCA", 0.25, 0.26, 0.2, 70)], transition="flash"),
        Scene("estudio", "Desligou? Ligue você para o número do cartão. Segue o TecSimples pra não cair em golpe.",
              variant=0, actors=[Actor("idoso", 4, 0.3, "cheer", enter="pop"), Actor("atendente", 2, 0.72, "wave", flip=True)],
              follow_card=True, transition="zoom"),
    ]


def investigacao() -> list[Scene]:
    """Formato: investigação."""
    return [
        Scene("delegacia", "Uma conta de rede social foi roubada. O detetive começa pela pista.", variant=2,
              actors=[Actor("detetive", 5, 0.3, "think"), Actor("policial", 3, 0.74, "point", flip=True)],
              labels=[LabelItem("CASO 42", 0.25, 0.2, 0.15)], props=[PropItem("alerta", 0.75, 0.3, 160, 0.3, "pop", "pulse")]),
        Scene("cafe", "A vítima entrou na conta usando o wi-fi grátis de um café.", variant=4,
              actors=[Actor("usuario", 11, 0.33, "typing"), Actor("hacker", 6, 0.78, "sneaky", enter="walk_right", flip=True)],
              props=[PropItem("notebook", 0.33, 0.47, 200, 0.05, "pop")],
              labels=[LabelItem("WI-FI GRÁTIS", 0.58, 0.36, 0.35)], transition="slide"),
        Scene("cafe", "Só que, na mesma mesa, alguém criou um wi-fi falso com o mesmo nome.", variant=4,
              actors=[Actor("usuario", 11, 0.33, "typing"), Actor("hacker", 6, 0.78, "sneaky", flip=True, speaking=True)],
              labels=[LabelItem("REDE FALSA", 0.55, 0.28, 0.4, 66)], camera="close:1"),
        Scene("data_center", "Tudo que a vítima digitou passou primeiro pelo computador dele.", variant=5,
              actors=[Actor("hacker", 6, 0.35, "typing", actions=[(0.55, "cheer")])],
              props=[PropItem("chave", 0.72, 0.25, 180, 0.2, "slide", "float"),
                     PropItem("email_alerta", 0.72, 0.42, 190, 0.5, "pop", "shake")],
              transition="flash"),
        Scene("delegacia", "Caso resolvido: o culpado foi a rede pública sem proteção.", variant=2,
              actors=[Actor("detetive", 5, 0.3, "point_up", speaking=True), Actor("policial", 3, 0.74, "cheer", flip=True)],
              props=[PropItem("cadeado_aberto", 0.72, 0.28, 190, 0.3, "pop", "shake")],
              labels=[LabelItem("CULPADO", 0.28, 0.24, 0.45, 70)], camera="push_in", transition="slide"),
        Scene("estudio", "Em rede aberta, use dados móveis ou VPN. Segue o TecSimples.", variant=1,
              actors=[Actor("dev", 8, 0.3, "wave", enter="pop"), Actor("detetive", 5, 0.72, "point", flip=True)],
              props=[PropItem("escudo", 0.5, 0.42, 160, 0.4, "pop", "pulse")], follow_card=True, transition="zoom"),
    ]


def leigo() -> list[Scene]:
    """Formato: explicando pro leigo."""
    return [
        Scene("escritorio", "O chefe pergunta: afinal, o que é essa tal de inteligência artificial?", variant=2,
              actors=[Actor("chefe", 7, 0.3, "shrug", speaking=True), Actor("dev", 12, 0.74, "idle", flip=True)],
              labels=[LabelItem("IA ???", 0.3, 0.24, 0.5, 70)]),
        Scene("escritorio", "O dev explica: é um programa que aprendeu com milhões de exemplos.", variant=2,
              actors=[Actor("chefe", 7, 0.3, "think"), Actor("dev", 12, 0.74, "explain", flip=True, speaking=True)],
              props=[PropItem("chip_ia", 0.5, 0.3, 220, 0.25, "pop", "pulse")], camera="push_in"),
        Scene("escola", "Do mesmo jeito que você aprendeu a ler vendo muitas palavras.", variant=3,
              actors=[Actor("estudante", 13, 0.3, "think", actions=[(0.6, "cheer")]), Actor("dev", 12, 0.74, "point_up", flip=True)],
              transition="slide"),
        Scene("escritorio", "Mas ela não pensa como gente. Ela chuta a resposta mais provável.", variant=2,
              actors=[Actor("robo", 1, 0.74, "explain", enter="walk_right", flip=True, speaking=True),
                      Actor("chefe", 7, 0.3, "surprised")],
              props=[PropItem("grafico_alta", 0.5, 0.28, 200, 0.4, "pop")],
              labels=[LabelItem("PROBABILIDADE", 0.5, 0.17, 0.55, 54)], transition="flash"),
        Scene("escritorio", "Então posso demitir todo mundo? Calma, chefe. Ela ainda erra bastante.", variant=2,
              actors=[Actor("chefe", 7, 0.3, "cheer", actions=[(0.5, "sad")]), Actor("robo", 1, 0.74, "shrug", flip=True)],
              props=[PropItem("alerta", 0.5, 0.3, 200, 0.5, "pop", "shake")], camera="close:0"),
        Scene("estudio", "Entendeu? Segue o TecSimples.", variant=2,
              actors=[Actor("robo", 1, 0.3, "wave", enter="pop"), Actor("dev", 12, 0.72, "cheer", flip=True),
                      ], follow_card=True, transition="zoom"),
    ]


STORIES = {"golpe": golpe, "investigacao": investigacao, "leigo": leigo}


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
