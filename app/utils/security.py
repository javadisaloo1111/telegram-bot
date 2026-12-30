"""Signed compact callback data, unguessable public tokens and upload validation."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from typing import Any

from app.config import get_settings

CALLBACK_MAX_LENGTH = 64
_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"  # no ambiguous chars


def secure_token(length: int = 12, alphabet: str = _ALPHABET) -> str:
    return "".join(secrets.choice(alphabet) for _ in range(length))


def pack_callback(*parts: Any) -> str:
    """Encode [op, ...args] with an HMAC tag; Telegram callback limit is 64 bytes."""
    raw = json.dumps(list(parts), separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    body = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(get_settings().hmac_key, body.encode("ascii"), hashlib.sha256).hexdigest()[:8]
    result = f"{body}.{sig}"
    if len(result) > CALLBACK_MAX_LENGTH:
        raise ValueError(f"Callback data exceeds Telegram 64-char limit: {result}")
    return result


class InvalidCallbackError(ValueError):
    pass


def unpack_callback(data: str, expected_op: str | None = None) -> tuple[Any, ...]:
    if "." not in data:
        raise InvalidCallbackError("Missing signature")
    body, sig = data.rsplit(".", 1)
    expected = hmac.new(get_settings().hmac_key, body.encode("ascii"), hashlib.sha256).hexdigest()[:8]
    if not hmac.compare_digest(sig, expected):
        raise InvalidCallbackError("Invalid signature")
    try:
        padded = body + "=" * (-len(body) % 4)
        parts = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except Exception as exc:
        raise InvalidCallbackError("Malformed payload") from exc
    if not isinstance(parts, list) or not parts:
        raise InvalidCallbackError("Malformed payload")
    if expected_op is not None and parts[0] != expected_op:
        raise InvalidCallbackError("Unexpected operation")
    return tuple(parts)


def verify_callback(data: str) -> bool:
    try:
        unpack_callback(data)
        return True
    except InvalidCallbackError:
        return False


def is_safe_text(text: str, max_len: int = 4000) -> bool:
    if not text or len(text) > max_len:
        return False
    # Reject control characters except newline/tab
    return all(ch == "\n" or ch == "\t" or ord(ch) >= 32 for ch in text)


IMAGE_SIGNATURES = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
    b"GIF87a": "image/gif",
    b"GIF89a": "image/gif",
    b"RIFF": "image/webp",
}


def validate_image_bytes(data: bytes, max_bytes: int | None = None) -> str:
    """Validate magic bytes and size; returns detected MIME type."""
    limit = max_bytes or get_settings().max_upload_bytes
    if not data or len(data) > limit:
        raise ValueError("Image is empty or too large")
    for magic, mime in IMAGE_SIGNATURES.items():
        if data.startswith(magic):
            if mime == "image/webp" and data[8:12] != b"WEBP":
                continue
            return mime
    raise ValueError("Unsupported or malicious file content")
