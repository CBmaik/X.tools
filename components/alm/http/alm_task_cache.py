from __future__ import annotations

import copy
import hashlib
import json
import time
from copy import deepcopy
from typing import Any

from components.alm.support.text_limits import truncate_text

# 与轮询间隔一致：缓存有效期内复用，避免重复请求
DEFAULT_TTL_SECONDS = 5 * 60
MAX_CACHE_ENTRIES = 48
MAX_CACHED_RESPONSE_CHARS = 256_000

_memory: dict[str, dict[str, Any]] = {}


def _canonical_payload(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def cache_key(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_payload(payload).encode("utf-8")).hexdigest()


def _slim_result(result: dict[str, Any]) -> dict[str, Any]:
    slim = copy.copy(result)
    preview = str(slim.get("response_preview", "") or "")
    if len(preview) > MAX_CACHED_RESPONSE_CHARS:
        slim["response_preview"] = truncate_text(preview, MAX_CACHED_RESPONSE_CHARS)
    body = str(slim.get("request_body", "") or "")
    if len(body) > 32_000:
        slim["request_body"] = truncate_text(body, 32_000)
    return slim


def prune_expired(ttl_seconds: int = DEFAULT_TTL_SECONDS) -> int:
    now = time.time()
    expired = [
        key
        for key, entry in _memory.items()
        if now - float(entry.get("fetched_at", 0) or 0) >= ttl_seconds
    ]
    for key in expired:
        _memory.pop(key, None)
    return len(expired)


def _evict_oldest_entries() -> None:
    while len(_memory) > MAX_CACHE_ENTRIES:
        oldest_key = min(_memory, key=lambda key: float(_memory[key].get("fetched_at", 0) or 0))
        _memory.pop(oldest_key, None)


def get(payload: dict[str, Any]) -> dict[str, Any] | None:
    prune_expired()
    key = cache_key(payload)
    entry = _memory.get(key)
    if entry is None:
        return None
    return {
        "payload": entry["payload"],
        "result": copy.copy(entry["result"]),
        "fetched_at": entry["fetched_at"],
    }


def set_entry(payload: dict[str, Any], result: dict[str, Any]) -> None:
    prune_expired()
    key = cache_key(payload)
    _memory[key] = {
        "payload": deepcopy(payload),
        "result": _slim_result(result),
        "fetched_at": time.time(),
    }
    _evict_oldest_entries()


def is_fresh(entry: dict[str, Any], ttl_seconds: int = DEFAULT_TTL_SECONDS) -> bool:
    fetched_at = float(entry.get("fetched_at", 0))
    if fetched_at <= 0:
        return False
    return (time.time() - fetched_at) < ttl_seconds


def clear() -> None:
    _memory.clear()
