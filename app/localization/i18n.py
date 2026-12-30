"""Simple JSON-catalog localization layer; add locales by dropping a JSON file in locales/."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

LOCALES_DIR = Path(__file__).parent / "locales"


@lru_cache(maxsize=16)
def load_catalog(locale: str) -> dict[str, str]:
    path = LOCALES_DIR / f"{locale}.json"
    if not path.exists():
        path = LOCALES_DIR / "fa.json"
    return json.loads(path.read_text(encoding="utf-8"))


def t(key: str, locale: str = "fa", **kwargs: Any) -> str:
    catalog = load_catalog(locale)
    template = catalog.get(key)
    if template is None and locale != "fa":
        template = load_catalog("fa").get(key)
    if template is None:
        return key
    if kwargs:
        try:
            return template.format(**kwargs)
        except (KeyError, ValueError, IndexError):
            return template
    return template
