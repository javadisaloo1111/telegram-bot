"""Safe HTML escaping and Telegram message chunking."""
from __future__ import annotations

from html import escape

from aiogram.utils.markdown import hide_link

MAX_MESSAGE_LENGTH = 4096


def html_safe(value: object) -> str:
    return escape(str(value if value is not None else "—"), quote=False)


def split_message(text: str, limit: int = MAX_MESSAGE_LENGTH) -> list[str]:
    chunks: list[str] = []
    while text:
        if len(text) <= limit:
            chunks.append(text)
            break
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")
    return chunks


def with_hidden_photo(url: str, caption: str) -> str:
    return hide_link(url) + caption
