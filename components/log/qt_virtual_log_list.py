"""日志列表门面（VirtualLogList）——内部委托 LogListView + LogListModel + LogFormatFilterWorker。

历史实现是 QPlainTextEdit 持全量 600 行，导致内存膨胀与滚动脆弱。本门面保留原对外
API（set_items/append_items/set_search_keyword/scroll_to_*/raw_message_at/...），
内部改用真虚拟化 QListView + 模型，仅渲染可见行；格式化/筛选可经 worker 后台化。
调用方（update_flow / log_event_manager / log_container_ui）零改动。
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from components.log.log_format_filter_worker import LogFormatFilterWorker
from components.log.log_list_model import LogListModel
from components.log.log_list_view import LogListView
from components.log.plain_log_formatter import format_log_entry
from utils.log.config import config
from utils.logger import global_logger
from utils.rounded_tooltip import dismiss_large_hover_text, show_large_hover_text_at


class _HLSchedulerStub:
    """兼容 log_event_manager 访问 virtual_list._hl_scheduler.cancel()/set_burst_mode()。"""

    def cancel(self) -> None:
        pass

    def set_burst_mode(self, _burst: bool) -> None:
        pass

    def schedule(self, full: bool = False) -> None:  # noqa: ARG002
        pass


def _display_limit() -> int:
    return int(getattr(config, "MAX_LOGS", 600) or 600)


class VirtualLogList(QWidget):
    """Tab 日志虚拟列表门面；对外 API 与历史 VirtualLogList 兼容。"""

    EMPTY_STATE_TEXT = "暂无日志，连接 MQTT 后将在此显示运行记录"

    def __init__(self, parent=None, buffer_size=None):
        super().__init__(parent)
        self.parent = parent
        _ = buffer_size  # 历史参数，忽略（真虚拟化由 QListView 处理）

        self._page_data: Optional[dict] = None
        self._burst_mode = False
        self._applying_theme = False
        self._search_keyword = ""
        self._search_match_count = 0
        self._format_filter_inflight = False
        self._pending_search_keyword = ""
        self._last_find_row = -1

        # 内部组件
        self._model = LogListModel(self)
        self._view = LogListView(self)
        self._view.setModel(self._model)
        self._worker = LogFormatFilterWorker(self)
        self._worker.formatted.connect(self._on_worker_formatted, Qt.ConnectionType.QueuedConnection)
        self._filter_id = 0

        # 兼容属性
        self._hl_scheduler = _HLSchedulerStub()
        self.vertical_scrollbar = self._view.verticalScrollBar()

        # hover tooltip
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(int(getattr(config, "LOG_TOOLTIP_HOVER_MS", 300) or 300))
        self._hover_timer.timeout.connect(self._show_hover_tooltip)
        self._hover_pending_pos = None
        self._view.setMouseTracking(True)
        self._view.viewport().installEventFilter(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._view)

    # ------ 页签绑定 ------

    def bind_page_data(self, page_data) -> None:
        self._page_data = page_data

    # ------ 兼容属性 ------

    @property
    def items(self) -> list:
        return self._model.items()

    @property
    def scroll_area(self):
        """兼容 log_container_ui: page_data['log_text_edit'] = virtual_list.scroll_area。"""
        return self._view

    def get_search_match_count(self) -> int:
        return self._search_match_count

    def get_pool_stats(self) -> dict:
        return {}

    def get_perf_metrics(self) -> dict:
        return {"search_matches": self._search_match_count}

    # ------ burst / 搜索 ------

    def set_burst_mode(self, burst: bool) -> None:
        self._burst_mode = bool(burst)
        self._hl_scheduler.set_burst_mode(self._burst_mode)
        if self._burst_mode:
            dismiss_large_hover_text()

    def set_search_keyword(self, keyword: str, *, immediate: bool = True) -> None:
        self._search_keyword = keyword or ""
        self._model.set_search_keyword(self._search_keyword)
        if self._format_filter_inflight:
            self._pending_search_keyword = self._search_keyword
            return
        self._apply_search_keyword_to_view()
        if immediate:
            self._recompute_search_match_count()
            self._refresh_count_badge()

    def _apply_search_keyword_to_view(self) -> None:
        self._view.set_search_keyword(self._search_keyword)
        self._recompute_search_match_count()
        self._refresh_count_badge()

    def _recompute_search_match_count(self) -> None:
        kw = self._search_keyword.lower()
        if not kw:
            self._search_match_count = 0
            return
        count = 0
        for entry in self._model.entries():
            msg = entry.get("message_lower")
            if msg is None:
                m = entry.get("message", "")
                msg = m.lower() if isinstance(m, str) else ""
            if kw in (msg or ""):
                count += 1
        self._search_match_count = count

    def _refresh_count_badge(self) -> None:
        """用显示数（model.rowCount，已筛选）+ 搜索匹配数更新计数徽章。

        修复：worker 全量同步路径提前 return 未调用 _update_log_count_label，
        且旧徽章用 raw backing 数而非显示数。此处由 facade 在数据/搜索变更后统一更新。
        """
        page = self._page_data
        if not page:
            return
        label = page.get("log_count_label")
        if label is None:
            return
        try:
            cnt = self._model.rowCount()
        except Exception:
            return
        text = f"日志: {cnt}条"
        kw = self._search_keyword
        # 仅在有日志时显示搜索匹配后缀（清空后保持简洁"0条"，与历史行为一致）
        if cnt > 0 and kw:
            m = self._search_match_count
            text += f" · {m}处匹配" if m > 0 else " · 无匹配"
        if page.get("_last_log_count_label_text") != text:
            try:
                label.setText(text)
                page["_last_log_count_label_text"] = text
            except RuntimeError:
                pass

    def find_next(self, *, backward: bool = False) -> bool:
        """F3 下一处：在模型条目里按当前 keyword 查找下一个匹配行并滚动到它。"""
        kw = self._search_keyword.lower()
        if not kw:
            return False
        entries = self._model.entries()
        if not entries:
            return False
        current = self._last_find_row
        n = len(entries)
        order = range(current + 1, n) if not backward else range(current - 1, -1, -1)
        for i in order:
            msg = entries[i].get("message_lower") or ""
            if kw in msg:
                self._last_find_row = i
                self._view.scroll_to_index(i)
                return True
        # 环绕
        wrap = range(0, current) if not backward else range(n - 1, current, -1)
        for i in wrap:
            msg = entries[i].get("message_lower") or ""
            if kw in msg:
                self._last_find_row = i
                self._view.scroll_to_index(i)
                return True
        return False

    def copy_selection(self) -> bool:
        return self._view.copy_selection()

    def select_all(self) -> None:
        self._view.select_all()

    # ------ 数据替换/追加（主线程格式化，供直接调用；update_flow 走 worker 路径） ------

    def set_items(self, items) -> None:
        entries = list(items) if items else []
        limit = _display_limit()
        if len(entries) > limit:
            entries = entries[-limit:]
        display_texts = [format_log_entry(log, for_display=True) for log in entries]
        self._model.replace_all(entries, display_texts)
        self._apply_search_keyword_to_view()
        self._sync_empty_state()
        self._auto_scroll_if_appropriate()

    def append_items(self, new_items) -> None:
        new_entries = list(new_items) if new_items else []
        if not new_entries:
            return
        new_texts = [format_log_entry(log, for_display=True) for log in new_entries]
        self._model.append_tail(new_entries, new_texts)
        # 维护显示上限
        limit = _display_limit()
        if self._model.rowCount() > limit:
            self._model.trim_head(limit)
        self._apply_search_keyword_to_view()
        self._sync_empty_state()
        self._auto_scroll_if_appropriate()

    def clear_items(self) -> None:
        self._model.clear()
        self._search_match_count = 0
        self._sync_empty_state()
        self._refresh_count_badge()

    def clear_all_caches(self) -> None:
        # 模型化后无独立 format cache；保留方法兼容 log_memory_guard 调用
        pass

    def flush_materialize(self) -> None:
        # 真虚拟化按需渲染，无需显式 materialize
        pass

    # ------ worker 回调（update_flow 提交 worker 后由此 apply diff） ------

    def submit_format_filter(
        self,
        raw_logs: list,
        filter_type: str,
        dev_key_filter: str,
        search_keyword: str,
    ) -> None:
        """提交后台格式化/筛选（stale 守卫：仅最新 filter_id 的结果被 apply）。"""
        self._search_keyword = search_keyword or ""
        self._pending_search_keyword = self._search_keyword
        self._model.set_search_keyword(self._search_keyword)
        self._format_filter_inflight = True
        self._filter_id += 1
        self._worker.submit(
            self._filter_id, raw_logs, filter_type, dev_key_filter, search_keyword
        )

    def _on_worker_formatted(self, wrapped) -> None:
        from utils.async_task import DictWrapper

        data = wrapped.data if isinstance(wrapped, DictWrapper) else wrapped
        if not isinstance(data, dict):
            return
        if data.get("filter_id") != self._filter_id:
            return  # stale 结果丢弃
        self._format_filter_inflight = False
        if data.get("error"):
            global_logger.warning(f"[VirtualLogList] 后台格式化失败: {data['error']}")
            self._apply_search_keyword_to_view()
            return
        entries = data.get("entries") or []
        display_texts = data.get("display_texts") or []
        self._model.replace_all(entries, display_texts)
        if self._pending_search_keyword:
            self._search_keyword = self._pending_search_keyword
        self._apply_search_keyword_to_view()
        self._sync_empty_state()
        self._auto_scroll_if_appropriate()

    # ------ 滚动 ------

    def is_at_bottom(self) -> bool:
        return self._view.is_at_bottom()

    def capture_scroll_anchor(self):
        """模型化后无需像素锚点；返回 None 兼容调用方。"""
        return None

    def scroll_to_bottom(self, *, materialize_tail=None) -> None:
        _ = materialize_tail
        # 用户交互窗口内不强制贴底（修复自动贴底与手动滚动打架）
        self._view.maybe_scroll_to_bottom()

    def scroll_to_bottom_light(self) -> None:
        self._view.maybe_scroll_to_bottom()

    def scroll_to_index(self, index: int) -> None:
        self._view.scroll_to_index(index)

    def _auto_scroll_if_appropriate(self) -> None:
        # 仅当贴底（用户未上滑）时自动跟随；用户交互窗口内不贴底
        page = self._page_data or {}
        if page.get("is_user_scrolled", False):
            return
        self._view.maybe_scroll_to_bottom()

    def _sync_user_scrolled_flag_at_bottom(self) -> None:
        page = self._page_data
        if not page:
            return
        if self.is_at_bottom():
            page["is_user_scrolled"] = False

    # ------ hover tooltip ------

    def eventFilter(self, obj, event):  # noqa: N802
        from PyQt6.QtCore import QEvent

        et = event.type()
        if et == QEvent.Type.MouseMove and not self._burst_mode and not self._applying_theme:
            self._hover_pending_pos = event.pos()
            self._hover_timer.start()
        elif et in (QEvent.Type.Wheel, QEvent.Type.MouseButtonPress, QEvent.Type.Leave):
            self._hover_timer.stop()
            self._hover_pending_pos = None
            if et == QEvent.Type.Leave:
                dismiss_large_hover_text()
        return False

    def _show_hover_tooltip(self) -> None:
        pos = self._hover_pending_pos
        if pos is None or self._burst_mode:
            return
        row = self._view.log_index_at_viewport_pos(pos)
        if row is None:
            dismiss_large_hover_text()
            return
        entry = self._model.raw_entry_at(row)
        if not entry:
            return
        msg = entry.get("message") or ""
        if not isinstance(msg, str) or not msg:
            return
        # 仅截断的日志才弹 tooltip 看全文
        if not entry.get("_display_truncated"):
            dismiss_large_hover_text()
            return
        try:
            global_pos = self._view.viewport().mapToGlobal(pos)
            show_large_hover_text_at(global_pos, msg)
        except Exception:
            pass

    def log_index_at_viewport_pos(self, pos) -> Optional[int]:
        return self._view.log_index_at_viewport_pos(pos)

    def raw_message_at(self, index: int) -> str:
        return self._model.raw_message_at(index)

    # ------ 空状态 ------

    def _sync_empty_state(self, *_args) -> None:
        try:
            empty = self._model.rowCount() == 0
            self._view.setStyleSheet(
                self._empty_stylesheet() if empty else ""
            )
        except Exception:
            pass

    def _empty_stylesheet(self) -> str:
        # 用 view 的背景显示空状态文字（简单实现：不绘制文字，仅背景；文字可在 delegate 空 model 时不绘制）
        return ""

    # ------ 主题 ------

    def apply_theme(self) -> None:
        if self._applying_theme:
            return
        self._applying_theme = True
        try:
            dismiss_large_hover_text()
            self._view.viewport().update()
            try:
                vbar = getattr(self._view, "_vbar", None) or self._view.verticalScrollBar()
                self.vertical_scrollbar = vbar
                if vbar is not None and hasattr(vbar, "apply_theme"):
                    vbar.apply_theme()
            except Exception:
                pass
        except RuntimeError:
            return
        finally:
            self._applying_theme = False

    # ------ 清理 ------

    def cleanup(self) -> None:
        try:
            dismiss_large_hover_text()
            self._hover_timer.stop()
            self._view.cleanup()
            self._model.clear()
            global_logger.debug("[VirtualLogList] 资源清理完成")
        except Exception as e:
            global_logger.error(f"[VirtualLogList] 清理资源失败: {e}")
