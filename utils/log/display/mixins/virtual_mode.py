"""LogDisplayManager mixin: virtual_mode."""

from __future__ import annotations

import time

from utils.logger import global_logger
from utils.qt_main_thread import defer_on_main_thread


class VirtualModeMixin:
    """VirtualLogList 初始化与更新（单一路径）。"""

    @staticmethod
    def _log_count_label_text(log_count: int, search_keyword: str, virtual_list) -> str:
        base = f"日志: {log_count}条"
        if not search_keyword or virtual_list is None:
            return base
        matches = virtual_list.get_search_match_count()
        if matches > 0:
            return f"{base} · {matches}处匹配"
        return f"{base} · 无匹配"

    def _sync_virtual_list_search(self, page_data, virtual_list, search_keyword: str) -> None:
        if virtual_list is None:
            return
        from utils.log.log_burst_controller import LogBurstController

        burst = LogBurstController.is_burst(page_data=page_data)
        virtual_list.set_search_keyword(search_keyword or "", immediate=not burst)
        page_data["_vlist_applied_search"] = search_keyword or ""

    def _update_log_count_label(self, page_data, log_count: int, search_keyword: str, virtual_list) -> None:
        cnt_str = self._log_count_label_text(log_count, search_keyword, virtual_list)
        log_count_label = page_data.get("log_count_label")
        if log_count_label and page_data.get("_last_log_count_label_text") != cnt_str:
            log_count_label.setText(cnt_str)
            page_data["_last_log_count_label_text"] = cnt_str

    def _init_virtual_log_list(self, page_data, log_container):
        """初始化 VirtualLogList（若尚未创建）。"""
        try:
            if page_data.get("virtual_log_list") is not None:
                return

            from components.log.qt_virtual_log_list import VirtualLogList

            old_editor = page_data.get("log_editor")
            toolbar = page_data.get("toolbar")
            if old_editor and old_editor not in (toolbar, page_data.get("virtual_log_list")):
                self._safe_release_editor(old_editor, page_data)

            virtual_list = VirtualLogList(log_container, buffer_size=5)
            virtual_list.bind_page_data(page_data)

            log_layout = log_container.layout()
            if log_layout:
                widgets_to_remove = []
                toolbar_divider = page_data.get("log_toolbar_divider")
                keep = {w for w in (toolbar, toolbar_divider) if w is not None}
                for i in range(log_layout.count()):
                    item = log_layout.itemAt(i)
                    if item and item.widget() and item.widget() not in keep:
                        widgets_to_remove.append(item.widget())

                for widget in widgets_to_remove:
                    widget.hide()
                    widget.setParent(None)
                    from PyQt6.QtCore import QTimer

                    QTimer.singleShot(100, lambda w=widget: w.deleteLater())

                log_layout.addWidget(virtual_list)

            page_data["virtual_log_list"] = virtual_list
            page_data["log_editor"] = virtual_list
            page_data["log_container"] = log_container
            page_data["log_text_edit"] = virtual_list.scroll_area

            global_logger.debug("[LogDisplayManager] VirtualLogList 已初始化")

            if getattr(self, "event_manager", None):
                try:
                    from utils.qt_main_thread import run_on_main_thread

                    run_on_main_thread(
                        lambda: self.event_manager._setup_scrollbar_events(
                            page_data, log_container
                        )
                    )
                except Exception as e:
                    global_logger.warning(
                        f"[LogDisplayManager] 虚拟列表滚动事件绑定失败: {e}"
                    )

        except Exception as e:
            global_logger.error(f"[LogDisplayManager] 初始化 VirtualLogList 失败: {e}")
            raise

    @staticmethod
    def _virtual_scroll_to_bottom(virtual_list, log_count, *, used_append_only):
        """贴底：增量优先 light；全量且条数多时用 light + 周期性完整滚底。"""
        from utils.log.config import config as _cfg

        period = int(getattr(_cfg, "VLOG_LIGHT_BOTTOM_FULL_EVERY_N", 12) or 0)
        light_threshold = int(
            getattr(_cfg, "VLOG_FULL_SYNC_LIGHT_BOTTOM_THRESHOLD", 120) or 120
        )

        def _light():
            virtual_list.scroll_to_bottom_light()

        def _full():
            virtual_list.scroll_to_bottom()

        if used_append_only:
            if period > 0:
                return "periodic"
            _light()
            return

        if log_count > light_threshold:
            _light()
            return

        _full()

    def _apply_virtual_bottom_scroll(
        self, page_data, virtual_list, log_count, used_append_only
    ):
        """执行虚拟列表贴底（含 append 周期精测计数）。"""
        from utils.log.config import config as _cfg

        period = int(getattr(_cfg, "VLOG_LIGHT_BOTTOM_FULL_EVERY_N", 12) or 0)
        mode = self._virtual_scroll_to_bottom(
            virtual_list, log_count, used_append_only=used_append_only
        )
        if mode != "periodic":
            return
        page_data["_vlog_light_bottom_i"] = page_data.get("_vlog_light_bottom_i", 0) + 1
        if page_data["_vlog_light_bottom_i"] % period == 0:
            virtual_list.scroll_to_bottom()
        else:
            virtual_list.scroll_to_bottom_light()

    def _update_log_display_virtual(
        self,
        page_data,
        filtered_logs,
        log_container,
        search_keyword,
        current_version=None,
        *,
        pending_format_refresh=False,
        saved_scroll_position=None,
        incremental_tail=None,
        incremental_display_total=None,
    ):
        """VirtualLogList 更新：全量 set_items 或增量 append_items。"""
        _incremental_tail_mode = incremental_tail is not None
        try:
            page_data["_fallback_count"] = 0
            self._init_virtual_log_list(page_data, log_container)

            virtual_list = page_data["virtual_log_list"]
            if not virtual_list:
                raise ValueError("VirtualLogList 未成功初始化")

            from utils.log.log_burst_controller import LogBurstController

            virtual_list.set_burst_mode(LogBurstController.is_burst(page_data=page_data))

            if incremental_tail is not None:
                if incremental_display_total is None:
                    raise ValueError(
                        "incremental_display_total 与 incremental_tail 必须同时提供"
                    )
                start_time = time.time()
                used_append_only = False
                if incremental_tail:
                    chunk = self._take_append_chunk(page_data, list(incremental_tail))
                    if chunk:
                        virtual_list.append_items(chunk)
                        used_append_only = True
                    self._maybe_schedule_log_backlog(page_data)

                current_log_count = int(incremental_display_total)
                was_at_bottom = not page_data.get("is_user_scrolled", False)
                scroll_anchor = (
                    None if was_at_bottom else virtual_list.capture_scroll_anchor()
                )
                if was_at_bottom:
                    if LogBurstController.is_burst(page_data=page_data):
                        virtual_list.scroll_to_bottom_light()
                    else:
                        self._apply_virtual_bottom_scroll(
                            page_data,
                            virtual_list,
                            current_log_count,
                            used_append_only=used_append_only,
                        )
                elif scroll_anchor is not None:
                    defer_on_main_thread(
                        lambda a=scroll_anchor, vl=virtual_list: vl.restore_scroll_anchor(a)
                    )

                page_data["last_log_count"] = current_log_count
                page_data["last_log_version"] = (
                    current_version
                    if current_version is not None
                    else page_data.get("last_log_version", 0)
                )
                page_data["last_log_type"] = page_data["current_log_type"]
                page_data["last_search_keyword"] = search_keyword
                page_data["last_dev_key_filter"] = page_data.get(
                    "current_search_filter", "全部"
                )

                self._sync_virtual_list_search(page_data, virtual_list, search_keyword)
                self._update_log_count_label(
                    page_data, current_log_count, search_keyword, virtual_list
                )

                elapsed = (time.time() - start_time) * 1000
                if elapsed > 50:
                    global_logger.debug(
                        f"[VirtualScroll] 尾部热路径耗时: {elapsed:.1f}ms (追加={len(incremental_tail)})"
                    )
                return

            current_log_count = len(filtered_logs)
            last_log_count = page_data.get("last_log_count", 0)

            if current_version is None:
                try:
                    from utils.mqtt.mqtt_message_handler import global_tab_logs_manager

                    tab_title = page_data.get("title")
                    if tab_title:
                        current_version = global_tab_logs_manager.get_version(tab_title)
                    else:
                        current_version = 0
                except Exception:
                    current_version = 0

            version_changed_v = page_data.get("last_log_version", 0) != current_version
            needs_full_update = self._virtual_list_needs_full_set_items(
                page_data,
                version_changed_v,
                current_log_count,
                last_log_count,
                pending_format_refresh,
            )

            start_time = time.time()
            used_append_only = False
            if needs_full_update or current_log_count < last_log_count:
                virtual_list.set_items(filtered_logs)
                page_data["_vlog_light_bottom_i"] = 0
            elif current_log_count > last_log_count:
                new_logs = filtered_logs[last_log_count:]
                if new_logs:
                    chunk = self._take_append_chunk(page_data, list(new_logs))
                    if chunk:
                        virtual_list.append_items(chunk)
                        used_append_only = True
                    self._maybe_schedule_log_backlog(page_data)

            was_at_bottom = not page_data.get("is_user_scrolled", False)
            saved_anchor = page_data.pop("_saved_scroll_anchor", None)
            if saved_anchor is not None:
                defer_on_main_thread(
                    lambda vl=virtual_list, a=saved_anchor: vl.restore_scroll_anchor(a)
                )
            elif saved_scroll_position is not None:
                self._restore_scroll_position(page_data, saved_scroll_position)
            elif was_at_bottom:
                self._apply_virtual_bottom_scroll(
                    page_data,
                    virtual_list,
                    current_log_count,
                    used_append_only=used_append_only,
                )

            page_data["last_log_count"] = current_log_count
            page_data["last_log_version"] = current_version
            page_data["last_log_type"] = page_data["current_log_type"]
            page_data["last_search_keyword"] = search_keyword
            page_data["last_dev_key_filter"] = page_data.get(
                "current_search_filter", "全部"
            )

            self._sync_virtual_list_search(page_data, virtual_list, search_keyword)
            self._update_log_count_label(
                page_data, current_log_count, search_keyword, virtual_list
            )

            elapsed = (time.time() - start_time) * 1000
            if elapsed > 50:
                global_logger.debug(
                    f"[VirtualScroll] 更新耗时: {elapsed:.1f}ms (日志数={current_log_count})"
                )

        except Exception as e:
            global_logger.error(
                f"[LogDisplayManager] 虚拟滚动模式更新失败: {e}", exc_info=True
            )
            if _incremental_tail_mode:
                raise
            self._show_error_to_user(page_data, str(e))
