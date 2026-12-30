"""HMAC-signed compact callback-data constructors (always <= 64 characters)."""
from __future__ import annotations

from typing import Any

from app.utils.security import pack_callback, unpack_callback


def cd(op: str, *args: Any) -> str:
    return pack_callback(op, *args)


def callback_op(data: str) -> str | None:
    try:
        return str(unpack_callback(data)[0])
    except Exception:
        return None


def args_of(data: str) -> tuple[Any, ...]:
    """Return all callback parts including the operation at index 0."""
    try:
        return unpack_callback(data)
    except Exception:
        return ()
