"""冷启动发布列 hydration：后台全文件读 → PublishSnapshotStore → UI refresh。"""

from __future__ import annotations

import threading
import weakref
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, Qt, pyqtSignal

from utils.logger import debug_log, global_logger
from utils.publish_read_service import get_point_latest_for_file
from utils.publish_scope import PublishScope, normalize_publish_data_type

FileKey = Tuple[str, str, str]
HydrateCallback = Callable[[], None]


def _is_qt_alive(obj) -> bool:
    if obj is None:
        return False
    try:
        from sip import isdeleted

        return not isdeleted(obj)
    except ImportError:
        try:
            obj.objectName()
            return True
        except RuntimeError:
            return False


def _make_file_key(
    tab_title: str, file_name: str, data_type: str | None = "point"
) -> FileKey:
    return (
        str(tab_title or ""),
        str(file_name or ""),
        normalize_publish_data_type(data_type),
    )


@dataclass
class _HydrateEntry:
    scheduled: bool = False
    hydrating: bool = False
    hydrated: bool = False
    rows: Optional[list] = None
    callbacks: List[HydrateCallback] = field(default_factory=list)


class _HydrateTask(QRunnable):
    def __init__(self, hydrator, file_key, generation, scope, table_ref):
        super().__init__()
        self._hydrator = hydrator
        self._file_key = file_key
        self._generation = generation
        self._scope = scope
        self._table_ref = table_ref
        self.setAutoDelete(True)

    def run(self):
        rows = []
        try:
            rows = get_point_latest_for_file(self._scope) or []
        except Exception as e:
            global_logger.warning(f"[PublishHydrator] 后台读取失败: {e}")
        if self._hydrator is not None:
            self._hydrator.hydrate_completed.emit(
                self._file_key,
                self._generation,
                rows,
                self._table_ref,
            )


class PublishHydrator(QObject):
    """(tab, file, data_type) 共享一次全文件 point_latest 读 + 首开灌 Store。"""

    hydrate_completed = pyqtSignal(object, int, object, object)

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                inst = super().__new__(cls)
                inst._hydrator_initialized = False
                inst._entries: Dict[FileKey, _HydrateEntry] = {}
                inst._entries_lock = threading.Lock()
                inst._table_generations: Dict[int, int] = {}
                inst._gen_lock = threading.Lock()
                inst._table_refs: Dict[int, weakref.ref] = {}
                cls._instance = inst
            return cls._instance

    def __init__(self):
        if self._hydrator_initialized:
            return
        super().__init__()
        self._hydrator_initialized = True
        if not hasattr(self, "_entries"):
            self._entries = {}
            self._entries_lock = threading.Lock()
            self._table_generations = {}
            self._gen_lock = threading.Lock()
            self._table_refs = {}
        self.hydrate_completed.connect(
            self._on_hydrate_completed,
            type=Qt.ConnectionType.QueuedConnection,
        )

    def next_generation(self, table) -> int:
        tid = id(table)
        with self._gen_lock:
            gen = self._table_generations.get(tid, 0) + 1
            self._table_generations[tid] = gen
            return gen

    def current_generation(self, table) -> int:
        with self._gen_lock:
            return self._table_generations.get(id(table), 0)

    def invalidate_table(self, table) -> None:
        self.next_generation(table)

    def invalidate(
        self,
        tab_title: str,
        file_name: str,
        data_type: str | None = "point",
    ) -> None:
        key = _make_file_key(tab_title, file_name, data_type)
        with self._entries_lock:
            self._entries.pop(key, None)

    def hydrate_active(self, table) -> None:
        """设备打开：0 delay 后台全文件读 + 主线程灌 Store。"""
        if not _is_qt_alive(table):
            return
        scope = PublishScope.from_table(table)
        if scope is None:
            return
        generation = self.current_generation(table)
        file_key = _make_file_key(
            scope.tab_title, scope.file_name, scope.data_type
        )
        self._table_refs[id(table)] = weakref.ref(table)

        with self._entries_lock:
            entry = self._entries.get(file_key)
            if entry is not None and entry.hydrated and entry.rows is not None:
                self._apply_to_table(table, entry.rows, generation)
                return
            if entry is None:
                entry = _HydrateEntry()
                self._entries[file_key] = entry
            if entry.hydrating:
                return
            entry.hydrating = True

        QThreadPool.globalInstance().start(
            _HydrateTask(self, file_key, generation, scope, id(table))
        )

    def schedule_background(
        self,
        tab_title: str,
        file_name: str,
        callback: HydrateCallback,
        delay_seconds: float = 2.0,
        limit: int = 10000,
        data_type: str = "point",
    ) -> None:
        """非活动表索引 warm（兼容原 PublishWarmService）。"""
        if not tab_title or not file_name:
            return
        scope = PublishScope.from_parts(tab_title, file_name, data_type=data_type)
        key = _make_file_key(scope.tab_title, scope.file_name, scope.data_type)

        with self._entries_lock:
            entry = self._entries.get(key)
            if entry is None:
                entry = _HydrateEntry()
                self._entries[key] = entry
            if callback not in entry.callbacks:
                entry.callbacks.append(callback)
            if entry.hydrated:
                threading.Thread(
                    target=self._safe_invoke,
                    args=(callback, key),
                    daemon=True,
                ).start()
                return
            if entry.scheduled:
                return
            entry.scheduled = True

        def _deferred() -> None:
            import time

            try:
                time.sleep(delay_seconds)
                with self._entries_lock:
                    entry = self._entries.get(key)
                    if entry is None:
                        return
                    if entry.hydrated:
                        callbacks = list(entry.callbacks)
                    else:
                        entry.hydrating = True
                        callbacks = None

                if callbacks is not None:
                    for cb in callbacks:
                        self._safe_invoke(cb, key)
                    return

                rows = get_point_latest_for_file(scope, limit=limit) or []
                with self._entries_lock:
                    entry = self._entries.get(key)
                    if entry is None:
                        return
                    entry.rows = rows
                    entry.hydrated = True
                    entry.hydrating = False
                    entry.scheduled = False
                    callbacks = list(entry.callbacks)

                debug_log(
                    f"[PublishHydrator] background warm: {key[1]}/{key[2]}, {len(rows)} 行"
                )
                for cb in callbacks:
                    self._safe_invoke(cb, key)
            except Exception as exc:
                debug_log(f"[PublishHydrator] background warm 失败: {exc}")
                with self._entries_lock:
                    entry = self._entries.get(key)
                    if entry is not None:
                        entry.hydrating = False
                        entry.scheduled = False
                        callbacks = list(entry.callbacks)
                for cb in callbacks:
                    self._safe_invoke(cb, key)

        threading.Thread(
            target=_deferred, daemon=True, name=f"HydratorBg-{file_name}"
        ).start()

    def get_cached_rows(
        self,
        tab_title: str,
        file_name: str,
        data_type: str = "point",
    ) -> Optional[list]:
        key = _make_file_key(tab_title, file_name, data_type)
        with self._entries_lock:
            entry = self._entries.get(key)
            if entry is not None and entry.hydrated:
                return entry.rows
        return None

    def get_batch_from_cache(
        self,
        tab_title: str,
        file_name: str,
        keys: list,
        data_type: str = "point",
    ) -> dict:
        rows = self.get_cached_rows(tab_title, file_name, data_type=data_type)
        if not rows or not keys:
            return {}
        lookup = {
            str(row["point_key"]): {
                "publish_val": (
                    ""
                    if row.get("publish_val") is None
                    else str(row.get("publish_val"))
                ),
                "ts": int(row.get("ts") or 0),
            }
            for row in rows
            if row.get("point_key")
        }
        return {str(k): lookup[k] for k in keys if k and str(k) in lookup}

    def _on_hydrate_completed(self, file_key, generation, rows, table_id):
        with self._entries_lock:
            entry = self._entries.get(file_key)
            if entry is not None:
                entry.rows = rows or []
                entry.hydrated = True
                entry.hydrating = False

        table = self._resolve_table(table_id)
        if table is None:
            return
        if self.current_generation(table) != generation:
            return
        self._apply_to_table(table, rows or [], generation)

    def _resolve_table(self, table_id):
        ref = self._table_refs.get(table_id)
        if ref is not None:
            return ref()
        return None

    def _apply_to_table(self, table, rows: list, generation: int) -> None:
        if not _is_qt_alive(table):
            return
        if self.current_generation(table) != generation:
            return

        batch = {
            str(row["point_key"]): {
                "publish_val": (
                    ""
                    if row.get("publish_val") is None
                    else str(row.get("publish_val"))
                ),
                "ts": int(row.get("ts") or 0),
            }
            for row in rows
            if row.get("point_key")
        }
        if not batch:
            return

        bridge = getattr(table, "publish_display_bridge", None)
        if bridge is None:
            return
        bridge.load_initial_publish_batch(batch)

    @staticmethod
    def _safe_invoke(callback: HydrateCallback, key: FileKey) -> None:
        try:
            callback()
        except Exception as exc:
            debug_log(f"[PublishHydrator] callback 失败 {key}: {exc}")


global_publish_hydrator = PublishHydrator()
