from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403

from components.alm.ui.assignee_member_picker_popup import AssigneeMemberPickerPopup
from components.alm.ui.member_avatar import format_member_search_row, member_display_name
from components.alm.http.alm_request_worker import (
    ALM_TASK_UPDATE_URL,
    build_alm_task_update_assign_body,
)
from components.alm.http.alm_task_db_save import patch_work_item_snapshot_assignee


class AlmWorkItemAssigneeMixin:
    """ALM mixin: 工作项负责人列点击改派。"""

    def _init_alm_work_item_assignee_state(self) -> None:
        from components.alm.ui.ui_debounce import UiDebounceTimer

        self._alm_work_item_assignee_picker: AssigneeMemberPickerPopup | None = None
        self._alm_work_item_assignee_search_status = QLabel()
        self._alm_work_item_assignee_search_status.hide()
        self._alm_work_item_assignee_target_row: int | None = None
        self._alm_work_item_assignee_target_uuid: str = ""
        self._alm_work_item_assignee_tasks: list[AlmRequestTask] = []
        self._alm_work_item_assignee_search_debounce = UiDebounceTimer(
            self,
            self._run_debounced_work_item_assignee_search,
            delay_ms=200,
        )

    def _ensure_alm_work_item_assignee_picker(self) -> AssigneeMemberPickerPopup:
        picker = getattr(self, "_alm_work_item_assignee_picker", None)
        if picker is None:
            self._init_alm_work_item_assignee_state()
            picker = AssigneeMemberPickerPopup(self.window())
            picker.search_requested.connect(self._schedule_work_item_assignee_search)
            picker.member_selected.connect(self._on_work_item_assignee_member_selected)
            self._alm_work_item_assignee_picker = picker
        return picker

    def _on_work_item_assignee_cell_clicked(self, row_index: int) -> None:
        table = getattr(self, "alm_result_table", None)
        if table is None or self._alm_current_tab_index != ALM_TAB_WORK_ITEMS:
            return
        row = table.task_model.row_at(row_index)
        if row is None:
            return
        task_uuid = str(row[11] if len(row) > 11 else "").strip()
        if not task_uuid:
            return

        self._alm_work_item_assignee_target_row = row_index
        self._alm_work_item_assignee_target_uuid = task_uuid

        index = table.model().index(row_index, self._view_column_for_assignee(table))
        if not index.isValid():
            return
        vp_rect = table.visualRect(index)
        global_rect = QRect(
            table.viewport().mapToGlobal(vp_rect.topLeft()),
            vp_rect.size(),
        )

        picker = self._ensure_alm_work_item_assignee_picker()
        roster_rows = self._member_records_from_work_item_rows()
        picker.set_results(roster_rows)
        current_assign = member_display_name(str(row[0] if len(row) > 0 else ""))
        picker.set_search_text(current_assign)
        picker.show_below_cell(global_rect)
        if current_assign:
            self._schedule_work_item_assignee_search()
        else:
            picker.focus_search()

    def _view_column_for_assignee(self, table: AlmTaskTableView) -> int:
        for view_col in range(table.columnCount()):
            if table.task_model.column_key_at(view_col) == COLUMN_KEY_ASSIGNEE:
                return view_col
        return 0

    def _schedule_work_item_assignee_search(self) -> None:
        self._alm_work_item_assignee_search_debounce.schedule()

    def _run_debounced_work_item_assignee_search(self) -> None:
        picker = getattr(self, "_alm_work_item_assignee_picker", None)
        if picker is None or not picker.isVisible():
            return
        keyword = picker._search_input.text().strip()  # noqa: SLF001
        if not keyword:
            roster_rows = self._member_records_from_work_item_rows()
            picker.set_results(roster_rows)
            return
        self._start_alm_member_search(
            keyword,
            picker,
            self._alm_work_item_assignee_search_status,
            allow_browser_refresh=True,
        )

    def _on_work_item_assignee_member_selected(self, record: dict) -> None:
        normalized = normalize_member_record(record)
        if normalized is None:
            return
        assign_key = str(normalized.get("key", "")).strip() or str(normalized.get("uuid", "")).strip()
        if not assign_key:
            return
        task_uuid = str(self._alm_work_item_assignee_target_uuid or "").strip()
        row_index = self._alm_work_item_assignee_target_row
        if not task_uuid or row_index is None:
            return
        self._start_work_item_assignee_update(
            task_uuid,
            row_index=row_index,
            assign_key=assign_key,
            member_record=normalized,
        )

    def _start_work_item_assignee_update(
        self,
        task_uuid: str,
        *,
        row_index: int,
        assign_key: str,
        member_record: dict[str, str],
        _skip_token_refresh: bool = False,
    ) -> None:
        token = str(task_uuid or "").strip()
        assign = str(assign_key or "").strip()
        if not token or not assign:
            return

        if not _skip_token_refresh and self._maybe_refresh_access_token_before_request(
            reason="work-item-assignee-pre-request",
            continue_fn=lambda: self._start_work_item_assignee_update(
                token,
                row_index=row_index,
                assign_key=assign,
                member_record=member_record,
                _skip_token_refresh=True,
            ),
        ):
            return

        session = load_alm_session()
        cookie = session.get("cookie", "")
        authorization = session.get("authorization", "")
        if not cookie and not authorization:
            self._refresh_alm_auth_or_prompt(
                reason="work-item-assignee-session-missing",
                on_success=lambda: self._start_work_item_assignee_update(
                    token,
                    row_index=row_index,
                    assign_key=assign,
                    member_record=member_record,
                ),
            )
            return

        payload = build_alm_task_update_assign_body(token, assign)
        task = AlmRequestTask(
            ALM_TASK_UPDATE_URL,
            payload,
            authorization if not cookie else "",
            cookie if cookie else "",
        )
        task.credential_type = "cookie" if cookie else "authorization"
        task.allow_browser_refresh = True
        task.alm_request_kind = "work_item_assignee"
        task.task_uuid = token
        task.row_index = row_index
        task.member_record = dict(member_record)
        task.signals.finished.connect(
            lambda result, t=task: self._on_work_item_assignee_update_finished(t, result), Qt.ConnectionType.QueuedConnection)
        task.signals.error.connect(
            lambda error_text, t=task: self._on_work_item_assignee_update_error(t, error_text), Qt.ConnectionType.QueuedConnection)
        self._alm_work_item_assignee_tasks.append(task)
        self._alm_task_pool.start(task)
        self._touch_alm_connection_ui()
        global_logger.info(
            "[ALM] POST %s work_item_assignee task=%s assign=%s",
            ALM_TASK_UPDATE_URL,
            token,
            assign,
        )

    def _remove_work_item_assignee_task(self, task: AlmRequestTask) -> None:
        try:
            self._alm_work_item_assignee_tasks.remove(task)
        except ValueError:
            pass
        self._touch_alm_connection_ui()

    def _apply_work_item_assignee_local(
        self,
        *,
        task_uuid: str,
        row_index: int,
        member_record: dict[str, str],
    ) -> None:
        assign_name = format_member_search_row(
            str(member_record.get("name", "")).strip(),
            str(member_record.get("key", "")).strip(),
        )
        assign_uuid = str(member_record.get("uuid", "")).strip()
        assign_key = str(member_record.get("key", "")).strip()

        table = getattr(self, "alm_result_table", None)
        if table is not None:
            row = table.task_model.row_at(row_index)
            if row is not None and str(row[11] if len(row) > 11 else "").strip() == task_uuid:
                updated = list(row)
                updated[0] = assign_name
                table.task_model.patch_row(row_index, tuple(updated))

        def _patch_rows(rows: list[AlmTaskRow]) -> None:
            for index, row in enumerate(rows):
                if str(row[11] if len(row) > 11 else "").strip() != task_uuid:
                    continue
                updated = list(row)
                updated[0] = assign_name
                rows[index] = tuple(updated)

        _patch_rows(self._alm_api_task_rows)
        _patch_rows(self._alm_all_task_rows)

        patch_work_item_snapshot_assignee(
            task_uuid,
            assign_key=assign_key,
            assign_uuid=assign_uuid,
            assign_name=assign_name,
        )

    def _on_work_item_assignee_update_finished(self, task: AlmRequestTask, result: dict) -> None:
        task_uuid = str(getattr(task, "task_uuid", "") or "").strip()
        row_index = getattr(task, "row_index", None)
        member_record = getattr(task, "member_record", {}) or {}

        global_logger.info(
            "[ALM] work_item_assignee response status=%s task=%s",
            result.get("status", ""),
            task_uuid,
        )
        HttpRequestLogPopup.record_snapshot(result, "工作项改派负责人")
        self._record_alm_http_activity("工作项改派负责人", result=result, url=ALM_TASK_UPDATE_URL)

        if self._is_alm_auth_failure(result):
            self._set_alm_online_status(False)
            if getattr(task, "allow_browser_refresh", True):
                self._refresh_alm_auth_or_prompt(
                    reason="work-item-assignee-rejected",
                    on_success=lambda: self._start_work_item_assignee_update(
                        task_uuid,
                        row_index=int(row_index),
                        assign_key=str(member_record.get("key", "") or member_record.get("uuid", "")),
                        member_record=member_record,
                    ),
                )
            self._remove_work_item_assignee_task(task)
            return

        payload = parse_alm_response_preview(result) or {}
        bad_tasks = payload.get("bad_tasks")
        if isinstance(bad_tasks, list) and bad_tasks:
            error_text = str(bad_tasks[0].get("desc", "") if isinstance(bad_tasks[0], dict) else bad_tasks[0])
            global_logger.error("[ALM] work_item_assignee rejected task=%s: %s", task_uuid, error_text)
            self._remove_work_item_assignee_task(task)
            return

        self._set_alm_online_status(True)
        if isinstance(row_index, int) and member_record:
            self._apply_work_item_assignee_local(
                task_uuid=task_uuid,
                row_index=row_index,
                member_record=member_record,
            )
        self._remove_work_item_assignee_task(task)

    def _on_work_item_assignee_update_error(self, task: AlmRequestTask, error_text: str) -> None:
        global_logger.error(
            "[ALM] work_item_assignee request failed task=%s: %s",
            getattr(task, "task_uuid", ""),
            error_text,
        )
        self._remove_work_item_assignee_task(task)

    def _apply_alm_work_item_assignee_theme(self) -> None:
        picker = getattr(self, "_alm_work_item_assignee_picker", None)
        if picker is not None:
            picker.apply_theme()
