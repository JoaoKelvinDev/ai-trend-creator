"""Base para provedores de clipes de vídeo de banco licenciado (Pexels, Pixabay).

Regras de uso (verificadas em 2026-11-26, ver docs/sources-and-licenses.md):
- uso somente via API oficial, em volume baixo (dezenas de buscas por dia), sem download em massa;
- respostas de busca ficam em cache local por >= 24h (exigência do Pixabay);
- o clipe é baixado para o storage local (sem hotlink) e usado como parte de uma obra editada;
- licença, autor, ID e página de origem são registrados para cada clipe.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

USER_AGENT = "AI-Trend-Creator/0.1 (stock video fetcher)"


class StockRateLimited(Exception):
    """O provedor respondeu 429; não insistir nesta execução."""


@dataclass(frozen=True)
class StockClip:
    """Um clipe candidato retornado por uma busca."""

    provider: str
    external_id: str
    download_url: str
    width: int
    height: int
    duration_s: float
    page_url: str
    author: str
    author_url: str
    license_name: str
    license_url: str
    query: str
    tags: tuple[str, ...] = field(default_factory=tuple)

    @property
    def key(self) -> str:
        """Identificador estável usado para evitar repetição (ex.: 'pexels:12345')."""
        return f"{self.provider}:{self.external_id}"

    @property
    def is_portrait(self) -> bool:
        return self.height > self.width

    def to_metadata(self) -> dict[str, Any]:
        data = asdict(self)
        data["tags"] = list(self.tags)
        data["clip_key"] = self.key
        return data


class SearchCache:
    """Cache simples em disco das respostas de busca (JSON por consulta)."""

    def __init__(self, root: Path, ttl_hours: int) -> None:
        self._root = root
        self._ttl_s = ttl_hours * 3600

    def _path(self, provider: str, params: dict[str, Any]) -> Path:
        raw = json.dumps(params, sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
        return self._root / provider / f"{digest}.json"

    def get(self, provider: str, params: dict[str, Any]) -> Any | None:
        path = self._path(provider, params)
        if not path.is_file():
            return None
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if time.time() - stored.get("stored_at", 0) > self._ttl_s:
            return None
        return stored.get("payload")

    def put(self, provider: str, params: dict[str, Any], payload: Any) -> None:
        path = self._path(provider, params)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"stored_at": time.time(), "payload": payload}, ensure_ascii=False),
            encoding="utf-8",
        )


class StockVideoProvider(ABC):
    """Interface comum dos provedores de clipe licenciado."""

    #: Domínios dos quais o download é permitido (proteção contra SSRF).
    allowed_download_hosts: tuple[str, ...] = ()

    def __init__(self, api_key: str, cache: SearchCache, timeout_s: float = 20.0) -> None:
        self._api_key = api_key
        self._cache = cache
        self._timeout_s = timeout_s

    @property
    @abstractmethod
    def provider_name(self) -> str: ...

    @property
    def cost_class(self) -> str:
        return "zero"

    @abstractmethod
    async def _search_remote(self, client: httpx.AsyncClient, params: dict[str, Any]) -> Any:
        """Executa a busca remota e devolve o JSON bruto."""

    @abstractmethod
    def _build_params(self, query: str, locale: str) -> dict[str, Any]: ...

    @abstractmethod
    def _parse(self, payload: Any, query: str) -> list[StockClip]: ...

    async def search(self, query: str, *, locale: str = "pt-BR") -> tuple[list[StockClip], bool]:
        """Busca clipes. Retorna (clipes, veio_da_rede) para contabilizar o orçamento."""
        params = self._build_params(query, locale)
        cached = self._cache.get(self.provider_name, params)
        if cached is not None:
            return self._parse(cached, query), False
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self._timeout_s), headers={"User-Agent": USER_AGENT}
        ) as client:
            payload = await self._search_remote(client, params)
        self._cache.put(self.provider_name, params, payload)
        return self._parse(payload, query), True

    def _check_host(self, url: str) -> None:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not any(
            host == allowed or host.endswith("." + allowed) for allowed in self.allowed_download_hosts
        ):
            raise ValueError(f"Download recusado: host não permitido ({host or 'vazio'})")

    async def download(self, clip: StockClip, dest: Path, *, max_bytes: int) -> Path:
        """Baixa o clipe para `dest` (streaming, com limite de tamanho)."""
        self._check_host(clip.download_url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        written = 0
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(60.0), headers={"User-Agent": USER_AGENT}, follow_redirects=True
        ) as client:
            async with client.stream("GET", clip.download_url) as response:
                # Redirecionamentos também precisam terminar em host permitido.
                self._check_host(str(response.url))
                response.raise_for_status()
                with tmp.open("wb") as handle:
                    async for chunk in response.aiter_bytes(1 << 16):
                        written += len(chunk)
                        if written > max_bytes:
                            handle.close()
                            tmp.unlink(missing_ok=True)
                            raise ValueError(f"Clipe excede o limite de {max_bytes} bytes")
                        handle.write(chunk)
        tmp.replace(dest)
        return dest


def raise_for_rate_limit(response: httpx.Response, provider: str) -> None:
    if response.status_code == 429:
        raise StockRateLimited(f"{provider}: limite de requisições atingido")
    response.raise_for_status()
