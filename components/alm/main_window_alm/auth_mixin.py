from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


class AlmAuthMixin:
    """ALM mixin: auth"""
    def _prompt_alm_login_and_refresh(self, *, reason: str, on_success=None) -> None:
        dialog = ALMLoginDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._start_alm_browser_auth(
            retry_request=True,
            reason=reason,
            on_success=on_success or (lambda: self._start_alm_request(allow_browser_refresh=False)),
        )
    def _show_http_request_log_popup(self) -> None:
        HttpRequestLogPopup.show_history(
            getattr(self.sidebar, "settings_btn", None) or getattr(self.sidebar, "version_label", None),
            "接口请求日志",
        )
    def _iter_alm_login_buttons(self) -> list[AlmLoginButton]:
        buttons: list[AlmLoginButton] = []
        for attr in ("_alm_login_btn", "_alm_preview_login_btn"):
            btn = getattr(self, attr, None)
            if isinstance(btn, AlmLoginButton) and btn not in buttons:
                buttons.append(btn)
        return buttons
    def _set_alm_login_loading(self, loading: bool, *, loading_text: str = "登录中") -> None:
        for btn in self._iter_alm_login_buttons():
            btn.set_loading(loading, loading_text=loading_text)

        label = getattr(self, "alm_status_label", None)
        if label is None:
            return
        if loading:
            if not getattr(self, "_alm_status_label_auth_saved", False):
                self._alm_status_label_auth_saved = True
                self._alm_status_label_auth_snapshot = (
                    label.text(),
                    label.styleSheet(),
                    label.isVisible(),
                )
            label.hide()
            return

        self._set_alm_status_label_visible(True)
        if getattr(self, "_alm_status_label_auth_saved", False):
            self._alm_status_label_auth_saved = False
            self._alm_status_label_auth_snapshot = None
        self._sync_alm_login_button_state()
        self._sync_alm_auth_status_label()
    def _sync_alm_login_button_state(self) -> None:
        if getattr(self, "_alm_auth_in_progress", False):
            return
        logged_in = self._is_alm_session_locally_valid()
        cached_name = ""
        if logged_in:
            cached_name = str(load_alm_current_user().get("name", "")).strip()
        for btn in self._iter_alm_login_buttons():
            if btn.is_loading():
                continue
            btn.set_logged_in(logged_in, user_name=cached_name or None)
        if logged_in:
            self._refresh_alm_current_user_profile()
    def _start_alm_browser_auth(
        self,
        *,
        retry_request: bool,
        reason: str,
        on_success=None,
    ) -> None:
        if self._alm_auth_in_progress:
            return

        self._alm_auth_in_progress = True
        self._alm_retry_after_auth = bool(retry_request)
        self._alm_current_user_fetched_session = False
        clear_alm_current_user()
        from components.alm.http.alm_credentials_store import (
            load_alm_browser_headed,
            load_alm_browser_kind,
        )

        headless = not load_alm_browser_headed()
        browser_kind = load_alm_browser_kind()
        global_logger.info(
            "[ALM] browser auth start: %s headless=%s browser_kind=%s",
            reason,
            headless,
            browser_kind,
        )
        self._set_alm_login_loading(True)
        self._touch_alm_connection_ui()

        # 有头交互登录可能含 SSO，给更长超时
        auth_timeout = 180 if not headless else 120
        task = AlmBrowserAuthTask(
            timeout_seconds=auth_timeout,
            headless=headless,
            browser_kind=browser_kind,
        )
        task.signals.finished.connect(lambda result, t=task: self._on_alm_browser_auth_finished(t, result, on_success))
        task.signals.error.connect(lambda error_text, t=task: self._on_alm_browser_auth_error(t, error_text))
        self._alm_auth_tasks.append(task)
        self._alm_task_pool.start(task)
        timeout_ms = (int(task.timeout_seconds) + 30) * 1000
        QTimer.singleShot(
            timeout_ms,
            lambda t=task: self._on_alm_browser_auth_watchdog(t),
        )
    def _on_alm_browser_auth_finished(self, task: AlmBrowserAuthTask, result: dict, on_success=None) -> None:
        if self._runtime_is_shutting_down():
            return
        if not getattr(self, "_alm_auth_in_progress", False) and task not in getattr(
            self, "_alm_auth_tasks", []
        ):
            return
        self._alm_auth_in_progress = False
        self._set_alm_login_loading(False)
        self._remove_alm_auth_task(task)
        self._touch_alm_connection_ui()
        global_logger.info(
            "[ALM] browser auth finished source=%s cookie_count=%s",
            result.get("source", ""),
            result.get("cookie_count", ""),
        )
        self._sync_alm_auth_status_label()
        self._record_alm_http_activity(
            "浏览器登录",
            result={
                "request_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "status": "OK",
                "url": "https://alm.chint.com/project/",
            },
        )
        self._refresh_alm_current_user_profile(force=True)
        if self._alm_retry_after_auth and callable(on_success):
            self._alm_retry_after_auth = False
            QTimer.singleShot(0, on_success)
    def _on_alm_browser_auth_watchdog(self, task: AlmBrowserAuthTask) -> None:
        if self._runtime_is_shutting_down():
            return
        if not getattr(self, "_alm_auth_in_progress", False):
            return
        if task not in getattr(self, "_alm_auth_tasks", []):
            return
        global_logger.warning("[ALM] browser auth watchdog fired after %ss", task.timeout_seconds)
        cancel = getattr(task, "cancel", None)
        if callable(cancel):
            try:
                cancel()
            except Exception:
                pass
        self._on_alm_browser_auth_error(task, "浏览器登录超时，请稍后重试。")

    def _on_alm_browser_auth_error(self, task: AlmBrowserAuthTask, error_text: str) -> None:
        if self._runtime_is_shutting_down():
            return
        if not getattr(self, "_alm_auth_in_progress", False) and task not in getattr(
            self, "_alm_auth_tasks", []
        ):
            return
        self._alm_auth_in_progress = False
        self._set_alm_login_loading(False)
        self._alm_retry_after_auth = False
        for pagination in self._alm_pagination_by_tab.values():
            pagination["next_page_loading"] = False
        self._remove_alm_auth_task(task)
        self._touch_alm_connection_ui()
        global_logger.error("[ALM] browser auth failed: %s", error_text)
        self._set_alm_online_status(False)
        snapshot = {
            "method": "GET",
            "url": "https://alm.chint.com/project/",
            "request_body": "",
            "request_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "AUTH_ERROR",
            "response_preview": error_text,
        }
        HttpRequestLogPopup.record_snapshot(snapshot, "ALM 浏览器登录失败")
        self._record_alm_http_activity(
            "浏览器登录",
            error=error_text,
            url="https://alm.chint.com/project/",
        )
    def _refresh_alm_current_user_profile(self, *, force: bool = False) -> None:
        if not self._is_alm_session_locally_valid():
            return
        if getattr(self, "_alm_current_user_fetch_in_progress", False):
            return
        if not force and getattr(self, "_alm_current_user_fetched_session", False):
            return

        self._alm_current_user_fetch_in_progress = True
        task = AlmCurrentUserTask()
        task.signals.finished.connect(
            lambda result, t=task: self._on_alm_current_user_fetched(t, result)
        )
        task.signals.error.connect(
            lambda error_text, t=task: self._on_alm_current_user_fetch_error(t, error_text)
        )
        tasks = getattr(self, "_alm_current_user_tasks", None)
        if tasks is None:
            self._alm_current_user_tasks = []
            tasks = self._alm_current_user_tasks
        tasks.append(task)
        self._alm_task_pool.start(task)

    def _remove_alm_current_user_task(self, task: AlmCurrentUserTask) -> None:
        try:
            self._alm_current_user_tasks.remove(task)
        except (ValueError, AttributeError):
            pass

    def _on_alm_current_user_fetched(self, task: AlmCurrentUserTask, result: dict) -> None:
        if self._runtime_is_shutting_down():
            return
        self._alm_current_user_fetch_in_progress = False
        self._alm_current_user_fetched_session = True
        self._remove_alm_current_user_task(task)
        name = str(result.get("name", "")).strip()
        if not name:
            return
        if self._is_alm_session_locally_valid():
            for btn in self._iter_alm_login_buttons():
                if btn.is_loading():
                    continue
                btn.set_logged_in(True, user_name=name)

    def _on_alm_current_user_fetch_error(self, task: AlmCurrentUserTask, error_text: str) -> None:
        if self._runtime_is_shutting_down():
            return
        self._alm_current_user_fetch_in_progress = False
        self._remove_alm_current_user_task(task)
        global_logger.warning("[ALM] current user profile fetch failed: %s", error_text)
        cached_name = str(load_alm_current_user().get("name", "")).strip()
        if cached_name and self._is_alm_session_locally_valid():
            for btn in self._iter_alm_login_buttons():
                if btn.is_loading():
                    continue
                btn.set_logged_in(True, user_name=cached_name)

    def _remove_alm_auth_task(self, task: AlmBrowserAuthTask) -> None:
        try:
            self._alm_auth_tasks.remove(task)
        except ValueError:
            pass
        self._touch_alm_connection_ui()
    def _get_authorization_expiry(self, authorization: str) -> int | None:
        return decode_jwt_exp(authorization)
    def _enqueue_alm_token_refresh(
        self,
        *,
        reason: str,
        on_success: Callable[[], None] | None = None,
        on_failure: Callable[[], None] | None = None,
    ) -> None:
        if not has_alm_refresh_token():
            if on_failure:
                on_failure()
            return

        callbacks = getattr(self, "_alm_token_refresh_callbacks", None)
        if callbacks is None:
            self._alm_token_refresh_callbacks = []
            callbacks = self._alm_token_refresh_callbacks
        callbacks.append((on_success, on_failure))

        if getattr(self, "_alm_token_refresh_in_progress", False):
            return

        self._start_alm_token_refresh(reason=reason)
    def _start_alm_token_refresh(self, *, reason: str) -> None:
        if getattr(self, "_alm_token_refresh_in_progress", False):
            return
        if not has_alm_refresh_token():
            self._dispatch_alm_token_refresh_callbacks(success=False)
            return

        self._alm_token_refresh_in_progress = True
        global_logger.info("[ALM] oauth token refresh start: %s", reason)
        self._touch_alm_connection_ui()

        task = AlmTokenRefreshTask(reason=reason)
        task.signals.finished.connect(
            lambda result, t=task: self._on_alm_token_refresh_finished(t, result)
        )
        task.signals.error.connect(
            lambda error_text, t=task: self._on_alm_token_refresh_error(t, error_text, reason=reason)
        )
        self._alm_token_refresh_tasks.append(task)
        self._alm_task_pool.start(task)
    def _dispatch_alm_token_refresh_callbacks(self, *, success: bool) -> None:
        entries = list(getattr(self, "_alm_token_refresh_callbacks", []) or [])
        self._alm_token_refresh_callbacks = []
        for on_success, on_failure in entries:
            try:
                if success and on_success is not None:
                    on_success()
                elif not success and on_failure is not None:
                    on_failure()
            except Exception as exc:
                global_logger.warning("[ALM] token refresh callback failed: %s", exc)
    def _on_alm_token_refresh_finished(self, task: AlmTokenRefreshTask, result: dict) -> None:
        if self._runtime_is_shutting_down():
            return
        self._alm_token_refresh_in_progress = False
        self._remove_alm_token_refresh_task(task)
        global_logger.info(
            "[ALM] oauth token refresh finished reason=%s refresh_token=%s",
            result.get("reason", ""),
            result.get("refresh_token", ""),
        )
        self._sync_alm_auth_status_label()
        self._dispatch_alm_token_refresh_callbacks(success=True)
        self._touch_alm_connection_ui()
    def _on_alm_token_refresh_error(
        self,
        task: AlmTokenRefreshTask,
        error_text: str,
        *,
        reason: str,
    ) -> None:
        if self._runtime_is_shutting_down():
            return
        self._alm_token_refresh_in_progress = False
        self._remove_alm_token_refresh_task(task)
        global_logger.warning("[ALM] oauth token refresh failed reason=%s error=%s", reason, error_text)
        self._set_alm_online_status(False)
        self._dispatch_alm_token_refresh_callbacks(success=False)
        self._touch_alm_connection_ui()
    def _remove_alm_token_refresh_task(self, task: AlmTokenRefreshTask) -> None:
        try:
            self._alm_token_refresh_tasks.remove(task)
        except ValueError:
            pass
    def _maybe_refresh_access_token_before_request(self, *, reason: str, continue_fn: Callable[[], None]) -> bool:
        if not has_alm_refresh_token() or not is_access_token_expiring_soon():
            return False
        self._enqueue_alm_token_refresh(
            reason=reason,
            on_success=continue_fn,
            on_failure=continue_fn,
        )
        return True
    def _fallback_alm_browser_auth(self, *, reason: str, on_success=None) -> None:
        if self._has_alm_credentials():
            self._start_alm_browser_auth(
                retry_request=True,
                reason=reason,
                on_success=on_success or (lambda: self._start_alm_request(allow_browser_refresh=False)),
            )
            return
        self._prompt_alm_login_and_refresh(reason=reason, on_success=on_success)
    def _refresh_alm_auth_or_prompt(self, *, reason: str, on_success=None) -> None:
        if has_alm_refresh_token():
            self._enqueue_alm_token_refresh(
                reason=reason,
                on_success=on_success or (lambda: self._start_alm_request(allow_browser_refresh=False)),
                on_failure=lambda: self._fallback_alm_browser_auth(reason=reason, on_success=on_success),
            )
            return
        self._fallback_alm_browser_auth(reason=reason, on_success=on_success)
    def _is_alm_auth_failure(self, result: dict) -> bool:
        status = str(result.get("status", "")).strip()
        if status in {"401", "403"}:
            return True

        response_preview = str(result.get("response_preview", "")).strip()
        if not response_preview:
            return False

        data = parse_alm_response_preview(result)
        if data is None:
            return "AuthFailure" in response_preview or "AccessTokenExpired" in response_preview

        values = {
            str(data.get("code", "")),
            str(data.get("errcode", "")),
            str(data.get("reason", "")),
            str(data.get("type", "")),
        }
        return bool({"401", "AuthFailure.AccessTokenExpired", "AccessTokenExpired", "AuthFailure"} & values)
    def _with_auth_failure_hint(self, result: dict) -> dict:
        response_preview = str(result.get("response_preview", "")).rstrip()
        credential_type = str(result.get("credential_type", "authorization")).strip()
        if credential_type == "cookie":
            hint = "ALM 会话已失效，请重新登录并保存 Cookie 后重试。"
        else:
            hint = "ALM Authorization 已失效，请更新会话后重试。"
        if hint in response_preview:
            return result

        updated = dict(result)
        updated["response_preview"] = f"{response_preview}\n\n{hint}" if response_preview else hint
        return updated
