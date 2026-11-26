"""Regressões encontradas na primeira rodada real da rotina diária (Etapa 8)."""

from uuid import uuid4

import pytest

from backend.app.agents.scriptwriter import (
    MIN_NARRATION_WORDS,
    Scriptwriter,
    ScriptwriterLLMOutput,
)
from backend.app.render.subtitles import SubtitleConfig, SubtitleGenerator
from backend.app.schemas.candidates import ContentPlanV1, NicheCategory


def _plan() -> ContentPlanV1:
    return ContentPlanV1(
        trace_id=uuid4(),
        candidate_id=uuid4(),
        niche=NicheCategory.TECNOLOGIA,
        target_audience="Desenvolvedores interessados em IA",
        angle="Como a IA está transformando o desenvolvimento",
        hook="Você sabia que 80% do código pode ser gerado por IA?",
        key_claims=["IA gera código", "Produtividade aumenta 2x"],
        duration_target_seconds=30,
    )


def _llm_output(words: int) -> ScriptwriterLLMOutput:
    return ScriptwriterLLMOutput(
        narration_segments=[{
            "segment_id": "s1",
            "text": " ".join(["palavra"] * words),
            "start_estimate_ms": 0,
            "duration_estimate_ms": 30000,
            "scene_id": "scene_1",
        }],
        title="Título de teste",
        caption="Legenda de teste suficientemente longa",
        hashtags=["#ia"],
        duration_estimate_seconds=30.0,
    )


class FakeLLM:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.contexts = []

    async def generate_structured(self, *, schema, prompt, context, temperature):
        self.contexts.append(context)
        return self.outputs.pop(0)


@pytest.mark.asyncio
async def test_short_script_is_retried_and_duration_comes_from_text():
    llm = FakeLLM([_llm_output(20), _llm_output(60)])
    script = await Scriptwriter(llm_provider=llm).write_script(_plan())

    assert len(llm.contexts) == 2
    assert "previous_attempt_too_short" in llm.contexts[1]
    assert script.duration_estimate_seconds == pytest.approx(60 / 2.5)


@pytest.mark.asyncio
async def test_script_still_short_after_retry_uses_fallback():
    llm = FakeLLM([_llm_output(10), _llm_output(MIN_NARRATION_WORDS - 1)])
    script = await Scriptwriter(llm_provider=llm).write_script(_plan())

    assert len(llm.contexts) == 2
    assert "Compartilhe" in " ".join(seg.text for seg in script.narration_segments)


def test_subtitle_times_accept_float_milliseconds():
    generator = SubtitleGenerator(SubtitleConfig(format="srt"))
    assert generator._ms_to_srt_time(30000.0) == "00:00:30,000"
    assert generator._ms_to_ass_time(12345.6) == "0:00:12.34"
