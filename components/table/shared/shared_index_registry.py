"""按文件 + data_type 共享倒排索引与预热调度（同类型多表复用一份索引）。"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, Tuple

from utils.logger import debug_log
from utils.publish_scope import normalize_publish_data_type

# (tab_title, file_name, data_type)
FileKey = Tuple[str, str, str]


def _make_key(tab_title: str, file_name: str, data_type: str = "point") -> FileKey:
    return (
        str(tab_title or ""),
        str(file_name or ""),
        normalize_publish_data_type(data_type),
    )


@dataclass
class _SharedIndexEntry:
    index: object
    refcount: int = 0
    warmup_done: bool = False
    warmup_scheduled: bool = False
    build_lock: threading.Lock = field(default_factory=threading.Lock)
    building: bool = False


class SharedIndexRegistry:
    """(tab_title, file_name, data_type) → 共享 InvertedIndexManager。"""

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                inst = super().__new__(cls)
                inst._entries: Dict[FileKey, _SharedIndexEntry] = {}
                cls._instance = inst
            return cls._instance

    def acquire(self, tab_title: str, file_name: str, data_type: str = "point"):
        from components.table.cache.inverted_index_manager import InvertedIndexManager

        key = _make_key(tab_title, file_name, data_type)
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                entry = _SharedIndexEntry(index=InvertedIndexManager(ttl=30, max_keys=10000))
                self._entries[key] = entry
            entry.refcount += 1
            return entry.index

    def release(self, tab_title: str, file_name: str, data_type: str = "point") -> None:
        key = _make_key(tab_title, file_name, data_type)
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return
            entry.refcount = max(0, entry.refcount - 1)
            if entry.refcount <= 0:
                try:
                    entry.index.clear()
                except Exception:
                    pass
                self._entries.pop(key, None)
                debug_log(f'[SharedIndexRegistry] 释放索引 {key}')

    def schedule_warmup(
        self,
        tab_title: str,
        file_name: str,
        build_fn: Callable[[], None],
        delay_seconds: float = 2.0,
        data_type: str = "point",
    ) -> None:
        """每个 (文件, data_type) 仅调度一次延迟预热。"""
        key = _make_key(tab_title, file_name, data_type)
        with self._lock:
            entry = self._entries.get(key)
            if entry is None or entry.warmup_scheduled or entry.warmup_done:
                return
            entry.warmup_scheduled = True

        def _deferred():
            try:
                time.sleep(delay_seconds)
                build_fn()
            finally:
                with self._lock:
                    e = self._entries.get(key)
                    if e is not None:
                        e.warmup_done = True

        threading.Thread(
            target=_deferred,
            daemon=True,
            name=f'IndexWarmup-{file_name}-{key[2]}',
        ).start()

    def try_begin_build(
        self, tab_title: str, file_name: str, data_type: str = "point"
    ) -> bool:
        """同一 (文件, data_type) 并发构建去重。"""
        key = _make_key(tab_title, file_name, data_type)
        with self._lock:
            entry = self._entries.get(key)
            if entry is None or entry.building:
                return False
            entry.building = True
            return True

    def end_build(
        self, tab_title: str, file_name: str, data_type: str = "point"
    ) -> None:
        key = _make_key(tab_title, file_name, data_type)
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None:
                entry.building = False

    def get_entry_count(self) -> int:
        with self._lock:
            return len(self._entries)


global_shared_index_registry = SharedIndexRegistry()
