"""Planejamento de cenas para vídeos com clipes de banco (Etapa 9B).

A linha do tempo é determinística: a narração REAL do roteiro é fatiada em trechos curtos
(~2–4 s de fala cada). O LLM só faz a tarefa simples de sugerir uma busca de vídeo por trecho;
se falhar, as buscas saem de palavras-chave do próprio texto.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from backend.app.providers.llm.base import LLMProvider

logger = logging.getLogger(__name__)

WORDS_PER_SECOND = 2.5
MIN_WORDS_PER_SCENE = 5
MAX_WORDS_PER_SCENE = 10
MAX_SCENES = 14

_STOPWORDS_PT = set("""
a à ao aos as às até com como da das de dele dela deles do dos e é ela ele eles em entre era essa esse
esta este eu foi há isso isto já la lá mais mas me mesmo meu minha muito na nas não nem no nos nós num
numa o os ou para pela pelas pelo pelos por porque qual quando que quem se sem ser seu seus sua suas só
também te tem têm ter um uma umas uns vai vão você vocês está estão sobre agora pode podem vamos sabia
acha cada isso ainda então aqui ali muito muita muitos muitas toda todo todos todas
""".split())


@dataclass(frozen=True)
class PlannedScene:
    order: int
    narration_text: str
    start_ms: int
    duration_ms: int
    queries: tuple[str, ...]


def _split_long(words: list[str]) -> list[list[str]]:
    """Divide uma frase longa em pedaços de até MAX_WORDS_PER_SCENE, de tamanho equilibrado."""
    if len(words) <= MAX_WORDS_PER_SCENE:
        return [words]
    parts = -(-len(words) // MAX_WORDS_PER_SCENE)  # teto
    size = -(-len(words) // parts)
    return [words[i:i + size] for i in range(0, len(words), size)]


def segment_narration(text: str) -> list[str]:
    """Fatia a narração em trechos curtos, respeitando pontuação quando possível."""
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return []
    # Frases, depois vírgulas/ponto-e-vírgula/dois-pontos dentro de frases longas.
    sentences = [s for s in re.split(r"(?<=[.!?…])\s+", clean) if s.strip()]
    pieces: list[list[str]] = []
    for sentence in sentences:
        words = sentence.split()
        if len(words) > MAX_WORDS_PER_SCENE:
            for clause in [c for c in re.split(r"(?<=[,;:])\s+", sentence) if c.strip()]:
                pieces.extend(_split_long(clause.split()))
        else:
            pieces.append(words)
    # Junta pedaços curtos demais com o vizinho seguinte (ou anterior no fim).
    merged: list[list[str]] = []
    for piece in pieces:
        if merged and len(merged[-1]) < MIN_WORDS_PER_SCENE and len(merged[-1]) + len(piece) <= MAX_WORDS_PER_SCENE + 3:
            merged[-1] = merged[-1] + piece
        else:
            merged.append(piece)
    if len(merged) > 1 and len(merged[-1]) < MIN_WORDS_PER_SCENE:
        tail = merged.pop()
        merged[-1] = merged[-1] + tail
    # Limite de cenas: junta pares adjacentes mais curtos até caber.
    while len(merged) > MAX_SCENES:
        i = min(range(len(merged) - 1), key=lambda k: len(merged[k]) + len(merged[k + 1]))
        merged[i:i + 2] = [merged[i] + merged[i + 1]]
    return [" ".join(p) for p in merged]


def _strip_accents(word: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", word) if unicodedata.category(c) != "Mn")


def keyword_query(text: str, max_words: int = 3) -> str:
    """Busca de reserva: palavras mais longas e relevantes do trecho (em português)."""
    words = re.findall(r"[\wÀ-ÿ]+", text.lower())
    seen: list[str] = []
    for w in words:
        if len(w) < 4 or w in _STOPWORDS_PT or _strip_accents(w) in _STOPWORDS_PT or w.isdigit():
            continue
        if w not in seen:
            seen.append(w)
    seen.sort(key=len, reverse=True)
    return " ".join(seen[:max_words])


SCENE_QUERY_PROMPT_V1 = """Você escolhe vídeos de banco (Pexels) para um vídeo vertical de TikTok.
Para CADA trecho de narração, escreva uma busca curta EM INGLÊS (2 a 5 palavras) descrevendo uma
imagem filmável e concreta que combine com o trecho.

REGRAS:
- Descreva o que a câmera mostra: objeto, lugar ou ação ligados ao SENTIDO do trecho.
- Não copie palavras deste enunciado; cada busca nasce do texto do trecho.
- NUNCA marcas, logotipos, nomes de jogos, empresas, celebridades ou pessoas reais.
- Para assuntos negativos (crime, doença, acidente, demissão), prefira objetos e ambientes, sem rostos.
- Varie as buscas entre os trechos; não repita a mesma busca.
- Devolva exatamente um item por trecho, na mesma ordem, com o mesmo "index".

FORMATO (JSON):
{"queries": [{"index": 0, "query": "..."}, {"index": 1, "query": "..."}]}
"""


class SceneQueriesLLMOutput(BaseModel):
    queries: list[dict[str, Any]] = Field(min_length=1)


_FORBIDDEN_QUERY = re.compile(r"[^a-zA-Z0-9 \-]")


def _clean_llm_query(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    query = _FORBIDDEN_QUERY.sub(" ", raw).strip()
    query = re.sub(r"\s+", " ", query)
    words = query.split()
    if not 1 <= len(words) <= 6:
        return None
    return query.lower()


async def suggest_queries(llm: LLMProvider | None, title: str, segments: list[str]) -> list[str | None]:
    """Pede ao LLM uma busca por trecho. Itens inválidos voltam como None."""
    if llm is None or not segments:
        return [None] * len(segments)
    try:
        result = await llm.generate_structured(
            schema=SceneQueriesLLMOutput,
            prompt=SCENE_QUERY_PROMPT_V1,
            context={
                "titulo": title,
                "trechos": [{"index": i, "texto": s} for i, s in enumerate(segments)],
            },
            temperature=0.3,
        )
    except Exception as exc:
        logger.warning("LLM não sugeriu buscas de cena; usando palavras-chave", extra={"error": str(exc)})
        return [None] * len(segments)
    by_index: dict[int, str] = {}
    for item in result.queries:
        try:
            idx = int(item.get("index"))
        except (TypeError, ValueError):
            continue
        cleaned = _clean_llm_query(item.get("query"))
        if cleaned and 0 <= idx < len(segments) and idx not in by_index:
            by_index[idx] = cleaned
    return [by_index.get(i) for i in range(len(segments))]


async def plan_scenes(script_text: str, title: str, llm: LLMProvider | None) -> list[PlannedScene]:
    """Gera as cenas: trechos reais da narração + buscas (LLM em inglês, reserva em português)."""
    segments = segment_narration(script_text)
    if not segments:
        return []
    llm_queries = await suggest_queries(llm, title, segments)
    topic = keyword_query(title, max_words=2)

    scenes: list[PlannedScene] = []
    cursor = 0
    for i, (segment, llm_query) in enumerate(zip(segments, llm_queries)):
        duration_ms = max(1500, int(len(segment.split()) / WORDS_PER_SECOND * 1000))
        # Prefixo de idioma: a busca do LLM é em inglês; as de reserva, em português.
        queries = [f"en:{llm_query}"] if llm_query else []
        queries += [f"pt:{q}" for q in (keyword_query(segment), topic) if q]
        # Remove duplicatas preservando a ordem
        unique = tuple(dict.fromkeys(queries))
        scenes.append(PlannedScene(
            order=i,
            narration_text=segment,
            start_ms=cursor,
            duration_ms=duration_ms,
            queries=unique,
        ))
        cursor += duration_ms
    return scenes


QUERY_SEPARATOR = " | "


def encode_queries(queries: tuple[str, ...] | list[str]) -> str:
    return QUERY_SEPARATOR.join(queries)


def split_locale(query: str) -> tuple[str, str]:
    """'en:gamer at night' -> ('gamer at night', 'en-US'); sem prefixo assume pt-BR."""
    if query.startswith("en:"):
        return query[3:].strip(), "en-US"
    if query.startswith("pt:"):
        return query[3:].strip(), "pt-BR"
    return query.strip(), "pt-BR"


def decode_queries(prompt: str | None) -> list[str]:
    return [q.strip() for q in (prompt or "").split(QUERY_SEPARATOR.strip()) if q.strip()]
