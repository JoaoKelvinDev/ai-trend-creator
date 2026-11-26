"""Vídeos explicativos animados (Etapa 10) no fluxo de aprovação.

`register_explainer_video` registra um vídeo animado já renderizado como projeto (candidato,
roteiro, vídeo, miniatura) para que a checagem de qualidade, o Telegram e a exportação
assistida funcionem igual aos demais vídeos. Candidatos registrados aqui têm
`selected_for_date = None`: não consomem a quota diária nem entram na rotina automática.
"""

from __future__ import annotations

import hashlib
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from backend.app.core.config import get_settings
from backend.app.db.models import (
    ContentCandidate, MediaAsset, MediaAssetKind, Script, TrendCluster, VideoProject,
)
from backend.app.db.session import get_db_context
from backend.app.domain.policies.states import VideoState

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ExplainerSubmission:
    video_path: Path
    title: str
    narration: str
    hook: str
    caption: str
    hashtags: tuple[str, ...]
    story_format: str
    topic_key: str           # identifica o assunto (evita registrar o mesmo vídeo duas vezes)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _probe(path: Path) -> tuple[int, int, int]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
         "-of", "default=noprint_wrappers=1", path.as_posix()],
        capture_output=True, text=True, check=True,
    ).stdout
    values = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    return int(values["width"]), int(values["height"]), round(float(values["duration"]) * 1000)


def _thumbnail(video: Path, dest: Path, at_s: float = 1.5) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{at_s}", "-i", video.as_posix(), "-frames:v", "1",
         "-q:v", "3", dest.as_posix()],
        check=True,
    )
    return dest


async def register_explainer_video(sub: ExplainerSubmission) -> UUID:
    """Cria (ou reaproveita) o projeto do vídeo animado. Retorna o project_id."""
    if not sub.video_path.is_file():
        raise FileNotFoundError(sub.video_path)
    from sqlalchemy import select

    video_hash = _sha256(sub.video_path)
    width, height, duration_ms = _probe(sub.video_path)
    cluster_key = f"explainer:{sub.topic_key}"

    async with get_db_context() as db:
        cluster = (await db.execute(
            select(TrendCluster).where(TrendCluster.cluster_key == cluster_key)
        )).scalar_one_or_none()
        if cluster is None:
            cluster = TrendCluster(cluster_key=cluster_key, title=sub.title[:200])
            db.add(cluster)
            await db.flush()
        candidate = (await db.execute(
            select(ContentCandidate).where(ContentCandidate.cluster_id == cluster.id)
        )).scalars().first()
        if candidate is None:
            candidate = ContentCandidate(
                cluster_id=cluster.id, score=0, confidence=0.0,
                rationale=f"Vídeo animado TecSimples ({sub.story_format}) registrado para aprovação",
                evidence_json={"story_format": sub.story_format}, selected_for_date=None,
            )
            db.add(candidate)
            await db.flush()
        project = (await db.execute(
            select(VideoProject).where(VideoProject.candidate_id == candidate.id)
            .order_by(VideoProject.revision.desc())
        )).scalars().first()
        if project is not None and project.video_hash == video_hash:
            return project.id
        revision = (project.revision + 1) if project else 1
        project = VideoProject(
            candidate_id=candidate.id, revision=revision, state=VideoState.RENDERING.value,
            target_duration_s=max(1, duration_ms // 1000),
        )
        db.add(project)
        await db.flush()

        db.add(Script(
            project_id=project.id, revision=revision,
            outline_json={
                "title": sub.title, "hook": sub.hook, "angle": sub.caption, "hashtags": list(sub.hashtags),
                "story_format": sub.story_format, "format": "explainer_animation",
            },
            script_text=sub.narration,
            citations_json={"claim_sources": []},
            duration_estimate_s=duration_ms / 1000,
        ))

        exports = Path(get_settings().LOCAL_STORAGE_ROOT) / "exports"
        thumb = _thumbnail(sub.video_path, exports / f"thumb_{project.id}_r{revision}.jpg")
        for kind, path, mime, dur in (
            (MediaAssetKind.VIDEO_CLIP, sub.video_path, "video/mp4", duration_ms),
            (MediaAssetKind.THUMBNAIL, thumb, "image/jpeg", None),
        ):
            db.add(MediaAsset(
                id=uuid4(), owner_project_id=project.id, kind=kind, uri=str(path.resolve()),
                sha256=video_hash if kind == MediaAssetKind.VIDEO_CLIP else _sha256(path),
                mime=mime, width=width, height=height, duration_ms=dur,
                # "ffmpeg" marca o vídeo FINAL do projeto (ver filtros em use_cases)
                provider="ffmpeg", model="tecsimples-explainer", license_ref="original",
            ))
        project.video_hash = video_hash
        project.quality_passed = None
        await db.commit()
        return project.id


async def submit_explainer_for_approval(sub: ExplainerSubmission) -> UUID:
    """Registra, roda a checagem de qualidade e pede aprovação no Telegram (espera a decisão)."""
    from backend.app.application.use_cases import _quality_check_async, _request_approval_async

    project_id = await register_explainer_video(sub)
    quality = await _quality_check_async(project_id)
    if not quality.passed:
        raise RuntimeError(f"Checagem de qualidade reprovou {sub.title!r}: {'; '.join(quality.issues)}")
    await _request_approval_async(project_id)
    return project_id
