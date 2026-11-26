from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.app.application import use_cases
from backend.app.db import session as db_session_module
from backend.app.db.models import (
    ContentCandidate,
    DailyQuota,
    Job,
    JobKindEnum,
    JobStatusEnum,
    TrendCluster,
    VideoProject,
)
from backend.app.domain.policies.states import VideoState
from backend.app.workers.scheduler import DailyPipelineScheduler


@pytest.fixture
async def isolated_database(test_engine, test_settings, monkeypatch):
    factory = async_sessionmaker(test_engine, expire_on_commit=False)

    @asynccontextmanager
    async def session_context():
        async with factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    monkeypatch.setattr(use_cases, "get_db_context", session_context)
    monkeypatch.setattr(db_session_module, "get_db_context", session_context)
    monkeypatch.setattr("backend.app.workers.scheduler.get_settings", lambda: test_settings)
    return test_settings


@pytest.mark.asyncio
async def test_completed_pipeline_job_is_not_started_again(isolated_database):
    revision = 1
    kind = "rendering"

    async with db_session_module.get_db_context() as db:
        cluster = TrendCluster(cluster_key="completed-cluster", title="Completed fixture")
        candidate = ContentCandidate(
            cluster=cluster,
            score=50,
            confidence=0.5,
            rationale="fixture",
            selected_for_date=use_cases.TimezonePolicy("UTC").today_local(),
        )
        project = VideoProject(candidate=candidate, revision=revision, state=VideoState.SELECTED.value)
        db.add(project)
        await db.flush()
        key = f"project:{project.id}:r{revision}:{kind}"
        db.add(Job(
            kind=JobKindEnum.RENDERING,
            project_id=project.id,
            status=JobStatusEnum.COMPLETED,
            finished_at=datetime.now(UTC),
            started_at=datetime.now(UTC),
            attempts=1,
            max_attempts=3,
            idempotency_key=key,
            context_json={},
        ))

    should_run = await use_cases._ensure_pipeline_job(project.id, revision, kind)

    assert should_run is False
    async with db_session_module.get_db_context() as db:
        job = (await db.execute(select(Job).where(Job.idempotency_key == key))).scalar_one()
        assert job.status == JobStatusEnum.COMPLETED
        assert job.attempts == 1


@pytest.mark.asyncio
async def test_started_pipeline_job_can_be_recovered_when_stale(isolated_database, monkeypatch):
    now = datetime.now(UTC)
    cluster = TrendCluster(cluster_key="stale-cluster", title="Stale fixture")
    candidate = ContentCandidate(
        cluster=cluster,
        score=50,
        confidence=0.5,
        rationale="fixture",
        selected_for_date=use_cases.TimezonePolicy(isolated_database.APP_TIMEZONE).today_local(),
    )
    project = VideoProject(candidate=candidate, revision=1, state=VideoState.SELECTED.value)
    job = Job(
        kind=JobKindEnum.RENDERING,
        status=JobStatusEnum.RUNNING,
        attempts=1,
        max_attempts=3,
        started_at=now - timedelta(hours=2),
        idempotency_key=f"project:{candidate.id}:r1:rendering",
        context_json={},
    )

    async with db_session_module.get_db_context() as db:
        db.add(project)
        await db.flush()
        job.project_id = project.id
        job.idempotency_key = f"project:{project.id}:r1:rendering"
        db.add(job)

    scheduler = DailyPipelineScheduler(settings=isolated_database)

    async def capture_pipeline(*, run_discovery=True):
        assert run_discovery is False

    monkeypatch.setattr(scheduler, "_run_pipeline_locked", capture_pipeline)

    recovered = await scheduler.recover_interrupted_jobs()

    assert recovered == 1


@pytest.mark.asyncio
async def test_daily_pipeline_counts_only_candidates_created_in_this_run(isolated_database, monkeypatch, tmp_path):
    settings = isolated_database
    settings.LOCAL_STORAGE_ROOT = str(tmp_path)
    now_date = use_cases.TimezonePolicy(settings.APP_TIMEZONE).today_local()
    settings.APP_CANDIDATE_LIMIT_PER_DAY = 3
    cluster = TrendCluster(cluster_key="cluster", title="Fixture cluster")

    async with db_session_module.get_db_context() as db:
        quota = DailyQuota(local_date=now_date, candidates_created=1, source_calls_json={})
        db.add_all([quota, cluster])

    async def no_discovery():
        return use_cases.DiscoveryResult(
            trends_found=0,
            trends_new=0,
            trends_updated=0,
            clusters_created=0,
            duration_ms=0,
            errors=[],
        )

    async def assessments(_cluster_id):
        return []

    monkeypatch.setattr(use_cases, "_run_discovery_async", no_discovery)
    monkeypatch.setattr(use_cases, "assess_cluster_trends", assessments)
    result = await use_cases._run_daily_pipeline_async(run_discovery=True)

    assert result.status == "COMPLETED"
    assert result.candidates_created == 0
    assert result.candidates_processed == 0
