"""Role and safety filters for aiogram routers."""
from __future__ import annotations

from typing import Any

from aiogram.filters import Filter
from aiogram.types import CallbackQuery, Message

from app.keyboards.callback_data import callback_op


class SuperAdminFilter(Filter):
    async def __call__(self, event: Message | CallbackQuery, **data: Any) -> bool:
        return bool(data.get("is_super_admin"))


class ActiveUserFilter(Filter):
    async def __call__(self, event: Message | CallbackQuery, **data: Any) -> bool:
        user = data.get("user")
        return bool(user and user.is_active)


class CallbackOp(Filter):
    def __init__(self, *ops: str) -> None:
        self.ops = set(ops)

    async def __call__(self, event: CallbackQuery) -> bool:
        return callback_op(event.data or "") in self.ops


__all__ = ["ActiveUserFilter", "CallbackOp", "SuperAdminFilter"]
