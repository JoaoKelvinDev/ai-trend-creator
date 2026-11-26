"""Scheduler local e opcional para a rotina diária."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from backend.app.core.config import get_settings
from backend.app.db.models import JobStatusEnum

logger = logging.getLogger(__name__)


class DailyPipelineScheduler:
    """Agenda uma execução diária; não depende de Redis nem Celery."""

    def __init__(self, settings=None) -> None:
        self._settings = settings or get_settings()
        self._scheduler: AsyncIOScheduler | None = None
        self._run_lock = asyncio.Lock()

    @property
    def running(self) -> bool:
        return bool(self._scheduler and self._scheduler.running)

    async def start(self) -> None:
        if not self._settings.SCHEDULER_ENABLED or self.running:
            return

        timezone = ZoneInfo(self._settings.APP_TIMEZONE)
        self._scheduler = AsyncIOScheduler(timezone=timezone)
        self._scheduler.add_job(
            self._run_pipeline,
            trigger=CronTrigger(
                hour=self._settings.SCHEDULER_DAILY_HOUR,
                minute=self._settings.SCHEDULER_DAILY_MINUTE,
                timezone=timezone,
            ),
            id="daily-pipeline",
            name="AI Trend Creator daily pipeline",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=self._settings.SCHEDULER_MISFIRE_GRACE_SECONDS,
        )
        self._scheduler.start()
        logger.info("Scheduler diário iniciado", extra={
            "timezone": self._settings.APP_TIMEZONE,
            "hour": self._settings.SCHEDULER_DAILY_HOUR,
            "minute": self._settings.SCHEDULER_DAILY_MINUTE,
        })

        if self._settings.SCHEDULER_RECOVER_ON_STARTUP:
            await self.recover_interrupted_jobs()
        if self._settings.SCHEDULER_CATCH_UP:
            await self.run_catch_up_if_due()

    async def _run_pipeline(self) -> None:
        async with self._run_lock:
            await self._run_pipeline_locked()

    async def _run_pipeline_locked(self, *, run_discovery: bool = True) -> None:
        from backend.app.application.use_cases import _run_daily_pipeline_async

        try:
            result = await _run_daily_pipeline_async(run_discovery=run_discovery)
            logger.info("Rotina diária concluída", extra={
                "local_date": result.local_date,
                "status": result.status,
                "candidates_created": result.candidates_created,
                "candidates_succeeded": result.candidates_succeeded,
                "candidates_failed": result.candidates_failed,
                "duration_ms": result.duration_ms,
            })
        except Exception:
            logger.exception("Rotina diária agendada falhou")

    async def recover_interrupted_jobs(self) -> int:
        """Executa recuperação de jobs antigos sem iniciar discovery novamente."""
        from backend.app.db.models import Job
        from backend.app.db import session as db_session_module
        from sqlalchemy import select

        cutoff = datetime.now(UTC) - timedelta(
            minutes=self._settings.SCHEDULER_STALE_JOB_MINUTES
        )
        async with db_session_module.get_db_context() as db:
            stale_count = (await db.execute(
                select(Job.id).where(
                    Job.project_id.is_not(None),
                    Job.status == JobStatusEnum.RUNNING,
                    Job.started_at.is_not(None),
                    Job.started_at < cutoff,
                )
            )).scalars().all()
        if stale_count:
            logger.info("Jobs interrompidos detectados", extra={"count": len(stale_count)})
            async with self._run_lock:
                await self._run_pipeline_locked(run_discovery=False)
        return len(stale_count)

    async def run_catch_up_if_due(self) -> None:
        """Executa a data local de hoje se o horário diário já passou."""
        from backend.app.domain.policies.quotas import TimezonePolicy
        from backend.app.db.models import Job
        from backend.app.db import session as db_session_module
        from sqlalchemy import select

        timezone = ZoneInfo(self._settings.APP_TIMEZONE)
        now = datetime.now(timezone)
        scheduled = now.replace(
            hour=self._settings.SCHEDULER_DAILY_HOUR,
            minute=self._settings.SCHEDULER_DAILY_MINUTE,
            second=0,
            microsecond=0,
        )
        if now < scheduled or now - scheduled > timedelta(
            seconds=self._settings.SCHEDULER_MISFIRE_GRACE_SECONDS
        ):
            return

        local_date = TimezonePolicy(self._settings.APP_TIMEZONE).today_local()
        key = f"daily:{local_date.isoformat()}:pipeline"
        async with db_session_module.get_db_context() as db:
            job = (await db.execute(
                select(Job).where(Job.idempotency_key == key)
            )).scalar_one_or_none()
        if not job or getattr(job.status, "value", job.status).lower() != "completed":
            async with self._run_lock:
                await self._run_pipeline_locked()

    async def shutdown(self) -> None:
        if self._scheduler and self._scheduler.running:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None
            logger.info("Scheduler diário encerrado")


# Scheduler configurado uma única vez por processo FastAPI.
daily_pipeline_scheduler = DailyPipelineScheduler()
