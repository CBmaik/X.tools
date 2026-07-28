from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


class AlmRequestCoreMixin:
    """ALM mixin: request core"""
    def _start_alm_request(
        self,
        allow_browser_refresh: bool = True,
        *,
        force_refresh: bool = False,
        page_after: str = "",
        append: bool = False,
        tab_index: int | None = None,
        _skip_token_refresh: bool = False,
    ) -> None:
        if self._alm_sidebar_blocks_list_fetch():
            return
        if not _skip_token_refresh and self._maybe_refresh_access_token_before_request(
            reason="list-pre-request",
            continue_fn=lambda: self._start_alm_request(
                allow_browser_refresh=allow_browser_refresh,
                force_refresh=force_refresh,
                page_after=page_after,
                append=append,
                tab_index=tab_index,
                _skip_token_refresh=True,
            ),
        ):
            return

        tab_index = self._alm_current_tab_index if tab_index is None else tab_index
        if not append and self._alm_should_skip_list_network_fetch():
            self._complete_alm_list_request_cycle(append=False, tab_index=tab_index)
            return
        pagination = self._alm_pagination(tab_index)
        page_after = str(page_after or "").strip()
        append = bool(append or page_after)
        if append and tab_index != self._alm_current_tab_index:
            if not getattr(self, "_alm_full_sync_running", False):
                return
        if append:
            if (
                pagination["next_page_loading"]
                or not pagination["has_next_page"]
                or not page_after
            ):
                return
            pagination["next_page_loading"] = True

        session = load_alm_session()
        cookie = session.get("cookie", "")
        authorization = session.get("authorization", "")
        credential_type = "cookie" if cookie else "authorization"
        request_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        base_payload = self._build_alm_task_request_payload(tab_index=tab_index)
        query_key = self._alm_query_key_for_payload(base_payload)
        if append and pagination["active_query_key"] and query_key != pagination["active_query_key"]:
            pagination["next_page_loading"] = False
            self._complete_alm_list_request_cycle(append=True)
            return
        if not append:
            pagination["active_query_key"] = query_key
        request_payload = self._build_alm_task_request_payload(page_after=page_after, tab_index=tab_index)
        request_url = self._alm_post_url_for_tab(tab_index)
        request_snapshot = {
            "method": "POST",
            "url": request_url,
            "request_body": json.dumps(request_payload, ensure_ascii=False, indent=2),
            "request_time": request_time,
        }
        filter_group = request_payload.get("variables", {}).get("filterGroup", [])
        filter_entry = filter_group[0] if filter_group else {}
        status_category_in = (
            filter_entry.get("statusCategory_in", []) if isinstance(filter_entry, dict) else []
        )
        if tab_index == ALM_TAB_DEFECTS:
            member_filter = (
                filter_entry.get("owner_in", []) if isinstance(filter_entry, dict) else []
            )
            global_logger.info(
                "[ALM] POST %s tab=%s statusCategory_in=%s owner_in=%s",
                request_url,
                ALM_TAB_LABELS[tab_index],
                status_category_in,
                member_filter,
            )
        elif tab_index == ALM_TAB_TEST_PLAN:
            member_filter = (
                filter_entry.get("assigns_in", []) if isinstance(filter_entry, dict) else []
            )
            status_in = (
                filter_entry.get("status_in", []) if isinstance(filter_entry, dict) else []
            )
            date_range = (
                filter_entry.get("_X5cdKi4y_range", {})
                if isinstance(filter_entry, dict)
                else {}
            )
            global_logger.info(
                "[ALM] POST %s tab=%s assigns_in=%s status_in=%s date_range=%s",
                request_url,
                ALM_TAB_LABELS[tab_index],
                member_filter,
                status_in,
                date_range,
            )
        elif tab_index == ALM_TAB_TEST_CASE:
            variables = request_payload.get("variables", {})
            test_case_filters = variables.get("testCaseFilter", [])
            test_case_entry = (
                test_case_filters[0] if isinstance(test_case_filters, list) and test_case_filters else {}
            )
            member_filter = (
                test_case_entry.get("assign_in", []) if isinstance(test_case_entry, dict) else []
            )
            date_range = (
                test_case_entry.get("createTime_range", {})
                if isinstance(test_case_entry, dict)
                else {}
            )
            libraries = (
                test_case_entry.get("testcaseLibrary_in", [])
                if isinstance(test_case_entry, dict)
                else []
            )
            global_logger.info(
                "[ALM] POST %s tab=%s testcaseLibrary_in=%s assign_in=%s date_range=%s search=%s moduleFilter=%s",
                request_url,
                ALM_TAB_LABELS[tab_index],
                libraries,
                member_filter,
                date_range,
                variables.get("search"),
                variables.get("moduleFilter"),
            )
        else:
            member_filter = (
                filter_entry.get("assign_in", []) if isinstance(filter_entry, dict) else []
            )
            global_logger.info(
                "[ALM] POST %s tab=%s statusCategory_in=%s assign_in=%s",
                request_url,
                ALM_TAB_LABELS[tab_index],
                status_category_in,
                member_filter,
            )
        global_logger.debug("[ALM] request_body=%s", request_snapshot["request_body"])
        if cookie:
            global_logger.debug("[ALM] cookie=present")
        elif authorization:
            global_logger.debug("[ALM] authorization=present")
        else:
            global_logger.warning("[ALM] ALM session is empty")
            self._set_alm_online_status(False)
            if allow_browser_refresh:
                if append:
                    pagination["next_page_loading"] = False
                self._stop_alm_refresh_batch()
                self._refresh_alm_auth_or_prompt(
                    reason="session-missing",
                    on_success=lambda tab=tab_index: self._start_alm_request(
                        allow_browser_refresh=False,
                        page_after=page_after,
                        append=append,
                        force_refresh=True,
                        tab_index=tab,
                    ),
                )
                return

            snapshot = {
                **request_snapshot,
                "status": "AUTH_REQUIRED",
                "response_preview": "未获取到 ALM 会话，请先通过浏览器刷新登录态。",
            }
            HttpRequestLogPopup.record_snapshot(snapshot)
            if append:
                pagination["next_page_loading"] = False
            if getattr(self, "_alm_full_sync_running", False):
                self._abort_alm_full_sync("ALM session missing")
                return
            self._stop_alm_refresh_batch()
            self._complete_alm_list_request_cycle(append=append)
            return

        if not cookie:
            expiry = self._get_authorization_expiry(authorization)
            if expiry is not None and expiry <= int(time.time()):
                expires_at = datetime.fromtimestamp(expiry).strftime("%Y-%m-%d %H:%M:%S")
                global_logger.warning("[ALM] authorization token expired before request, exp=%s", expires_at)
                self._set_alm_online_status(False)
                if allow_browser_refresh:
                    if append:
                        pagination["next_page_loading"] = False
                    self._stop_alm_refresh_batch()
                    self._refresh_alm_auth_or_prompt(
                        reason="authorization-expired",
                        on_success=lambda tab=tab_index: self._start_alm_request(
                            allow_browser_refresh=False,
                            page_after=page_after,
                            append=append,
                            force_refresh=True,
                            tab_index=tab,
                            _skip_token_refresh=True,
                        ),
                    )
                    return

                snapshot = {
                    **request_snapshot,
                    "status": "AUTH_EXPIRED",
                    "response_preview": f"ALM Authorization 已过期，过期时间：{expires_at}。请通过浏览器刷新会话后重试。",
                }
                HttpRequestLogPopup.record_snapshot(snapshot)
                if append:
                    pagination["next_page_loading"] = False
                if getattr(self, "_alm_full_sync_running", False):
                    self._abort_alm_full_sync("ALM authorization expired")
                    return
                self._stop_alm_refresh_batch()
                self._complete_alm_list_request_cycle(append=append)
                return

        if not force_refresh and not append:
            cached_entry = get_alm_task_cache(request_payload)
            if cached_entry is not None:
                self._apply_alm_task_result(
                    cached_entry.get("result", {}),
                    from_cache=True,
                    query_key=query_key,
                    tab_index=tab_index,
                )
                if is_alm_task_cache_fresh(cached_entry):
                    global_logger.info("[ALM] task_cache hit fresh, skip network")
                    self._clear_alm_tab_fetch_stale(tab_index)
                    self._complete_alm_list_request_cycle(append=append)
                    return
                global_logger.info("[ALM] task_cache hit stale, refreshing in background")
                self._mark_alm_tab_fetch_stale(tab_index)
                cached_result = cached_entry.get("result", {})
                stale_persist_done = None
                if self._alm_list_uses_database(tab_index):

                    def stale_persist_done() -> None:
                        if tab_index == ALM_TAB_DEFECTS:
                            self._refresh_defect_table_from_database(
                                apply_table=self._is_alm_tab_active(ALM_TAB_DEFECTS),
                            )
                        elif tab_index == ALM_TAB_WORK_ITEMS:
                            self._refresh_work_item_table_from_database(
                                apply_table=self._is_alm_tab_active(ALM_TAB_WORK_ITEMS),
                            )
                        elif tab_index == ALM_TAB_TEST_PLAN:
                            self._refresh_test_plan_table_from_database(
                                apply_table=self._is_alm_tab_active(ALM_TAB_TEST_PLAN),
                            )
                        elif tab_index == ALM_TAB_TEST_CASE:
                            self._refresh_test_case_table_from_database(
                                apply_table=self._is_alm_tab_active(ALM_TAB_TEST_CASE),
                            )

                self._persist_alm_snapshots_from_stale_cache(
                    cached_result if isinstance(cached_result, dict) else {},
                    tab_index=tab_index,
                    on_complete=stale_persist_done,
                )

        self._track_alm_list_request_started(tab_index)
        self._touch_alm_connection_ui()
        task = AlmRequestTask(
            request_url,
            request_payload,
            authorization if not cookie else "",
            cookie if cookie else "",
        )
        task.credential_type = credential_type
        task.allow_browser_refresh = allow_browser_refresh
        task.append_page = append
        task.page_after = page_after
        task.query_key = query_key
        task.alm_tab_index = tab_index
        task.signals.finished.connect(lambda result, t=task: self._on_alm_request_finished(t, result))
        task.signals.error.connect(lambda error_text, t=task: self._on_alm_request_error(t, error_text))
        self._alm_tasks.append(task)
        self._alm_task_pool.start(task)
        self._touch_alm_connection_ui()
    def _remove_alm_task(self, task: AlmRequestTask) -> None:
        try:
            self._alm_tasks.remove(task)
        except ValueError:
            pass
        self._touch_alm_connection_ui()
    def _on_alm_request_finished(self, task: AlmRequestTask, result: dict) -> None:
        if self._runtime_is_shutting_down():
            return
        append = bool(getattr(task, "append_page", False))
        page_after = str(getattr(task, "page_after", "") or "")
        query_key = str(getattr(task, "query_key", "") or "")
        tab_index = int(getattr(task, "alm_tab_index", ALM_TAB_WORK_ITEMS))
        global_logger.info("[ALM] response status=%s", result.get("status", ""))
        from components.alm.support.alm_logger import log_preview_text

        preview_text = log_preview_text(result.get("response_preview", ""))
        global_logger.debug("[ALM] response_preview=%s", preview_text)
        if "Malformed.GraphQL" in preview_text:
            tab_label = (
                ALM_TAB_LABELS[tab_index]
                if 0 <= tab_index < len(ALM_TAB_LABELS)
                else str(tab_index)
            )
            global_logger.warning(
                "[ALM] GraphQL 参数错误 tab=%s，列表可能为空，请检查 search 等 variables",
                tab_label,
            )
        pagination = self._alm_pagination(tab_index)
        if query_key and query_key != pagination["active_query_key"]:
            global_logger.info("[ALM] ignore stale task response after query changed tab=%s", tab_index)
            if append:
                pagination["next_page_loading"] = False
            self._remove_alm_task(task)
            self._complete_alm_list_request_cycle(append=append, tab_index=tab_index)
            return
        if self._is_alm_auth_failure(result):
            result = self._with_auth_failure_hint(result)
            global_logger.warning("[ALM] session expired or rejected")
            self._set_alm_online_status(False)
            if getattr(task, "allow_browser_refresh", True):
                self._refresh_alm_auth_or_prompt(
                    reason="request-rejected",
                    on_success=lambda tab=tab_index: self._start_alm_request(
                        allow_browser_refresh=False,
                        page_after=page_after,
                        append=append,
                        force_refresh=True,
                        tab_index=tab,
                    ),
                )
            HttpRequestLogPopup.record_snapshot(result)
            tab_label = ALM_TAB_LABELS[tab_index] if 0 <= tab_index < len(ALM_TAB_LABELS) else "列表"
            kind = f"{tab_label}列表{'（翻页）' if append else ''}"
            request_url = str(getattr(task, "url", "") or self._alm_post_url_for_tab(tab_index))
            self._record_alm_http_activity(kind, result=result, url=request_url)
            self._remove_alm_task(task)
            if getattr(self, "_alm_full_sync_running", False):
                self._abort_alm_full_sync("session expired or rejected")
                return
            self._stop_alm_refresh_batch()
            self._complete_alm_list_request_cycle(append=append, tab_index=tab_index)
            return

        self._set_alm_online_status(True)
        request_payload = (
            task.payload
            if isinstance(getattr(task, "payload", None), dict)
            else self._build_alm_task_request_payload(tab_index=tab_index)
        )
        set_alm_task_cache(request_payload, result)
        self._apply_alm_task_result(
            result,
            from_cache=False,
            append=append,
            page_after=page_after,
            query_key=query_key,
            tab_index=tab_index,
        )
        HttpRequestLogPopup.record_snapshot(result)
        tab_label = ALM_TAB_LABELS[tab_index] if 0 <= tab_index < len(ALM_TAB_LABELS) else "列表"
        kind = f"{tab_label}列表{'（翻页）' if append else ''}"
        request_url = str(getattr(task, "url", "") or self._alm_post_url_for_tab(tab_index))
        self._record_alm_http_activity(kind, result=result, url=request_url)
        self._remove_alm_task(task)
        self._clear_alm_tab_fetch_stale(tab_index)
        self._complete_alm_list_request_cycle(append=append, tab_index=tab_index)
    def _on_alm_request_error(self, task: AlmRequestTask, error_text: str) -> None:
        if self._runtime_is_shutting_down():
            return
        global_logger.error("[ALM] request failed: %s", error_text)
        if getattr(task, "append_page", False):
            tab_index = int(getattr(task, "alm_tab_index", ALM_TAB_WORK_ITEMS))
            self._alm_pagination(tab_index)["next_page_loading"] = False
        tab_index = int(getattr(task, "alm_tab_index", ALM_TAB_WORK_ITEMS))
        request_payload = (
            task.payload
            if isinstance(getattr(task, "payload", None), dict)
            else self._build_alm_task_request_payload(tab_index=tab_index)
        )
        request_url = str(getattr(task, "url", "") or self._alm_post_url_for_tab(tab_index))
        snapshot = {
            "method": "POST",
            "url": request_url,
            "request_body": json.dumps(request_payload, ensure_ascii=False, indent=2),
            "request_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "ERROR",
            "response_preview": error_text,
        }
        HttpRequestLogPopup.record_snapshot(snapshot)
        append = bool(getattr(task, "append_page", False))
        tab_label = ALM_TAB_LABELS[tab_index] if 0 <= tab_index < len(ALM_TAB_LABELS) else "列表"
        kind = f"{tab_label}列表{'（翻页）' if append else ''}"
        self._record_alm_http_activity(kind, error=error_text, url=request_url)
        self._remove_alm_task(task)
        if getattr(self, "_alm_full_sync_running", False):
            self._abort_alm_full_sync(error_text)
            return
        self._stop_alm_refresh_batch()
        self._complete_alm_list_request_cycle(append=append, tab_index=tab_index)
