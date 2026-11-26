"""Etapa 9A/9B: clipes de banco licenciado, planejamento de cenas e comando de render."""

from pathlib import Path

import pytest

from backend.app.agents.scene_planner import (
    MAX_SCENES,
    MAX_WORDS_PER_SCENE,
    SceneQueriesLLMOutput,
    decode_queries,
    encode_queries,
    keyword_query,
    plan_scenes,
    segment_narration,
    split_locale,
    suggest_queries,
)
from backend.app.providers.stock import (
    PexelsVideoProvider,
    PixabayVideoProvider,
    SearchCache,
    StockClip,
    StockClipSelector,
    StockRateLimited,
)
from backend.app.render.ffmpeg import RenderConfig, allocate_durations, build_render_command

NARRATION = (
    "Você acha que a habilidade de um jogador é determinada apenas pela complexidade do jogo? "
    "Jogos mais complexos exigem habilidades mais avançadas. A experiência do jogador é crucial "
    "para melhorar sua habilidade. A tecnologia pode ajudar a desenvolver habilidades de jogos."
)


# ── Planejamento de cenas ─────────────────────────────────────────────

def test_segment_narration_keeps_every_word_and_respects_limits():
    segments = segment_narration(NARRATION)
    assert " ".join(segments).split() == NARRATION.split()
    assert 1 < len(segments) <= MAX_SCENES
    assert all(len(s.split()) <= MAX_WORDS_PER_SCENE + 3 for s in segments)


def test_segment_narration_caps_scene_count():
    long_text = " ".join(f"Frase numero {i} com algumas palavras extras." for i in range(40))
    assert len(segment_narration(long_text)) <= MAX_SCENES


def test_keyword_query_drops_stopwords():
    assert keyword_query("A tecnologia pode ajudar a desenvolver habilidades") == "desenvolver habilidades tecnologia"


def test_query_encoding_roundtrip_and_locale():
    encoded = encode_queries(("en:gamer at night", "pt:habilidade jogador"))
    assert decode_queries(encoded) == ["en:gamer at night", "pt:habilidade jogador"]
    assert split_locale("en:gamer at night") == ("gamer at night", "en-US")
    assert split_locale("pt:jogo") == ("jogo", "pt-BR")


class FakeLLM:
    def __init__(self, output=None, error=None):
        self.output, self.error = output, error

    async def generate_structured(self, **kwargs):
        if self.error:
            raise self.error
        return self.output


@pytest.mark.asyncio
async def test_suggest_queries_cleans_and_rejects_invalid_items():
    llm = FakeLLM(SceneQueriesLLMOutput(queries=[
        {"index": 0, "query": "Gamer playing at night!"},
        {"index": 1, "query": "x " * 20},          # longa demais
        {"index": 7, "query": "out of range"},
        {"index": "a", "query": "bad index"},
    ]))
    result = await suggest_queries(llm, "título", ["um", "dois", "três"])
    assert result == ["gamer playing at night", None, None]


@pytest.mark.asyncio
async def test_plan_scenes_falls_back_to_keywords_when_llm_fails():
    scenes = await plan_scenes(NARRATION, "Habilidade nos jogos", FakeLLM(error=RuntimeError("down")))
    assert scenes
    assert all(q.startswith("pt:") for s in scenes for q in s.queries)
    assert [s.start_ms for s in scenes] == sorted(s.start_ms for s in scenes)


# ── Provedores ────────────────────────────────────────────────────────

def _cache(tmp_path):
    return SearchCache(tmp_path, ttl_hours=24)


def test_pexels_parse_picks_portrait_mp4_closest_to_1080(tmp_path):
    provider = PexelsVideoProvider(api_key="k", cache=_cache(tmp_path))
    payload = {"videos": [
        {"id": 1, "duration": 9, "url": "https://www.pexels.com/video/1/", "user": {"name": "Ana", "url": "u"},
         "video_files": [
             {"file_type": "video/mp4", "width": 1920, "height": 1080, "link": "https://videos.pexels.com/a.mp4"},
             {"file_type": "video/mp4", "width": 2160, "height": 3840, "link": "https://videos.pexels.com/b.mp4"},
             {"file_type": "video/mp4", "width": 1080, "height": 1920, "link": "https://videos.pexels.com/c.mp4"},
         ]},
        {"id": 2, "duration": 5, "video_files": [
            {"file_type": "video/mp4", "width": 640, "height": 360, "link": "https://videos.pexels.com/d.mp4"},
        ]},
    ]}
    clips = provider._parse(payload, "gamer")
    assert len(clips) == 1
    assert clips[0].download_url.endswith("c.mp4")
    assert clips[0].key == "pexels:1"
    assert clips[0].license_name == "Pexels License"


def test_pixabay_prefers_portrait_and_accepts_only_tall_landscape(tmp_path):
    provider = PixabayVideoProvider(api_key="k", cache=_cache(tmp_path))
    portrait = provider._best_rendition({
        "large": {"url": "https://cdn.pixabay.com/l.mp4", "width": 2160, "height": 3840},
        "medium": {"url": "https://cdn.pixabay.com/m.mp4", "width": 1080, "height": 1920},
    })
    assert portrait["url"].endswith("m.mp4")
    assert provider._best_rendition({"medium": {"url": "https://cdn.pixabay.com/x.mp4", "width": 1920, "height": 1080}}) is None


def test_download_rejects_hosts_outside_allowlist(tmp_path):
    provider = PexelsVideoProvider(api_key="k", cache=_cache(tmp_path))
    with pytest.raises(ValueError):
        provider._check_host("https://evil.example.com/video.mp4")
    with pytest.raises(ValueError):
        provider._check_host("http://videos.pexels.com/video.mp4")  # sem https
    provider._check_host("https://videos.pexels.com/video.mp4")


def test_search_cache_respects_ttl(tmp_path, monkeypatch):
    cache = SearchCache(tmp_path, ttl_hours=24)
    cache.put("pexels", {"query": "a"}, {"videos": []})
    assert cache.get("pexels", {"query": "a"}) == {"videos": []}
    import backend.app.providers.stock.base as base
    real_time = base.time.time
    monkeypatch.setattr(base.time, "time", lambda: real_time() + 25 * 3600)
    assert cache.get("pexels", {"query": "a"}) is None


# ── Seletor ───────────────────────────────────────────────────────────

def _clip(provider, cid, *, portrait=True, duration=8.0):
    w, h = (1080, 1920) if portrait else (1920, 1080)
    return StockClip(provider=provider, external_id=str(cid), download_url="https://x", width=w, height=h,
                     duration_s=duration, page_url="", author="", author_url="", license_name="L",
                     license_url="", query="q")


class FakeProvider:
    def __init__(self, name, results=None, error=None, remote=True):
        self.provider_name = name
        self.results, self.error, self.remote = results or [], error, remote
        self.calls = []

    async def search(self, query, *, locale):
        self.calls.append((query, locale))
        if self.error:
            raise self.error
        return self.results, self.remote


@pytest.mark.asyncio
async def test_selector_skips_excluded_and_prefers_portrait():
    provider = FakeProvider("pexels", [_clip("pexels", 1), _clip("pexels", 2, portrait=False), _clip("pexels", 3)])
    selector = StockClipSelector([provider], max_remote_calls=5, excluded_keys={"pexels:1"})
    clip = await selector.select(["en:gamer"], min_duration_s=3)
    assert clip.key == "pexels:3"
    assert provider.calls == [("gamer", "en-US")]


@pytest.mark.asyncio
async def test_selector_disables_rate_limited_provider_and_uses_next():
    limited = FakeProvider("pexels", error=StockRateLimited("429"))
    backup = FakeProvider("pixabay", [_clip("pixabay", 9)])
    selector = StockClipSelector([limited, backup], max_remote_calls=5)
    assert (await selector.select(["pt:jogo"], min_duration_s=3)).key == "pixabay:9"
    await selector.select(["pt:outro"], min_duration_s=3)
    assert len(limited.calls) == 1  # desligado depois do 429


@pytest.mark.asyncio
async def test_selector_budget_counts_only_remote_calls():
    cached = FakeProvider("pexels", [], remote=False)
    selector = StockClipSelector([cached], max_remote_calls=1)
    assert await selector.select(["pt:a", "pt:b", "pt:c"], min_duration_s=3) is None
    assert len(cached.calls) == 3 and selector.remaining_calls == 1

    remote = FakeProvider("pexels", [], remote=True)
    selector = StockClipSelector([remote], max_remote_calls=1)
    assert await selector.select(["pt:a", "pt:b"], min_duration_s=3) is None
    assert len(remote.calls) == 1 and selector.remaining_calls == 0


# ── Render ────────────────────────────────────────────────────────────

def test_allocate_durations_sums_exactly():
    durations = allocate_durations([3000, 2000, 1000], 3, 10_001)
    assert sum(durations) == 10_001
    assert durations[0] > durations[1] > durations[2]
    assert allocate_durations(None, 4, 1000) == [250, 250, 250, 250]


def test_render_command_fills_frame_loops_clips_and_follows_audio():
    cmd = build_render_command(
        scene_files=[Path("clip.mp4"), Path("img.png")],
        audio_path=Path("voice.wav"),
        subtitle_path=Path("C:/dados/legenda.srt"),
        output_path=Path("out.mp4"),
        audio_duration_ms=10_000,
        scene_durations_ms=[5000, 5000],
        config=RenderConfig(),
    )
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert cmd[cmd.index("-stream_loop") + 1] == "-1"
    assert "force_original_aspect_ratio=increase,crop=1080:1920" in graph
    assert "pad=" not in graph
    assert "C\\:/dados/legenda.srt" in graph
    assert cmd[cmd.index("-t", cmd.index("-map")) + 1] == "10.400"
    assert "-shortest" not in cmd


# ── Relevância por tags (Pixabay) ─────────────────────────────────────

def test_relevance_prefers_subject_and_ignores_generic_words():
    from backend.app.providers.stock.selector import relevance
    controller = ("gaming", "controller", "gamepad")
    tennis = ("tennis", "game", "player")
    family = ("kiss", "family", "together", "play")
    assert relevance("player holding game controller", controller) > relevance("player holding game controller", tennis)
    assert relevance("competitive gamers playing together", family) == 0.0


@pytest.mark.asyncio
async def test_selector_rejects_tagged_clips_without_subject_match():
    def tagged(cid, tags):
        clip = _clip("pixabay", cid)
        return StockClip(**{**clip.__dict__, "tags": tags})

    provider = FakeProvider("pixabay", [tagged(1, ("family", "kiss")), tagged(2, ("tennis", "player"))])
    selector = StockClipSelector([provider], max_remote_calls=5)
    assert await selector.select(["en:game controller"], min_duration_s=3) is None
    provider.results.append(tagged(3, ("gamepad", "controller")))
    assert (await selector.select(["en:game controller"], min_duration_s=3)).key == "pixabay:3"
