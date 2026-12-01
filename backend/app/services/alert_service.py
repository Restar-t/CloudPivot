"""告警服务（M8.4）：落库 + 列表；外部 Webhook 可选（未启用）。"""
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.search_alert import Alert

logger = logging.getLogger(__name__)


async def emit_alert(db: AsyncSession, type_: str, detail: str) -> None:
    db.add(Alert(type=type_, detail=detail[:512]))
    await db.commit()
    logger.warning("alert emitted", extra={"alert_type": type_, "detail": detail[:120]})


async def list_alerts(db: AsyncSession, status: str | None = None, limit: int = 100) -> list[dict]:
    stmt = select(Alert).order_by(Alert.created_at.desc()).limit(limit)
    if status:
        stmt = stmt.where(Alert.status == status)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {"id": a.id, "type": a.type, "detail": a.detail, "status": a.status,
         "created_at": a.created_at}
        for a in rows
    ]
