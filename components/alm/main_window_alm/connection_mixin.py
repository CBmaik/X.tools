from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


class AlmConnectionMixin:
    """ALM mixin: connection"""

    def _init_alm_http_inflight_listener(self) -> None:
        if getattr(self, "_alm_http_inflight_listener_ready", False):
            return
        from components.alm.http.alm_http_inflight import AlmHttpInflightNotifier

        notifier = AlmHttpInflightNotifier.instance()
        notifier.activity_changed.connect(self._touch_alm_connection_ui)
        self._alm_http_inflight_listener_ready = True

    def _create_alm_status_activity_dot(self) -> QWidget:
        dot = QWidget()
        dot.setObjectName("AlmStatusActivityDot")
        dot.setFixedSize(6, 6)
        dot.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        dot.setStyleSheet(alm_status_activity_dot_style())
        dot.setToolTip("接口请求进行中")
        dot.hide()
        return dot
    def _alm_has_inflight_requests(self) -> bool:
        from components.alm.http.alm_http_inflight import alm_http_inflight_count

        return bool(
            alm_http_inflight_count() > 0
            or getattr(self, "_alm_auth_in_progress", False)
        )
    def _touch_alm_connection_ui(self) -> None:
        dot = getattr(self, "alm_status_activity_dot", None)
        if dot is not None:
            busy = self._alm_has_inflight_requests()
            dot.setVisible(busy)
            dot.setStyleSheet(alm_status_activity_dot_style())
        self._refresh_alm_status_tooltip()
    def _maybe_probe_alm_connection(self) -> None:
        if not self._is_alm_session_locally_valid():
            return
        if self._alm_has_inflight_requests():
            return
        last_ok = getattr(self, "_alm_last_success_http_activity", None)
        if isinstance(last_ok, dict):
            age = time.monotonic() - float(last_ok.get("at_mono", 0.0))
            if age < self._ALM_CONNECTION_PROBE_STALE_SEC:
                return
        self._start_alm_stamps_request()
    @pyqtSlot(str)
    def _on_alm_session_watch_due(self, source: str = "scheduler") -> None:
        global_logger.debug("[ALM] session watch tick (%s)", source)
        self._on_alm_session_watch_tick()

    def _on_alm_session_watch_tick(self) -> None:
        was_online = bool(getattr(self, "_alm_online_state", False))
        locally_valid = self._is_alm_session_locally_valid()
        if was_online and not locally_valid:
            if has_alm_refresh_token():
                self._enqueue_alm_token_refresh(reason="watch-expired")
            else:
                self._set_alm_online_status(False)
            return
        if not locally_valid:
            if has_alm_refresh_token():
                self._enqueue_alm_token_refresh(reason="watch-refresh")
            elif self._alm_online_state is not False:
                self._set_alm_online_status(False)
            return
        if has_alm_refresh_token() and is_access_token_expiring_soon():
            self._enqueue_alm_token_refresh(reason="watch-proactive")
        if not was_online:
            self._set_alm_online_status(True)
        self._maybe_probe_alm_connection()
        self._touch_alm_connection_ui()
    def _handle_alm_icon_clicked(self) -> None:
        self._switch_page(0, "mqtt")
    def _is_alm_session_locally_valid(self) -> bool:
        session = load_alm_session()
        if not session.get("cookie") and not session.get("authorization"):
            return False

        expiry = get_access_expires_at(session)
        return bool(expiry is not None and expiry > int(time.time()))
    def _set_alm_status_label_visible(self, visible: bool) -> None:
        label = getattr(self, "alm_status_label", None)
        if label is not None:
            label.setVisible(visible)
    def _paint_alm_status_label(self, online: bool) -> None:
        if self.alm_status_label is None:
            return
        if getattr(self, "_alm_auth_in_progress", False):
            self.alm_status_label.hide()
            return
        self.alm_status_label.show()
        if online:
            self.alm_status_label.setText("在线")
            self.alm_status_label.setStyleSheet(alm_status_online_style())
        else:
            self.alm_status_label.setText("离线")
            self.alm_status_label.setStyleSheet(alm_status_offline_style())
    def _set_alm_online_status(self, online: bool) -> None:
        if self.alm_status_label is None:
            return

        auth_loading = getattr(self, "_alm_auth_in_progress", False)
        if self._alm_online_state is online:
            if auth_loading:
                self.alm_status_label.hide()
            else:
                self._paint_alm_status_label(online)
            self._touch_alm_connection_ui()
            self._sync_alm_login_button_state()
            return

        self._alm_online_state = online
        if auth_loading:
            self.alm_status_label.hide()
        else:
            self._paint_alm_status_label(online)
        if online:
            if self._alm_stamps_retry_pending and not self._alm_stamps_tasks:
                self._alm_stamps_retry_pending = False
                QTimer.singleShot(0, self._start_alm_stamps_request)
        tray = getattr(self, "_tray_manager", None)
        if tray is not None:
            tray.set_alm_online_status(online)
        self._touch_alm_connection_ui()
        self._sync_alm_login_button_state()
    def _sync_alm_auth_status_label(self) -> None:
        locally_valid = self._is_alm_session_locally_valid()
        if not locally_valid:
            self._set_alm_online_status(False)
            self._sync_alm_login_button_state()
            return

        last_ok = getattr(self, "_alm_last_success_http_activity", None)
        if isinstance(last_ok, dict):
            age = time.monotonic() - float(last_ok.get("at_mono", 0.0))
            if age < self._ALM_CONNECTION_PROBE_STALE_SEC:
                self._set_alm_online_status(True)
                self._sync_alm_login_button_state()
                return

        if not getattr(self, "_alm_online_state", False):
            self._set_alm_online_status(True)
        else:
            self._touch_alm_connection_ui()
        self._maybe_probe_alm_connection()
        self._sync_alm_login_button_state()
    def _format_alm_duration_since_mono(self, at_mono: float | None) -> str:
        if at_mono is None:
            return "暂无"
        seconds = max(0, int(time.monotonic() - at_mono))
        return self._format_alm_elapsed_seconds(seconds)
    def _format_alm_elapsed_seconds(self, seconds: int) -> str:
        if seconds < 60:
            return f"{seconds} 秒前"
        minutes, sec = divmod(seconds, 60)
        if minutes < 60:
            if sec:
                return f"{minutes} 分 {sec} 秒前"
            return f"{minutes} 分钟前"
        hours, minutes = divmod(minutes, 60)
        if hours < 24:
            if minutes:
                return f"{hours} 小时 {minutes} 分前"
            return f"{hours} 小时前"
        days, hours = divmod(hours, 24)
        if hours:
            return f"{days} 天 {hours} 小时前"
        return f"{days} 天前"
    def _parse_alm_request_time(self, value: Any) -> datetime | None:
        text = str(value or "").strip()
        if not text or text == "—":
            return None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
            try:
                return datetime.strptime(text[:19], fmt)
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(text)
        except ValueError:
            return None
    def _format_alm_activity_age(self, activity: dict[str, Any]) -> str:
        request_dt = self._parse_alm_request_time(activity.get("request_time"))
        if request_dt is not None:
            seconds = max(0, int((datetime.now() - request_dt).total_seconds()))
            return self._format_alm_elapsed_seconds(seconds)
        return self._format_alm_duration_since_mono(activity.get("at_mono"))
    def _format_alm_duration_until(self, target_ts: int) -> str:
        delta = target_ts - int(time.time())
        if delta <= 0:
            return "已过期"
        if delta < 60:
            return f"剩余 {delta} 秒"
        minutes, sec = divmod(delta, 60)
        if delta < 3600:
            if sec:
                return f"剩余 {minutes} 分 {sec} 秒"
            return f"剩余 {minutes} 分钟"
        hours, minutes = divmod(minutes, 60)
        if delta < 86400:
            if minutes:
                return f"剩余 {hours} 小时 {minutes} 分"
            return f"剩余 {hours} 小时"
        days, hours = divmod(hours, 24)
        if hours:
            return f"剩余 {days} 天 {hours} 小时"
        return f"剩余 {days} 天"
    @pyqtSlot(object)
    def _on_tray_scheduled_poll_activity(self, summary: object) -> None:
        """托盘后台轮询完成后，同步「最近请求」与连接状态（Queued 到主线程）。"""
        if self._runtime_is_shutting_down():
            return
        if not isinstance(summary, dict):
            return
        kind = str(summary.get("kind", "定时轮询（托盘）") or "定时轮询（托盘）")
        url = str(summary.get("url", "") or "")
        error = summary.get("error")
        result = summary.get("result")
        if isinstance(error, str) and error.strip():
            self._record_alm_http_activity(kind, error=error.strip(), url=url)
            return
        if isinstance(result, dict):
            self._record_alm_http_activity(kind, result=result, url=url)
            if self._is_alm_auth_failure(result):
                self._set_alm_online_status(False)
            elif summary.get("auth_refreshed"):
                self._set_alm_online_status(True)
        if summary.get("auth_refreshed"):
            self._sync_alm_auth_status_label()
        if isinstance(summary, dict) and (
            summary.get("poll_ok") or summary.get("persisted_tabs")
        ):
            self._async_apply_alm_ui_after_background_persist(summary)

    def _record_alm_http_activity(
        self,
        kind: str,
        *,
        result: dict | None = None,
        error: str | None = None,
        url: str = "",
    ) -> None:
        request_time = ""
        status = ""
        resolved_url = url.strip()
        if result:
            request_time = str(result.get("request_time", "")).strip()
            status = str(result.get("status", "")).strip()
            if not resolved_url:
                resolved_url = str(result.get("url", "")).strip()
        if error:
            status = status or "ERROR"
        if not request_time:
            request_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        ok = error is None and status not in {
            "",
            "ERROR",
            "AUTH_REQUIRED",
            "AUTH_EXPIRED",
            "AUTH_ERROR",
        }
        if result is not None and ok:
            ok = not self._is_alm_auth_failure(result)

        activity = {
            "at_mono": time.monotonic(),
            "request_time": request_time,
            "kind": kind,
            "status": status or ("失败" if error else "—"),
            "url": resolved_url,
            "ok": ok,
            "error": (error or "").strip()[:240],
        }
        self._alm_last_http_activity = activity
        if ok:
            self._alm_last_success_http_activity = activity
        self._touch_alm_connection_ui()
    def _alm_inflight_request_summary(self) -> str:
        from components.alm.http.alm_http_inflight import alm_http_inflight_kinds

        kind_labels = {
            "alm-post": "接口",
            "alm-request": "列表/详情",
            "oauth-token": "刷新鉴权",
            "current-user": "当前用户",
        }
        parts: list[str] = []
        for kind, count in sorted(alm_http_inflight_kinds().items()):
            label = kind_labels.get(kind, kind)
            parts.append(f"{label} {count}" if count > 1 else label)
        if getattr(self, "_alm_auth_in_progress", False):
            parts.append("浏览器登录 1")
        return " · ".join(parts) if parts else "无"
    def _build_alm_connection_tooltip(self) -> str:
        online = bool(getattr(self, "_alm_online_state", False))
        session = load_alm_session()
        cookie = session.get("cookie", "")
        authorization = session.get("authorization", "")
        updated_at = session.get("updated_at", "").strip()
        source = session.get("source", "").strip()
        refresh_token = session.get("refresh_token", "").strip()
        credential = "Cookie" if cookie else ("Authorization" if authorization else "未配置")
        lines = [
            f"连接状态：{'在线' if online else '离线'}",
            f"本地会话：{'有效' if self._is_alm_session_locally_valid() else '无效或未登录'}",
            f"凭证类型：{credential}",
        ]
        if source:
            lines.append(f"登录来源：{format_alm_session_source(source)}")
        if refresh_token:
            lines.append("刷新凭证：已配置")
        else:
            lines.append("刷新凭证：未配置（需浏览器登录一次）")
        if updated_at:
            lines.append(f"会话更新：{updated_at}")

        expiry = self._get_authorization_expiry(authorization) if authorization else None
        if expiry is not None:
            expiry_text = datetime.fromtimestamp(expiry).strftime("%Y-%m-%d %H:%M:%S")
            lines.append(
                f"凭证过期：{expiry_text}（{self._format_alm_duration_until(expiry)}）"
            )

        last = getattr(self, "_alm_last_http_activity", None)
        if isinstance(last, dict):
            lines.append("")
            lines.append(f"最近请求：{last.get('kind', '—')}")
            lines.append(f"请求时间：{last.get('request_time', '—')}")
            lines.append(f"距今：{self._format_alm_activity_age(last)}")
            if last.get("url"):
                lines.append(f"地址：{last['url']}")
            lines.append(f"响应状态：{last.get('status', '—')}")
            if last.get("error"):
                lines.append(f"错误：{last['error']}")
        else:
            lines.append("")
            lines.append("最近请求：暂无")

        last_ok = getattr(self, "_alm_last_success_http_activity", None)
        if isinstance(last_ok, dict) and last_ok is not last:
            lines.append("")
            lines.append(f"最近成功：{last_ok.get('kind', '—')}")
            lines.append(
                f"成功间隔：{self._format_alm_activity_age(last_ok)}"
            )

        poll_seconds = 300
        scheduler = getattr(self, "_alm_background_scheduler", None)
        if scheduler is not None:
            poll_seconds = max(1, int(scheduler.poll_interval_sec))
        lines.append("")
        lines.append(
            f"定时轮询：每 {poll_seconds // 60} 分钟（消息锚点 + Win32 定时）"
            if poll_seconds >= 60
            else f"定时轮询：每 {poll_seconds} 秒（消息锚点 + Win32 定时）"
        )
        last_attempt = getattr(self, "_alm_last_poll_attempt_mono", None)
        if scheduler is not None:
            sched_attempt = scheduler.last_poll_attempt_mono
            if sched_attempt is not None:
                last_attempt = (
                    sched_attempt
                    if last_attempt is None
                    else max(float(last_attempt), float(sched_attempt))
                )
        if last_attempt is not None:
            lines.append(
                f"上次轮询尝试：{self._format_alm_duration_since_mono(last_attempt)}"
            )
        if scheduler is not None:
            next_sec = int(scheduler.seconds_until_poll())
            if next_sec >= 60:
                lines.append(f"下次轮询：约 {next_sec // 60} 分 {next_sec % 60} 秒后")
            else:
                lines.append(f"下次轮询：约 {next_sec} 秒后")
        lines.append(f"进行中请求：{self._alm_inflight_request_summary()}")
        return "\n".join(lines)
    def _refresh_alm_status_tooltip(self) -> None:
        label = getattr(self, "alm_status_label", None)
        if label is None:
            return
        label.setToolTip(self._build_alm_connection_tooltip())
        from components.alm.support.pointed_tooltip import hide_pointed_tooltip_if_away

        hide_pointed_tooltip_if_away()
