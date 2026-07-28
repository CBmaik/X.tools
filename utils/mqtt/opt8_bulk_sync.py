"""opt=8 批量 EdgeSync 同步状态（per-tab generation + A1 进行中标志）。"""

from __future__ import annotations

import threading

_active_tabs: set[str] = set()
_job_ids: dict[str, int] = {}
_guard = threading.Lock()


def _key(tab_title: str) -> str:
    return str(tab_title or "").strip()


def begin_opt8_job(tab_title: str) -> int:
    """开始新一轮 opt=8 任务，递增 generation；旧 A2 见过期 job_id 即退出。"""
    key = _key(tab_title)
    if not key:
        return 0
    with _guard:
        job_id = int(_job_ids.get(key, 0)) + 1
        _job_ids[key] = job_id
        _active_tabs.add(key)
        return job_id


def end_opt8_job(tab_title: str, job_id: int) -> None:
    """结束 A1；仅当 job_id 仍为当前任务时清除 active 标志。"""
    key = _key(tab_title)
    if not key:
        return
    with _guard:
        if _job_ids.get(key) == job_id:
            _active_tabs.discard(key)


def get_opt8_job_id(tab_title: str) -> int:
    key = _key(tab_title)
    if not key:
        return 0
    with _guard:
        return int(_job_ids.get(key, 0))


def is_opt8_job_current(tab_title: str, job_id: int) -> bool:
    key = _key(tab_title)
    if not key or not job_id:
        return False
    with _guard:
        return _job_ids.get(key) == job_id


def set_opt8_bulk_sync_active(tab_title: str, active: bool) -> None:
    """兼容旧调用：active=True 等价 begin（若尚无 job）；False 清除 active。"""
    key = _key(tab_title)
    if not key:
        return
    with _guard:
        if active:
            if key not in _job_ids:
                _job_ids[key] = 1
            _active_tabs.add(key)
        else:
            _active_tabs.discard(key)


def is_opt8_bulk_sync_active(tab_title: str) -> bool:
    key = _key(tab_title)
    if not key:
        return False
    with _guard:
        return key in _active_tabs
