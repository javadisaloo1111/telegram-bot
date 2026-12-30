"""Generic pagination helper for inline lists."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class Page:
    items: Sequence[T]
    page: int
    total_pages: int
    total: int
    offset: int


def paginate(items: Sequence[T], page: int = 1, per_page: int = 8) -> Page:
    total = len(items)
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))
    offset = (page - 1) * per_page
    return Page(items=items[offset: offset + per_page], page=page,
                total_pages=total_pages, total=total, offset=offset)
