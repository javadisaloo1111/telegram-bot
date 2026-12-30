"""Audit trail and sanitized system error logging."""
from __future__ import annotations

from typing import Any

from app.logging_config import new_request_id, sanitize
from app.repositories import SystemRepository


class AuditService:
    def __init__(self, session) -> None:
        self.system = SystemRepository(session)

    async def record(self, *, actor: Any, action: str, entity_type: str,
                     entity_id: Any = None, business_id: int | None = None,
                     details: dict | None = None) -> None:
        telegram_id = getattr(actor, "telegram_id", None)
        user_id = getattr(actor, "id", None) if telegram_id else None
        await self.system.audit(
            actor_user_id=user_id, actor_telegram_id=telegram_id,
            action=action, entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            business_id=business_id, details=details,
        )

    async def log_error(self, exc: BaseException, *, module: str,
                        status: str = "logged", request_id: str | None = None) -> None:
        await self.system.log_error(
            level="ERROR", module=module,
            message=sanitize(f"{type(exc).__name__}: {exc}")[:4000],
            request_id=request_id or new_request_id(), status=status,
            exception_type=type(exc).__name__,
        )
