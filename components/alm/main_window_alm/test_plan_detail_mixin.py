from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403

from components.alm.ui.alm_test_plan_module_tree_panel import AlmTestPlanModuleTreePanel
from components.alm.ui.alm_test_plan_detail_stats import AlmTestPlanDetailStatsBar
from components.alm.http.alm_test_plan_module_tree import TestPlanModuleSelection
from components.alm.ui.alm_table_column_defs import TABLE_KEY_TEST_PLAN_DETAIL
from components.alm.ui.alm_test_plan_case_progress import decode_test_plan_case_counts
from components.alm.ui.alm_test_plan_case_detail_popup import AlmTestPlanCaseDetailPopup
from components.alm.http.alm_request_worker import (
    AlmRequestTask,
    build_alm_test_plan_case_detail_body,
    build_alm_test_plan_case_detail_url,
    build_alm_test_plan_case_list_body,
    build_alm_test_plan_case_list_url,
    build_alm_test_plan_module_tree_body,
    build_alm_test_plan_module_tree_url,
)
from components.alm.http.alm_response_parse import (
    collect_test_plan_case_modules,
    parse_alm_test_plan_case_detail,
)
from components.alm.http.alm_task_cache import (
    get as get_alm_task_cache,
    is_fresh as is_alm_task_cache_fresh,
    set_entry as set_alm_task_cache,
)
from components.alm.http.alm_response_parse import (
    extract_alm_response_page_info,
    extract_test_plan_summary_from_case_list,
)
from components.alm.http.alm_test_plan_case_db import (
    apply_alm_test_plan_case_detail_snapshot,
    load_alm_test_plan_case_snapshot_by_case_uuid,
    mark_test_plan_case_steps_synced,
)
from components.alm.http.alm_test_plan_case_step_db import save_alm_test_plan_case_steps
from components.alm.http.alm_test_plan_case_rows import (
    append_test_plan_case_rows,
    enrich_test_plan_detail_rows_with_step_stats,
    extract_test_plan_case_rows_from_result,
    extract_test_plan_case_total_count,
    load_test_plan_case_rows,
    patch_test_plan_row_step_stats,
    set_test_plan_case_rows,
)
from components.alm.http.alm_test_plan_case_step_db import (
    actual_result_stats_for_plan_case,
    actual_result_stats_from_steps,
)
from components.alm.http.alm_surface_styles import (
    alm_test_plan_detail_back_btn_style,
    alm_test_plan_detail_header_style,
    alm_test_plan_detail_subtitle_style,
)


class AlmTestPlanDetailMixin:
    """ALM mixin: 测试计划列表 → 计划用例详情导航与请求。"""

    _ALM_TEST_PLAN_PAGE_LIST = 0
    _ALM_TEST_PLAN_PAGE_DETAIL = 1

    def _init_alm_test_plan_detail_state(self) -> None:
        from components.alm.ui.ui_debounce import UiDebounceTimer

        self._alm_test_plan_detail_tasks: list[AlmRequestTask] = []
        self._alm_test_plan_detail_loading_uuid: str | None = None
        self._alm_test_plan_detail_pagination = empty_alm_pagination_state()
        self._alm_test_plan_detail_scroll_hooked = False
        self._alm_test_plan_detail_next_page_debounce = UiDebounceTimer(
            self,
            self._run_debounced_test_plan_detail_next_page,
            delay_ms=120,
        )
        self._alm_test_plan_case_detail_popup: AlmTestPlanCaseDetailPopup | None = None
        self._alm_test_plan_case_detail_tasks: list[AlmRequestTask] = []
        self._alm_test_plan_case_detail_row_index = 0
        self._alm_test_plan_module_tree_tasks: list[AlmRequestTask] = []
        self._alm_test_plan_module_tree_loading_uuid: str | None = None
        self._alm_test_plan_detail_module_filter_uuids: list[str] | None = None
        self._alm_test_plan_detail_module_filter_snapshot: list[str] | None = None
        self._alm_test_plan_detail_module_selection: TestPlanModuleSelection | None = None

    def _build_alm_test_plan_page(self) -> QWidget:
        self._init_alm_test_plan_detail_state()

        page = QWidget()
        page.setObjectName("AlmTestPlanPage")
        page.setStyleSheet(workspace_page_style())
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._alm_test_plan_page_stack = QStackedWidget(page)
        self._alm_test_plan_page_stack.setObjectName("AlmTestPlanPageStack")

        list_page = QWidget(page)
        list_layout = QVBoxLayout(list_page)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(0)

        self.alm_test_plan_table = self._preview_table(TABLE_KEY_TEST_PLANS)
        self._alm_all_test_plan_rows = []
        self.alm_test_plan_table.set_rows([])
        self._install_alm_table_column_width_persistence(self.alm_test_plan_table)
        self._install_alm_table_pagination_trigger(self.alm_test_plan_table, ALM_TAB_TEST_PLAN)
        self.alm_test_plan_table.primary_link_clicked.connect(self._on_alm_test_plan_primary_clicked)
        list_layout.addWidget(self.alm_test_plan_table, 1)

        detail_page = self._build_alm_test_plan_detail_page(page)
        self._alm_test_plan_page_stack.addWidget(list_page)
        self._alm_test_plan_page_stack.addWidget(detail_page)
        self._alm_test_plan_page_stack.setCurrentIndex(self._ALM_TEST_PLAN_PAGE_LIST)

        layout.addWidget(self._alm_test_plan_page_stack, 1)
        self._alm_test_plan_detail_plan_uuid: str | None = None
        self._alm_test_plan_detail_plan_row: AlmTaskRow | None = None
        return page

    def _build_alm_test_plan_detail_page(self, parent: QWidget) -> QWidget:
        page = QWidget(parent)
        page.setObjectName("AlmTestPlanDetailPage")
        page.setStyleSheet(workspace_page_style())
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget(page)
        header.setObjectName("AlmTestPlanDetailHeader")
        header.setStyleSheet(alm_test_plan_detail_header_style())
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(12, 10, 12, 10)
        header_layout.setSpacing(6)

        back_btn = QPushButton("<", header)
        back_btn.setObjectName("AlmTestPlanDetailBackButton")
        back_btn.setStyleSheet(alm_test_plan_detail_back_btn_style())
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        back_btn.clicked.connect(self._on_alm_test_plan_detail_back)
        self._alm_test_plan_detail_back_btn = back_btn
        header_layout.addWidget(back_btn, 0, Qt.AlignmentFlag.AlignLeft)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(12)
        meta_row.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self._alm_test_plan_detail_subtitle = QLabel("", header)
        self._alm_test_plan_detail_subtitle.setObjectName("AlmTestPlanDetailSubtitle")
        self._alm_test_plan_detail_subtitle.setStyleSheet(alm_test_plan_detail_subtitle_style())
        self._alm_test_plan_detail_subtitle.setSizePolicy(
            QSizePolicy.Policy.Maximum,
            QSizePolicy.Policy.Preferred,
        )
        meta_row.addWidget(self._alm_test_plan_detail_subtitle, 0, Qt.AlignmentFlag.AlignVCenter)

        self._alm_test_plan_detail_stats = AlmTestPlanDetailStatsBar(header)
        meta_row.addWidget(self._alm_test_plan_detail_stats, 0, Qt.AlignmentFlag.AlignVCenter)

        header_layout.addLayout(meta_row)
        layout.addWidget(header)

        body = QWidget(page)
        body.setObjectName("AlmTestPlanDetailBody")
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        self._alm_test_plan_module_tree_panel = AlmTestPlanModuleTreePanel(body)
        self._alm_test_plan_module_tree_panel.setMinimumWidth(236)
        self._alm_test_plan_module_tree_panel.setMaximumWidth(360)
        self._alm_test_plan_module_tree_panel.selection_changed.connect(
            self._on_alm_test_plan_module_tree_selection_changed
        )

        self.alm_test_plan_detail_table = self._preview_table(TABLE_KEY_TEST_PLAN_DETAIL)
        self.alm_test_plan_detail_table.setObjectName("AlmTestPlanDetailTable")
        self.alm_test_plan_detail_table.set_rows([])
        self._install_alm_table_column_width_persistence(self.alm_test_plan_detail_table)
        self._install_alm_test_plan_detail_pagination_trigger(self.alm_test_plan_detail_table)
        self.alm_test_plan_detail_table.row_clicked.connect(
            self._on_alm_test_plan_detail_row_clicked
        )

        splitter = QSplitter(Qt.Orientation.Horizontal, body)
        splitter.setObjectName("AlmTestPlanDetailSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._alm_test_plan_module_tree_panel)
        splitter.addWidget(self.alm_test_plan_detail_table)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([248, 760])
        body_layout.addWidget(splitter, 1)
        layout.addWidget(body, 1)
        return page

    def _reset_alm_test_plan_detail_pagination(self) -> None:
        pagination = self._alm_test_plan_detail_pagination
        pagination["active_query_key"] = ""
        pagination["next_page_cursor"] = ""
        pagination["has_next_page"] = False
        pagination["next_page_loading"] = False

    def _install_alm_test_plan_detail_pagination_trigger(
        self,
        table: AlmTaskTableView | None,
    ) -> None:
        if table is None or self._alm_test_plan_detail_scroll_hooked:
            return
        table.verticalScrollBar().valueChanged.connect(self._on_alm_test_plan_detail_scroll)
        self._alm_test_plan_detail_scroll_hooked = True

    def _on_alm_test_plan_detail_scroll(self, value: int) -> None:
        stack = getattr(self, "_alm_test_plan_page_stack", None)
        if stack is None or stack.currentIndex() != self._ALM_TEST_PLAN_PAGE_DETAIL:
            return
        table = getattr(self, "alm_test_plan_detail_table", None)
        if table is None:
            return
        scrollbar = table.verticalScrollBar()
        if scrollbar.maximum() <= 0 or value < scrollbar.maximum():
            return
        self._alm_test_plan_detail_next_page_debounce.schedule()

    def _run_debounced_test_plan_detail_next_page(self) -> None:
        plan_uuid = str(self._alm_test_plan_detail_plan_uuid or "").strip()
        if not plan_uuid:
            return
        pagination = self._alm_test_plan_detail_pagination
        if (
            not pagination["has_next_page"]
            or pagination["next_page_loading"]
            or not pagination["next_page_cursor"]
        ):
            return
        self._fetch_alm_test_plan_detail_cases(
            plan_uuid,
            plan_row=self._alm_test_plan_detail_plan_row,
            force_refresh=True,
            append=True,
            page_after=str(pagination["next_page_cursor"]),
        )

    def _update_alm_test_plan_detail_pagination_from_result(
        self,
        result: dict,
        *,
        page_after: str = "",
    ) -> None:
        page_info = extract_alm_response_page_info(result)
        end_cursor = str(page_info.get("endCursor", "")).strip() if page_info else ""
        has_next = self._page_info_has_next(page_info) if page_info else None
        pagination = self._alm_test_plan_detail_pagination
        pagination["next_page_cursor"] = end_cursor
        pagination["has_next_page"] = bool(
            end_cursor
            and end_cursor != str(page_after or "").strip()
            and (has_next is not False)
        )

    def _on_alm_test_plan_primary_clicked(self, row_index: int) -> None:
        table = getattr(self, "alm_test_plan_table", None)
        if table is None:
            return
        plan_row = table.task_model.row_at(row_index)
        if plan_row is None:
            return
        plan_uuid = str(plan_row[11] if len(plan_row) > 11 else "").strip()
        plan_name = str(plan_row[2] if len(plan_row) > 2 else "").strip()
        if not plan_uuid:
            return
        self._open_alm_test_plan_detail(plan_row, plan_uuid=plan_uuid, plan_name=plan_name)

    def _open_alm_test_plan_detail(
        self,
        plan_row: AlmTaskRow,
        *,
        plan_uuid: str,
        plan_name: str,
    ) -> None:
        stack = getattr(self, "_alm_test_plan_page_stack", None)
        detail_table = getattr(self, "alm_test_plan_detail_table", None)
        if stack is None or detail_table is None:
            return

        self._alm_test_plan_detail_plan_uuid = plan_uuid
        self._alm_test_plan_detail_plan_row = plan_row
        self._alm_test_plan_detail_module_filter_uuids = None
        self._alm_test_plan_detail_module_filter_snapshot = None
        self._alm_test_plan_detail_module_selection = None
        self._reset_alm_test_plan_detail_pagination()

        module_tree = getattr(self, "_alm_test_plan_module_tree_panel", None)
        if module_tree is not None:
            module_tree.set_loading(True)

        self._update_alm_test_plan_detail_header_title(
            plan_name,
            plan_uuid=plan_uuid,
            loading=True,
        )
        self._update_alm_test_plan_detail_subtitle(plan_row, loading=True)

        cached_rows = load_test_plan_case_rows(plan_uuid, prefer_database=True)
        detail_table.set_rows(cached_rows)
        self._update_alm_test_plan_detail_stats(plan_row)
        stack.setCurrentIndex(self._ALM_TEST_PLAN_PAGE_DETAIL)

        self._maybe_flush_deferred_test_plan_cascade(source="detail-open")
        self._fetch_alm_test_plan_module_tree(plan_uuid)
        self._fetch_alm_test_plan_detail_cases(plan_uuid, plan_row=plan_row, force_refresh=False)

    def _format_alm_test_plan_detail_back_label(self, plan_name: str, plan_uuid: str = "") -> str:
        token = str(plan_name or "").strip() or str(plan_uuid or "").strip()
        return f"< {token}" if token else "<"

    def _update_alm_test_plan_detail_header_title(
        self,
        plan_name: str = "",
        *,
        plan_uuid: str = "",
        loading: bool = False,
    ) -> None:
        back_btn = getattr(self, "_alm_test_plan_detail_back_btn", None)
        if back_btn is None:
            return
        if loading:
            back_btn.setText("< 用例加载中…")
            return
        back_btn.setText(
            self._format_alm_test_plan_detail_back_label(plan_name, plan_uuid=plan_uuid)
        )

    def _update_alm_test_plan_detail_subtitle(
        self,
        plan_row: AlmTaskRow | None,
        *,
        loading: bool = False,
        case_count: int | None = None,
        error_text: str = "",
    ) -> None:
        subtitle_label = getattr(self, "_alm_test_plan_detail_subtitle", None)
        stats_bar = getattr(self, "_alm_test_plan_detail_stats", None)
        if subtitle_label is None:
            return
        if error_text:
            subtitle_label.setText(error_text)
            if stats_bar is not None:
                stats_bar.clear_summary()
            plan_row = plan_row or self._alm_test_plan_detail_plan_row
            plan_uuid = str(self._alm_test_plan_detail_plan_uuid or "").strip()
            plan_name = str(plan_row[2] if plan_row is not None and len(plan_row) > 2 else "").strip()
            self._update_alm_test_plan_detail_header_title(
                plan_name,
                plan_uuid=plan_uuid,
            )
            return
        if loading:
            subtitle_label.setText("用例加载中…")
            if stats_bar is not None:
                stats_bar.clear_summary()
            return
        parts: list[str] = []
        if plan_row is not None:
            assign = str(plan_row[0] if len(plan_row) > 0 else "").strip()
            if assign:
                parts.append(f"负责人 {assign}")
        if case_count is not None:
            parts.append(f"共 {case_count} 条用例")
        subtitle_label.setText(" · ".join(parts))
        plan_row = plan_row or self._alm_test_plan_detail_plan_row
        if plan_row is not None:
            plan_name = str(plan_row[2] if len(plan_row) > 2 else "").strip()
            plan_uuid = str(self._alm_test_plan_detail_plan_uuid or "").strip()
            self._update_alm_test_plan_detail_header_title(plan_name, plan_uuid=plan_uuid)

    def _counts_from_plan_row(self, plan_row: AlmTaskRow | None) -> dict[str, int]:
        if plan_row is None:
            return {}
        progress_raw = str(plan_row[14] if len(plan_row) > 14 else "").strip()
        counts = decode_test_plan_case_counts(progress_raw)
        return counts if any(counts.values()) else {}

    def _update_alm_test_plan_detail_stats(
        self,
        plan_row: AlmTaskRow | None,
        *,
        result: dict | None = None,
        plan_uuid: str = "",
    ) -> None:
        stats_bar = getattr(self, "_alm_test_plan_detail_stats", None)
        if stats_bar is None:
            return
        counts = extract_test_plan_summary_from_case_list(result, plan_uuid) if result else {}
        if not any(counts.values()):
            counts = self._counts_from_plan_row(plan_row)
        stats_bar.set_summary(counts)

    def _module_filter_uuids_for_fetch(self) -> list[str] | None:
        tokens = self._alm_test_plan_detail_module_filter_uuids
        if tokens is None:
            return None
        normalized = [str(value).strip() for value in tokens if str(value).strip()]
        return normalized or None

    def _on_alm_test_plan_module_tree_selection_changed(self, selection: object) -> None:
        plan_uuid = str(self._alm_test_plan_detail_plan_uuid or "").strip()
        if not plan_uuid:
            return
        if getattr(self, "_alm_test_plan_module_tree_loading_uuid", None):
            return
        if selection is None or not isinstance(selection, TestPlanModuleSelection):
            self._alm_test_plan_detail_module_filter_uuids = None
            self._alm_test_plan_detail_module_selection = None
        elif selection.kind == "all":
            self._alm_test_plan_detail_module_filter_uuids = None
            self._alm_test_plan_detail_module_selection = selection
        else:
            module_uuids = sorted(selection.module_uuids)
            self._alm_test_plan_detail_module_filter_uuids = module_uuids
            self._alm_test_plan_detail_module_selection = selection
        previous = getattr(self, "_alm_test_plan_detail_module_filter_snapshot", None)
        current = self._alm_test_plan_detail_module_filter_uuids
        if previous == current or (previous is None and current is None):
            return
        self._alm_test_plan_detail_module_filter_snapshot = (
            list(current) if current is not None else None
        )
        self._reset_alm_test_plan_detail_pagination()
        self._fetch_alm_test_plan_detail_cases(
            plan_uuid,
            plan_row=self._alm_test_plan_detail_plan_row,
            force_refresh=True,
        )

    def _fetch_alm_test_plan_module_tree(
        self,
        plan_uuid: str,
        *,
        force_refresh: bool = False,
        _skip_token_refresh: bool = False,
    ) -> None:
        token = str(plan_uuid or "").strip()
        if not token:
            return
        if getattr(self, "_alm_test_plan_module_tree_loading_uuid", None) == token and not force_refresh:
            return
        if not _skip_token_refresh and self._maybe_refresh_access_token_before_request(
            reason="test-plan-module-tree-pre-request",
            continue_fn=lambda: self._fetch_alm_test_plan_module_tree(
                token,
                force_refresh=force_refresh,
                _skip_token_refresh=True,
            ),
        ):
            return

        session = load_alm_session()
        cookie = session.get("cookie", "")
        authorization = session.get("authorization", "")
        if not cookie and not authorization:
            panel = getattr(self, "_alm_test_plan_module_tree_panel", None)
            if panel is not None:
                panel.clear()
            self._refresh_alm_auth_or_prompt(
                reason="test-plan-module-tree-session-missing",
                on_success=lambda: self._fetch_alm_test_plan_module_tree(token, force_refresh=True),
            )
            return

        request_payload = build_alm_test_plan_module_tree_body(token)
        if not force_refresh:
            cached_entry = get_alm_task_cache(request_payload)
            if cached_entry is not None and is_alm_task_cache_fresh(cached_entry):
                self._apply_alm_test_plan_module_tree_result(token, cached_entry.get("result", {}))
                return

        self._alm_test_plan_module_tree_loading_uuid = token
        panel = getattr(self, "_alm_test_plan_module_tree_panel", None)
        if panel is not None:
            panel.set_loading(True)

        request_url = build_alm_test_plan_module_tree_url(token)
        task = AlmRequestTask(
            request_url,
            request_payload,
            authorization if not cookie else "",
            cookie if cookie else "",
        )
        task.credential_type = "cookie" if cookie else "authorization"
        task.allow_browser_refresh = True
        task.plan_uuid = token
        task.alm_request_kind = "test_plan_module_tree"
        task.signals.finished.connect(
            lambda result, t=task: self._on_alm_test_plan_module_tree_finished(t, result)
        )
        task.signals.error.connect(
            lambda error_text, t=task: self._on_alm_test_plan_module_tree_error(t, error_text)
        )
        self._alm_test_plan_module_tree_tasks.append(task)
        self._alm_task_pool.start(task)
        self._touch_alm_connection_ui()

    def _remove_alm_test_plan_module_tree_task(self, task: AlmRequestTask) -> None:
        try:
            self._alm_test_plan_module_tree_tasks.remove(task)
        except ValueError:
            pass
        self._touch_alm_connection_ui()

    def _apply_alm_test_plan_module_tree_result(self, plan_uuid: str, result: dict) -> None:
        if self._alm_test_plan_detail_plan_uuid != plan_uuid:
            return
        panel = getattr(self, "_alm_test_plan_module_tree_panel", None)
        modules = collect_test_plan_case_modules(result)
        if panel is not None:
            panel.set_modules(modules)
        if self._alm_test_plan_module_tree_loading_uuid == plan_uuid:
            self._alm_test_plan_module_tree_loading_uuid = None

    def _on_alm_test_plan_module_tree_finished(self, task: AlmRequestTask, result: dict) -> None:
        if self._runtime_is_shutting_down():
            return
        plan_uuid = str(getattr(task, "plan_uuid", "") or "").strip()
        if self._is_alm_auth_failure(result):
            panel = getattr(self, "_alm_test_plan_module_tree_panel", None)
            if panel is not None:
                panel.clear()
            if getattr(task, "allow_browser_refresh", True):
                self._refresh_alm_auth_or_prompt(
                    reason="test-plan-module-tree-rejected",
                    on_success=lambda uuid=plan_uuid: self._fetch_alm_test_plan_module_tree(
                        uuid,
                        force_refresh=True,
                    ),
                )
            HttpRequestLogPopup.record_snapshot(result)
            self._remove_alm_test_plan_module_tree_task(task)
            if self._alm_test_plan_module_tree_loading_uuid == plan_uuid:
                self._alm_test_plan_module_tree_loading_uuid = None
            return

        self._set_alm_online_status(True)
        request_payload = task.payload if isinstance(getattr(task, "payload", None), dict) else {}
        if request_payload:
            set_alm_task_cache(request_payload, result)
        self._apply_alm_test_plan_module_tree_result(plan_uuid, result)
        HttpRequestLogPopup.record_snapshot(result)
        self._record_alm_http_activity(
            "测试计划功能模块树",
            result=result,
            url=str(getattr(task, "url", "")),
        )
        self._remove_alm_test_plan_module_tree_task(task)

    def _on_alm_test_plan_module_tree_error(self, task: AlmRequestTask, error_text: str) -> None:
        if self._runtime_is_shutting_down():
            return
        plan_uuid = str(getattr(task, "plan_uuid", "") or "").strip()
        global_logger.error("[ALM] test_plan_module_tree failed plan=%s: %s", plan_uuid, error_text)
        panel = getattr(self, "_alm_test_plan_module_tree_panel", None)
        if panel is not None and self._alm_test_plan_detail_plan_uuid == plan_uuid:
            panel.clear()
        self._remove_alm_test_plan_module_tree_task(task)
        if self._alm_test_plan_module_tree_loading_uuid == plan_uuid:
            self._alm_test_plan_module_tree_loading_uuid = None

    def _fetch_alm_test_plan_detail_cases(
        self,
        plan_uuid: str,
        *,
        plan_row: AlmTaskRow | None = None,
        force_refresh: bool = False,
        append: bool = False,
        page_after: str = "",
        _skip_token_refresh: bool = False,
    ) -> None:
        token = str(plan_uuid or "").strip()
        if not token:
            return

        pagination = self._alm_test_plan_detail_pagination
        page_after = str(page_after or "").strip()
        if append:
            if (
                pagination["next_page_loading"]
                or not pagination["has_next_page"]
                or not page_after
            ):
                return
            pagination["next_page_loading"] = True
        elif not page_after:
            self._reset_alm_test_plan_detail_pagination()

        if not _skip_token_refresh and self._maybe_refresh_access_token_before_request(
            reason="test-plan-detail-pre-request",
            continue_fn=lambda: self._fetch_alm_test_plan_detail_cases(
                token,
                plan_row=plan_row,
                force_refresh=force_refresh,
                append=append,
                page_after=page_after,
                _skip_token_refresh=True,
            ),
        ):
            if append:
                pagination["next_page_loading"] = False
            return

        module_filter = self._module_filter_uuids_for_fetch()
        request_payload = build_alm_test_plan_case_list_body(
            token,
            page_after=page_after,
            module_filter_uuids=module_filter,
        )
        if not append and not force_refresh and not page_after:
            cached_entry = get_alm_task_cache(request_payload)
            if cached_entry is not None:
                self._apply_alm_test_plan_detail_result(
                    token,
                    cached_entry.get("result", {}),
                    plan_row=plan_row,
                    append=False,
                    page_after=page_after,
                )
                if is_alm_task_cache_fresh(cached_entry):
                    global_logger.info("[ALM] test_plan_detail cache hit fresh plan=%s", token)
                    return

        session = load_alm_session()
        cookie = session.get("cookie", "")
        authorization = session.get("authorization", "")
        if not cookie and not authorization:
            if append:
                pagination["next_page_loading"] = False
            self._update_alm_test_plan_detail_subtitle(plan_row, error_text="未登录，请先登录 ALM")
            self._refresh_alm_auth_or_prompt(
                reason="test-plan-detail-session-missing",
                on_success=lambda: self._fetch_alm_test_plan_detail_cases(
                    token,
                    plan_row=plan_row,
                    force_refresh=True,
                ),
            )
            return

        request_url = build_alm_test_plan_case_list_url(token)
        request_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if not append:
            self._alm_test_plan_detail_loading_uuid = token
            self._update_alm_test_plan_detail_subtitle(plan_row, loading=True)

        task = AlmRequestTask(
            request_url,
            request_payload,
            authorization if not cookie else "",
            cookie if cookie else "",
        )
        task.credential_type = "cookie" if cookie else "authorization"
        task.allow_browser_refresh = True
        task.plan_uuid = token
        task.alm_request_kind = "test_plan_detail"
        task.append_page = append
        task.page_after = page_after
        task.signals.finished.connect(
            lambda result, t=task: self._on_alm_test_plan_detail_request_finished(t, result)
        )
        task.signals.error.connect(
            lambda error_text, t=task: self._on_alm_test_plan_detail_request_error(t, error_text)
        )
        self._alm_test_plan_detail_tasks.append(task)
        self._alm_task_pool.start(task)
        self._touch_alm_connection_ui()

        snapshot = {
            "method": "POST",
            "url": request_url,
            "request_body": json.dumps(request_payload, ensure_ascii=False, indent=2),
            "request_time": request_time,
        }
        global_logger.info(
            "[ALM] POST %s test_plan_detail plan=%s append=%s after=%s",
            request_url,
            token,
            append,
            page_after or "(first)",
        )
        global_logger.debug("[ALM] test_plan_detail request_body=%s", snapshot["request_body"])

    def _remove_alm_test_plan_detail_task(self, task: AlmRequestTask) -> None:
        try:
            self._alm_test_plan_detail_tasks.remove(task)
        except ValueError:
            pass
        self._touch_alm_connection_ui()

    def _apply_alm_test_plan_detail_result(
        self,
        plan_uuid: str,
        result: dict,
        *,
        plan_row: AlmTaskRow | None = None,
        append: bool = False,
        page_after: str = "",
    ) -> None:
        if self._alm_test_plan_detail_plan_uuid != plan_uuid:
            return

        pagination = self._alm_test_plan_detail_pagination
        new_rows = extract_test_plan_case_rows_from_result(result)
        detail_table = getattr(self, "alm_test_plan_detail_table", None)

        if append:
            before_count = len(load_test_plan_case_rows(plan_uuid) or [])
            merged_rows = append_test_plan_case_rows(plan_uuid, new_rows)
            appended = merged_rows[before_count:]
            if detail_table is not None:
                if appended:
                    detail_table.append_rows(appended)
                elif not merged_rows:
                    detail_table.set_rows(merged_rows)
            new_rows = merged_rows
        else:
            enriched_rows = enrich_test_plan_detail_rows_with_step_stats(plan_uuid, new_rows)
            set_test_plan_case_rows(plan_uuid, enriched_rows)
            if detail_table is not None:
                detail_table.set_rows(enriched_rows)

        self._update_alm_test_plan_detail_pagination_from_result(
            result,
            page_after=page_after,
        )
        pagination["next_page_loading"] = False

        total_count = extract_test_plan_case_total_count(result)
        if total_count is None:
            total_count = len(load_test_plan_case_rows(plan_uuid))
        resolved_row = plan_row or self._alm_test_plan_detail_plan_row
        self._update_alm_test_plan_detail_subtitle(
            resolved_row,
            case_count=total_count,
        )
        self._update_alm_test_plan_detail_stats(
            resolved_row,
            result=result,
            plan_uuid=plan_uuid,
        )
        self._persist_alm_test_plan_detail_snapshots(
            result,
            plan_uuid,
            replace_cases=not append,
        )

    def _on_alm_test_plan_detail_request_finished(self, task: AlmRequestTask, result: dict) -> None:
        if self._runtime_is_shutting_down():
            return
        plan_uuid = str(getattr(task, "plan_uuid", "") or "").strip()
        plan_row = self._alm_test_plan_detail_plan_row
        append = bool(getattr(task, "append_page", False))
        page_after = str(getattr(task, "page_after", "") or "")
        append_kind = "测试计划用例详情" + ("（翻页）" if append else "")

        global_logger.info(
            "[ALM] test_plan_detail response status=%s plan=%s",
            result.get("status", ""),
            plan_uuid,
        )

        if self._is_alm_auth_failure(result):
            result = self._with_auth_failure_hint(result)
            self._set_alm_online_status(False)
            self._update_alm_test_plan_detail_subtitle(plan_row, error_text="会话已过期，请重新登录")
            if getattr(task, "allow_browser_refresh", True):
                self._refresh_alm_auth_or_prompt(
                    reason="test-plan-detail-rejected",
                    on_success=lambda uuid=plan_uuid, row=plan_row: self._fetch_alm_test_plan_detail_cases(
                        uuid,
                        plan_row=row,
                        force_refresh=True,
                    ),
                )
            HttpRequestLogPopup.record_snapshot(result)
            self._record_alm_http_activity(append_kind, result=result, url=str(getattr(task, "url", "")))
            self._remove_alm_test_plan_detail_task(task)
            if append:
                self._alm_test_plan_detail_pagination["next_page_loading"] = False
            if self._alm_test_plan_detail_loading_uuid == plan_uuid:
                self._alm_test_plan_detail_loading_uuid = None
            return

        self._set_alm_online_status(True)
        request_payload = task.payload if isinstance(getattr(task, "payload", None), dict) else {}
        if request_payload:
            set_alm_task_cache(request_payload, result)
        self._apply_alm_test_plan_detail_result(
            plan_uuid,
            result,
            plan_row=plan_row,
            append=append,
            page_after=page_after,
        )

        global_logger.info(
            "[ALM] test_plan_detail applied plan=%s rows=%s append=%s has_next=%s cursor=%s",
            plan_uuid,
            len(load_test_plan_case_rows(plan_uuid)),
            append,
            self._alm_test_plan_detail_pagination["has_next_page"],
            "present" if self._alm_test_plan_detail_pagination["next_page_cursor"] else "",
        )
        HttpRequestLogPopup.record_snapshot(result)
        self._record_alm_http_activity(append_kind, result=result, url=str(getattr(task, "url", "")))
        self._remove_alm_test_plan_detail_task(task)
        if self._alm_test_plan_detail_loading_uuid == plan_uuid:
            self._alm_test_plan_detail_loading_uuid = None

    def _on_alm_test_plan_detail_request_error(self, task: AlmRequestTask, error_text: str) -> None:
        if self._runtime_is_shutting_down():
            return
        plan_uuid = str(getattr(task, "plan_uuid", "") or "").strip()
        append = bool(getattr(task, "append_page", False))
        global_logger.error("[ALM] test_plan_detail request failed plan=%s: %s", plan_uuid, error_text)
        if append:
            self._alm_test_plan_detail_pagination["next_page_loading"] = False
        if self._alm_test_plan_detail_plan_uuid == plan_uuid and not append:
            self._update_alm_test_plan_detail_subtitle(
                self._alm_test_plan_detail_plan_row,
                error_text=f"加载失败：{error_text}",
            )
        request_payload = task.payload if isinstance(getattr(task, "payload", None), dict) else {}
        snapshot = {
            "method": "POST",
            "url": str(getattr(task, "url", "")),
            "request_body": json.dumps(request_payload, ensure_ascii=False, indent=2)
            if request_payload
            else "",
            "status": "ERROR",
            "response_preview": error_text,
        }
        HttpRequestLogPopup.record_snapshot(snapshot)
        self._record_alm_http_activity("测试计划用例详情", result=snapshot, url=str(getattr(task, "url", "")))
        self._remove_alm_test_plan_detail_task(task)
        if self._alm_test_plan_detail_loading_uuid == plan_uuid:
            self._alm_test_plan_detail_loading_uuid = None

    def _on_alm_test_plan_detail_back(self) -> None:
        stack = getattr(self, "_alm_test_plan_page_stack", None)
        if stack is None:
            return
        stack.setCurrentIndex(self._ALM_TEST_PLAN_PAGE_LIST)
        self._alm_test_plan_detail_plan_uuid = None
        self._alm_test_plan_detail_plan_row = None
        self._alm_test_plan_detail_loading_uuid = None
        self._alm_test_plan_detail_module_filter_uuids = None
        self._alm_test_plan_detail_module_filter_snapshot = None
        self._alm_test_plan_detail_module_selection = None
        self._alm_test_plan_module_tree_loading_uuid = None
        module_tree = getattr(self, "_alm_test_plan_module_tree_panel", None)
        if module_tree is not None:
            module_tree.clear()
        self._reset_alm_test_plan_detail_pagination()

    def _test_plan_detail_case_uuid_at_row(self, row_index: int) -> str:
        table = getattr(self, "alm_test_plan_detail_table", None)
        if table is None:
            return ""
        row = table.task_model.row_at(row_index)
        if row is None:
            return ""
        return str(row[11] if len(row) > 11 else "").strip()

    def _test_plan_detail_loaded_case_uuids(self) -> list[str]:
        plan_uuid = str(self._alm_test_plan_detail_plan_uuid or "").strip()
        if not plan_uuid:
            return []
        uuids: list[str] = []
        seen: set[str] = set()
        for row in load_test_plan_case_rows(plan_uuid):
            token = str(row[11] if len(row) > 11 else "").strip()
            if token and token not in seen:
                seen.add(token)
                uuids.append(token)
        return uuids

    def _test_plan_detail_nav_index_for_uuid(self, case_uuid: str) -> int:
        token = str(case_uuid or "").strip()
        if not token:
            return -1
        try:
            return self._test_plan_detail_loaded_case_uuids().index(token)
        except ValueError:
            return -1

    def _test_plan_detail_plan_name(self) -> str:
        plan_row = self._alm_test_plan_detail_plan_row
        if plan_row is None:
            return ""
        return str(plan_row[2] if len(plan_row) > 2 else "").strip()

    def _on_alm_test_plan_detail_row_clicked(self, row_index: int) -> None:
        case_uuid = self._test_plan_detail_case_uuid_at_row(row_index)
        if not case_uuid:
            return
        self._alm_test_plan_case_detail_row_index = row_index
        self._open_alm_test_plan_case_detail_popup(case_uuid, row_index=row_index)

    def _open_alm_test_plan_case_detail_popup(
        self,
        case_uuid: str,
        *,
        row_index: int | None = None,
    ) -> None:
        token = str(case_uuid or "").strip()
        plan_uuid = str(self._alm_test_plan_detail_plan_uuid or "").strip()
        if not token or not plan_uuid:
            return

        case_uuids = self._test_plan_detail_loaded_case_uuids()
        if token not in case_uuids:
            case_uuids.append(token)

        nav_index = self._test_plan_detail_nav_index_for_uuid(token)
        if nav_index < 0:
            nav_index = row_index if row_index is not None else 0
        nav_index = max(0, min(nav_index, len(case_uuids) - 1))
        self._alm_test_plan_case_detail_row_index = nav_index

        popup = self._alm_test_plan_case_detail_popup
        if popup is None or not popup.isVisible():
            popup = AlmTestPlanCaseDetailPopup(
                self,
                plan_name=self._test_plan_detail_plan_name(),
                on_prev=self._show_previous_test_plan_case_detail,
                on_next=self._show_next_test_plan_case_detail,
            )
            self._alm_test_plan_case_detail_popup = popup
        popup.set_navigation(
            case_uuids=case_uuids,
            current_uuid=token,
            can_prev=nav_index > 0,
            can_next=nav_index < len(case_uuids) - 1,
        )
        popup.set_loading(True, message="用例详情加载中…")
        db_snapshot = load_alm_test_plan_case_snapshot_by_case_uuid(plan_uuid, token)
        if db_snapshot.get("condition"):
            popup.prefill_condition(db_snapshot["condition"])
        popup.present()
        self._fetch_alm_test_plan_case_detail(token, plan_uuid=plan_uuid, case_uuids=case_uuids)

    def _merge_test_plan_case_detail_from_db(
        self,
        detail: dict[str, Any],
        *,
        plan_uuid: str,
        case_uuid: str,
    ) -> dict[str, Any]:
        snapshot = load_alm_test_plan_case_snapshot_by_case_uuid(plan_uuid, case_uuid)
        if not snapshot:
            return detail
        merged = dict(detail)
        if not str(merged.get("condition", "")).strip():
            condition = snapshot.get("condition", "")
            if condition:
                merged["condition"] = condition
        return merged

    def _show_previous_test_plan_case_detail(self) -> None:
        case_uuids = self._test_plan_detail_loaded_case_uuids()
        nav_index = self._alm_test_plan_case_detail_row_index
        if nav_index <= 0 or nav_index >= len(case_uuids):
            return
        case_uuid = case_uuids[nav_index - 1]
        if case_uuid:
            self._open_alm_test_plan_case_detail_popup(case_uuid, row_index=nav_index - 1)

    def _show_next_test_plan_case_detail(self) -> None:
        case_uuids = self._test_plan_detail_loaded_case_uuids()
        nav_index = self._alm_test_plan_case_detail_row_index
        if nav_index >= len(case_uuids) - 1:
            return
        case_uuid = case_uuids[nav_index + 1]
        if case_uuid:
            self._open_alm_test_plan_case_detail_popup(case_uuid, row_index=nav_index + 1)

    def _fetch_alm_test_plan_case_detail(
        self,
        case_uuid: str,
        *,
        plan_uuid: str,
        case_uuids: list[str],
        _skip_token_refresh: bool = False,
    ) -> None:
        token = str(case_uuid or "").strip()
        plan_token = str(plan_uuid or "").strip()
        if not token or not plan_token:
            return

        if not _skip_token_refresh and self._maybe_refresh_access_token_before_request(
            reason="test-plan-case-detail-pre-request",
            continue_fn=lambda: self._fetch_alm_test_plan_case_detail(
                token,
                plan_uuid=plan_token,
                case_uuids=case_uuids,
                _skip_token_refresh=True,
            ),
        ):
            return

        nav_index = self._alm_test_plan_case_detail_row_index
        last_case_uuid = ""
        if nav_index > 0 and nav_index - 1 < len(case_uuids):
            last_case_uuid = case_uuids[nav_index - 1]
        elif case_uuids:
            last_case_uuid = case_uuids[0]

        request_payload = build_alm_test_plan_case_detail_body(
            plan_token,
            token,
            last_case_uuid=last_case_uuid,
            nav_case_uuids=case_uuids,
        )

        session = load_alm_session()
        cookie = session.get("cookie", "")
        authorization = session.get("authorization", "")
        if not cookie and not authorization:
            popup = self._alm_test_plan_case_detail_popup
            if popup is not None:
                popup.apply_detail(None, error_text="未登录，请先登录 ALM")
            self._refresh_alm_auth_or_prompt(
                reason="test-plan-case-detail-session-missing",
                on_success=lambda: self._fetch_alm_test_plan_case_detail(
                    token,
                    plan_uuid=plan_token,
                    case_uuids=case_uuids,
                ),
            )
            return

        request_url = build_alm_test_plan_case_detail_url(token)
        task = AlmRequestTask(
            request_url,
            request_payload,
            authorization if not cookie else "",
            cookie if cookie else "",
        )
        task.credential_type = "cookie" if cookie else "authorization"
        task.allow_browser_refresh = True
        task.plan_uuid = plan_token
        task.case_uuid = token
        task.alm_request_kind = "test_plan_case_detail"
        task.signals.finished.connect(
            lambda result, t=task: self._on_alm_test_plan_case_detail_finished(t, result)
        )
        task.signals.error.connect(
            lambda error_text, t=task: self._on_alm_test_plan_case_detail_error(t, error_text)
        )
        self._alm_test_plan_case_detail_tasks.append(task)
        self._alm_task_pool.start(task)
        self._touch_alm_connection_ui()

    def _remove_alm_test_plan_case_detail_task(self, task: AlmRequestTask) -> None:
        try:
            self._alm_test_plan_case_detail_tasks.remove(task)
        except ValueError:
            pass
        self._touch_alm_connection_ui()

    def _on_alm_test_plan_case_detail_finished(self, task: AlmRequestTask, result: dict) -> None:
        if self._runtime_is_shutting_down():
            return
        case_uuid = str(getattr(task, "case_uuid", "") or "").strip()
        popup = self._alm_test_plan_case_detail_popup

        if self._is_alm_auth_failure(result):
            if popup is not None:
                popup.apply_detail(None, error_text="会话已过期，请重新登录")
            if getattr(task, "allow_browser_refresh", True):
                self._refresh_alm_auth_or_prompt(
                    reason="test-plan-case-detail-rejected",
                    on_success=lambda uuid=case_uuid: self._open_alm_test_plan_case_detail_popup(
                        uuid,
                        row_index=self._alm_test_plan_case_detail_row_index,
                    ),
                )
            HttpRequestLogPopup.record_snapshot(result)
            self._remove_alm_test_plan_case_detail_task(task)
            return

        detail = parse_alm_test_plan_case_detail(result)
        if popup is not None:
            if detail is None:
                popup.apply_detail(None, error_text="未能解析用例详情响应")
            else:
                plan_uuid = str(self._alm_test_plan_detail_plan_uuid or "").strip()
                detail = self._merge_test_plan_case_detail_from_db(
                    detail,
                    plan_uuid=plan_uuid,
                    case_uuid=case_uuid,
                )
                popup.apply_detail(detail)
                self._persist_alm_test_plan_case_detail_popup(detail)
        HttpRequestLogPopup.record_snapshot(result)
        self._record_alm_http_activity(
            "测试计划用例详情",
            result=result,
            url=str(getattr(task, "url", "")),
        )
        self._remove_alm_test_plan_case_detail_task(task)

    def _refresh_test_plan_detail_step_stats_cells(
        self,
        *,
        case_uuids: list[str] | None = None,
    ) -> None:
        plan_uuid = str(self._alm_test_plan_detail_plan_uuid or "").strip()
        detail_table = getattr(self, "alm_test_plan_detail_table", None)
        if not plan_uuid or detail_table is None:
            return

        from components.alm.http.alm_test_plan_case_step_db import load_test_plan_actual_result_stats_map

        stats_map = load_test_plan_actual_result_stats_map(plan_uuid)
        if not stats_map and not case_uuids:
            return

        allowed = {str(value).strip() for value in (case_uuids or []) if str(value).strip()}
        model = detail_table.task_model
        stats_col = None
        for view_col in range(detail_table.columnCount()):
            from components.alm.ui.alm_table_column_defs import COLUMN_KEY_ACTUAL_STEP_STATS

            if model.column_key_at(view_col) == COLUMN_KEY_ACTUAL_STEP_STATS:
                stats_col = view_col
                break
        if stats_col is None:
            return

        for row_index, row in enumerate(model.rows()):
            case_uuid = str(row[11] if len(row) > 11 else "").strip()
            if allowed and case_uuid not in allowed:
                continue
            case_id = str(row[12] if len(row) > 12 else "").strip()
            label = stats_map.get(case_uuid) or stats_map.get(case_id) or ""
            patched = patch_test_plan_row_step_stats(row, label)
            if patched != row:
                model.patch_row(row_index, patched)
            cell_index = model.index(row_index, stats_col)
            if cell_index.isValid():
                detail_table.update(cell_index)

    def _persist_alm_test_plan_case_detail_popup(self, detail: dict[str, Any]) -> None:
        plan_uuid = str(self._alm_test_plan_detail_plan_uuid or detail.get("plan_uuid", "")).strip()
        plan_case_key = str(detail.get("plan_case_key", "")).strip()
        if not plan_uuid or not plan_case_key:
            return
        apply_alm_test_plan_case_detail_snapshot(plan_uuid, detail)
        self._schedule_alm_member_cards_refresh()
        steps = detail.get("steps")
        stats_label = ""
        if isinstance(steps, list):
            save_alm_test_plan_case_steps(
                plan_uuid,
                plan_case_key,
                steps,
                case_uuid=str(detail.get("case_uuid", "")).strip(),
                replace=True,
            )
            mark_test_plan_case_steps_synced(
                plan_uuid,
                plan_case_key,
                executed_time_raw=str(detail.get("executed_time", "")).strip(),
            )
            stats_label = actual_result_stats_from_steps(steps)
        if not stats_label:
            stats_label = actual_result_stats_for_plan_case(plan_uuid, plan_case_key)

        case_uuid = str(detail.get("case_uuid", "")).strip()
        detail_table = getattr(self, "alm_test_plan_detail_table", None)
        if detail_table is not None and stats_label and case_uuid:
            model = detail_table.task_model
            for row_index, row in enumerate(model.rows()):
                if str(row[11] if len(row) > 11 else "").strip() != case_uuid:
                    continue
                model.patch_row(row_index, patch_test_plan_row_step_stats(row, stats_label))
                break
        elif case_uuid:
            self._refresh_test_plan_detail_step_stats_cells(case_uuids=[case_uuid])
        self._refresh_test_plan_list_actual_step_stats_for_plan(plan_uuid)

    def _refresh_test_plan_list_actual_step_stats_for_plan(self, plan_uuid: str) -> None:
        token = str(plan_uuid or "").strip()
        if not token:
            return
        from components.alm.http.alm_test_plan_case_step_db import (
            load_plan_level_actual_result_stats_map,
            patch_test_plan_list_row_step_stats,
        )
        from components.alm.http.alm_ui_constants import ALM_TAB_TEST_PLAN
        from components.alm.ui.alm_table_column_defs import COLUMN_KEY_ACTUAL_STEP_STATS

        label = load_plan_level_actual_result_stats_map([token]).get(token, "")
        if self._alm_test_plan_list_uses_database():
            if self._is_alm_tab_active(ALM_TAB_TEST_PLAN):
                self._refresh_test_plan_table_from_database(apply_table=True)
            return

        updated = False
        for index, row in enumerate(self._alm_api_test_plan_rows):
            if str(row[11] if len(row) > 11 else "").strip() != token:
                continue
            self._alm_api_test_plan_rows[index] = patch_test_plan_list_row_step_stats(row, label)
            updated = True
            break
        if not updated:
            return
        rows = list(self._alm_api_test_plan_rows)
        if self._set_alm_rows_for_tab(ALM_TAB_TEST_PLAN, rows):
            self._assign_alm_seen_row_keys(ALM_TAB_TEST_PLAN, rows)
        table = getattr(self, "alm_test_plan_table", None)
        if table is None or not self._is_alm_tab_active(ALM_TAB_TEST_PLAN):
            return
        model = table.task_model
        stats_col = None
        for view_col in range(table.columnCount()):
            if model.column_key_at(view_col) == COLUMN_KEY_ACTUAL_STEP_STATS:
                stats_col = view_col
                break
        for row_index, row in enumerate(model.rows()):
            if str(row[11] if len(row) > 11 else "").strip() != token:
                continue
            model.patch_row(row_index, self._alm_api_test_plan_rows[row_index])
            if stats_col is not None:
                cell_index = model.index(row_index, stats_col)
                if cell_index.isValid():
                    table.update(cell_index)
            break

    def _on_alm_test_plan_case_detail_error(self, task: AlmRequestTask, error_text: str) -> None:
        if self._runtime_is_shutting_down():
            return
        popup = self._alm_test_plan_case_detail_popup
        if popup is not None:
            popup.apply_detail(None, error_text=f"加载失败：{error_text}")
        self._remove_alm_test_plan_case_detail_task(task)

    def _apply_alm_test_plan_detail_theme(self) -> None:
        detail_page_stack = getattr(self, "_alm_test_plan_page_stack", None)
        if detail_page_stack is None:
            return
        page = detail_page_stack.widget(self._ALM_TEST_PLAN_PAGE_DETAIL)
        if page is None:
            return
        header = page.findChild(QWidget, "AlmTestPlanDetailHeader")
        if header is not None:
            header.setStyleSheet(alm_test_plan_detail_header_style())
        back_btn = page.findChild(QPushButton, "AlmTestPlanDetailBackButton")
        if back_btn is not None:
            back_btn.setStyleSheet(alm_test_plan_detail_back_btn_style())
        subtitle = page.findChild(QLabel, "AlmTestPlanDetailSubtitle")
        if subtitle is not None:
            subtitle.setStyleSheet(alm_test_plan_detail_subtitle_style())
        detail_table = getattr(self, "alm_test_plan_detail_table", None)
        if detail_table is not None:
            detail_table.apply_theme()
        stats_bar = getattr(self, "_alm_test_plan_detail_stats", None)
        if stats_bar is not None:
            stats_bar.apply_theme()
        module_tree = getattr(self, "_alm_test_plan_module_tree_panel", None)
        if module_tree is not None:
            module_tree.apply_theme()
