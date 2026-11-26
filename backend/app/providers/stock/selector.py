"""Seleção de clipes por cena respeitando orçamento de chamadas e evitando repetição."""

from __future__ import annotations

import logging
import re

from backend.app.providers.stock.base import StockClip, StockRateLimited, StockVideoProvider

logger = logging.getLogger(__name__)

# Palavras que não definem o assunto do clipe (não contam para relevância).
GENERIC_WORDS = set("""
a an the and or of in on at to for with by from into using use holding hold playing play plays
together people person man woman men women someone doing making working setup set up new big small
close closeup view shot scene background video footage modern young old happy different various
some many one two group action actions
""".split())


def _matches(word: str, token: str) -> bool:
    """Prefixo comum de pelo menos 4 letras: 'game'~'gamer'/'gamepad', 'controller'~'controllers'."""
    if len(word) < 4 or len(token) < 4:
        return word == token
    return word.startswith(token) or token.startswith(word)


def relevance(query: str, tags: tuple[str, ...]) -> float:
    """Pontuação 0..1 de quanto as tags do clipe cobrem o assunto da busca.

    A última palavra de assunto vale o dobro: em buscas curtas em inglês ela é o núcleo
    ("game CONTROLLER", "server ROOM").
    """
    words = [w for w in re.findall(r"[a-zà-ÿ]+", query.lower()) if len(w) >= 3 and w not in GENERIC_WORDS]
    words = list(dict.fromkeys(words))
    if not words or not tags:
        return 0.0
    tokens = {t for tag in tags for t in re.findall(r"[a-zà-ÿ]+", tag.lower())}
    weights = [1.0] * len(words)
    weights[-1] = 2.0
    hits = sum(wt for w, wt in zip(words, weights) if any(_matches(w, t) for t in tokens))
    return hits / sum(weights)


class StockClipSelector:
    """Escolhe um clipe por cena entre os provedores configurados.

    - `max_remote_calls`: teto de buscas na rede por vídeo (cache não conta);
    - `excluded_keys`: clipes já usados neste vídeo ou recentemente (ex.: 'pexels:123');
    - um provedor que responder 429 é desligado até o fim desta execução.
    """

    def __init__(
        self,
        providers: list[StockVideoProvider],
        *,
        max_remote_calls: int,
        excluded_keys: set[str] | None = None,
        locale: str = "pt-BR",
    ) -> None:
        self._providers = list(providers)
        self._remaining_calls = max_remote_calls
        self._excluded = set(excluded_keys or ())
        self._locale = locale
        self._disabled: set[str] = set()

    @property
    def remaining_calls(self) -> int:
        return self._remaining_calls

    def mark_used(self, clip: StockClip) -> None:
        self._excluded.add(clip.key)

    @staticmethod
    def _rank(clip: StockClip, min_duration_s: float, relevance: float = 0.0) -> tuple:
        # Assunto primeiro; depois retrato; clipes que cobrem a cena sem loop; mais perto de 1080px.
        return (
            -relevance,
            0 if clip.is_portrait else 1,
            0 if clip.duration_s >= min_duration_s else 1,
            abs(clip.width - 1080),
        )

    async def select(self, queries: list[str], *, min_duration_s: float) -> StockClip | None:
        from backend.app.agents.scene_planner import split_locale

        for raw_query in [q.strip() for q in queries if q and q.strip()]:
            query, locale = split_locale(raw_query)
            if not query:
                continue
            for provider in self._providers:
                if provider.provider_name in self._disabled:
                    continue
                if self._remaining_calls <= 0:
                    logger.info("Orçamento de buscas de stock esgotado neste vídeo")
                    return None
                try:
                    clips, remote = await provider.search(query, locale=locale)
                except StockRateLimited as exc:
                    logger.warning("Provedor de stock limitado", extra={"provider": provider.provider_name, "error": str(exc)})
                    self._disabled.add(provider.provider_name)
                    continue
                except Exception as exc:  # rede/JSON: tentar o próximo provedor
                    logger.warning("Falha na busca de stock", extra={
                        "provider": provider.provider_name, "query": query, "error": f"{type(exc).__name__}: {exc}",
                    })
                    self._remaining_calls -= 1
                    continue
                if remote:
                    self._remaining_calls -= 1
                usable = [c for c in clips if c.key not in self._excluded and c.duration_s >= 2.0]
                scored = [(c, relevance(query, c.tags)) for c in usable]
                # Quando o provedor informa tags, exige ao menos uma palavra relevante em comum.
                scored = [(c, r) for c, r in scored if not c.tags or r > 0]
                if scored:
                    best, _ = min(scored, key=lambda cr: self._rank(cr[0], min_duration_s, cr[1]))
                    return best
        return None
