"""Shared helpers for encoding and decoding opaque pagination cursors."""

import base64
import json

from fastapi import HTTPException


def encode_cursor(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(token: str) -> dict:
    try:
        padded = token + "=" * (-len(token) % 4)
        raw = base64.urlsafe_b64decode(padded.encode())
        value = json.loads(raw)
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"type": "value_error", "loc": ["query", "cursor"], "msg": "Invalid cursor"}],
        ) from exc
    if not isinstance(value, dict):
        raise HTTPException(
            status_code=422,
            detail=[{"type": "value_error", "loc": ["query", "cursor"], "msg": "Invalid cursor"}],
        )
    return value
