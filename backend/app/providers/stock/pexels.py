"""Provedor Pexels (https://www.pexels.com/api/documentation/).

Licença: Pexels License (https://www.pexels.com/license/) — uso comercial permitido em obra
editada, atribuição não obrigatória (mas apreciada). Limite padrão: 200 req/h, 20.000 req/mês.
"""

from __future__ import annotations

from typing import Any

import httpx

from backend.app.providers.stock.base import StockClip, StockVideoProvider, raise_for_rate_limit

PEXELS_SEARCH_URL = "https://api.pexels.com/v1/videos/search"
PEXELS_LICENSE_URL = "https://www.pexels.com/license/"


class PexelsVideoProvider(StockVideoProvider):
    allowed_download_hosts = ("pexels.com", "vimeo.com")

    @property
    def provider_name(self) -> str:
        return "pexels"

    def _build_params(self, query: str, locale: str) -> dict[str, Any]:
        return {
            "query": query[:100],
            "orientation": "portrait",
            "size": "medium",  # mínimo Full HD
            "per_page": 15,
            "locale": locale,
        }

    async def _search_remote(self, client: httpx.AsyncClient, params: dict[str, Any]) -> Any:
        response = await client.get(
            PEXELS_SEARCH_URL, params=params, headers={"Authorization": self._api_key}
        )
        raise_for_rate_limit(response, self.provider_name)
        return response.json()

    @staticmethod
    def _best_file(files: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Escolhe o MP4 retrato mais próximo de 1080x1920, sem passar muito disso."""
        candidates = [
            f for f in files
            if f.get("file_type") == "video/mp4"
            and f.get("link")
            and (f.get("width") or 0) >= 720
            and (f.get("height") or 0) > (f.get("width") or 0)
        ]
        if not candidates:
            return None
        return min(candidates, key=lambda f: abs((f.get("width") or 0) - 1080))

    def _parse(self, payload: Any, query: str) -> list[StockClip]:
        clips: list[StockClip] = []
        for video in (payload or {}).get("videos", []):
            best = self._best_file(video.get("video_files") or [])
            if not best:
                continue
            user = video.get("user") or {}
            clips.append(StockClip(
                provider=self.provider_name,
                external_id=str(video.get("id")),
                download_url=best["link"],
                width=int(best.get("width") or 0),
                height=int(best.get("height") or 0),
                duration_s=float(video.get("duration") or 0),
                page_url=video.get("url") or "",
                author=user.get("name") or "",
                author_url=user.get("url") or "",
                license_name="Pexels License",
                license_url=PEXELS_LICENSE_URL,
                query=query,
            ))
        return clips
