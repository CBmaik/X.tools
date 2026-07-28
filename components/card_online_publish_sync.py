"""设备卡片同步 @online_status 发布时间与新鲜度（展开/收起均展示）。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtCore import QObject, Qt, QTimer

from utils.mqtt_processing.timestamp_manager import ONLINE_STATUS_POINT_KEY
from utils.publish_freshness import DEFAULT_PERIOD_MS
from utils.safe_logger import safe_debug

if TYPE_CHECKING:
    from components.virtual_file_card_list import VirtualFileCardList

# 与测点表一致：同一 ts 会随墙钟变灰/变红；卡片无 paint 重算，需定时刷新。
_FRESHNESS_TICK_MS = 5_000


def _period_from_entry(entry: dict) -> int:
    for key in ("period_ms", "period"):
        raw = entry.get(key)
        if raw is None or raw == "":
            continue
        try:
            pm = int(float(raw))
        except (TypeError, ValueError):
            continue
        if pm > 0:
            return pm
    return DEFAULT_PERIOD_MS


class CardOnlinePublishSync(QObject):
    """维护 file_name → (ts, period_ms) 缓存，并驱动可见 FileCard。"""

    def __init__(self, card_list: VirtualFileCardList) -> None:
        parent = card_list if isinstance(card_list, QObject) else None
        super().__init__(parent)
        self._list = card_list
        self._enabled = False
        self._cache: dict[str, tuple[int, int]] = {}
        self._connected = False
        self._hydrate_gen = 0
        self._freshness_timer = QTimer(self)
        self._freshness_timer.setInterval(_FRESHNESS_TICK_MS)
        self._freshness_timer.timeout.connect(self._on_freshness_tick)

    @property
    def enabled(self) -> bool:
        return self._enabled

    def connect_notifier(self) -> None:
        if self._connected:
            return
        from utils.data_change_notifier import global_data_change_notifier

        global_data_change_notifier.publish_batch_changed.connect(
            self._on_publish_batch,
            Qt.ConnectionType.QueuedConnection,
        )
        self._connected = True

    def disconnect_notifier(self) -> None:
        self._hydrate_gen += 1
        self._stop_freshness_timer()
        if not self._connected:
            return
        try:
            from utils.data_change_notifier import global_data_change_notifier

            global_data_change_notifier.publish_batch_changed.disconnect(
                self._on_publish_batch
            )
        except (TypeError, RuntimeError):
            pass
        self._connected = False

    def set_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._enabled:
            if enabled:
                self._apply_to_visible_cards()
                self._start_freshness_timer()
            return
        self._enabled = enabled
        if enabled:
            self.connect_notifier()
            # 异步 hydrate：不在主线程同步扫 500 次 DB
            self.hydrate_all_items()
            self.refresh_visible_cards()
            self._start_freshness_timer()
        else:
            self._hydrate_gen += 1
            self._stop_freshness_timer()
            self._hide_all_cards()

    def clear_cache(self) -> None:
        self._hydrate_gen += 1
        self._cache.clear()

    def refresh_visible_cards(self) -> None:
        self._apply_to_visible_cards()

    def refresh_visible_freshness(self) -> None:
        """仅重算可见卡片圆点色（ts 不变，对齐测点表随时间变色）。"""
        self._on_freshness_tick()

    def hydrate_all_items(self) -> None:
        """后台一次 SQL 批量补齐 @online_status；主线程只合并缓存。"""
        tab = getattr(self._list.data_manager, "tab_title", None) or ""
        if not tab:
            return
        self._hydrate_gen += 1
        gen = self._hydrate_gen

        from utils.async_utils import run_async
        from utils.publish_read_service import get_online_status_latest_for_tab

        def _on_done(result) -> None:
            self._apply_hydrate_result(gen, result)

        run_async(get_online_status_latest_for_tab, tab, callback=_on_done)

    def _apply_hydrate_result(self, gen: int, result) -> None:
        if gen != self._hydrate_gen or not self._enabled:
            return
        if not isinstance(result, dict) or not result.get("success"):
            err = (result or {}).get("error") if isinstance(result, dict) else None
            if err:
                safe_debug(f"卡片 online_status 异步 hydrate 失败: {err}")
            return
        data = result.get("data") or {}
        if not isinstance(data, dict):
            return
        from utils.tab_device_paths import normalize_device_file_name

        for raw_name, entry in data.items():
            if not isinstance(entry, dict):
                continue
            file_name = normalize_device_file_name(raw_name)
            if not file_name:
                continue
            try:
                ts = int(entry.get("ts") or 0)
            except (TypeError, ValueError):
                ts = 0
            if ts <= 0:
                continue
            prev = self._cache.get(file_name)
            if prev is not None and ts < prev[0]:
                continue
            self._cache[file_name] = (ts, _period_from_entry(entry))
        self.refresh_visible_cards()

    def _start_freshness_timer(self) -> None:
        if not self._freshness_timer.isActive():
            self._freshness_timer.start()

    def _stop_freshness_timer(self) -> None:
        if self._freshness_timer.isActive():
            self._freshness_timer.stop()

    def _on_freshness_tick(self) -> None:
        if not self._enabled:
            return
        for index in list(getattr(self._list, "visible_items", []) or []):
            widget = self._list.item_widgets.get(index)
            if widget is None:
                continue
            refresh = getattr(widget, "refresh_online_publish_freshness", None)
            if callable(refresh):
                try:
                    refresh()
                except Exception:
                    pass

    def apply_to_card(self, file_card, file_name: str | None = None) -> None:
        """绑定/复用卡片时同步 ts 与新鲜度（cache miss 不主线程读库）。"""
        if file_card is None:
            return
        fn = file_name or getattr(file_card, "full_file_name", None) or ""
        if not self._enabled:
            file_card.set_online_publish_mode(False)
            return
        file_card.set_online_publish_mode(True)
        ts, period_ms = self._cache.get(fn, (0, DEFAULT_PERIOD_MS))
        file_card.set_online_publish_ts(ts, period_ms=period_ms)

    def _apply_to_visible_cards(self) -> None:
        for index in list(getattr(self._list, "visible_items", []) or []):
            widget = self._list.item_widgets.get(index)
            if widget is None:
                continue
            fn = getattr(widget, "full_file_name", None)
            if not fn and index < len(self._list.items):
                fn = self._list.items[index][0]
            self.apply_to_card(widget, fn)

    def _hide_all_cards(self) -> None:
        for widget in list(getattr(self._list, "item_widgets", {}).values()):
            try:
                widget.set_online_publish_mode(False)
            except Exception:
                pass

    def _on_publish_batch(
        self, file_path: str, batch_data: dict, data_type: str = "point"
    ) -> None:
        if not self._enabled or not batch_data:
            return
        from utils.publish_scope import normalize_publish_data_type

        if normalize_publish_data_type(data_type) != "point":
            return
        entry = batch_data.get(ONLINE_STATUS_POINT_KEY)
        if not isinstance(entry, dict):
            return
        try:
            ts = int(entry.get("ts") or 0)
        except (TypeError, ValueError):
            ts = 0
        if ts <= 0:
            return
        period_ms = _period_from_entry(entry)

        from utils.tab_device_paths import resolve_file_name_from_path

        file_name = resolve_file_name_from_path(file_path) or ""
        if not file_name:
            return

        tab = getattr(self._list.data_manager, "tab_title", None) or ""
        if tab:
            from utils.mqtt.device_source_sync import resolve_tab_title_from_device_path

            batch_tab = resolve_tab_title_from_device_path(file_path)
            if batch_tab and batch_tab != tab:
                return

        prev = self._cache.get(file_name)
        if prev is not None and ts < prev[0]:
            return
        self._cache[file_name] = (ts, period_ms)

        for index in list(getattr(self._list, "visible_items", []) or []):
            widget = self._list.item_widgets.get(index)
            if widget is None:
                continue
            if getattr(widget, "full_file_name", None) == file_name:
                widget.set_online_publish_mode(True)
                widget.set_online_publish_ts(ts, period_ms=period_ms)
