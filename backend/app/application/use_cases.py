"""Casos de uso da aplicação - Orquestração de alto nível."""

import asyncio
import hashlib
import logging
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from backend.app.core.config import get_settings
from backend.app.providers.factory import get_provider_factory
from backend.app.workflows.orchestrator import workflow_orchestrator
from backend.app.db.session import get_db_context
from backend.app.db.models import (
    VideoProject, ContentCandidate, TrendCluster, TrendItem,
    TrendSnapshot, Script, StoryboardScene, MediaAsset, Job, DailyQuota,
    TrendClusterItem, CandidateStatusEnum, JobKindEnum, JobStatusEnum
)
from sqlalchemy import select
from backend.app.domain.policies.states import VideoState
from backend.app.domain.policies.quotas import quota_policy, timezone_policy, DailyQuotaUsage, TimezonePolicy
from backend.app.schemas.trends import TrendAssessmentV1
from backend.app.schemas.trends import TrendCandidateV1, TrendSource, TrendMetrics, TrendLanguage, NicheCategory
from backend.app.application.clustering import run_clustering_use_case
from backend.app.agents.trend_analyst import assess_cluster_trends
from backend.app.agents.content_strategist import create_content_plan_use_case
from backend.app.agents.scriptwriter import write_script_use_case
from backend.app.agents.storyboarder import StoryboardResult
from backend.app.schemas.candidates import ContentPlanV1, ScriptV1
from backend.app.render.ffmpeg import FFmpegRenderer, RenderConfig
from backend.app.render.subtitles import SubtitleGenerator, SubtitleSegment, SubtitleConfig
from backend.app.providers.speech.base import SpeechSpec

# Windows fix: psycopg não suporta ProactorEventLoop
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# Dataclasses para resultados
# ──────────────────────────────────────────────

@dataclass(frozen=True)
class DiscoveryResult:
    trends_found: int
    trends_new: int
    trends_updated: int
    clusters_created: int
    duration_ms: int
    errors: list[str]
    source_calls: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class ScoringResult:
    candidates_created: int
    top_candidate_id: UUID | None
    error: str | None = None


@dataclass(frozen=True)
class ScriptResult:
    script_id: UUID
    project_id: UUID
    plan: ContentPlanV1 | None = None
    script: ScriptV1 | None = None


@dataclass(frozen=True)
class ContentPlanResult:
    plan_id: UUID
    project_id: UUID
    plan: ContentPlanV1


@dataclass(frozen=True)
class AssetsResult:
    assets_count: int


@dataclass(frozen=True)
class RenderResult:
    video_path: str
    duration_ms: int


@dataclass(frozen=True)
class QualityResult:
    passed: bool
    issues: list[str]


@dataclass(frozen=True)
class ApprovalResult:
    approval_id: UUID


@dataclass(frozen=True)
class ExportResult:
    export_path: str


@dataclass(frozen=True)
class DailyPipelineResult:
    candidates_processed: int
    local_date: str = ""
    status: str = "COMPLETED"
    candidates_created: int = 0
    candidates_succeeded: int = 0
    candidates_failed: int = 0
    recovered_jobs: int = 0
    duration_ms: int = 0
    report_path: str | None = None
    errors: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class CleanupResult:
    cleaned_count: int


# ──────────────────────────────────────────────
# Use Cases
# ──────────────────────────────────────────────

def run_discovery_use_case() -> DiscoveryResult:
    """Executa descoberta de tendências de todas as fontes habilitadas."""
    import asyncio
    return asyncio.run(_run_discovery_async())


async def _run_discovery_async() -> DiscoveryResult:
    factory = get_provider_factory()
    providers = factory.get_all_discovery_providers()

    all_trends: list[TrendCandidateV1] = []
    all_errors: list[str] = []
    total_calls: dict[str, int] = {}
    start_time = datetime.now(timezone.utc)

    for provider in providers:
        try:
            result = await provider.fetch_trends(limit=100)
            all_trends.extend(result.trends)
            all_errors.extend(result.errors)
            for k, v in result.source_calls.items():
                total_calls[k] = total_calls.get(k, 0) + v
        except Exception as e:
            logger.error("Erro no provedor de descoberta", extra={
                "provider": getattr(provider, "provider_name", type(provider).__name__),
                "error": str(e),
            })
            all_errors.append(f"{getattr(provider, 'provider_name', type(provider).__name__)}: {e}")

    # Persistir trends (deduplicação simples por canonical_key)
    new_count = 0
    updated_count = 0
    today = TimezonePolicy(get_settings().APP_TIMEZONE).today_local()

    async with get_db_context() as db:
        quota = (await db.execute(
            select(DailyQuota).where(DailyQuota.local_date == today)
        )).scalar_one_or_none()
        if quota is None:
            quota = DailyQuota(local_date=today, source_calls_json={})
            db.add(quota)
            await db.flush()
        source_calls = dict(quota.source_calls_json or {})
        for source, calls in total_calls.items():
            source_calls[source] = source_calls.get(source, 0) + calls
        quota.source_calls_json = source_calls

        for trend in all_trends:
            # Verificar se já existe
            existing = await db.execute(
                select(TrendItem).where(
                    TrendItem.canonical_key == trend.canonical_key
                )
            )
            existing = existing.scalar_one_or_none()

            # Normalizar source (pode vir como string do mock)
            source_value = trend.source.value if hasattr(trend.source, 'value') else str(trend.source)
            language_value = trend.language.value if hasattr(trend.language, 'value') else str(trend.language)
            category_value = trend.category.value if trend.category and hasattr(trend.category, 'value') else (str(trend.category) if trend.category else None)

            if existing:
                # Atualizar métricas se houver snapshot novo
                snapshot = TrendSnapshot(
                    trend_item_id=existing.id,
                    captured_at=datetime.now(timezone.utc),
                    views=trend.metrics.views,
                    likes=trend.metrics.likes,
                    comments=trend.metrics.comments,
                    shares=trend.metrics.shares,
                    raw_metrics_json=trend.raw_data,
                )
                db.add(snapshot)
                updated_count += 1
            else:
                # Criar novo trend_item
                trend_item = TrendItem(
                    provider=source_value,
                    source_id=trend.external_id,
                    original_url=str(trend.url),
                    canonical_key=trend.canonical_key,
                    title=trend.title,
                    published_at=trend.published_at,
                    discovered_at=trend.observed_at,
                    language=language_value,
                    niche_guess=category_value,
                )
                db.add(trend_item)
                await db.flush()

                # Snapshot inicial
                snapshot = TrendSnapshot(
                    trend_item_id=trend_item.id,
                    captured_at=datetime.now(timezone.utc),
                    views=trend.metrics.views,
                    likes=trend.metrics.likes,
                    comments=trend.metrics.comments,
                    shares=trend.metrics.shares,
                    raw_metrics_json=trend.raw_data,
                )
                db.add(snapshot)
                new_count += 1

        await db.commit()

    # Clustering - agrupar trends similares
    clusters_created = 0
    if new_count > 0 or updated_count > 0:
        try:
            clusters_created = await run_clustering_use_case()
        except Exception as e:
            logger.warning("Erro no clustering", extra={"error": str(e)})
            all_errors.append(f"clustering: {e}")

    duration_ms = int((datetime.now(timezone.utc) - start_time).total_seconds() * 1000)

    return DiscoveryResult(
        trends_found=len(all_trends),
        trends_new=new_count,
        trends_updated=updated_count,
        clusters_created=clusters_created,
        duration_ms=duration_ms,
        errors=all_errors,
        source_calls=total_calls,
    )


def score_trends_use_case(cluster_id: UUID) -> ScoringResult:
    """Executa scoring de tendências e cria candidatos."""
    import asyncio
    return asyncio.run(_score_trends_async(cluster_id))


async def _score_trends_async(
    cluster_id: UUID,
    assessment: TrendAssessmentV1 | None = None,
) -> ScoringResult:
    """Cria no máximo um candidato por cluster e consome quota atomicamente."""
    today = TimezonePolicy(get_settings().APP_TIMEZONE).today_local()
    if assessment is None:
        assessments = await assess_cluster_trends(cluster_id)
        if not assessments:
            return ScoringResult(candidates_created=0, top_candidate_id=None, error="Nenhuma tendência no cluster")
        assessment = max(assessments, key=lambda item: (item.score, item.confidence))

    async with get_db_context() as db:
        cluster = await db.get(TrendCluster, cluster_id)
        if not cluster:
            raise ValueError(f"Cluster {cluster_id} não encontrado")

        existing = (await db.execute(
            select(ContentCandidate)
            .where(ContentCandidate.cluster_id == cluster_id)
            .order_by(ContentCandidate.created_at.desc())
        )).scalars().first()
        if existing:
            return ScoringResult(
                candidates_created=0,
                top_candidate_id=existing.id,
                error="Cluster já possui candidato",
            )

        quota = (await db.execute(
            select(DailyQuota).where(DailyQuota.local_date == today)
        )).scalar_one_or_none()
        if quota is None:
            quota = DailyQuota(local_date=today, source_calls_json={})
            db.add(quota)
            await db.flush()

        usage = DailyQuotaUsage(local_date=today, candidates_created=quota.candidates_created)
        can_create, error = quota_policy.can_create_candidate(usage)
        if not can_create:
            return ScoringResult(candidates_created=0, top_candidate_id=None, error=error)

        candidate = ContentCandidate(
            cluster_id=cluster_id,
            score=assessment.score,
            confidence=assessment.confidence,
            rationale=assessment.rationale,
            evidence_json={
                "signals": assessment.signals.model_dump(mode="json"),
                "missing_signals": assessment.missing_signals,
                "safety_flags": assessment.safety_flags,
                "evidence_refs": assessment.evidence_refs,
                "model_version": assessment.model_version,
            },
            selected_for_date=today,
            status=CandidateStatusEnum.scored.value,
        )
        db.add(candidate)
        await db.flush()
        quota.candidates_created += 1
        await db.commit()
        return ScoringResult(candidates_created=1, top_candidate_id=candidate.id)


def generate_script_use_case(candidate_id: UUID) -> ScriptResult:
    """Gera plano de conteúdo e roteiro para um candidato (Etapa 3)."""
    return asyncio.run(_generate_script_async(candidate_id))


async def _generate_script_async(candidate_id: UUID) -> ScriptResult:
    async with get_db_context() as db:
        candidate = await db.get(ContentCandidate, candidate_id)
        if not candidate:
            raise ValueError(f"Candidato {candidate_id} não encontrado")

        # Verificar se já existe projeto para este candidato
        from sqlalchemy import select
        result = await db.execute(
            select(VideoProject)
            .where(VideoProject.candidate_id == candidate_id)
            .order_by(VideoProject.revision.desc())
        )
        existing_project = result.scalars().first()

        if existing_project:
            # Retry da mesma produção reutiliza o projeto e o roteiro já persistido.
            # Uma nova revisão só é criada após solicitação humana de revisão.
            if getattr(existing_project.state, "value", existing_project.state) != VideoState.REVISION_REQUESTED.value:
                existing_script = (await db.execute(
                    select(Script)
                    .where(Script.project_id == existing_project.id)
                    .order_by(Script.created_at.desc())
                )).scalars().first()
                if existing_script:
                    return ScriptResult(
                        script_id=existing_script.id,
                        project_id=existing_project.id,
                    )
                project = existing_project
            else:
                project = VideoProject(
                    candidate_id=candidate_id,
                    revision=existing_project.revision + 1,
                    state=VideoState.SELECTED.value,
                    target_duration_s=30,
                )
        else:
            project = VideoProject(
                candidate_id=candidate_id,
                revision=1,
                state=VideoState.SELECTED.value,
                target_duration_s=30,
            )
        if project.id is None:
            db.add(project)
            await db.flush()

        # Buscar cluster para título da tendência
        cluster = await db.get(TrendCluster, candidate.cluster_id)
        candidate_title = cluster.title if cluster else "Tendência"
        candidate_url = ""  # TODO: buscar do trend_item

        # Reconstruir assessment do evidence_json
        evidence = candidate.evidence_json or {}
        from backend.app.schemas.trends import TrendAssessmentV1, TrendSignals
        signals = TrendSignals(**evidence.get("signals", {}))
        assessment = TrendAssessmentV1(
            trace_id=uuid4(),
            trend_id=candidate.cluster_id,
            score=candidate.score,
            confidence=candidate.confidence,
            signals=signals,
            missing_signals=evidence.get("missing_signals", []),
            rationale=candidate.rationale or "",
            safety_flags=evidence.get("safety_flags", []),
            evidence_refs=evidence.get("evidence_refs", []),
            model_version=evidence.get("model_version", "unknown"),
        )

    # 1. Criar plano de conteúdo com o título real do cluster.
    from backend.app.agents.content_strategist import ContentStrategist
    strategist = ContentStrategist()
    plan = await strategist.create_plan(
        candidate_title=candidate_title,
        candidate_url=candidate_url,
        assessment=assessment,
    )

    # 2. Escrever roteiro
    from backend.app.agents.scriptwriter import write_script_use_case
    script = await write_script_use_case(project.id, plan)

    # 3. Persistir script
    async with get_db_context() as db:
        project = await db.get(VideoProject, project.id)
        if not project:
            raise ValueError(f"Projeto {project.id} não encontrado")

        # Salvar plano como JSON no projeto (metadados)
        # TODO: Adicionar campo plan_json no VideoProject ou tabela separada

        # Salvar script
        script_model = Script(
            project_id=project.id,
            revision=project.revision,
            outline_json={
                "hook": plan.hook,
                "angle": plan.angle,
                "key_claims": plan.key_claims,
                "target_audience": plan.target_audience,
                "style": plan.style,
            },
            script_text="\n".join([seg.text for seg in script.narration_segments]),
            citations_json={
                "claim_sources": [
                    {
                        "claim": cs.claim,
                        "source_url": str(cs.source_url) if cs.source_url else None,
                        "source_title": cs.source_title,
                        "source_type": cs.source_type,
                        "verified": cs.verified,
                        "confidence": cs.confidence,
                    }
                    for cs in script.claim_sources
                ]
            },
            duration_estimate_s=script.duration_estimate_seconds,
        )
        db.add(script_model)

        # Atualizar estado do projeto e candidato
        project.state = VideoState.SCRIPTED.value
        project.target_duration_s = int(script.duration_estimate_seconds)
        candidate.status = CandidateStatusEnum.scripted.value

        await db.commit()

    return ScriptResult(
        script_id=script_model.id,
        project_id=project.id,
        plan=plan,
        script=script,
    )


def create_storyboard_use_case(project_id: UUID) -> StoryboardResult:
    """Cria storyboard para um projeto (Etapa 4)."""
    import asyncio
    import sys

    # Check if we're already in an event loop
    try:
        loop = asyncio.get_running_loop()
        # We're in an async context - can't use asyncio.run()
        if sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        return asyncio.run(_create_storyboard_async(project_id))
    except RuntimeError:
        # No running loop - safe to use asyncio.run()
        if sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        return asyncio.run(_create_storyboard_async(project_id))


async def _create_storyboard_async(project_id: UUID) -> StoryboardResult:
    from backend.app.db.session import get_db_context
    from backend.app.db.models import VideoProject, Script
    from sqlalchemy import select

    async with get_db_context() as db:
        project = await db.get(VideoProject, project_id)
        if not project:
            raise ValueError(f"Projeto {project_id} não encontrado")

        # Buscar script mais recente para este projeto (revisão do script pode diferir da do projeto)
        result = await db.execute(
            select(Script).where(
                Script.project_id == project_id,
            ).order_by(Script.created_at.desc())
        )
        script_model = result.scalars().first()
        if not script_model:
            raise ValueError(f"Script não encontrado para projeto {project_id}")

        # Converter Script model para ScriptV1
        from backend.app.schemas.candidates import ScriptV1, NarrationSegment, OnScreenText, ClaimSource
        import json

        # Reconstruir narration_segments do script_text
        # O script_text é a concatenação dos segmentos, precisamos dividir
        narration_text = script_model.script_text
        narration_segments = []
        # Tentar recuperar do outline_json se disponível
        outline = script_model.outline_json or {}

        if script_model.citations_json:
            citations = script_model.citations_json.get("claim_sources", [])
        else:
            citations = []

        # Criar segmentos básicos baseados no texto
        # Estimativa simples: dividir por sentenças ou usar outline
        # Para o fallback, criar um segmento por ~100 chars
        words = narration_text.split()
        words_per_segment = max(1, len(words) // max(1, len(outline.get("key_claims", [1]))))

        # Usar os key_claims do outline como guia para segmentos
        key_claims = outline.get("key_claims", [])
        if key_claims:
            for i, claim in enumerate(key_claims):
                seg_start = i * (script_model.duration_estimate_s * 1000 // max(1, len(key_claims)))
                seg_duration = script_model.duration_estimate_s * 1000 // max(1, len(key_claims))
                narration_segments.append(NarrationSegment(
                    segment_id=f"s{i+1}",
                    text=claim,
                    start_estimate_ms=seg_start,
                    duration_estimate_ms=seg_duration,
                    scene_id=f"scene_{i+1}",
                ))
        else:
            # Fallback: um segmento único
            narration_segments.append(NarrationSegment(
                segment_id="s1",
                text=narration_text[:500],
                start_estimate_ms=0,
                duration_estimate_ms=int(script_model.duration_estimate_s * 1000),
                scene_id="scene_1",
            ))

        # Reconstruir on_screen_text do outline
        on_screen_text = []
        hook = outline.get("hook", "")
        angle = outline.get("angle", "")
        if hook:
            on_screen_text.append(OnScreenText(
                text_id="t1",
                text=hook[:100],
                start_ms=0,
                duration_ms=5000,
                position="top",
                style="highlight",
            ))
        if angle:
            on_screen_text.append(OnScreenText(
                text_id="t2",
                text=angle[:100],
                start_ms=5000,
                duration_ms=10000,
                position="center",
                style="default",
            ))

        # Reconstruir claim_sources
        claim_sources = []
        for cs in citations:
            claim_sources.append(ClaimSource(
                claim=cs.get("claim", ""),
                source_url=cs.get("source_url"),
                source_title=cs.get("source_title"),
                source_type=cs.get("source_type", "other"),
                verified=cs.get("verified", False),
                confidence=cs.get("confidence", 0.5),
            ))

        script_v1 = ScriptV1(
            trace_id=uuid4(),
            project_id=project_id,
            revision=project.revision,
            narration_segments=narration_segments,
            on_screen_text=on_screen_text,
            title=outline.get("hook", "Sem título")[:150],
            caption=script_model.script_text[:2200],
            hashtags=outline.get("hashtags", []),
            claim_sources=claim_sources,
            duration_estimate_seconds=script_model.duration_estimate_s,
        )

    # Usar o Storyboarder agent
    from backend.app.agents.storyboarder import Storyboarder
    storyboarder = Storyboarder()
    storyboard = await storyboarder.create_storyboard(script_v1)

    # Persistir storyboard no banco
    async with get_db_context() as db:
        project = await db.get(VideoProject, project_id)
        if not project:
            raise ValueError(f"Projeto {project_id} não encontrado")

        # Salvar cenas uma única vez por projeto/revisão.
        from backend.app.db.models import StoryboardScene
        existing_scenes = (await db.execute(
            select(StoryboardScene).where(
                StoryboardScene.project_id == project_id,
                StoryboardScene.revision == project.revision,
            )
        )).scalars().all()
        if existing_scenes:
            return StoryboardResult(scenes_count=len(existing_scenes))

        for scene in storyboard.scenes:
            visual_kind_value = scene.visual_kind.value if hasattr(scene.visual_kind, 'value') else str(scene.visual_kind)
            scene_model = StoryboardScene(
                project_id=project_id,
                revision=project.revision,
                order_index=scene.order,
                start_ms=scene.start_ms,
                duration_ms=scene.duration_ms,
                visual_kind=visual_kind_value,
                prompt=scene.visual_prompt,
            )
            db.add(scene_model)

        project.state = "STORYBOARDED"
        await db.commit()

    return StoryboardResult(scenes_count=len(storyboard.scenes))


def generate_assets_use_case(project_id: UUID) -> AssetsResult:
    """Gera assets (imagens, áudio) para o storyboard."""
    import asyncio
    return asyncio.run(_generate_assets_async(project_id))


async def _generate_assets_async(project_id: UUID) -> AssetsResult:
    factory = get_provider_factory()
    image_provider = factory.get_image_provider()
    speech_provider = factory.get_speech_provider()
    asset_store = factory.get_asset_store()

    from backend.app.domain.enums import VisualKind, MediaAssetKind

    async with get_db_context() as db:
        project = await db.get(VideoProject, project_id)
        if not project:
            raise ValueError(f"Projeto {project_id} não encontrado")

        # Buscar cenas como ORM objects para poder atualizar
        from sqlalchemy import select
        result = await db.execute(
            select(StoryboardScene).where(
                StoryboardScene.project_id == project_id,
                StoryboardScene.revision == project.revision,
            ).order_by(StoryboardScene.order_index)
        )
        scenes = result.scalars().all()

        # Buscar script para obter segmentos de narração
        result = await db.execute(
            select(Script).where(
                Script.project_id == project_id,
            ).order_by(Script.created_at.desc())
        )
        script_model = result.scalars().first()

        assets_created = 0

        # 1. Gerar imagens para cenas visuais
        for scene in scenes:
            if scene.asset_id:
                continue
            if scene.visual_kind in (VisualKind.LOCAL_AI_IMAGE, VisualKind.ORIGINAL_MOTION_GRAPHIC, VisualKind.TEXT_CARD):
                from backend.app.providers.images.base import ImageSpec
                spec = ImageSpec(
                    prompt=scene.prompt or "",
                    width=1080,
                    height=1920,
                    metadata={"scene_id": str(scene.id), "project_id": str(project_id)},
                )
                result_img = await image_provider.generate_image(spec)
                asset_id = uuid4()
                asset_metadata = await asset_store.put(
                    result_img.image_path,
                    asset_id=asset_id,
                    kind="image",
                    metadata={
                        "provider": result_img.provider,
                        "model": result_img.model,
                        "license_ref": result_img.license_ref,
                        "owner_project_id": str(project_id),
                        "scene_id": str(scene.id),
                    },
                )

                from backend.app.db.models import MediaAsset
                media_asset = MediaAsset(
                    id=asset_id,
                    owner_project_id=project_id,
                    kind=MediaAssetKind.IMAGE,
                    uri=str(result_img.image_path),
                    sha256=result_img.sha256,
                    mime=result_img.mime_type,
                    width=result_img.width,
                    height=result_img.height,
                    duration_ms=None,
                    provider=result_img.provider,
                    model=result_img.model,
                    license_ref=result_img.license_ref,
                )
                db.add(media_asset)

                scene.asset_id = asset_id
                assets_created += 1

        # 2. Gerar áudio de narração (Etapa 5 - Piper TTS)
        if script_model and script_model.script_text and not project.audio_asset_id:
            # Usar todo o texto do script para narração
            speech_spec = SpeechSpec(
                text=script_model.script_text,
                voice="default",  # Usará voz padrão do provider
                language="pt-BR",
                speed=1.0,
                pitch=1.0,
                output_format="wav",
            )

            speech_result = await speech_provider.synthesize(speech_spec)

            # Salvar áudio como asset
            audio_asset_id = uuid4()
            await asset_store.put(
                speech_result.audio_path,
                asset_id=audio_asset_id,
                kind="audio",
                metadata={
                    "provider": speech_result.provider,
                    "model": speech_result.model,
                    "license_ref": speech_result.license_ref,
                    "owner_project_id": str(project_id),
                    "duration_ms": speech_result.duration_ms,
                    "sample_rate": speech_result.sample_rate,
                },
            )

            audio_asset = MediaAsset(
                id=audio_asset_id,
                owner_project_id=project_id,
                kind=MediaAssetKind.AUDIO,
                uri=str(speech_result.audio_path),
                sha256=speech_result.sha256,
                mime=speech_result.mime_type,
                width=None,
                height=None,
                duration_ms=speech_result.duration_ms,
                provider=speech_result.provider,
                model=speech_result.model,
                license_ref=speech_result.license_ref,
            )
            db.add(audio_asset)
            assets_created += 1

            # Guardar caminho do áudio para uso no rendering
            project.audio_asset_id = audio_asset_id

        # 3. Gerar legendas (SRT/ASS) a partir dos segmentos de narração
        if script_model and not project.subtitle_asset_id:
            # Reconstruir segmentos de narração do outline_json
            outline = script_model.outline_json or {}
            key_claims = outline.get("key_claims", [])
            narration_segments = []

            if key_claims:
                # Dividir duração total entre as claims
                total_duration = int(round(script_model.duration_estimate_s * 1000))
                per_segment = total_duration // max(1, len(key_claims))
                for i, claim in enumerate(key_claims):
                    narration_segments.append({
                        "text": claim,
                        "duration_ms": per_segment,
                    })
            else:
                narration_segments.append({
                    "text": script_model.script_text[:500],
                    "duration_ms": int(round(script_model.duration_estimate_s * 1000)),
                })

            # Gerar legendas
            subtitle_config = SubtitleConfig(format="srt")
            subtitle_gen = SubtitleGenerator(subtitle_config)
            subtitle_segments = SubtitleGenerator.create_segments_from_narration(narration_segments)

            subtitle_dir = Path(get_settings().LOCAL_STORAGE_ROOT) / "assets" / "subtitles"
            subtitle_dir.mkdir(parents=True, exist_ok=True)
            subtitle_path = subtitle_dir / f"subtitle_{project_id}_{project.revision}.srt"
            subtitle_gen.generate(subtitle_segments, subtitle_path)

            # Salvar legenda como asset
            subtitle_asset_id = uuid4()
            await asset_store.put(
                subtitle_path,
                asset_id=subtitle_asset_id,
                kind="subtitle",
                metadata={
                    "format": "srt",
                    "owner_project_id": str(project_id),
                    "segments": len(subtitle_segments),
                },
            )

            subtitle_asset = MediaAsset(
                id=subtitle_asset_id,
                owner_project_id=project_id,
                kind=MediaAssetKind.SUBTITLE,
                uri=str(subtitle_path),
                sha256=hashlib.sha256(subtitle_path.read_bytes()).hexdigest(),
                mime="text/srt",
                width=None,
                height=None,
                duration_ms=None,
                provider="subtitle_generator",
                model="srt",
                license_ref="CC0",
            )
            db.add(subtitle_asset)
            project.subtitle_asset_id = subtitle_asset_id
            assets_created += 1

        project.state = VideoState.GENERATING_ASSETS.value
        await db.commit()

        return AssetsResult(assets_count=assets_created)


def render_video_use_case(project_id: UUID) -> RenderResult:
    """Renderiza vídeo final com FFmpeg."""
    import asyncio
    return asyncio.run(_render_video_async(project_id))


async def _render_video_async(project_id: UUID) -> RenderResult:
    """Renderiza vídeo real usando FFmpeg com assets, áudio e legendas."""
    async with get_db_context() as db:
        project = await db.get(VideoProject, project_id)
        if not project:
            raise ValueError(f"Projeto {project_id} não encontrado")

        # Buscar cenas com assets
        from sqlalchemy import select
        from backend.app.db.models import StoryboardScene, MediaAsset
        result = await db.execute(
            select(StoryboardScene).where(
                StoryboardScene.project_id == project_id,
                StoryboardScene.revision == project.revision,
            ).order_by(StoryboardScene.order_index)
        )
        scenes = result.scalars().all()

        # Coletar arquivos de imagem das cenas
        scene_files = []
        for scene in scenes:
            if scene.asset_id:
                asset = await db.get(MediaAsset, scene.asset_id)
                if asset and asset.uri:
                    scene_files.append(Path(asset.uri))

        if not scene_files:
            raise ValueError("Nenhuma cena com asset de imagem encontrada para renderização")

        # Buscar áudio de narração
        audio_path = None
        if project.audio_asset_id:
            audio_asset = await db.get(MediaAsset, project.audio_asset_id)
            if audio_asset and audio_asset.uri:
                audio_path = Path(audio_asset.uri)

        if not audio_path or not audio_path.exists():
            raise ValueError("Asset de áudio não encontrado para renderização")

        # Buscar legenda
        subtitle_path = None
        if project.subtitle_asset_id:
            subtitle_asset = await db.get(MediaAsset, project.subtitle_asset_id)
            if subtitle_asset and subtitle_asset.uri:
                subtitle_path = Path(subtitle_asset.uri)

        project.state = VideoState.RENDERING.value
        await db.commit()

    # Renderizar com FFmpeg
    renderer = FFmpegRenderer(
        config=RenderConfig(
            target_duration_ms=project.target_duration_s * 1000,
            force_cpu=True,  # Forçar CPU no Windows por enquanto
        )
    )

    try:
        render_result = await renderer.render_video(
            scene_files=scene_files,
            audio_path=audio_path,
            subtitle_path=subtitle_path,
            thumbnail_time_ms=1000,
            output_id=f"{project_id}_r{project.revision}",
        )

        # Persistir os artefatos do próprio projeto; nunca escolher o arquivo
        # mais recente de outro projeto durante retry ou execução paralela.
        from backend.app.db.models import MediaAssetKind
        async with get_db_context() as db:
            project = await db.get(VideoProject, project_id)
            if not project:
                raise ValueError(f"Projeto {project_id} não encontrado após renderização")

            artifact_specs = (
                (MediaAssetKind.VIDEO_CLIP, render_result.video_path, "video/mp4", render_result.duration_ms),
                (MediaAssetKind.THUMBNAIL, render_result.thumbnail_path, "image/jpeg", None),
            )
            for kind, path, mime, duration_ms in artifact_specs:
                existing_asset = (await db.execute(
                    select(MediaAsset).where(
                        MediaAsset.owner_project_id == project_id,
                        MediaAsset.kind == kind,
                    )
                )).scalars().first()
                values = {
                    "uri": str(path),
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "mime": mime,
                    "duration_ms": duration_ms,
                    "provider": "ffmpeg",
                    "model": "local-ffmpeg",
                    "license_ref": "original",
                }
                if existing_asset:
                    for key, value in values.items():
                        setattr(existing_asset, key, value)
                else:
                    db.add(MediaAsset(
                        owner_project_id=project_id,
                        kind=kind,
                        width=render_result.width,
                        height=render_result.height,
                        **values,
                    ))

            project.video_hash = render_result.sha256
            project.quality_passed = None
            project.quality_report_json = {}
            project.state = VideoState.RENDERING.value
            await db.commit()

        return RenderResult(
            video_path=str(render_result.video_path),
            duration_ms=render_result.duration_ms,
        )
    finally:
        await renderer.close()


def quality_check_use_case(project_id: UUID) -> QualityResult:
    """Executa verificação de qualidade do vídeo renderizado com ffprobe real."""
    import asyncio
    return asyncio.run(_quality_check_async(project_id))


async def _quality_check_async(project_id: UUID) -> QualityResult:
    from backend.app.domain.policies.quality import quality_policy
    from backend.app.render.ffmpeg import FFmpegRenderer, RenderConfig

    async with get_db_context() as db:
        project = await db.get(VideoProject, project_id)
        if not project:
            raise ValueError(f"Projeto {project_id} não encontrado")

        if not project.video_hash:
            raise ValueError("Vídeo não renderizado ainda (sem video_hash)")

        # Buscar somente o vídeo vinculado ao projeto e ao hash aprovado para QA.
        from backend.app.db.models import MediaAsset, MediaAssetKind
        result = await db.execute(
            select(MediaAsset).where(
                MediaAsset.owner_project_id == project_id,
                MediaAsset.sha256 == project.video_hash,
                MediaAsset.kind == MediaAssetKind.VIDEO_CLIP,
            )
        )
        video_asset = result.scalar_one_or_none()
        if not video_asset or not video_asset.uri:
            raise ValueError("Arquivo de vídeo renderizado não encontrado para este projeto")
        video_path = Path(video_asset.uri)
        if not video_path.is_file():
            raise ValueError(f"Arquivo de vídeo não existe: {video_path}")

        subtitle_path = None
        if project.subtitle_asset_id:
            subtitle_asset = await db.get(MediaAsset, project.subtitle_asset_id)
            if subtitle_asset:
                subtitle_path = str(subtitle_asset.uri)

        # Validar com ffprobe real. Falhas de inspeção não são substituídas por
        # metadados presumidos da configuração.
        renderer = FFmpegRenderer(config=RenderConfig())
        try:
            video_info = await renderer._probe_video(video_path)
        finally:
            await renderer.close()

        report = quality_policy.run_all_checks(
            width=video_info["width"],
            height=video_info["height"],
            duration_seconds=video_info["duration_ms"] / 1000.0,
            video_codec=video_info["video_codec"],
            audio_codec=video_info["audio_codec"] or "none",
            has_audio=video_info["has_audio"],
            audio_bitrate_kbps=video_info.get("audio_bitrate_kbps"),
            file_size_bytes=video_path.stat().st_size,
            ffprobe_ok=True,
            has_safe_margins=True,
            subtitle_file=subtitle_path,
        )

        project.quality_passed = report.passed
        project.quality_report_json = {
            "passed": report.passed,
            "checks": [check.value for check in report.checks_performed],
            "issues": [
                {
                    "check": issue.check.value,
                    "severity": issue.severity.value,
                    "message": issue.message,
                    "expected": issue.expected,
                    "actual": issue.actual,
                }
                for issue in report.issues
            ],
            "warnings": report.warnings,
            "video_asset_id": str(video_asset.id),
            "duration_ms": video_info["duration_ms"],
            "width": video_info["width"],
            "height": video_info["height"],
        }
        project.state = (
            VideoState.QUALITY_CHECK.value if report.passed
            else VideoState.FAILED_RETRYABLE.value
        )
        await db.commit()

        return QualityResult(
            passed=report.passed,
            issues=[i.message for i in report.blocking_issues],
        )


async def record_approval_decision(decision: Any) -> None:
    """Persiste uma decisão humana de forma idempotente e vinculada ao hash."""
    from backend.app.db.models import ApprovalDecision, ApprovalDecisionEnum, ApprovalRequest

    if decision.action not in {"approve", "reject", "request_revision"}:
        raise ValueError(f"Ação de aprovação inválida: {decision.action}")

    async with get_db_context() as db:
        approval = await db.get(ApprovalRequest, decision.approval_id)
        if not approval:
            raise ValueError(f"Solicitação de aprovação {decision.approval_id} não encontrada")
        project = await db.get(VideoProject, approval.project_id)
        if not project:
            raise ValueError(f"Projeto {approval.project_id} não encontrado")
        if (
            approval.revision != project.revision
            or approval.video_sha256 != project.video_hash
        ):
            approval.status = "invalidated"
            await db.commit()
            raise ValueError("A decisão não corresponde à revisão e ao hash atuais")

        existing = (await db.execute(
            select(ApprovalDecision).where(ApprovalDecision.approval_id == approval.id)
        )).scalar_one_or_none()
        if existing:
            existing_action = getattr(existing.action, "value", existing.action)
            if existing_action != decision.action:
                raise ValueError("A solicitação já possui uma decisão diferente")
        else:
            db.add(ApprovalDecision(
                approval_id=approval.id,
                actor_id=decision.actor_id,
                action=ApprovalDecisionEnum(decision.action),
                feedback=decision.feedback,
                decided_at=datetime.fromisoformat(decision.decided_at),
            ))

        states = {
            "approve": ("approved", VideoState.APPROVED.value),
            "reject": ("rejected", VideoState.REJECTED.value),
            "request_revision": ("revision_requested", VideoState.REVISION_REQUESTED.value),
        }
        approval.status, target_state = states[decision.action]
        current_state = getattr(project.state, "value", project.state)
        if current_state != VideoState.READY_FOR_MANUAL_POST.value:
            project.state = target_state
        await db.commit()


def request_approval_use_case(project_id: UUID) -> ApprovalResult:
    """Solicita aprovação humana via Telegram (ou mock)."""
    import asyncio
    return asyncio.run(_request_approval_async(project_id))


async def _request_approval_async(project_id: UUID) -> ApprovalResult:
    from backend.app.core.config import get_settings
    from backend.app.db.models import MediaAsset, MediaAssetKind

    # ─── Buscar dados reais do projeto ───
    video_path: Path | None = None
    thumbnail_path: Path | None = None
    caption = ""
    hashtags: list[str] = []
    title = "Vídeo"
    niche = "geral"
    sources_summary = ""
    resolved_status = "pending"

    async with get_db_context() as db:
        project = await db.get(VideoProject, project_id)
        if not project:
            raise ValueError(f"Projeto {project_id} não encontrado")

        result = await db.execute(
            select(MediaAsset).where(
                MediaAsset.owner_project_id == project_id,
                MediaAsset.sha256 == project.video_hash,
                MediaAsset.kind == MediaAssetKind.VIDEO_CLIP,
            )
        )
        video_asset = result.scalar_one_or_none()
        if not video_asset or not video_asset.uri:
            raise ValueError("Vídeo do projeto não encontrado para solicitar aprovação")
        video_path = Path(video_asset.uri)

        # Buscar thumbnail
        result = await db.execute(
            select(MediaAsset).where(
                MediaAsset.owner_project_id == project_id,
                MediaAsset.kind == MediaAssetKind.THUMBNAIL,
            )
        )
        thumb_asset = result.scalar_one_or_none()
        if thumb_asset and thumb_asset.uri:
            thumbnail_path = Path(thumb_asset.uri)

        # Buscar script para legenda e título
        result = await db.execute(
            select(Script).where(Script.project_id == project_id)
            .order_by(Script.created_at.desc())
        )
        script_model = result.scalars().first()

        if script_model:
            outline = script_model.outline_json or {}
            caption = outline.get("angle", "") or script_model.script_text[:500]
            hashtags = outline.get("hashtags", [])
            title = outline.get("hook", "Vídeo")[:150]

        # Buscar nicho do cluster
        # Busca explícita: lazy load de relacionamentos não funciona em sessão async
        candidate = await db.get(ContentCandidate, project.candidate_id) if project.candidate_id else None
        cluster = await db.get(TrendCluster, candidate.cluster_id) if candidate and candidate.cluster_id else None
        if cluster:
            sources_summary = f"Cluster: {cluster.title}"
            niche_id = getattr(cluster, "niche_id", None)
            if niche_id:
                from backend.app.db.models import Niche
                niche_model = await db.get(Niche, niche_id)
                if niche_model:
                    niche = niche_model.slug

        if not project.video_hash or project.quality_passed is not True:
            raise ValueError("Somente vídeos que passaram no QA podem ser enviados para aprovação")

        from backend.app.db.models import ApprovalRequest
        approval = (await db.execute(
            select(ApprovalRequest).where(
                ApprovalRequest.project_id == project_id,
                ApprovalRequest.revision == project.revision,
            )
        )).scalar_one_or_none()
        if approval:
            if approval.video_sha256 != project.video_hash:
                raise ValueError("A aprovação existente pertence a outro hash de vídeo")
            approval_id = approval.id
            resolved_status = approval.status
            if resolved_status not in {"pending", "approved", "rejected", "revision_requested"}:
                raise ValueError(f"Estado de aprovação não suportado: {resolved_status}")
            terminal_states = {
                "approved": VideoState.APPROVED.value,
                "rejected": VideoState.REJECTED.value,
                "revision_requested": VideoState.REVISION_REQUESTED.value,
            }
            if resolved_status in terminal_states:
                current_state = getattr(project.state, "value", project.state)
                if current_state != VideoState.READY_FOR_MANUAL_POST.value:
                    project.state = terminal_states[resolved_status]
        else:
            approval_id = uuid4()
            approval = ApprovalRequest(
                id=approval_id,
                project_id=project_id,
                revision=project.revision,
                video_sha256=project.video_hash,
                status="pending",
            )
            db.add(approval)
        if resolved_status == "pending":
            project.state = VideoState.PENDING_APPROVAL.value
        await db.commit()

    if resolved_status != "pending":
        if (
            resolved_status == "approved"
            and getattr(project.state, "value", project.state) != VideoState.READY_FOR_MANUAL_POST.value
        ):
            # A decisão já foi persistida; recuperar apenas a exportação perdida.
            export_result = await _export_package_async(project_id)
            if get_settings().TELEGRAM_ENABLED:
                approval_provider = get_provider_factory().get_approval_provider()
                if hasattr(approval_provider, "send_export_notification"):
                    await approval_provider.send_export_notification(project_id, export_result.export_path)
        return ApprovalResult(approval_id=approval_id)

    # ─── Enviar para aprovação ───
    approval_provider = get_provider_factory().get_approval_provider()
    from backend.app.providers.approvals.base import ApprovalRequest as ApprovalReq
    if getattr(approval_provider, "provider_name", "") == "mock":
        raise RuntimeError(
            "O MockApprovalProvider não pode aprovar automaticamente na rotina diária. "
            "Configure Telegram ou retome a aprovação manualmente."
        )

    sent = await approval_provider.send_for_approval(ApprovalReq(
        approval_id=approval_id,
        project_id=project_id,
        revision=project.revision,
        video_path=video_path or Path("/nonexistent"),
        thumbnail_path=thumbnail_path,
        title=title,
        niche=niche,
        duration_seconds=project.target_duration_s,
        caption=caption,
        hashtags=hashtags,
        sources_summary=sources_summary or "N/A",
        license_warnings=[],
        trace_id=str(project_id),
    ))

    if not sent:
        logger.error("Falha ao enviar solicitação de aprovação", extra={"project_id": str(project_id)})
        async with get_db_context() as db:
            project = await db.get(VideoProject, project_id)
            if project:
                project.state = VideoState.QUALITY_CHECK.value
                await db.commit()
        raise RuntimeError("Falha ao enviar para aprovação")

    decision = await approval_provider.wait_for_decision(
        approval_id,
        timeout_seconds=get_settings().APPROVAL_WAIT_TIMEOUT_SECONDS,
    )

    if not decision or decision.action in {"timeout", "cancel"}:
        # Continua pendente; nunca interpretar timeout/cancelamento como aceite.
        return ApprovalResult(approval_id=approval_id)

    await record_approval_decision(decision)

    if decision.action == "approve":
        export_result = await _export_package_async(project_id)
        if get_settings().TELEGRAM_ENABLED and hasattr(approval_provider, "send_export_notification"):
            await approval_provider.send_export_notification(project_id, export_result.export_path)
        logger.info("Vídeo aprovado e exportado", extra={
            "project_id": str(project_id),
            "export_path": export_result.export_path,
        })

    return ApprovalResult(approval_id=approval_id)


def export_package_use_case(project_id: UUID) -> ExportResult:
    """Exporta pacote para publicação assistida."""
    import asyncio
    return asyncio.run(_export_package_async(project_id))


async def _export_package_async(project_id: UUID) -> ExportResult:
    factory = get_provider_factory()
    publisher = factory.get_publisher()

    from backend.app.core.config import get_settings
    from backend.app.db.models import MediaAsset, MediaAssetKind

    # ─── Buscar dados reais ───
    video_path: Path | None = None
    thumbnail_path: Path | None = None
    caption = ""
    hashtags: list[str] = []

    async with get_db_context() as db:
        project = await db.get(VideoProject, project_id)
        if not project:
            raise ValueError(f"Projeto {project_id} não encontrado")

        from backend.app.db.models import ApprovalRequest, PublicationJob, PublicationStatusEnum
        existing_export = (await db.execute(
            select(PublicationJob).where(
                PublicationJob.project_id == project_id,
                PublicationJob.revision == project.revision,
                PublicationJob.destination == "tiktok",
            )
        )).scalar_one_or_none()
        if existing_export and existing_export.status == PublicationStatusEnum.EXPORTED:
            if existing_export.exported_path and Path(existing_export.exported_path).is_dir():
                return ExportResult(export_path=existing_export.exported_path)

        approval = (await db.execute(
            select(ApprovalRequest).where(
                ApprovalRequest.project_id == project_id,
                ApprovalRequest.revision == project.revision,
                ApprovalRequest.video_sha256 == project.video_hash,
                ApprovalRequest.status == "approved",
            )
        )).scalar_one_or_none()
        if not approval or getattr(project.state, "value", project.state) != VideoState.APPROVED.value:
            raise PermissionError("Exportação exige aprovação humana da revisão e do hash atuais")

        result = await db.execute(
            select(MediaAsset).where(
                MediaAsset.owner_project_id == project_id,
                MediaAsset.sha256 == project.video_hash,
                MediaAsset.kind == MediaAssetKind.VIDEO_CLIP,
            )
        )
        video_asset = result.scalar_one_or_none()
        if not video_asset or not video_asset.uri:
            raise ValueError("Vídeo do projeto não encontrado para exportação")
        video_path = Path(video_asset.uri)

        # Buscar thumbnail
        result = await db.execute(
            select(MediaAsset).where(
                MediaAsset.owner_project_id == project_id,
                MediaAsset.kind == MediaAssetKind.THUMBNAIL,
            )
        )
        thumb_asset = result.scalar_one_or_none()
        if thumb_asset and thumb_asset.uri:
            thumbnail_path = Path(thumb_asset.uri)

        # Buscar legenda do script
        result = await db.execute(
            select(Script).where(Script.project_id == project_id)
            .order_by(Script.created_at.desc())
        )
        script_model = result.scalars().first()

        if script_model:
            outline = script_model.outline_json or {}
            caption = outline.get("angle", "") or script_model.script_text[:500]
            hashtags = outline.get("hashtags", [])

    if not video_path or not video_path.exists():
        raise ValueError(f"Arquivo de vídeo não encontrado para exportação: {project_id}")

    # ─── Criar pacote de publicação ───
    from backend.app.providers.publishing.base import PublicationPackage

    export_dir = Path(get_settings().LOCAL_STORAGE_ROOT) / "exports" / str(project_id)
    export_dir.mkdir(parents=True, exist_ok=True)

    package = PublicationPackage(
        project_id=project_id,
        revision=project.revision,
        video_path=video_path,
        thumbnail_path=thumbnail_path,
        caption=caption,
        hashtags=hashtags,
        privacy_settings={},
        export_dir=export_dir,
        metadata={
            "video_hash": project.video_hash,
            "target_duration_s": project.target_duration_s,
        },
    )

    result = await publisher.prepare_package(package)

    if result.success:
        async with get_db_context() as db:
            from backend.app.db.models import (
                PublicationJob,
                PublicationModeEnum,
                PublicationStatusEnum,
            )
            project = await db.get(VideoProject, project_id)
            if not project:
                raise ValueError(f"Projeto {project_id} não encontrado após exportação")

            pub_job = (await db.execute(
                select(PublicationJob).where(
                    PublicationJob.project_id == project_id,
                    PublicationJob.revision == project.revision,
                    PublicationJob.destination == "tiktok",
                )
            )).scalar_one_or_none()
            if not pub_job:
                pub_job = PublicationJob(
                    project_id=project_id,
                    revision=project.revision,
                    destination="tiktok",
                    mode=PublicationModeEnum.ASSISTED,
                )
                db.add(pub_job)
            pub_job.status = PublicationStatusEnum.EXPORTED
            pub_job.exported_path = result.export_path
            project.state = VideoState.READY_FOR_MANUAL_POST.value
            await db.commit()

        return ExportResult(export_path=result.export_path or "")
    else:
        raise RuntimeError(f"Falha na exportação: {result.error}")


def run_daily_pipeline_use_case() -> DailyPipelineResult:
    """Executa pipeline diário completo: descoberta -> scoring -> até 2 candidatos."""
    import asyncio
    return asyncio.run(_run_daily_pipeline_async())


async def _run_daily_pipeline_async(*, run_discovery: bool = True) -> DailyPipelineResult:
    """Descobre, ranqueia e processa candidatos respeitando o limite do dia local."""
    import json
    import os
    import tempfile
    import time
    from datetime import timedelta

    settings = get_settings()
    timezone_policy = TimezonePolicy(settings.APP_TIMEZONE)
    local_date = timezone_policy.today_local()
    started = time.perf_counter()
    root = Path(settings.LOCAL_STORAGE_ROOT)
    report_dir = root / "reports"
    report_path = report_dir / f"daily-{local_date.isoformat()}.json"
    report_dir.mkdir(parents=True, exist_ok=True)
    daily_key = f"daily:{local_date.isoformat()}:pipeline"
    recovery_cutoff = datetime.now(timezone.utc) - timedelta(
        minutes=settings.SCHEDULER_STALE_JOB_MINUTES
    )

    async with get_db_context() as db:
        daily_job = (await db.execute(
            select(Job).where(Job.idempotency_key == daily_key)
        )).scalar_one_or_none()
        if daily_job and getattr(daily_job.status, "value", daily_job.status) == "completed":
            if report_path.is_file():
                try:
                    stored = json.loads(report_path.read_text(encoding="utf-8"))
                    result_data = {
                        key: stored[key]
                        for key in (
                            "candidates_processed", "local_date", "status", "candidates_created",
                            "candidates_succeeded", "candidates_failed", "recovered_jobs",
                            "duration_ms", "report_path", "errors",
                        )
                        if key in stored
                    }
                    return DailyPipelineResult(**result_data)
                except (OSError, ValueError, TypeError):
                    logger.warning("Relatório diário persistido inválido; refazendo coleta", extra={
                        "local_date": local_date.isoformat(),
                    })
        if not daily_job:
            daily_job = Job(
                kind=JobKindEnum.DISCOVERY,
                status=JobStatusEnum.PENDING,
                idempotency_key=daily_key,
                max_attempts=3,
                context_json={},
            )
            db.add(daily_job)
            await db.flush()
        elif daily_job.attempts >= daily_job.max_attempts:
            raise RuntimeError("Limite de tentativas da rotina diária atingido")
        daily_job.status = JobStatusEnum.RUNNING
        daily_job.attempts += 1
        daily_job.started_at = datetime.now(timezone.utc)
        daily_job.finished_at = None
        await db.commit()

    errors: list[str] = []
    if run_discovery:
        try:
            discovery_result = await _run_discovery_async()
            errors.extend(discovery_result.errors)
            logger.info("Descoberta diária concluída", extra={
                "trends_found": discovery_result.trends_found,
                "local_date": local_date.isoformat(),
            })
        except Exception as exc:
            logger.exception("Descoberta diária falhou")
            errors.append(f"discovery: {type(exc).__name__}: {exc}")

    # Recuperar jobs abandonados. Mantemos a etapa na chave de idempotência;
    # os use cases retomam a partir do último artefato persistido.
    recovered_jobs = 0
    async with get_db_context() as db:
        stale_jobs = (await db.execute(
            select(Job).where(
                Job.project_id.is_not(None),
                Job.status == JobStatusEnum.RUNNING,
                Job.started_at.is_not(None),
                Job.started_at < recovery_cutoff,
            )
        )).scalars().all()
        for job in stale_jobs:
            job.status = "retrying"
            job.error_type = "stale_job_recovered"
            job.finished_at = None
            recovered_jobs += 1
        await db.commit()

        quota = (await db.execute(
            select(DailyQuota).where(DailyQuota.local_date == local_date)
        )).scalar_one_or_none()
        quota_count = quota.candidates_created if quota else 0
        remaining = max(0, settings.APP_CANDIDATE_LIMIT_PER_DAY - quota_count)

        # Retomar trabalhos existentes primeiro; eles já consumiram quota.
        active_projects = (await db.execute(
            select(VideoProject)
            .join(ContentCandidate, VideoProject.candidate_id == ContentCandidate.id)
            .where(
                ContentCandidate.selected_for_date == local_date,
                VideoProject.state.not_in([
                    VideoState.READY_FOR_MANUAL_POST.value,
                    VideoState.REJECTED.value,
                    VideoState.FAILED_TERMINAL.value,
                    VideoState.PUBLISHED.value,
                    VideoState.MANUALLY_PUBLISHED.value,
                    VideoState.REVISION_REQUESTED.value,
                ]),
            )
            .order_by(ContentCandidate.score.desc(), ContentCandidate.created_at.asc())
        )).scalars().all()
        active_project_ids = [project.id for project in active_projects]

        # Não considerar clusters que já tenham candidato, nem reavaliar sem limite.
        candidate_clusters = select(ContentCandidate.cluster_id).distinct()
        cluster_query = (
            select(TrendCluster)
            .where(~TrendCluster.id.in_(candidate_clusters))
            .order_by(TrendCluster.created_at.desc())
            .limit(settings.DAILY_MAX_CLUSTERS_TO_SCORE)
        )
        clusters = list((await db.execute(cluster_query)).scalars().all()) if remaining else []

    candidate_ids: list[UUID] = []
    candidate_errors: dict[str, str] = {}
    for project_id in active_project_ids:
        async with get_db_context() as db:
            project = await db.get(VideoProject, project_id)
            if project:
                candidate_ids.append(project.candidate_id)

    if remaining and clusters:
        assessments: list[tuple[float, float, UUID, TrendAssessmentV1]] = []
        for cluster in clusters:
            try:
                evaluated = await assess_cluster_trends(cluster.id)
                if not evaluated:
                    continue
                best = max(evaluated, key=lambda item: (item.score, item.confidence))
                assessments.append((best.score, best.confidence, cluster.id, best))
            except Exception as exc:
                errors.append(f"scoring {cluster.id}: {type(exc).__name__}: {exc}")

        assessments.sort(key=lambda item: (item[0], item[1]), reverse=True)
        for _, _, cluster_id, assessment in assessments[:remaining]:
            try:
                scoring = await _score_trends_async(cluster_id, assessment=assessment)
                if scoring.candidates_created and scoring.top_candidate_id:
                    candidate_ids.append(scoring.top_candidate_id)
                elif scoring.error:
                    errors.append(f"selection {cluster_id}: {scoring.error}")
            except Exception as exc:
                errors.append(f"selection {cluster_id}: {type(exc).__name__}: {exc}")

    # Uma execução de pipeline por vez reduz pressão de CPU/FFmpeg e mantém
    # o limite diário alinhado à quota do banco.
    successes = 0
    failures = 0
    for candidate_id in candidate_ids[:settings.APP_CANDIDATE_LIMIT_PER_DAY]:
        try:
            async with get_db_context() as db:
                project = (await db.execute(
                    select(VideoProject)
                    .where(VideoProject.candidate_id == candidate_id)
                    .order_by(VideoProject.revision.desc())
                )).scalars().first()
            if not project:
                script_result = await _generate_script_async(candidate_id)
                project_id = script_result.project_id
            else:
                project_id = project.id

            async with get_db_context() as db:
                project = await db.get(VideoProject, project_id)
                if not project:
                    raise ValueError(f"Projeto {project_id} não encontrado")
                project_state = getattr(project.state, "value", project.state)
                has_script = (await db.execute(
                    select(Script.id).where(
                        Script.project_id == project_id,
                        Script.revision == project.revision,
                    )
                )).scalar_one_or_none()
                has_scenes = (await db.execute(
                    select(StoryboardScene.id).where(
                        StoryboardScene.project_id == project_id,
                        StoryboardScene.revision == project.revision,
                    ).limit(1)
                )).scalar_one_or_none()
                project_revision = project.revision
                candidate_id = project.candidate_id

            if project_state not in {
                VideoState.PENDING_APPROVAL.value,
                VideoState.APPROVED.value,
                VideoState.READY_FOR_MANUAL_POST.value,
                VideoState.REJECTED.value,
                VideoState.REVISION_REQUESTED.value,
            }:
                if await _ensure_pipeline_job(project_id, project_revision, "scripting"):
                    if not has_script:
                        await _generate_script_async(candidate_id)
                    await _complete_pipeline_job(project_id, project_revision, "scripting")

                if await _ensure_pipeline_job(project_id, project_revision, "storyboarding"):
                    if not has_scenes:
                        await _create_storyboard_async(project_id)
                    await _complete_pipeline_job(project_id, project_revision, "storyboarding")

                if await _ensure_pipeline_job(project_id, project_revision, "asset_generation"):
                    await _generate_assets_async(project_id)
                    await _complete_pipeline_job(project_id, project_revision, "asset_generation")

            if project_state not in {
                VideoState.PENDING_APPROVAL.value,
                VideoState.APPROVED.value,
                VideoState.READY_FOR_MANUAL_POST.value,
                VideoState.REJECTED.value,
            }:
                if await _ensure_pipeline_job(project_id, project_revision, "rendering"):
                    async with get_db_context() as db:
                        project = await db.get(VideoProject, project_id)
                        current_hash = project.video_hash if project else None
                        current_state = getattr(project.state, "value", project.state) if project else None
                    if not current_hash or current_state in {
                        VideoState.GENERATING_ASSETS.value,
                        VideoState.STORYBOARDED.value,
                        VideoState.REVISION_REQUESTED.value,
                    }:
                        await _render_video_async(project_id)
                    await _complete_pipeline_job(project_id, project_revision, "rendering")

                if await _ensure_pipeline_job(project_id, project_revision, "quality_check"):
                    async with get_db_context() as db:
                        project = await db.get(VideoProject, project_id)
                        qa_passed = project.quality_passed if project else False
                    if qa_passed is not True:
                        quality = await _quality_check_async(project_id)
                        if not quality.passed:
                            raise RuntimeError("QA reprovado: " + "; ".join(quality.issues))
                    await _complete_pipeline_job(project_id, project_revision, "quality_check")

            async with get_db_context() as db:
                project = await db.get(VideoProject, project_id)
                project_state = getattr(project.state, "value", project.state) if project else None
            if project_state in {
                VideoState.QUALITY_CHECK.value,
                VideoState.PENDING_APPROVAL.value,
                VideoState.APPROVED.value,
            }:
                if await _ensure_pipeline_job(project_id, project_revision, "telegram_notify"):
                    await _request_approval_async(project_id)
                    await _complete_pipeline_job(project_id, project_revision, "telegram_notify")
            successes += 1
        except Exception as exc:
            failures += 1
            candidate_errors[str(candidate_id)] = f"{type(exc).__name__}: {exc}"
            errors.append(f"candidate {candidate_id}: {type(exc).__name__}: {exc}")
            logger.exception("Falha no pipeline de candidato", extra={"candidate_id": str(candidate_id)})

    async with get_db_context() as db:
        daily_job = (await db.execute(
            select(Job).where(Job.idempotency_key == daily_key)
        )).scalar_one_or_none()
        if daily_job:
            daily_job.status = (
                JobStatusEnum.COMPLETED if failures == 0 else JobStatusEnum.FAILED
            )
            daily_job.finished_at = datetime.now(timezone.utc)
            daily_job.error_type = "candidate_failures" if failures else None

        quota = (await db.execute(
            select(DailyQuota).where(DailyQuota.local_date == local_date)
        )).scalar_one_or_none()
        candidates_created = quota.candidates_created if quota else 0

    duration_ms = int((time.perf_counter() - started) * 1000)
    created_this_run = max(0, candidates_created - quota_count)
    result = DailyPipelineResult(
        candidates_processed=len(candidate_ids),
        local_date=local_date.isoformat(),
        status="COMPLETED" if failures == 0 else "PARTIAL_FAILURE",
        candidates_created=created_this_run,
        candidates_succeeded=successes,
        candidates_failed=failures,
        recovered_jobs=recovered_jobs,
        duration_ms=duration_ms,
        report_path=str(report_path),
        errors=errors,
    )
    payload = {
        "candidates_processed": result.candidates_processed,
        "local_date": result.local_date,
        "status": result.status,
        "candidates_created": result.candidates_created,
        "candidates_succeeded": result.candidates_succeeded,
        "candidates_failed": result.candidates_failed,
        "recovered_jobs": result.recovered_jobs,
        "duration_ms": result.duration_ms,
        "report_path": result.report_path,
        "errors": result.errors,
        "discovery_errors": errors[:],
        "candidate_errors": candidate_errors,
        "candidate_ids": [str(item) for item in candidate_ids],
        "fixture_mode": settings.APP_ENV in {"test", "testing"},
    }
    fd, temporary_path = tempfile.mkstemp(prefix=f"daily-{local_date}-", suffix=".tmp", dir=report_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as report_file:
            json.dump(payload, report_file, ensure_ascii=False, indent=2)
            report_file.flush()
            os.fsync(report_file.fileno())
        os.replace(temporary_path, report_path)
    finally:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)

    async with get_db_context() as db:
        daily_job = (await db.execute(
            select(Job).where(Job.idempotency_key == daily_key)
        )).scalar_one_or_none()
        if daily_job:
            daily_job.context_json = payload
            await db.commit()

    return result


async def _ensure_pipeline_job(project_id: UUID, revision: int, kind: str) -> bool:
    from backend.app.db.models import JobKindEnum
    from backend.app.db import session as db_session_module

    idempotency_key = f"project:{project_id}:r{revision}:{kind}"
    async with db_session_module.get_db_context() as db:
        job = (await db.execute(
            select(Job).where(Job.idempotency_key == idempotency_key)
        )).scalar_one_or_none()
        if job and getattr(job.status, "value", job.status).lower() == "completed":
            return False
        if not job:
            job = Job(
                kind=JobKindEnum(kind),
                project_id=project_id,
                status=JobStatusEnum.PENDING,
                idempotency_key=idempotency_key,
                context_json={"project_id": str(project_id), "revision": revision, "step": kind},
            )
            db.add(job)
            await db.flush()
        elif job.attempts >= job.max_attempts:
            raise RuntimeError(f"Limite de tentativas atingido na etapa {kind} do projeto {project_id}")
        job.status = JobStatusEnum.RUNNING
        job.started_at = datetime.now(timezone.utc)
        job.finished_at = None
        job.attempts += 1
        await db.commit()
        return True


async def _complete_pipeline_job(project_id: UUID, revision: int, kind: str) -> None:
    from backend.app.db import session as db_session_module

    idempotency_key = f"project:{project_id}:r{revision}:{kind}"
    async with db_session_module.get_db_context() as db:
        job = (await db.execute(
            select(Job).where(Job.idempotency_key == idempotency_key)
        )).scalar_one_or_none()
        if job:
            job.status = JobStatusEnum.COMPLETED
            job.finished_at = datetime.now(timezone.utc)
            job.error_type = None
            await db.commit()


def cleanup_assets_use_case() -> CleanupResult:
    """Remove assets de projetos rejeitados antigos (política de retenção)."""
    import asyncio
    return asyncio.run(_cleanup_assets_async())


async def _cleanup_assets_async() -> CleanupResult:
    # TODO: Implementar limpeza baseada em política de retenção
    return CleanupResult(cleaned_count=0)