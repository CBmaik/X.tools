"""发布列专用 UI 桥：订阅 publish_batch_changed，批量刷新模型。"""

from __future__ import annotations

import os

from PyQt6.QtCore import QObject, Qt, QTimer

from components.table.publish_display_scheduler import PublishDisplayScheduler
from utils.data_change_notifier import global_data_change_notifier
from utils.logger import debug_log


class PublishDisplayBridge(QObject):
    """将发布快照批量写入表格模型，绕过 RealtimeUpdater 合并窗口。"""

    def __init__(self, table, parent=None):
        super().__init__(parent or table)
        self._table = table
        self._connected = False
        self._ui_active = True
        self._pending_keys: set[str] = set()
        from utils.runtime_tuning import publish_display_flush_interval_ms

        self._flush_interval_ms = publish_display_flush_interval_ms()
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.timeout.connect(self._flush_pending_keys)
        self._display_scheduler = PublishDisplayScheduler(self, self)
        self._register()

    def _register(self) -> None:
        if self._connected:
            return
        try:
            global_data_change_notifier.publish_batch_changed.connect(
                self._on_publish_batch,
                Qt.ConnectionType.QueuedConnection,
            )
            self._connected = True
        except Exception:
            pass

    def set_ui_active(self, active: bool) -> None:
        was_active = self._ui_active
        self._ui_active = bool(active)
        if self._ui_active and not was_active:
            self._stop_flush_timer()
            keys = list(self._pending_keys)
            self._pending_keys.clear()
            if keys:
                self._display_scheduler.enqueue_keys(keys)
            if self._display_scheduler.has_pending():
                self._display_scheduler.flush_all()
        elif not self._ui_active:
            self._stop_flush_timer()
            if self._display_scheduler.has_pending():
                self._pending_keys.update(self._display_scheduler.drain_pending_keys())

    def _path_matches(self, file_path: str) -> bool:
        from utils.publish_scope import PublishScope

        scope = PublishScope.from_table(self._table)
        if scope is not None:
            return scope.paths_match(file_path)
        table_path = getattr(self._table, "file_path", None)
        if not table_path or not file_path:
            return False
        return os.path.normpath(table_path).lower() == os.path.normpath(file_path).lower()

    def _build_row_map_for_keys(self, keys: list[str]) -> dict[int, str]:
        index = getattr(self._table, "publish_key_row_index", None)
        if index is not None:
            row_map = index.lookup_rows(keys)
            if row_map:
                return row_map
        key_set = {str(k) for k in keys if k}
        if not key_set:
            return {}
        row_map: dict[int, str] = {}
        display_rows = getattr(self._table, "get_display_row_count", lambda: 0)()
        for row in range(display_rows):
            point = self._table.get_point_for_display_row(row)
            if not point:
                continue
            pk = self._table.extract_publish_key_from_point(point)
            if pk and str(pk) in key_set:
                row_map[row] = str(pk)
        return row_map

    def load_initial_publish_batch(self, batch: dict) -> None:
        """首开灌库：仅补全 store 缺失 key + 全表发布列刷新。"""
        store = getattr(self._table, "publish_snapshot_store", None)
        if store is None or not batch:
            return
        store.apply_batch_fill_missing(batch)
        index = getattr(self._table, "publish_key_row_index", None)
        if index is not None:
            index.rebuild(self._table)
        model = getattr(self._table, "points_model", None)
        if model is not None and self._ui_active:
            model.refresh_publish_columns()

    def _on_publish_batch(self, file_path: str, batch_data: dict) -> None:
        if not batch_data or not self._path_matches(file_path):
            return
        store = getattr(self._table, "publish_snapshot_store", None)
        if store is None:
            return
        changed_keys = store.apply_batch(batch_data)
        if not changed_keys:
            return
        self._pending_keys.update(changed_keys)
        if not self._ui_active:
            return
        if self._flush_interval_ms <= 0:
            self._stop_flush_timer()
            keys = list(self._pending_keys)
            self._pending_keys.clear()
            self._display_scheduler.enqueue_keys(keys)
            if self._display_scheduler.has_pending():
                self._display_scheduler.flush_all()
            return
        self._flush_timer.start(self._flush_interval_ms)

    def _stop_flush_timer(self) -> None:
        try:
            if self._flush_timer.isActive():
                self._flush_timer.stop()
        except RuntimeError:
            pass

    def _flush_pending_keys(self) -> None:
        if not self._pending_keys:
            return
        if not self._ui_active:
            return
        keys = list(self._pending_keys)
        self._pending_keys.clear()
        self._display_scheduler.enqueue_keys(keys)

    def _apply_ui_for_keys(self, keys: list[str]) -> None:
        model = getattr(self._table, "points_model", None)
        if model is None or not keys:
            return
        row_map = self._build_row_map_for_keys(keys)
        if not row_map:
            return
        model.apply_publish_batch(row_map)
        if len(keys) > 10:
            debug_log(
                f"[PublishDisplayBridge] 批量刷新发布列: "
                f"{len(row_map)} 行 / {len(keys)} keys"
            )

    def prefetch_to_store_and_refresh(
        self,
        batch: dict,
        top_row: int | None = None,
        bottom_row: int | None = None,
    ) -> None:
        del top_row, bottom_row
        store = getattr(self._table, "publish_snapshot_store", None)
        if store is None or not batch:
            return
        changed = store.apply_batch(batch)
        if not changed or not self._ui_active:
            return
        self._display_scheduler.enqueue_keys(changed)

    def cleanup(self) -> None:
        if not self._connected:
            return
        try:
            global_data_change_notifier.publish_batch_changed.disconnect(
                self._on_publish_batch
            )
        except TypeError:
            pass
        self._connected = False
        self._stop_flush_timer()
        self._display_scheduler.clear()
        self._pending_keys.clear()
        self._table = None
