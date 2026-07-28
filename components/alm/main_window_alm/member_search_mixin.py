from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


class AlmMemberSearchMixin:
    """ALM mixin: member search"""
    def _start_alm_member_search(
        self,
        keyword: str,
        result_list: MemberSearchDropdown,
        status_label: QLabel,
        allow_browser_refresh: bool = True,
        _skip_token_refresh: bool = False,
    ) -> None:
        keyword = keyword.strip()
        if not keyword:
            return
        if not _skip_token_refresh and self._maybe_refresh_access_token_before_request(
            reason="member-search-pre-request",
            continue_fn=lambda: self._start_alm_member_search(
                keyword,
                result_list,
                status_label,
                allow_browser_refresh=allow_browser_refresh,
                _skip_token_refresh=True,
            ),
        ):
            return

        session = load_alm_session()
        cookie = session.get("cookie", "")
        authorization = session.get("authorization", "")
        if not cookie and not authorization:
            status_label.setText("会话缺失，正在刷新登录态...")
            if allow_browser_refresh:
                self._refresh_alm_auth_or_prompt(
                    reason="member-search-session-missing",
                    on_success=lambda: self._start_alm_member_search(
                        keyword,
                        result_list,
                        status_label,
                        allow_browser_refresh=False,
                    ),
                )
            return

        payload = build_alm_user_search_body(keyword)
        result_list.setProperty("alm_member_keyword", keyword)
        global_logger.info("[ALM Member Search] POST %s keyword=%s", ALM_USER_SEARCH_URL, keyword)
        global_logger.debug("[ALM Member Search] request_body=%s", json.dumps(payload, ensure_ascii=False))
        task = AlmRequestTask(ALM_USER_SEARCH_URL, payload, authorization if not cookie else "", cookie if cookie else "")
        task.keyword = keyword
        task.allow_browser_refresh = allow_browser_refresh
        task.signals.finished.connect(
            lambda result, t=task, widget=result_list, label=status_label: self._on_alm_member_search_finished(
                t,
                result,
                widget,
                label,
            ), Qt.ConnectionType.QueuedConnection)
        task.signals.error.connect(
            lambda error_text, t=task, label=status_label: self._on_alm_member_search_error(t, error_text, label), Qt.ConnectionType.QueuedConnection)
        self._alm_member_search_tasks.append(task)
        self._alm_task_pool.start(task)
        self._touch_alm_connection_ui()
    def _remove_alm_member_search_task(self, task: AlmRequestTask) -> None:
        try:
            self._alm_member_search_tasks.remove(task)
        except ValueError:
            pass
        self._touch_alm_connection_ui()
    def _on_alm_member_search_finished(
        self,
        task: AlmRequestTask,
        result: dict,
        result_list: MemberSearchDropdown,
        status_label: QLabel,
    ) -> None:
        if self._runtime_is_shutting_down():
            return
        global_logger.info(
            "[ALM Member Search] keyword=%s status=%s",
            getattr(task, "keyword", ""),
            result.get("status", ""),
        )
        global_logger.debug("[ALM Member Search] response_preview=%s", result.get("response_preview", ""))
        HttpRequestLogPopup.record_snapshot(result, "ALM 成员搜索")
        self._record_alm_http_activity("成员搜索", result=result, url=ALM_USER_SEARCH_URL)
        if self._is_alm_auth_failure(result):
            self._set_alm_online_status(False)
            try:
                status_label.setText("会话失效，正在刷新登录态...")
            except RuntimeError:
                self._remove_alm_member_search_task(task)
                return
            if getattr(task, "allow_browser_refresh", True):
                keyword = str(getattr(task, "keyword", "")).strip()
                self._refresh_alm_auth_or_prompt(
                    reason="member-search-rejected",
                    on_success=lambda: self._start_alm_member_search(
                        keyword,
                        result_list,
                        status_label,
                        allow_browser_refresh=False,
                    ),
                )
            self._remove_alm_member_search_task(task)
            return

        rows = self._extract_alm_member_search_rows(result)
        try:
            if result_list.property("alm_member_keyword") != getattr(task, "keyword", ""):
                self._remove_alm_member_search_task(task)
                return
            if rows:
                status_label.setText(f"搜索完成，共 {len(rows)} 条")
                result_list.set_results(rows)
            else:
                status_label.setText("未搜索到成员")
                result_list.hide_popup()
                result_list.clear_results()
        except RuntimeError:
            pass
        self._remove_alm_member_search_task(task)
    def _on_alm_member_search_error(self, task: AlmRequestTask, error_text: str, status_label: QLabel) -> None:
        if self._runtime_is_shutting_down():
            return
        global_logger.error("[ALM Member Search] request failed: %s", error_text)
        snapshot = {
            "method": "POST",
            "url": ALM_USER_SEARCH_URL,
            "request_body": json.dumps(
                build_alm_user_search_body(str(getattr(task, "keyword", "")).strip()),
                ensure_ascii=False,
                indent=2,
            ),
            "request_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "ERROR",
            "response_preview": error_text,
        }
        HttpRequestLogPopup.record_snapshot(snapshot, "ALM 成员搜索失败")
        self._record_alm_http_activity(
            "成员搜索",
            error=error_text,
            url=ALM_USER_SEARCH_URL,
        )
        try:
            status_label.setText(f"搜索失败：{error_text}")
        except RuntimeError:
            pass
        self._remove_alm_member_search_task(task)
    def _extract_alm_member_search_rows(self, result: dict) -> list[dict[str, str]]:
        data = parse_alm_response_preview(result)
        if data is None:
            return []

        rows: list[dict[str, str]] = []
        seen: set[str] = set()

        def visit(value) -> None:
            if len(rows) >= 50:
                return
            if isinstance(value, dict):
                name = str(value.get("name", "")).strip()
                key = str(value.get("key", "")).strip()
                uuid = str(value.get("uuid", "")).strip()
                email = str(value.get("email", "") or value.get("mail", "")).strip()
                if name:
                    record = {
                        "name": name,
                        "key": key,
                        "uuid": uuid,
                        "display": member_search_display_text(format_member_search_row(name, key, uuid)),
                    }
                    if email:
                        record["email"] = email
                        record["display"] = f"{record['display']} {email}".strip()
                    identity = member_record_identity(record)
                    if identity not in seen:
                        seen.add(identity)
                        rows.append(record)
                for child in value.values():
                    visit(child)
            elif isinstance(value, list):
                for item in value:
                    visit(item)

        visit(data)
        return rows
