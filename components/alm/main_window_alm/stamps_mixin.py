from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


class AlmStampsMixin:
    """ALM mixin: stamps"""
    def _start_alm_stamps_request(self, *, _skip_token_refresh: bool = False) -> None:
        if self._alm_stamps_tasks:
            return
        if not _skip_token_refresh and self._maybe_refresh_access_token_before_request(
            reason="stamps-pre-request",
            continue_fn=lambda: self._start_alm_stamps_request(_skip_token_refresh=True),
        ):
            return

        session = load_alm_session()
        cookie = session.get("cookie", "")
        authorization = session.get("authorization", "")
        credential_type = "cookie" if cookie else "authorization"
        request_snapshot = {
            "method": "POST",
            "url": ALM_STAMPS_URL,
            "request_body": json.dumps(ALM_STAMPS_BODY, ensure_ascii=False, indent=2),
            "request_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

        global_logger.info("[ALM Stamps] POST %s", ALM_STAMPS_URL)
        global_logger.debug("[ALM Stamps] request_body=%s", request_snapshot["request_body"])
        if not cookie and not authorization:
            global_logger.warning("[ALM Stamps] ALM session is empty")
            self._alm_stamps_retry_pending = True
            HttpRequestLogPopup.record_snapshot(
                {
                    **request_snapshot,
                    "status": "AUTH_REQUIRED",
                    "response_preview": "未获取到 ALM 会话，启动基础数据请求未发送。",
                },
                "ALM 基础数据",
            )
            return

        if not cookie:
            expiry = self._get_authorization_expiry(authorization)
            if expiry is not None and expiry <= int(time.time()):
                if has_alm_refresh_token():
                    self._alm_stamps_retry_pending = True
                    self._enqueue_alm_token_refresh(
                        reason="stamps-expired",
                        on_success=lambda: self._start_alm_stamps_request(_skip_token_refresh=True),
                    )
                    return
                expires_at = datetime.fromtimestamp(expiry).strftime("%Y-%m-%d %H:%M:%S")
                global_logger.warning("[ALM Stamps] authorization token expired before request, exp=%s", expires_at)
                self._alm_stamps_retry_pending = True
                HttpRequestLogPopup.record_snapshot(
                    {
                        **request_snapshot,
                        "status": "AUTH_EXPIRED",
                        "response_preview": f"ALM Authorization 已过期，启动基础数据请求未发送。过期时间：{expires_at}。",
                    },
                    "ALM 基础数据",
                )
                return

        task = AlmRequestTask(
            ALM_STAMPS_URL,
            dict(ALM_STAMPS_BODY),
            authorization if not cookie else "",
            cookie if cookie else "",
        )
        self._alm_stamps_retry_pending = False
        task.credential_type = credential_type
        task.signals.finished.connect(lambda result, t=task: self._on_alm_stamps_finished(t, result), Qt.ConnectionType.QueuedConnection)
        task.signals.error.connect(lambda error_text, t=task: self._on_alm_stamps_error(t, error_text), Qt.ConnectionType.QueuedConnection)
        self._alm_stamps_tasks.append(task)
        self._alm_task_pool.start(task)
        self._touch_alm_connection_ui()
    def _remove_alm_stamps_task(self, task: AlmRequestTask) -> None:
        try:
            self._alm_stamps_tasks.remove(task)
        except ValueError:
            pass
        self._touch_alm_connection_ui()
    def _on_alm_stamps_finished(self, task: AlmRequestTask, result: dict) -> None:
        if self._runtime_is_shutting_down():
            return
        global_logger.info("[ALM Stamps] response status=%s", result.get("status", ""))
        global_logger.debug("[ALM Stamps] response_preview=%s", result.get("response_preview", ""))
        if self._is_alm_auth_failure(result):
            self._alm_stamps_retry_pending = True
            self._set_alm_online_status(False)
        else:
            self._alm_stamps_retry_pending = False
            self._set_alm_online_status(True)
            user_groups = self._extract_alm_user_groups(result)
            project_names = self._extract_alm_project_names_by_uuid(result)
            update_alm_project_name_lookup(project_names)
            if self._alm_filter_panel is not None:
                self._alm_filter_panel.set_user_group_records(user_groups)
                self._schedule_alm_member_cards_refresh(immediate=True)
            global_logger.info(
                "[ALM Stamps] user_groups_count=%s projects_count=%s",
                len(user_groups),
                len(project_names),
            )
        HttpRequestLogPopup.record_snapshot(result, "ALM 基础数据")
        self._record_alm_http_activity("基础数据", result=result, url=ALM_STAMPS_URL)
        self._remove_alm_stamps_task(task)
    def _extract_alm_user_groups(self, result: dict) -> list[dict[str, str]]:
        payload = parse_alm_response_preview(result)
        if payload is None:
            return []

        data = payload.get("data")
        source = data if isinstance(data, dict) else payload
        group = source.get("group") if isinstance(source, dict) else None
        if not isinstance(group, dict):
            return []

        groups = group.get("groups")
        if not isinstance(groups, list):
            return []

        records: list[dict[str, str]] = []
        seen: set[str] = set()
        for item in groups:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            uuid = str(item.get("uuid", "")).strip()
            if not name or not uuid or uuid in seen:
                continue
            seen.add(uuid)
            member_uuids: list[str] = []
            raw_members = item.get("members")
            if isinstance(raw_members, list):
                for member_id in raw_members:
                    member_uuid = str(member_id or "").strip()
                    if member_uuid and member_uuid not in member_uuids:
                        member_uuids.append(member_uuid)
            records.append({"name": name, "uuid": uuid, "members": member_uuids})
        return records
    def _extract_alm_project_names_by_uuid(self, result: dict) -> dict[str, str]:
        payload = parse_alm_response_preview(result)
        if payload is None:
            return {}

        data = payload.get("data")
        source = data if isinstance(data, dict) else payload
        project = source.get("project") if isinstance(source, dict) else None
        if not isinstance(project, dict):
            return {}

        projects = project.get("projects")
        if not isinstance(projects, list):
            return {}

        names_by_uuid: dict[str, str] = {}
        for item in projects:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            uuid = str(item.get("uuid", "")).strip()
            if name and uuid:
                names_by_uuid[uuid] = name
        return names_by_uuid
    def _on_alm_stamps_error(self, task: AlmRequestTask, error_text: str) -> None:
        if self._runtime_is_shutting_down():
            return
        global_logger.error("[ALM Stamps] request failed: %s", error_text)
        self._alm_stamps_retry_pending = True
        HttpRequestLogPopup.record_snapshot(
            {
                "method": "POST",
                "url": ALM_STAMPS_URL,
                "request_body": json.dumps(ALM_STAMPS_BODY, ensure_ascii=False, indent=2),
                "request_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "status": "ERROR",
                "response_preview": error_text,
            },
            "ALM 基础数据失败",
        )
        self._record_alm_http_activity("基础数据", error=error_text, url=ALM_STAMPS_URL)
        self._remove_alm_stamps_task(task)
