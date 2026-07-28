from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403

from components.alm.ui.alm_work_item_detail_popup import AlmWorkItemDetailPopup
from components.alm.http.alm_task_detail_query import ALM_TASK_DETAIL_URL, build_alm_task_detail_body
from components.alm.http.alm_task_db_load import lookup_work_item_task_key
from components.alm.http.alm_response_parse import parse_alm_task_detail


class AlmWorkItemDetailMixin:
    """ALM mixin: 工作项列点击拉取 Task 详情并展示弹窗。"""

    def _init_alm_work_item_detail_state(self) -> None:
        self._alm_work_item_detail_popup: AlmWorkItemDetailPopup | None = None
        self._alm_work_item_detail_tasks: list[AlmRequestTask] = []
        self._alm_work_item_detail_loading_key: str | None = None
        self._alm_work_item_key_by_uuid: dict[str, str] = {}

    def _ensure_alm_work_item_detail_popup(self) -> AlmWorkItemDetailPopup:
        popup = getattr(self, "_alm_work_item_detail_popup", None)
        if popup is None:
            self._init_alm_work_item_detail_state()
            popup = AlmWorkItemDetailPopup(self.window())
            self._alm_work_item_detail_popup = popup
        return popup

    def _index_work_item_task_keys_from_result(self, result: dict) -> None:
        for task in collect_alm_response_tasks(result):
            if not isinstance(task, dict):
                continue
            task_uuid = str(task.get("uuid", "")).strip()
            task_key = str(task.get("key", "")).strip()
            if task_uuid and task_key:
                self._alm_work_item_key_by_uuid[task_uuid] = task_key

    def _resolve_work_item_task_key(self, task_uuid: str) -> str:
        uuid = str(task_uuid or "").strip()
        if not uuid:
            return ""
        key = lookup_work_item_task_key(uuid)
        if key:
            return key
        cache = getattr(self, "_alm_work_item_key_by_uuid", {})
        return str(cache.get(uuid, "")).strip()

    def _on_work_item_primary_clicked(self, row_index: int) -> None:
        if self._alm_current_tab_index != ALM_TAB_WORK_ITEMS:
            return
        table = getattr(self, "alm_result_table", None)
        if table is None:
            return
        row = table.task_model.row_at(row_index)
        if row is None:
            return
        task_uuid = str(row[11] if len(row) > 11 else "").strip()
        task_number = str(row[12] if len(row) > 12 else "").strip()
        task_name = str(row[2] if len(row) > 2 else "").strip()
        task_key = self._resolve_work_item_task_key(task_uuid)
        if not task_key:
            popup = self._ensure_alm_work_item_detail_popup()
            popup.set_loading(task_number=task_number, task_name=task_name)
            popup.apply_detail(None, error_text="未找到工作项 task_key，请先同步工作项数据")
            popup.present()
            return

        popup = self._ensure_alm_work_item_detail_popup()
        popup.set_loading(task_number=task_number, task_name=task_name)
        popup.present()
        self._fetch_alm_work_item_detail(
            task_key,
            preview_number=task_number,
            preview_name=task_name,
        )

    def _fetch_alm_work_item_detail(
        self,
        task_key: str,
        *,
        preview_number: str = "",
        preview_name: str = "",
        _skip_token_refresh: bool = False,
    ) -> None:
        key = str(task_key or "").strip()
        if not key:
            return

        if not _skip_token_refresh and self._maybe_refresh_access_token_before_request(
            reason="work-item-detail-pre-request",
            continue_fn=lambda: self._fetch_alm_work_item_detail(
                key,
                preview_number=preview_number,
                preview_name=preview_name,
                _skip_token_refresh=True,
            ),
        ):
            return

        session = load_alm_session()
        cookie = session.get("cookie", "")
        authorization = session.get("authorization", "")
        popup = self._ensure_alm_work_item_detail_popup()
        if not cookie and not authorization:
            popup.apply_detail(None, error_text="未登录，请先登录 ALM")
            self._refresh_alm_auth_or_prompt(
                reason="work-item-detail-session-missing",
                on_success=lambda: self._fetch_alm_work_item_detail(
                    key,
                    preview_number=preview_number,
                    preview_name=preview_name,
                ),
            )
            return

        try:
            request_payload = build_alm_task_detail_body(key)
        except ValueError as exc:
            popup.apply_detail(None, error_text=str(exc))
            return

        self._alm_work_item_detail_loading_key = key
        task = AlmRequestTask(
            ALM_TASK_DETAIL_URL,
            request_payload,
            authorization if not cookie else "",
            cookie if cookie else "",
        )
        task.credential_type = "cookie" if cookie else "authorization"
        task.allow_browser_refresh = True
        task.alm_request_kind = "work_item_detail"
        task.work_item_task_key = key
        task.signals.finished.connect(
            lambda result, t=task: self._on_alm_work_item_detail_finished(t, result), Qt.ConnectionType.QueuedConnection)
        task.signals.error.connect(
            lambda error_text, t=task: self._on_alm_work_item_detail_error(t, error_text), Qt.ConnectionType.QueuedConnection)
        self._alm_work_item_detail_tasks.append(task)
        self._alm_task_pool.start(task)
        self._touch_alm_connection_ui()

    def _remove_alm_work_item_detail_task(self, task: AlmRequestTask) -> None:
        try:
            self._alm_work_item_detail_tasks.remove(task)
        except ValueError:
            pass
        self._touch_alm_connection_ui()

    def _on_alm_work_item_detail_finished(self, task: AlmRequestTask, result: dict) -> None:
        if self._runtime_is_shutting_down():
            return
        expected_key = str(getattr(task, "work_item_task_key", "") or "").strip()
        popup = self._alm_work_item_detail_popup

        if self._is_alm_auth_failure(result):
            if popup is not None:
                popup.apply_detail(None, error_text="会话已过期，请重新登录")
            self._remove_alm_work_item_detail_task(task)
            self._refresh_alm_auth_or_prompt(
                reason="work-item-detail-auth-expired",
                on_success=lambda: self._fetch_alm_work_item_detail(expected_key),
            )
            return

        if expected_key and self._alm_work_item_detail_loading_key not in {None, expected_key}:
            self._remove_alm_work_item_detail_task(task)
            return

        status = str(result.get("status", "")).strip()
        if not status.startswith("2"):
            message = str(result.get("response_preview", "")).strip() or f"HTTP {status}"
            if popup is not None:
                popup.apply_detail(None, error_text=message[:800])
            self._remove_alm_work_item_detail_task(task)
            self._alm_work_item_detail_loading_key = None
            return

        detail = parse_alm_task_detail(result)
        if popup is not None:
            if detail is None:
                popup.apply_detail(None, error_text="响应中未包含 task 详情")
            else:
                detail_key = str(detail.get("key", "")).strip()
                if detail_key:
                    uuid = str(detail.get("uuid", "")).strip()
                    if uuid:
                        self._alm_work_item_key_by_uuid[uuid] = detail_key
                popup.apply_detail(detail)
        self._remove_alm_work_item_detail_task(task)
        self._alm_work_item_detail_loading_key = None

    def _on_alm_work_item_detail_error(self, task: AlmRequestTask, error_text: str) -> None:
        if self._runtime_is_shutting_down():
            return
        popup = self._alm_work_item_detail_popup
        if popup is not None:
            popup.apply_detail(None, error_text=error_text or "请求失败")
        self._remove_alm_work_item_detail_task(task)
        self._alm_work_item_detail_loading_key = None
