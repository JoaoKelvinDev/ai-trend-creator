"""Rotas para uso de quotas diárias."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import get_settings
from backend.app.db.models import DailyQuota
from backend.app.db.session import get_db_session
from backend.app.schemas.base import BaseSchema
from backend.app.domain.policies.quotas import DailyQuotaUsage, QuotaPolicy, TimezonePolicy

router = APIRouter(prefix="/quotas", tags=["quotas"])


class QuotaUsageResponse(BaseSchema):
    """Resposta de uso de quota."""
    local_date: str
    candidates_created: int
    candidates_remaining: int
    limit: int
    regenerations: dict[str, int]


@router.get("", response_model=QuotaUsageResponse)
async def get_quota_usage(
    db: AsyncSession = Depends(get_db_session),
) -> QuotaUsageResponse:
    """Retorna uso de quota do dia atual (fuso local)."""
    settings = get_settings()
    today = TimezonePolicy(settings.APP_TIMEZONE).today_local()
    quota = (await db.execute(
        select(DailyQuota).where(DailyQuota.local_date == today)
    )).scalar_one_or_none()
    usage = DailyQuotaUsage(
        local_date=today,
        candidates_created=quota.candidates_created if quota else 0,
        regenerations_used={},
    )
    policy = QuotaPolicy()
    return QuotaUsageResponse(
        local_date=today.isoformat(),
        candidates_created=usage.candidates_created,
        candidates_remaining=policy.get_remaining_candidates(usage),
        limit=policy.limits.daily_candidates,
        regenerations=usage.regenerations_used,
    )