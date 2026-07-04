"""日志 UI 爆发背压：高并发 MQTT 时自适应合帧、append 限速、精测分帧预算。"""

from __future__ import annotations

import time
from typing import Optional

from utils.log.config import config


class LogBurstController:
    """跨模块共享的爆发态检测与 UI 预算策略（主线程）。"""

    _tab_burst_until: dict[str, float] = {}

    @classmethod
    def note_ingest(cls, tab_title: str, raw_delta: int, page_data: Optional[dict] = None) -> None:
        if not tab_title or raw_delta <= 0:
            return
        threshold = int(getattr(config, "LOG_BURST_INGEST_DELTA_THRESHOLD", 25) or 25)
        ttl = float(getattr(config, "LOG_BURST_TTL_SEC", 2.5) or 2.5)
        if raw_delta >= threshold:
            until = time.time() + ttl
            cls._tab_burst_until[tab_title] = until
            if page_data is not None:
                page_data["_log_burst_until"] = until

    @classmethod
    def is_burst(cls, tab_title: str = "", page_data: Optional[dict] = None) -> bool:
        now = time.time()
        if page_data is not None and "_log_burst_until" in page_data:
            until = float(page_data.get("_log_burst_until", 0) or 0)
            return now < until
        if tab_title:
            until = float(cls._tab_burst_until.get(tab_title, 0) or 0)
            return now < until
        return any(now < t for t in cls._tab_burst_until.values())

    @classmethod
    def refresh_coalesce_ms(cls, tab_title: str = "") -> int:
        base = max(1, int(getattr(config, "LOG_REFRESH_COALESCE_MS", 150) or 150))
        burst_ms = int(getattr(config, "LOG_BURST_COALESCE_MS", 450) or 450)
        if cls.is_burst(tab_title):
            return max(base, burst_ms)
        return base

    @classmethod
    def append_chunk_limit(cls, page_data: Optional[dict], default: int) -> int:
        if page_data and cls.is_burst(page_data=page_data):
            cap = int(getattr(config, "LOG_BURST_APPEND_MAX_PER_TICK", 12) or 12)
            return max(1, min(default, cap))
        return default

    @classmethod
    def materialize_slice_rows(cls, page_data: Optional[dict] = None) -> int:
        normal = max(4, int(getattr(config, "VLOG_MATERIALIZE_ROWS_PER_SLICE", 12) or 12))
        if page_data and cls.is_burst(page_data=page_data):
            burst = int(getattr(config, "LOG_BURST_MATERIALIZE_ROWS_PER_SLICE", 2) or 2)
            return max(1, min(normal, burst))
        return normal

    @classmethod
    def materialize_frame_budget_ms(cls) -> int:
        return max(2, int(getattr(config, "VLOG_MATERIALIZE_FRAME_BUDGET_MS", 6) or 6))

    @classmethod
    def should_materialize_all_on_load(cls, page_data: Optional[dict], row_count: int) -> bool:
        if page_data and cls.is_burst(page_data=page_data):
            return False
        max_all = int(getattr(config, "VLOG_MATERIALIZE_ALL_ON_LOAD_MAX", 250) or 250)
        return 0 < row_count <= max_all

    @classmethod
    def skip_plaintext_json_pretty(cls, page_data: Optional[dict] = None) -> bool:
        return bool(page_data and cls.is_burst(page_data=page_data))
