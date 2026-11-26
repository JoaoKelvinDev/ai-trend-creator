"""Provedor Pixabay (https://pixabay.com/api/docs/) — reserva do Pexels.

Licença: Pixabay Content License (https://pixabay.com/service/license-summary/) — uso gratuito,
modificação permitida, sem atribuição obrigatória. Limite: 100 req/60s; cache de 24h exigido;
sem download em massa. O endpoint de vídeos não filtra orientação: filtramos pelas dimensões.
"""

from __future__ import annotations

from typing import Any

import httpx

from backend.app.providers.stock.base import StockClip, StockVideoProvider, raise_for_rate_limit

PIXABAY_SEARCH_URL = "https://pixabay.com/api/videos/"
PIXABAY_LICENSE_URL = "https://pixabay.com/service/license-summary/"


class PixabayVideoProvider(StockVideoProvider):
    allowed_download_hosts = ("pixabay.com",)

    @property
    def provider_name(self) -> str:
        return "pixabay"

    def _build_params(self, query: str, locale: str) -> dict[str, Any]:
        return {
            "q": query[:100],
            "lang": locale.split("-")[0].lower(),
            "safesearch": "true",
            "per_page": 20,
        }

    async def _search_remote(self, client: httpx.AsyncClient, params: dict[str, Any]) -> Any:
        # A chave entra só na requisição; o cache é indexado pelos parâmetros sem ela.
        response = await client.get(PIXABAY_SEARCH_URL, params={**params, "key": self._api_key})
        raise_for_rate_limit(response, self.provider_name)
        return response.json()

    @staticmethod
    def _best_rendition(videos: dict[str, Any]) -> dict[str, Any] | None:
        renditions = [r for r in (videos or {}).values() if isinstance(r, dict) and r.get("url")]
        portrait = [r for r in renditions if (r.get("height") or 0) > (r.get("width") or 0)
                    and (r.get("width") or 0) >= 720]
        if portrait:
            return min(portrait, key=lambda r: abs((r.get("width") or 0) - 1080))
        # Paisagem só se for alta o bastante para um recorte 9:16 sem upscale exagerado.
        tall = [r for r in renditions if (r.get("height") or 0) >= 1440]
        if tall:
            return min(tall, key=lambda r: r.get("height") or 0)
        return None

    def _parse(self, payload: Any, query: str) -> list[StockClip]:
        clips: list[StockClip] = []
        for hit in (payload or {}).get("hits", []):
            best = self._best_rendition(hit.get("videos") or {})
            if not best:
                continue
            clips.append(StockClip(
                provider=self.provider_name,
                external_id=str(hit.get("id")),
                download_url=best["url"],
                width=int(best.get("width") or 0),
                height=int(best.get("height") or 0),
                duration_s=float(hit.get("duration") or 0),
                page_url=hit.get("pageURL") or "",
                author=hit.get("user") or "",
                author_url="",
                license_name="Pixabay Content License",
                license_url=PIXABAY_LICENSE_URL,
                query=query,
                tags=tuple(t.strip() for t in (hit.get("tags") or "").split(",") if t.strip()),
            ))
        return clips
