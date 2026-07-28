from __future__ import annotations

import html

from components.alm.http.alm_filter_store import STATUS_LABEL_BY_CATEGORY
from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


class AlmSyncMixin:
    """ALM mixin: sync"""
    def _install_alm_sync_progress_in_header(self, header: QWidget) -> None:
        self._alm_sync_progress = AlmSyncProgressCapsule(header)
        self._alm_sync_progress.hide()

        def _center_sync_progress(_event=None) -> None:
            bar = getattr(self, "_alm_sync_progress", None)
            if bar is None:
                return
            x = max(0, (header.width() - bar.width()) // 2)
            y = max(0, (header.height() - bar.height()) // 2)
            bar.move(x, y)
            bar.raise_()

        original_resize = header.resizeEvent

        def _header_resize_event(event) -> None:
            original_resize(event)
            _center_sync_progress()

        header.resizeEvent = _header_resize_event  # type: ignore[method-assign]
        _center_sync_progress()
    def _hide_alm_full_sync_progress(self) -> None:
        bar = getattr(self, "_alm_sync_progress", None)
        if bar is not None:
            bar.reset()
    def _alm_full_sync_accumulated_rows(self, tab_index: int) -> int:
        if tab_index == ALM_TAB_WORK_ITEMS:
            return len(self._alm_api_task_rows)
        if tab_index == ALM_TAB_DEFECTS:
            return len(self._alm_api_defect_rows)
        if tab_index == ALM_TAB_TEST_PLAN:
            return len(self._alm_api_test_plan_rows)
        if tab_index == ALM_TAB_TEST_CASE:
            return len(self._alm_api_test_case_rows)
        return 0
    def _alm_full_sync_total_for_tab(self, tab_index: int) -> int | None:
        if tab_index == ALM_TAB_WORK_ITEMS:
            return self._alm_work_item_total_count
        if tab_index == ALM_TAB_DEFECTS:
            return self._alm_defect_total_count
        if tab_index == ALM_TAB_TEST_PLAN:
            return self._alm_test_plan_total_count
        if tab_index == ALM_TAB_TEST_CASE:
            return self._alm_test_case_total_count
        return None
    def _compute_alm_full_sync_progress_ratio(self) -> float:
        order = list(ALM_DATA_TABS)
        done_total = 0
        plan_total = 0
        for tab_index in order:
            total = self._alm_full_sync_total_for_tab(tab_index)
            if total is None or total <= 0:
                continue
            accumulated = self._alm_full_sync_accumulated_rows(tab_index)
            done_total += min(accumulated, total)
            plan_total += total

        if plan_total > 0:
            return min(0.99, done_total / plan_total)

        tab_index = getattr(self, "_alm_full_sync_tab_index", None)
        if tab_index not in order:
            return 0.0

        tab_weight = 1.0 / len(order)
        completed_tabs = order.index(tab_index)
        base = completed_tabs * tab_weight
        pages = int(self._alm_full_sync_pages_fetched.get(tab_index, 0) or 0)
        tab_ratio = min(0.92, max(0.05, pages * 0.12))
        return min(0.99, base + tab_ratio * tab_weight)
    def _update_alm_full_sync_progress(
        self,
        *,
        phase: str = "",
        in_flight: bool = False,
        force_ratio: float | None = None,
    ) -> None:
        if not getattr(self, "_alm_full_sync_running", False):
            return
        bar = getattr(self, "_alm_sync_progress", None)
        if bar is None:
            return

        tab_index = getattr(self, "_alm_full_sync_tab_index", None)
        tab_label = (
            ALM_TAB_LABELS[tab_index]
            if tab_index is not None and 0 <= tab_index < len(ALM_TAB_LABELS)
            else ""
        )
        accumulated = self._alm_full_sync_accumulated_rows(tab_index) if tab_index is not None else 0
        total = self._alm_full_sync_total_for_tab(tab_index) if tab_index is not None else None

        ratio = force_ratio if force_ratio is not None else self._compute_alm_full_sync_progress_ratio()
        if in_flight and force_ratio is None:
            ratio = min(0.99, ratio + 0.012)

        pct = int(round(ratio * 100))
        if phase == "同步完成":
            title, detail, busy = "完成", "", False
        elif phase == "准备同步…":
            title, detail, busy = "0%", "准备中", False
        elif phase:
            title, detail, busy = phase, tab_label, False
        elif in_flight:
            detail_label = tab_label or "同步"
            title, detail, busy = f"{pct}%", detail_label, True
        elif total is not None and total > 0:
            global_done = sum(
                min(self._alm_full_sync_accumulated_rows(t), self._alm_full_sync_total_for_tab(t) or 0)
                for t in ALM_DATA_TABS
                if (self._alm_full_sync_total_for_tab(t) or 0) > 0
            )
            global_total = sum(
                self._alm_full_sync_total_for_tab(t) or 0
                for t in ALM_DATA_TABS
                if (self._alm_full_sync_total_for_tab(t) or 0) > 0
            )
            if global_total > 0:
                detail = f"{global_done}/{global_total}"
            else:
                detail = f"{accumulated}/{total}"
            title, detail, busy = f"{pct}%", detail, False
        elif tab_label:
            title, detail, busy = f"{pct}%", tab_label, False
        else:
            title, detail, busy = f"{pct}%", "同步", False

        bar.set_progress(ratio, title=title, detail=detail, busy=busy)

    def _capture_alm_sync_filter_snapshot(self) -> None:
        if self._alm_filter_panel is None:
            return
        if self._alm_current_tab_index in ALM_DATA_TABS:
            self._capture_alm_statuses_from_panel(self._alm_current_tab_index)
            self._capture_alm_created_dates_from_panel(self._alm_current_tab_index)
            self._capture_alm_page_search()

    def _alm_sync_confirm_member_summary(self) -> str:
        panel = self._alm_filter_panel
        if panel is None:
            return "未设置"
        records = panel.selected_member_records()
        if not records:
            if panel.skip_request_without_members():
                return "未指定（已启用「未选成员不请求」，将跳过拉取）"
            return "全部成员"
        names: list[str] = []
        for record in records:
            raw_name = member_display_name(str(record.get("name", "")).strip())
            if record.get(MEMBER_KIND_KEY) == MEMBER_KIND_USER_GROUP:
                label = f"{raw_name}（用户组）" if raw_name else "用户组"
            else:
                label = raw_name or str(record.get("key", "")).strip() or "未知成员"
            names.append(label)
        summary = "、".join(names)
        if len(summary) > 54:
            return f"{summary[:51]}…等 {len(names)} 项"
        return summary

    def _alm_sync_confirm_status_lines(self) -> list[str]:
        tab_specs = (
            (ALM_TAB_WORK_ITEMS, "工作项"),
            (ALM_TAB_DEFECTS, "缺陷"),
            (ALM_TAB_TEST_PLAN, "测试计划"),
            (ALM_TAB_TEST_CASE, "测试用例"),
        )
        status_sets: list[tuple[str, ...]] = []
        lines: list[str] = []
        for tab_index, short_label in tab_specs:
            categories = self._alm_statuses_for_tab(tab_index)
            status_sets.append(tuple(categories))
            labels = [
                STATUS_LABEL_BY_CATEGORY.get(category, category)
                for category in categories
                if category in STATUS_LABEL_BY_CATEGORY
            ]
            lines.append(f"{short_label}：{'、'.join(labels) if labels else '全部'}")
        if len(set(status_sets)) == 1:
            shared_labels = [
                STATUS_LABEL_BY_CATEGORY.get(category, category)
                for category in status_sets[0]
                if category in STATUS_LABEL_BY_CATEGORY
            ]
            return [f"全部类型：{'、'.join(shared_labels) if shared_labels else '全部'}"]
        return lines

    def _alm_sync_confirm_date_summary(self) -> str:
        created_start, created_end = self._alm_shared_created_dates()
        if created_start and created_end:
            return f"{created_start} 至 {created_end}"
        if created_start:
            return f"{created_start} 起"
        if created_end:
            return f"至 {created_end}"
        return "不限"

    @staticmethod
    def _alm_sync_confirm_html_field(label: str, value: str, *, label_color: str, value_color: str) -> str:
        safe_label = html.escape(label, quote=False)
        safe_value = html.escape(value, quote=False).replace("\n", "<br/>")
        return (
            f"<div style='margin:0 0 8px 0;'>"
            f"<span style='color:{label_color}; font-weight:600;'>{safe_label}</span>"
            f"<div style='margin:2px 0 0 12px; color:{value_color};'>{safe_value}</div>"
            f"</div>"
        )

    @staticmethod
    def _alm_sync_confirm_html_section(title: str, body: str, *, title_color: str) -> str:
        safe_title = html.escape(title, quote=False)
        return (
            f"<div style='margin:0 0 12px 0;'>"
            f"<div style='color:{title_color}; font-weight:600; margin:0 0 8px 0;'>{safe_title}</div>"
            f"{body}"
            f"</div>"
        )

    def _build_alm_full_sync_confirm_message(self) -> str:
        self._capture_alm_sync_filter_snapshot()
        from components.alm.theme_bridge import global_theme_manager

        tokens = global_theme_manager.tokens
        title_color = tokens.text_primary
        body_color = tokens.text_secondary
        muted_color = tokens.text_muted

        member_value = self._alm_sync_confirm_member_summary()
        date_value = self._alm_sync_confirm_date_summary()
        status_lines = self._alm_sync_confirm_status_lines()
        status_value = "<br/>".join(
            f"<span style='display:inline-block; margin:0 0 2px 12px;'>{html.escape(line, quote=False)}</span>"
            for line in status_lines
        )

        filter_body = "".join(
            [
                self._alm_sync_confirm_html_field(
                    "成员",
                    member_value,
                    label_color=title_color,
                    value_color=body_color,
                ),
                self._alm_sync_confirm_html_field(
                    "日期",
                    date_value,
                    label_color=title_color,
                    value_color=body_color,
                ),
                (
                    "<div style='margin:0 0 8px 0;'>"
                    f"<span style='color:{title_color}; font-weight:600;'>状态</span>"
                    f"<div style='margin:2px 0 0 0; color:{body_color}; line-height:1.5;'>{status_value}</div>"
                    "</div>"
                ),
            ]
        )

        steps = (
            "1. 清除本地数据库中的已同步数据",
            "2. 拉取并落库全部工作项",
            "3. 同步缺陷数据",
            "4. 同步测试计划",
            "5. 同步测试用例",
        )
        steps_body = "".join(
            f"<div style='margin:0 0 4px 12px; color:{body_color};'>{html.escape(step, quote=False)}</div>"
            for step in steps
        )

        return (
            f"<div style='line-height:1.5; color:{body_color}; font-size:14px;'>"
            f"{self._alm_sync_confirm_html_section('筛选条件', filter_body, title_color=title_color)}"
            f"<div style='margin:0 0 6px 0; color:{muted_color}; font-size:13px;'>从 ALM 分页拉取，每页 50 条</div>"
            f"{self._alm_sync_confirm_html_section('执行顺序', steps_body, title_color=title_color)}"
            f"<div style='margin:4px 0 0 0; color:{body_color};'>"
            f"{html.escape('数据量较大时可能耗时较长，是否继续？', quote=False)}"
            "</div>"
            "</div>"
        )

    def _on_alm_sync_clicked(self) -> None:
        if self._alm_sync_btn is not None and not self._alm_sync_btn.isEnabled():
            return
        if not ConfirmDialog.show_confirm(
            self,
            title="确认同步",
            message=self._build_alm_full_sync_confirm_message(),
        ):
            return
        self._start_alm_full_sync()
    def _start_alm_full_sync(self) -> None:
        """按筛选条件分页（50 条/页）拉取并落库：先清库 → 工作项 → 缺陷 → 测试计划 → 测试用例。"""
        if self._alm_filter_panel is None:
            return
        if getattr(self, "_alm_full_sync_running", False):
            return

        self._stop_alm_refresh_batch()
        self._alm_full_sync_running = True
        self._alm_full_sync_tab_index = None
        self._alm_full_sync_pages_fetched = {}
        self._alm_full_sync_ui_rows_shown.clear()
        self._alm_full_sync_cache_dirty = False
        self._init_alm_perf_helpers()
        self._alm_full_sync_ui_debounce.cancel()
        self._alm_refresh_batch_running = True
        self._invalidate_alm_member_count_caches()
        global_logger.info("[ALM Full Sync] started")
        self._alm_filter_refresh_dirty_during_sync = False
        self._update_alm_full_sync_progress(phase="正在清空本地缓存…", force_ratio=0.02)
        self._clear_local_db_before_full_sync()

    def _clear_local_db_before_full_sync(self) -> None:
        """全量同步前在后台清空本地快照表，完成后再开始分页拉取。"""
        from PyQt6.QtCore import QObject, QRunnable, Qt, pyqtSignal

        class _ClearSignals(QObject):
            finished = pyqtSignal(object)
            error = pyqtSignal(str)

        class _ClearTask(QRunnable):
            def __init__(self, signals: _ClearSignals) -> None:
                super().__init__()
                self.signals = signals

            def run(self) -> None:
                try:
                    from components.alm.http.alm_task_db_save import clear_alm_synced_snapshot_data

                    deleted = clear_alm_synced_snapshot_data()
                    self.signals.finished.emit(deleted)
                except Exception as exc:
                    self.signals.error.emit(str(exc))

        signals = _ClearSignals(self)
        task = _ClearTask(signals)
        queued = Qt.ConnectionType.QueuedConnection
        signals.finished.connect(self._on_alm_full_sync_db_cleared, queued)
        signals.error.connect(self._on_alm_full_sync_db_clear_error, queued)
        self._alm_full_sync_clear_signals = signals
        pool = getattr(self, "_alm_task_pool", None)
        if pool is not None:
            pool.start(task)
        else:
            from PyQt6.QtCore import QThreadPool

            QThreadPool.globalInstance().start(task)

    def _on_alm_full_sync_db_clear_error(self, error_text: str) -> None:
        if self._runtime_is_shutting_down():
            return
        if not getattr(self, "_alm_full_sync_running", False):
            return
        global_logger.warning("[ALM Full Sync] clear local snapshots failed: %s", error_text)
        self._abort_alm_full_sync(f"清除本地数据失败：{error_text}")

    def _on_alm_full_sync_db_cleared(self, deleted: object) -> None:
        if self._runtime_is_shutting_down():
            return
        if not getattr(self, "_alm_full_sync_running", False):
            return
        detail = deleted if isinstance(deleted, dict) else {}
        total_deleted = sum(int(v or 0) for v in detail.values()) if detail else 0
        global_logger.info(
            "[ALM Full Sync] cleared local snapshots rows=%s detail=%s",
            total_deleted,
            detail,
        )

        try:
            from components.ai.alm_data_tools import invalidate_db_overview_cache

            invalidate_db_overview_cache()
        except Exception:
            pass

        # 清库后内存列表置空，避免 UI 短暂显示旧数据。
        self._alm_api_task_rows = []
        self._alm_api_defect_rows = []
        self._alm_api_test_plan_rows = []
        self._alm_api_test_case_rows = []
        self._alm_api_test_case_member_roster = None
        for tab_index in (
            ALM_TAB_WORK_ITEMS,
            ALM_TAB_DEFECTS,
            ALM_TAB_TEST_PLAN,
            ALM_TAB_TEST_CASE,
        ):
            self._alm_seen_row_keys.setdefault(tab_index, set()).clear()
            self._reset_alm_pagination_state(tab_index=tab_index, clear_rows=True)

        if hasattr(self, "_notify_bi_data_changed"):
            self._notify_bi_data_changed("full_sync_clear", refresh_ui=False)

        self._update_alm_full_sync_progress(phase="准备同步…", force_ratio=0.04)
        self._begin_alm_full_sync_tab(ALM_TAB_WORK_ITEMS)
    def _begin_alm_full_sync_tab(self, tab_index: int) -> None:
        self._alm_full_sync_tab_index = tab_index
        self._alm_full_sync_pages_fetched[tab_index] = 0
        self._alm_full_sync_ui_rows_shown[tab_index] = 0
        self._reset_alm_pagination_state(tab_index=tab_index, clear_rows=True)
        pagination = self._alm_pagination(tab_index)
        pagination["active_query_key"] = ""
        self._alm_seen_row_keys.setdefault(tab_index, set()).clear()

        if tab_index == ALM_TAB_WORK_ITEMS:
            self._alm_api_task_rows = []
        elif tab_index == ALM_TAB_DEFECTS:
            self._alm_api_defect_rows = []
        elif tab_index == ALM_TAB_TEST_PLAN:
            self._alm_api_test_plan_rows = []
        elif tab_index == ALM_TAB_TEST_CASE:
            self._alm_api_test_case_rows = []
            self._alm_api_test_case_member_roster = None

        global_logger.info(
            "[ALM Full Sync] begin tab=%s",
            ALM_TAB_LABELS[tab_index] if 0 <= tab_index < len(ALM_TAB_LABELS) else tab_index,
        )
        self._update_alm_full_sync_progress()
        self._start_alm_full_sync_page(tab_index, page_after="", append=False)
    def _start_alm_full_sync_page(
        self,
        tab_index: int,
        *,
        page_after: str = "",
        append: bool = False,
    ) -> None:
        if not getattr(self, "_alm_full_sync_running", False):
            return
        if self._alm_sidebar_blocks_list_fetch() and self._alm_list_request_in_flight:
            QTimer.singleShot(
                120,
                lambda: self._start_alm_full_sync_page(
                    tab_index,
                    page_after=page_after,
                    append=append,
                ),
            )
            return
        self._update_alm_full_sync_progress(in_flight=True)
        self._start_alm_request(
            force_refresh=True,
            page_after=page_after,
            append=append,
            tab_index=tab_index,
        )
    def _schedule_alm_full_sync_ui_refresh(self, tab_index: int) -> None:
        self._init_alm_perf_helpers()
        self._alm_full_sync_pending_tab = tab_index
        if tab_index == self._alm_current_tab_index:
            self._alm_full_sync_ui_debounce.schedule()
    def _flush_alm_full_sync_ui(self, *, force_full: bool = False) -> None:
        if not getattr(self, "_alm_full_sync_running", False) and not force_full:
            return

        tab_index = self._alm_full_sync_pending_tab
        if tab_index is None:
            tab_index = getattr(self, "_alm_full_sync_tab_index", None)
        if tab_index is None or tab_index != self._alm_current_tab_index:
            return

        if tab_index == ALM_TAB_WORK_ITEMS:
            if self._alm_work_item_list_uses_database():
                return
            rows = list(self._alm_api_task_rows)
            self._set_alm_rows_for_tab(ALM_TAB_WORK_ITEMS, rows)
        elif tab_index == ALM_TAB_DEFECTS:
            if self._alm_defect_list_uses_database():
                return
            rows = list(self._alm_api_defect_rows)
            self._set_alm_rows_for_tab(ALM_TAB_DEFECTS, rows)
        elif tab_index == ALM_TAB_TEST_PLAN:
            rows = list(self._alm_api_test_plan_rows)
            self._set_alm_rows_for_tab(ALM_TAB_TEST_PLAN, rows)
        elif tab_index == ALM_TAB_TEST_CASE:
            if self._alm_test_case_list_uses_database():
                return
            rows = list(self._alm_api_test_case_rows)
            self._set_alm_rows_for_tab(ALM_TAB_TEST_CASE, rows)
        else:
            return

        self._apply_alm_full_sync_table_rows(tab_index, force_full=force_full)
    def _apply_alm_full_sync_table_rows(
        self,
        tab_index: int,
        *,
        force_full: bool,
    ) -> None:
        filtered = list(self._alm_rows_after_panel_filters(tab_index=tab_index))
        if self._alm_focused_member_record:
            filtered = [
                row
                for row in filtered
                if self._row_matches_focused_member(row, tab_index=tab_index)
            ]
        filtered = self._alm_rows_after_page_search(filtered, tab_index=tab_index)

        shown = int(self._alm_full_sync_ui_rows_shown.get(tab_index, 0) or 0)
        delta = len(filtered) - shown
        use_append = (
            not force_full
            and shown > 0
            and delta > 0
            and delta <= 80
        )

        table = self._alm_table_for_tab(tab_index)
        if table is None:
            return

        table.setUpdatesEnabled(False)
        try:
            if use_append:
                self._append_alm_table_rows(filtered[shown:], tab_index=tab_index)
            else:
                self._defer_or_apply_alm_table(tab_index)
        finally:
            table.setUpdatesEnabled(True)

        if not use_append:
            self._schedule_apply_alm_table_column_widths(table)
        self._alm_full_sync_ui_rows_shown[tab_index] = len(filtered)
    def _continue_alm_full_sync_after_page(self, tab_index: int, *, has_next: bool) -> None:
        if not getattr(self, "_alm_full_sync_running", False):
            return
        if tab_index != getattr(self, "_alm_full_sync_tab_index", None):
            return

        pagination = self._alm_pagination(tab_index)
        if has_next:
            next_cursor = str(pagination.get("next_page_cursor", "")).strip()
            if next_cursor:
                self._start_alm_full_sync_page(
                    tab_index,
                    page_after=next_cursor,
                    append=True,
                )
            return

        self._flush_alm_full_sync_ui(force_full=True)
        self._advance_alm_full_sync_to_next_tab()
    def _on_alm_full_sync_page_saved(self, tab_index: int) -> None:
        if not getattr(self, "_alm_full_sync_running", False):
            return
        if tab_index != getattr(self, "_alm_full_sync_tab_index", None):
            return

        pagination = self._alm_pagination(tab_index)
        page_no = int(self._alm_full_sync_pages_fetched.get(tab_index, 0)) + 1
        self._alm_full_sync_pages_fetched[tab_index] = page_no
        self._schedule_alm_full_sync_ui_refresh(tab_index)
        self._update_alm_full_sync_progress()

        if tab_index == ALM_TAB_WORK_ITEMS:
            row_count = len(self._alm_api_task_rows)
            total_count = self._alm_work_item_total_count
        elif tab_index == ALM_TAB_DEFECTS:
            row_count = len(self._alm_api_defect_rows)
            total_count = self._alm_defect_total_count
        elif tab_index == ALM_TAB_TEST_PLAN:
            row_count = len(self._alm_api_test_plan_rows)
            total_count = self._alm_test_plan_total_count
        elif tab_index == ALM_TAB_TEST_CASE:
            row_count = len(self._alm_api_test_case_rows)
            total_count = self._alm_test_case_total_count
        else:
            row_count = 0
            total_count = None

        next_cursor = str(pagination.get("next_page_cursor", "")).strip()
        has_next = bool(pagination.get("has_next_page")) and bool(next_cursor)
        global_logger.info(
            "[ALM Full Sync] tab=%s page=%s accumulated=%s total=%s has_next=%s",
            ALM_TAB_LABELS[tab_index] if 0 <= tab_index < len(ALM_TAB_LABELS) else tab_index,
            page_no,
            row_count,
            total_count,
            has_next,
        )

        gap_ms = self._ALM_FULL_SYNC_PAGE_GAP_MS if has_next else 0
        QTimer.singleShot(
            gap_ms,
            lambda ti=tab_index, next_page=has_next: self._continue_alm_full_sync_after_page(
                ti,
                has_next=next_page,
            ),
        )
    def _advance_alm_full_sync_to_next_tab(self) -> None:
        if not getattr(self, "_alm_full_sync_running", False):
            return
        current = getattr(self, "_alm_full_sync_tab_index", None)
        order = list(ALM_DATA_TABS)
        try:
            next_index = order.index(current) + 1
        except (TypeError, ValueError):
            self._finish_alm_full_sync()
            return
        if next_index < len(order):
            self._begin_alm_full_sync_tab(order[next_index])
        else:
            self._finish_alm_full_sync()
    def _finish_alm_full_sync(self, *, success: bool = True) -> None:
        pages = dict(getattr(self, "_alm_full_sync_pages_fetched", {}) or {})
        if success:
            self._update_alm_full_sync_progress(phase="同步完成", force_ratio=1.0)
        else:
            self._hide_alm_full_sync_progress()
        self._init_alm_perf_helpers()
        self._alm_full_sync_ui_debounce.cancel()
        self._flush_alm_full_sync_ui(force_full=True)
        self._alm_full_sync_running = False
        self._alm_full_sync_tab_index = None
        self._alm_full_sync_pages_fetched = {}
        self._alm_full_sync_ui_rows_shown.clear()
        self._alm_full_sync_pending_tab = None
        if getattr(self, "_alm_full_sync_cache_dirty", False):
            self._schedule_alm_member_cards_refresh(immediate=True)
        self._alm_full_sync_cache_dirty = False
        self._invalidate_alm_db_load_cache()
        try:
            from components.ai.alm_data_tools import invalidate_db_overview_cache

            invalidate_db_overview_cache()
        except ImportError:
            pass
        if success:
            try:
                from components.ai.alm_ai_prewarm import schedule_alm_ai_prewarm

                schedule_alm_ai_prewarm()
            except ImportError:
                pass
            if hasattr(self, "_notify_bi_data_changed"):
                self._notify_bi_data_changed("full_sync_done", refresh_ui=True)
        self._stop_alm_refresh_batch()
        self._apply_work_item_list_display(
            apply_table=self._is_alm_tab_active(ALM_TAB_WORK_ITEMS),
        )
        self._apply_defect_list_display(
            apply_table=self._is_alm_tab_active(ALM_TAB_DEFECTS),
        )
        self._apply_test_plan_list_display(
            apply_table=self._is_alm_tab_active(ALM_TAB_TEST_PLAN),
        )
        self._apply_test_case_list_display(
            apply_table=self._is_alm_tab_active(ALM_TAB_TEST_CASE),
        )
        self._schedule_alm_member_cards_refresh(immediate=True)
        if getattr(self, "_alm_filter_refresh_dirty_during_sync", False):
            self._alm_filter_refresh_dirty_during_sync = False
            self._init_alm_perf_helpers()
            self._alm_filter_refresh_debounce.schedule()
        self._restore_alm_button()
        if success:
            self._xiaotai_autonomous_on_alm_refresh_done()
        global_logger.info("[ALM Full Sync] finished success=%s pages=%s", success, pages)
        if success:
            QTimer.singleShot(700, self._hide_alm_full_sync_progress)
    def _abort_alm_full_sync(self, reason: str) -> None:
        global_logger.error("[ALM Full Sync] aborted: %s", reason)
        self._finish_alm_full_sync(success=False)
