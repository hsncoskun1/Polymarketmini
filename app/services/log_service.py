"""
Log Service — yapısal log kayıtlarını DB'ye yazar ve sorgular.

SystemLog → genel sistem olayları (INFO, WARNING, ERROR, CRITICAL)
TradeAuditLog → trade karar zinciri (signal → risk → order → fill → exit)

Kullanım:
    svc = get_log_service()
    await svc.write(session, level="INFO", category="trading", message="...")
    await svc.audit(session, stage="signal", action="evaluate", result="pass", ...)
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, List, Optional

from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.storage.models.log_event import SystemLog, TradeAuditLog

logger = logging.getLogger(__name__)


class LogService:
    """DB tabanlı yapısal log servisi."""

    # ------------------------------------------------------------------
    # SystemLog yazma
    # ------------------------------------------------------------------

    async def write(
        self,
        session:    AsyncSession,
        level:      str,            # DEBUG / INFO / WARNING / ERROR / CRITICAL
        message:    str,
        category:   str | None    = None,
        event_name: str | None    = None,
        context:    dict | None   = None,
    ) -> SystemLog:
        """Sistem log kaydı oluşturur."""
        log = SystemLog(
            level       = level.upper(),
            category    = category,
            event_name  = event_name,
            message     = message[:2000],
            context_json= json.dumps(context, default=str) if context else None,
        )
        session.add(log)
        await session.flush()
        return log

    # ------------------------------------------------------------------
    # TradeAuditLog yazma
    # ------------------------------------------------------------------

    async def audit(
        self,
        session:      AsyncSession,
        stage:        str,          # signal / risk / order / position / exit
        action:       str,          # evaluate / check / submit / open / close
        result:       str,          # pass / fail / info / skip
        related_type: str | None  = None,
        related_id:   str | None  = None,
        detail:       dict | None = None,
    ) -> TradeAuditLog:
        """Trade audit kaydı oluşturur."""
        entry = TradeAuditLog(
            stage        = stage,
            action       = action,
            result       = result,
            related_type = related_type,
            related_id   = str(related_id) if related_id else None,
            detail_json  = json.dumps(detail, default=str) if detail else None,
        )
        session.add(entry)
        await session.flush()
        return entry

    # ------------------------------------------------------------------
    # Sorgulama
    # ------------------------------------------------------------------

    async def query_system_logs(
        self,
        session:  AsyncSession,
        level:    str | None    = None,
        category: str | None    = None,
        limit:    int           = 100,
    ) -> List[SystemLog]:
        q = select(SystemLog).order_by(desc(SystemLog.created_at)).limit(limit)
        if level:
            q = q.where(SystemLog.level == level.upper())
        if category:
            q = q.where(SystemLog.category == category)
        result = await session.execute(q)
        return list(result.scalars().all())

    async def query_audit_logs(
        self,
        session:      AsyncSession,
        stage:        str | None  = None,
        result_filter:str | None  = None,
        related_id:   str | None  = None,
        limit:        int         = 100,
    ) -> List[TradeAuditLog]:
        q = select(TradeAuditLog).order_by(desc(TradeAuditLog.created_at)).limit(limit)
        if stage:
            q = q.where(TradeAuditLog.stage == stage)
        if result_filter:
            q = q.where(TradeAuditLog.result == result_filter)
        if related_id:
            q = q.where(TradeAuditLog.related_id == related_id)
        result = await session.execute(q)
        return list(result.scalars().all())

    # ------------------------------------------------------------------
    # Kısayollar
    # ------------------------------------------------------------------

    async def info(self, session: AsyncSession, message: str,
                   category: str | None = None, **kw) -> SystemLog:
        return await self.write(session, "INFO", message, category=category, **kw)

    async def warning(self, session: AsyncSession, message: str,
                      category: str | None = None, **kw) -> SystemLog:
        return await self.write(session, "WARNING", message, category=category, **kw)

    async def error(self, session: AsyncSession, message: str,
                    category: str | None = None, **kw) -> SystemLog:
        return await self.write(session, "ERROR", message, category=category, **kw)


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_log_service: LogService | None = None


def get_log_service() -> LogService:
    global _log_service
    if _log_service is None:
        _log_service = LogService()
    return _log_service
