"""Shared on-minute / interval timing helpers for MQTT publish mixins."""

from __future__ import annotations

import hashlib
import math
import os
import time


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def tab_stagger_ms(tab_title: str | None) -> int:
    """整分钟发布 Tab 级错峰偏移（毫秒），避免多 Tab 同时 wire 洪峰。"""
    step = max(0, _int_env("MQTT_WHOLE_MINUTE_STAGGER_STEP_MS", 200))
    slots = max(1, _int_env("MQTT_WHOLE_MINUTE_STAGGER_SLOTS", 10))
    if not tab_title or step <= 0:
        return 0
    digest = int(hashlib.md5(tab_title.encode("utf-8")).hexdigest(), 16)
    return (digest % slots) * step


def floor_minute_epoch(now: float | None = None) -> float:
    """Epoch seconds aligned to the start of the current minute."""
    ts = time.time() if now is None else now
    return math.floor(ts / 60) * 60


def delay_ms_until_next_minute(now: float | None = None) -> int:
    """Milliseconds until the next whole minute boundary."""
    ts = time.time() if now is None else now
    current_minute = floor_minute_epoch(ts)
    return int((current_minute + 60 - ts) * 1000)


def delay_ms_until_next_minute_from_base(
    minute_base_time: float,
    now: float | None = None,
    *,
    min_delay_ms: int = 100,
) -> int:
    """Next publish delay when a minute-aligned base time is established."""
    ts = time.time() if now is None else now
    elapsed_seconds = ts - minute_base_time
    current_round = math.floor(elapsed_seconds / 60)
    next_minute_time = minute_base_time + (current_round + 1) * 60
    if next_minute_time - ts < 1:
        next_minute_time += 60
    return max(int((next_minute_time - ts) * 1000), min_delay_ms)
