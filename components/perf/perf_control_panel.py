"""Left-side page-performance controls (themed to match MQTT left panel)."""

from __future__ import annotations

import os
from typing import Optional

from PyQt6.QtCore import QDateTime, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from components.custom_button import CustomButton
from components.form_widget import FormWidget
from utils.left_container.layout_constants import LEFT_MARGIN_H, LEFT_SECTION_SPACING
from utils.perf_addon.client import PerfHttpClient
from utils.perf_addon.launcher import PerfAddonLauncher
from utils.perf_addon.manifest import install_hint, resolve_addon
from utils.style_manager import global_style_manager
from utils.theme_styles import apply_themed_style, hint_text_style


class _StartWorker(QThread):
    ok = pyqtSignal(str)
    err = pyqtSignal(str)

    def __init__(self, launcher: PerfAddonLauncher, parent=None):
        super().__init__(parent)
        self._launcher = launcher

    def run(self):
        try:
            if self._launcher.ensure_started():
                self.ok.emit(self._launcher.base_url)
            else:
                self.err.emit("启动失败")
        except Exception as e:
            self.err.emit(str(e))


class _SubmitWorker(QThread):
    submitted = pyqtSignal(str)
    err = pyqtSignal(str)

    def __init__(self, client: PerfHttpClient, payload: dict, parent=None):
        super().__init__(parent)
        self._client = client
        self._payload = payload

    def run(self):
        try:
            result = self._client.submit_audit(**self._payload)
            job_id = result.get("jobId")
            if not job_id:
                self.err.emit("服务未返回 jobId")
                return
            self.submitted.emit(str(job_id))
        except Exception as e:
            self.err.emit(str(e))


class _PollWorker(QThread):
    ok = pyqtSignal(object)
    err = pyqtSignal(str)

    def __init__(self, client: PerfHttpClient, job_id: str, parent=None):
        super().__init__(parent)
        self._client = client
        self._job_id = job_id

    def run(self):
        try:
            self.ok.emit(self._client.get_job(self._job_id))
        except Exception as e:
            self.err.emit(str(e))


class _HealthWorker(QThread):
    done = pyqtSignal(object)  # dict payload for UI

    def __init__(self, client: Optional[PerfHttpClient], parent=None):
        super().__init__(parent)
        self._client = client

    def run(self):
        info = resolve_addon()
        connected = False
        base_url = ""
        if info is not None and self._client is not None:
            try:
                connected = bool(self._client.supports_auth())
                base_url = str(getattr(self._client, "base_url", "") or "")
            except Exception:
                connected = False
        self.done.emit(
            {
                "info": info,
                "connected": connected,
                "base_url": base_url,
            }
        )


class PerfControlPanel(QWidget):
    """Left container: install hint / form / start / progress log."""

    report_ready = pyqtSignal(object, str)  # summary, report_url
    job_started = pyqtSignal()
    job_progress = pyqtSignal(str)
    job_failed = pyqtSignal(str)

    def __init__(self, main_window, parent=None):
        super().__init__(parent or main_window)
        self._main_window = main_window
        self._launcher = PerfAddonLauncher(self)
        self._client: Optional[PerfHttpClient] = None
        self._job_id: Optional[str] = None
        self._start_worker: Optional[_StartWorker] = None
        self._submit_worker: Optional[_SubmitWorker] = None
        self._poll_worker: Optional[_PollWorker] = None
        self._health_worker: Optional[_HealthWorker] = None
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(1200)
        self._poll_timer.timeout.connect(self._poll_job)
        self._hint_is_muted = False
        self._last_event_seq = 0
        self._poll_fail_count = 0
        self._auth_field_wraps: dict[str, QWidget] = {}
        self._auth_row_wraps: list[QWidget] = []
        self._stable_auth_pref_applied = False
        self._job_running = False
        self._last_refresh_ms = 0
        self._seen_event_fps: set[tuple] = set()
        self._shutting_down = False
        self._client_auth_ok = False

        self._launcher.failed.connect(self._on_launch_failed)

        self._build_ui()
        self.apply_theme()
        self.refresh_install_state()

    @staticmethod
    def _detach_form_field(form: FormWidget, field_name: str) -> tuple[QLabel, QWidget]:
        """从 FormWidget 的 QFormLayout 取下 label/widget，便于自定义横向排版。"""
        label = form._field_labels[field_name]
        widget = form.fields[field_name]
        layout = form.form_layout
        layout.removeWidget(label)
        layout.removeWidget(widget)
        label.setParent(None)
        widget.setParent(None)
        return label, widget

    def _field_column(self, form: FormWidget, field_name: str, parent: QWidget) -> QWidget:
        """单字段竖列：标签在上、控件在下（复选框改为标签与控件同行）。"""
        label, widget = self._detach_form_field(form, field_name)
        col = QWidget(parent)
        lay = QVBoxLayout(col)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        field_type = form.field_types.get(field_name)
        if field_type == "check_box":
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            row.addWidget(widget, 0)
            row.addWidget(label, 1)
            lay.addLayout(row)
        else:
            lay.addWidget(label)
            widget.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Fixed,
            )
            lay.addWidget(widget)
        return col

    def _hfield_row(
        self,
        form: FormWidget,
        field_names: list[str],
        parent: QWidget,
        *,
        store_auth: bool = False,
    ) -> QWidget:
        """若干字段等分横向排列。"""
        row_w = QWidget(parent)
        row = QHBoxLayout(row_w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        for name in field_names:
            col = self._field_column(form, name, row_w)
            if store_auth:
                self._auth_field_wraps[name] = col
            row.addWidget(col, 1)
        if store_auth:
            self._auth_row_wraps.append(row_w)
        return row_w

    def _build_ui(self) -> None:
        from utils.left_container.layout_constants import (
            LEFT_TOP_BAR_GAP_BELOW,
            LEFT_TOP_BAR_HEIGHT,
            left_top_bar_margins,
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 顶栏：与 MQTT / ALM / BI 同左距与上间距，为收起侧栏展开钮让位
        header = QWidget(self)
        header.setObjectName("PerfLeftTopBar")
        header.setFixedHeight(LEFT_TOP_BAR_HEIGHT)
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(*left_top_bar_margins())
        header_row.setSpacing(8)
        self.title_label = QLabel("页面性能测试", header)
        apply_themed_style(self.title_label, "page_title")
        header_row.addWidget(self.title_label, 1)
        self.status_label = QLabel("未连接", header)
        self.status_label.setObjectName("PerfStatusChip")
        self.status_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        apply_themed_style(self.status_label, "caption_label")
        header_row.addWidget(self.status_label, 0)
        root.addWidget(header)

        gap = QWidget(self)
        gap.setFixedHeight(LEFT_TOP_BAR_GAP_BELOW)
        gap.setStyleSheet("background: transparent;")
        root.addWidget(gap)

        body = QWidget(self)
        body_root = QVBoxLayout(body)
        body_root.setContentsMargins(LEFT_MARGIN_H, 0, LEFT_MARGIN_H, LEFT_MARGIN_H)
        body_root.setSpacing(LEFT_SECTION_SPACING)

        # —— 路径提示（原页眉副文案）——
        hint_host = QWidget(body)
        header_layout = QVBoxLayout(hint_host)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(2)

        self.hint_label = QLabel(hint_host)
        self.hint_label.setWordWrap(False)
        self.hint_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        apply_themed_style(self.hint_label, "caption_label")
        header_layout.addWidget(self.hint_label)
        body_root.addWidget(hint_host)

        # —— 测试参数卡片 ——
        self.params_card = QFrame(self)
        self.params_card.setObjectName("MqttConfigSection")
        params_layout = QVBoxLayout(self.params_card)
        params_layout.setContentsMargins(12, 12, 12, 12)
        params_layout.setSpacing(8)

        params_head = QHBoxLayout()
        params_head.setSpacing(8)
        self.params_accent = QFrame(self.params_card)
        self.params_accent.setObjectName("MqttSectionAccent")
        self.params_accent.setFixedWidth(3)
        self.params_accent.setMinimumHeight(16)
        params_head.addWidget(self.params_accent)
        self.params_title = QLabel("测试参数", self.params_card)
        self.params_title.setObjectName("MqttSectionHeader")
        params_head.addWidget(self.params_title, 1)
        params_layout.addLayout(params_head)

        self.form = FormWidget(self.params_card)
        self.form.form_layout.setSpacing(LEFT_SECTION_SPACING)
        self.form.form_layout.setLabelAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        self.form.add_field(
            "url",
            "line_edit",
            "目标 URL",
            placeholder="https://example.com",
        )
        self.form.add_field(
            "network",
            "combo_box",
            "网络",
            options={
                "none": "无限制",
                "wifi": "Wi‑Fi",
                "4g": "4G",
                "3g": "3G",
            },
            initial_value="无限制",
        )
        self.form.add_field(
            "form_factor",
            "combo_box",
            "设备",
            options={"desktop": "桌面", "mobile": "移动端"},
            initial_value="桌面",
        )
        self.form.add_field(
            "browser_mode",
            "combo_box",
            "模式",
            options={"headless": "无头", "headed": "有头"},
            initial_value="无头",
        )
        self.form.add_field(
            "browser_channel",
            "combo_box",
            "引擎",
            options={
                "auto": "自动",
                "chrome": "系统 Chrome",
                "chromium": "Chromium",
            },
            initial_value="自动",
        )
        self.form.add_field(
            "runs",
            "spin_box",
            "次数",
            initial_value=1,
            min_value=1,
            max_value=10,
        )
        self.form.add_field(
            "lighthouse",
            "check_box",
            "Lighthouse",
            initial_checked=True,
        )
        self.form.hide()

        params_layout.addWidget(self._hfield_row(self.form, ["url"], self.params_card))
        params_layout.addWidget(
            self._hfield_row(self.form, ["network", "form_factor"], self.params_card)
        )
        params_layout.addWidget(
            self._hfield_row(
                self.form, ["browser_mode", "browser_channel", "runs"], self.params_card
            )
        )

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        lh_col = self._field_column(self.form, "lighthouse", self.params_card)
        action_row.addWidget(lh_col, 0)

        self.start_btn = CustomButton(self.params_card, "启动服务")
        apply_themed_style(self.start_btn, "neutral_action")
        self.start_btn.setMinimumHeight(34)
        self.start_btn.clicked.connect(self._on_start_clicked)

        self.run_btn = CustomButton(self.params_card, "开始测试")
        apply_themed_style(self.run_btn, "primary_action")
        self.run_btn.setMinimumHeight(34)
        self.run_btn.clicked.connect(self._on_run_clicked)

        action_row.addWidget(self.start_btn, 1)
        action_row.addWidget(self.run_btn, 2)
        params_layout.addLayout(action_row)
        body_root.addWidget(self.params_card)

        # —— 登录态：启用开关放标题行，未启用时卡片极简 ——
        self.auth_card = QFrame(self)
        self.auth_card.setObjectName("MqttConfigSection")
        auth_layout = QVBoxLayout(self.auth_card)
        auth_layout.setContentsMargins(12, 10, 12, 10)
        auth_layout.setSpacing(8)

        auth_head = QHBoxLayout()
        auth_head.setSpacing(8)
        self.auth_accent = QFrame(self.auth_card)
        self.auth_accent.setObjectName("MqttSectionAccent")
        self.auth_accent.setFixedWidth(3)
        self.auth_accent.setMinimumHeight(16)
        auth_head.addWidget(self.auth_accent)
        self.auth_title = QLabel("登录态", self.auth_card)
        self.auth_title.setObjectName("MqttSectionHeader")
        auth_head.addWidget(self.auth_title, 1)

        self.auth_form = FormWidget(self.auth_card)
        self.auth_form.form_layout.setSpacing(LEFT_SECTION_SPACING)
        self.auth_form.form_layout.setLabelAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.auth_form.add_field(
            "auth_enabled",
            "check_box",
            "启用",
            initial_checked=False,
        )
        self.auth_form.add_field(
            "auth_mode",
            "combo_box",
            "方式",
            options={
                "manual": "手动登录",
                "storageState": "复用已保存",
            },
            initial_value="手动登录",
        )
        self.auth_form.add_field(
            "login_url",
            "line_edit",
            "登录页 URL",
            placeholder="https://example.com/login",
        )
        self.auth_form.add_field(
            "success_selector",
            "line_edit",
            "成功选择器",
            placeholder="可选 .user-avatar",
        )
        self.auth_form.add_field(
            "success_url",
            "line_edit",
            "成功 URL",
            placeholder="可选，登录落地页",
        )
        self.auth_form.add_field(
            "state_file",
            "line_edit",
            "状态文件",
            placeholder="可留空，默认 .auth/user.json",
        )
        self.auth_form.add_field(
            "keep_state",
            "check_box",
            "保留文件",
            initial_checked=True,
        )
        self.auth_form.hide()
        self.auth_form.value_changed.connect(self._on_auth_form_changed)

        enable_col = self._field_column(self.auth_form, "auth_enabled", self.auth_card)
        self._auth_field_wraps["auth_enabled"] = enable_col
        auth_head.addWidget(enable_col, 0)
        auth_layout.addLayout(auth_head)

        self.auth_hint = QLabel(
            "未启用时将智能探测登录页，需登录则等待登录后自动续测；"
            "启用后可手动登录或复用已保存态。",
            self.auth_card,
        )
        self.auth_hint.setWordWrap(True)
        apply_themed_style(self.auth_hint, "caption_label")
        auth_layout.addWidget(self.auth_hint)

        auth_layout.addWidget(
            self._hfield_row(
                self.auth_form, ["auth_mode"], self.auth_card, store_auth=True
            )
        )
        auth_layout.addWidget(
            self._hfield_row(
                self.auth_form, ["login_url"], self.auth_card, store_auth=True
            )
        )
        auth_layout.addWidget(
            self._hfield_row(
                self.auth_form,
                ["success_selector", "success_url"],
                self.auth_card,
                store_auth=True,
            )
        )
        auth_layout.addWidget(
            self._hfield_row(
                self.auth_form,
                ["state_file", "keep_state"],
                self.auth_card,
                store_auth=True,
            )
        )
        body_root.addWidget(self.auth_card)
        self._sync_auth_field_visibility()

        # —— 运行日志 ——
        self.log_card = QFrame(self)
        self.log_card.setObjectName("MqttConfigSection")
        log_layout = QVBoxLayout(self.log_card)
        log_layout.setContentsMargins(12, 10, 12, 10)
        log_layout.setSpacing(6)

        log_head = QHBoxLayout()
        log_head.setSpacing(8)
        self.log_accent = QFrame(self.log_card)
        self.log_accent.setObjectName("MqttSectionAccent")
        self.log_accent.setFixedWidth(3)
        self.log_accent.setMinimumHeight(16)
        log_head.addWidget(self.log_accent)
        self.log_title = QLabel("运行日志", self.log_card)
        self.log_title.setObjectName("MqttSectionHeader")
        log_head.addWidget(self.log_title, 1)
        log_layout.addLayout(log_head)

        self.log = QTextEdit(self.log_card)
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(100)
        self.log.setObjectName("PerfProgressLog")
        from components.scrollbar_helper import install_custom_scrollbars

        install_custom_scrollbars(self.log)
        log_layout.addWidget(self.log, 1)
        body_root.addWidget(self.log_card, 1)
        root.addWidget(body, 1)

    def apply_theme(self) -> None:
        sm = global_style_manager
        apply_themed_style(self.title_label, "page_title")
        apply_themed_style(self.status_label, "caption_label")
        apply_themed_style(self.auth_hint, "caption_label")
        if self._hint_is_muted:
            self.hint_label.setStyleSheet(hint_text_style())
        else:
            apply_themed_style(self.hint_label, "caption_label")

        apply_themed_style(self.start_btn, "neutral_action")
        apply_themed_style(self.run_btn, "primary_action")

        card_qss = sm.get_style("mqtt_page", "section_card")
        accent_qss = sm.get_style("mqtt_page", "section_accent")
        header_qss = sm.get_style("mqtt_page", "section_header")
        self.params_card.setStyleSheet(card_qss)
        self.auth_card.setStyleSheet(card_qss)
        self.log_card.setStyleSheet(card_qss)
        self.params_accent.setStyleSheet(accent_qss)
        self.auth_accent.setStyleSheet(accent_qss)
        self.log_accent.setStyleSheet(accent_qss)
        self.params_title.setStyleSheet(header_qss)
        self.auth_title.setStyleSheet(header_qss)
        self.log_title.setStyleSheet(header_qss)

        self.form.apply_theme()
        self.auth_form.apply_theme()
        self.log.setStyleSheet(sm.get_style("form", "input"))

    def _on_auth_form_changed(self, field_name: str, value: object) -> None:
        if field_name == "auth_enabled" and bool(value):
            stable = self._stable_auth_path()
            mode = self._auth_mode_key()
            login_url = str(self.auth_form.get_value("login_url") or "").strip()
            if stable and mode == "manual" and not login_url:
                self.auth_form.set_value("auth_mode", "复用已保存")
        self._sync_auth_field_visibility()

    def _set_auth_row_visible(self, field_name: str, visible: bool) -> None:
        wrap = self._auth_field_wraps.get(field_name)
        if wrap is not None:
            wrap.setVisible(visible)
        widget = self.auth_form.fields.get(field_name)
        label = self.auth_form._field_labels.get(field_name)
        if widget is not None:
            widget.setVisible(visible)
            widget.setEnabled(visible)
        if label is not None:
            label.setVisible(visible)

    def _auth_mode_key(self) -> str:
        raw = str(self.auth_form.get_value("auth_mode") or "manual")
        if raw in ("storageState", "复用已保存"):
            return "storageState"
        return "manual"

    def _stable_auth_path(self) -> Optional[str]:
        """Return default stable login-state path if the file exists."""
        info = resolve_addon()
        if info is None:
            return None
        stable = os.path.join(str(info.root), ".auth", "user.json")
        return stable if os.path.isfile(stable) else None

    def _sync_auth_field_visibility(self) -> None:
        enabled = bool(self.auth_form.get_value("auth_enabled"))
        mode = self._auth_mode_key()
        # 未启用时也显示智能探测说明；启用后切换为操作提示
        self.auth_hint.setVisible(True)
        if enabled:
            self.auth_hint.setText(
                "登录成功后保存态；localStorage 站点会自动跳过 Lighthouse。"
            )
        else:
            self.auth_hint.setText(
                "未启用时将智能探测登录页，需登录则等待登录后自动续测。"
            )
        self._set_auth_row_visible("auth_mode", enabled)
        self._set_auth_row_visible("login_url", enabled and mode == "manual")
        self._set_auth_row_visible("success_selector", enabled and mode == "manual")
        self._set_auth_row_visible("success_url", enabled and mode == "manual")
        self._set_auth_row_visible("state_file", enabled and mode == "storageState")
        self._set_auth_row_visible("keep_state", enabled and mode == "manual")
        for row in self._auth_row_wraps:
            children = [
                wrap
                for wrap in self._auth_field_wraps.values()
                if wrap.parentWidget() is row
            ]
            row.setVisible(any(c.isVisible() for c in children))

    def _build_auth_payload(self) -> Optional[dict]:
        if not bool(self.auth_form.get_value("auth_enabled")):
            return None
        mode = self._auth_mode_key()
        if mode == "storageState":
            state_file = str(self.auth_form.get_value("state_file") or "").strip()
            auth: dict = {"mode": "storageState", "keepState": True}
            if state_file:
                auth["stateFile"] = state_file
            return auth

        login_url = str(self.auth_form.get_value("login_url") or "").strip()
        success_selector = str(self.auth_form.get_value("success_selector") or "").strip()
        success_url = str(self.auth_form.get_value("success_url") or "").strip()
        if not login_url:
            stable = self._stable_auth_path()
            if stable:
                self._append(f"未填登录页 URL，自动复用已保存登录态：{stable}")
                return {"mode": "storageState", "keepState": True}
            raise ValueError("请填写登录页 URL，或切换为「复用已保存」")
        if not login_url.startswith(("http://", "https://")):
            raise ValueError("登录页 URL 必须以 http:// 或 https:// 开头")

        auth: dict = {
            "mode": "manual",
            "loginUrl": login_url,
            "keepState": bool(self.auth_form.get_value("keep_state")),
            "timeoutMs": 600000,
        }
        if success_selector:
            auth["successSelector"] = success_selector
        if success_url:
            auth["successUrl"] = success_url
        return auth

    def _form_payload(self) -> dict:
        values = self.form.get_all_values()
        mode = str(values.get("browser_mode") or "headless")
        payload = {
            "urls": [str(values.get("url") or "").strip()],
            "runs": int(values.get("runs") or 1),
            "network": str(values.get("network") or "none"),
            "form_factor": str(values.get("form_factor") or "desktop"),
            "lighthouse": bool(values.get("lighthouse")),
            "trace": True,
            "headless": mode != "headed",
            "browser_channel": str(values.get("browser_channel") or "auto"),
            "auth_auto": True,
        }
        auth = self._build_auth_payload()
        if auth:
            payload["auth"] = auth
        return payload

    def refresh_install_state(self) -> None:
        if self._shutting_down:
            return
        self._last_refresh_ms = int(QDateTime.currentMSecsSinceEpoch())
        if self._health_worker is not None and self._health_worker.isRunning():
            return
        worker = _HealthWorker(self._client, self)
        self._health_worker = worker
        worker.done.connect(self._on_health_probe_done)
        worker.start()

    def _on_health_probe_done(self, payload: object) -> None:
        if self._shutting_down:
            return
        data = payload if isinstance(payload, dict) else {}
        info = data.get("info")
        if info is None:
            self._hint_is_muted = True
            self.hint_label.setText(install_hint())
            self.hint_label.setToolTip("")
            self.hint_label.setStyleSheet(hint_text_style())
            self.start_btn.setEnabled(False)
            self.run_btn.setEnabled(False)
            self.status_label.setText("外挂未安装")
            return

        self._hint_is_muted = False
        self.hint_label.setText(f"外挂就绪 · {info.source} v{info.version}")
        self.hint_label.setToolTip(str(info.root))
        apply_themed_style(self.hint_label, "caption_label")
        self.start_btn.setEnabled(True)
        if not self._job_running:
            self.run_btn.setEnabled(True)

        connected = bool(data.get("connected"))
        self._client_auth_ok = connected
        if connected:
            self.status_label.setText("已连接")
            self.status_label.setToolTip(str(data.get("base_url") or ""))
        else:
            self.status_label.setText("服务未启动")
            self.status_label.setToolTip("")
        self._maybe_apply_stable_auth_pref(info.root)

    def _maybe_apply_stable_auth_pref(self, addon_root: str) -> None:
        """仅提示存在稳定登录态文件；不自动勾选（避免未登录却显示「复用」）。
        智能探测路径会在服务端自行验证并复用有效态。"""
        if self._stable_auth_pref_applied:
            return
        candidates = []
        try:
            from utils.path_manager import global_path_manager

            data_root = global_path_manager.get_page_performance_data_path()
            candidates.append(os.path.join(data_root, ".auth", "user.json"))
        except Exception:
            pass
        if addon_root:
            candidates.append(os.path.join(addon_root, ".auth", "user.json"))
        stable = next((p for p in candidates if os.path.isfile(p)), None)
        if not stable:
            return
        self._stable_auth_pref_applied = True
        self._append(f"检测到已保存登录态（测试时将自动验证是否可复用）：{stable}")

    def showEvent(self, event):
        super().showEvent(event)
        # 切页时 main_window 也会 refresh；距上次 <1s 则跳过，避免重复探测
        now = int(QDateTime.currentMSecsSinceEpoch())
        if self._last_refresh_ms and (now - self._last_refresh_ms) < 1000:
            return
        self.refresh_install_state()

    def _append(self, text: str) -> None:
        self.log.append(text)

    def _set_run_enabled(self, enabled: bool) -> None:
        if self._job_running and enabled:
            return
        self.run_btn.setEnabled(enabled)

    def _on_start_clicked(self) -> None:
        if resolve_addon() is None:
            self.refresh_install_state()
            return
        if self._start_worker is not None and self._start_worker.isRunning():
            return
        self.start_btn.setEnabled(False)
        self.status_label.setText("正在启动…")
        self._append("正在启动性能服务…")
        worker = _StartWorker(self._launcher, self)
        self._start_worker = worker
        worker.ok.connect(self._on_started)
        worker.err.connect(self._on_start_error)
        worker.finished.connect(lambda: self.start_btn.setEnabled(True))
        worker.start()

    def _on_started(self, base_url: str) -> None:
        if self._shutting_down:
            return
        self._client = PerfHttpClient(base_url)
        # ensure_started already verified auth-capable health; avoid sync HTTP on UI.
        self._client_auth_ok = True
        self.status_label.setText("已连接")
        self.status_label.setToolTip(base_url)
        self._append(f"服务就绪：{base_url}（支持登录态）")
        self.refresh_install_state()

    def _on_start_error(self, msg: str) -> None:
        self.status_label.setText("启动失败")
        self._append(f"启动失败：{msg}")

    def _on_launch_failed(self, msg: str) -> None:
        if msg == "addon_missing":
            self.refresh_install_state()
            return
        self._append(f"启动失败：{msg}")

    def _submit_audit(self) -> None:
        if self._shutting_down:
            return
        if self._client is None:
            self._job_running = False
            self._set_run_enabled(True)
            self.job_failed.emit("性能服务未连接")
            return
        # Never call ensure_started()/supports_auth() on the UI thread.
        needs_restart = not bool(self._client_auth_ok)
        if needs_restart:
            self._append("当前服务不支持登录态 API（build<5），正在重启…")
            self._client = None
            if self._start_worker is not None and self._start_worker.isRunning():
                self._job_running = False
                self._set_run_enabled(True)
                self._append("服务正在启动，请稍后再试")
                return
            starter = _StartWorker(self._launcher, self)
            self._start_worker = starter

            def after_restart(base_url: str) -> None:
                if self._shutting_down:
                    return
                self._on_started(base_url)
                self._submit_audit_after_ready()

            def after_restart_fail(msg: str) -> None:
                if self._shutting_down:
                    return
                self._on_start_error(msg)
                self._job_running = False
                self._set_run_enabled(True)
                self.job_failed.emit("无法启动支持登录态的性能服务")

            starter.ok.connect(after_restart)
            starter.err.connect(after_restart_fail)
            starter.start()
            return
        self._submit_audit_after_ready()

    def _submit_audit_after_ready(self) -> None:
        if self._shutting_down:
            return
        if self._client is None:
            self._job_running = False
            self._set_run_enabled(True)
            self.job_failed.emit("性能服务未连接")
            return
        try:
            payload = self._form_payload()
        except ValueError as e:
            QMessageBox.warning(self, "页面性能", str(e))
            self._job_running = False
            self._set_run_enabled(True)
            self.job_failed.emit(str(e))
            return
        worker = _SubmitWorker(self._client, payload, self)
        self._submit_worker = worker
        worker.submitted.connect(self._on_job_submitted)
        worker.err.connect(self._on_submit_error)
        worker.start()

    def _on_run_clicked(self) -> None:
        if self._job_running or (self._job_id and self._poll_timer.isActive()):
            self._append("已有任务在运行，请等待完成")
            return
        url = str(self.form.get_value("url") or "").strip()
        if not url:
            QMessageBox.warning(self, "页面性能", "请填写目标 URL")
            return
        if not url.startswith(("http://", "https://")):
            QMessageBox.warning(self, "页面性能", "URL 必须以 http:// 或 https:// 开头")
            return

        try:
            self._form_payload()
        except ValueError as e:
            QMessageBox.warning(self, "页面性能", str(e))
            return

        self._job_running = True
        self._set_run_enabled(False)
        self._job_id = None
        self._poll_fail_count = 0
        self._poll_timer.stop()
        self.job_started.emit()

        if self._client is not None:
            self._submit_audit()
            return

        self._append("服务未就绪，先启动…")
        if self._start_worker is not None and self._start_worker.isRunning():
            # 已置 running=True，但本轮无法 submit；必须复位，否则按钮永久禁用
            self._job_running = False
            self._set_run_enabled(True)
            self._append("服务正在启动，请稍后再试")
            return
        starter = _StartWorker(self._launcher, self)
        self._start_worker = starter

        def after_start(base_url: str):
            if self._shutting_down:
                return
            self._on_started(base_url)
            self._submit_audit()

        def after_fail(msg: str):
            if self._shutting_down:
                return
            self._on_start_error(msg)
            self._job_running = False
            self._set_run_enabled(True)
            self.job_failed.emit(msg)

        starter.ok.connect(after_start)
        starter.err.connect(after_fail)
        starter.start()

    def _on_job_submitted(self, job_id: str) -> None:
        if self._shutting_down:
            return
        self._job_id = job_id
        self._last_event_seq = 0
        self._seen_event_fps = set()
        self._poll_fail_count = 0
        self._append(f"任务已提交：{job_id}")
        self.status_label.setText("运行中")
        self.status_label.setToolTip(job_id)
        self.job_progress.emit(f"任务运行中：{job_id}")
        self._poll_timer.start()

    def _on_submit_error(self, msg: str) -> None:
        if self._shutting_down:
            return
        self._job_running = False
        self._set_run_enabled(True)
        self._append(f"提交失败：{msg}")
        self.status_label.setText("提交失败")
        self.job_failed.emit(msg)

    def _stop_poll_as_failed(self, message: str) -> None:
        if self._shutting_down:
            return
        self._poll_timer.stop()
        self._job_id = None
        self._poll_fail_count = 0
        self._job_running = False
        self._set_run_enabled(True)
        self._append(message)
        self.status_label.setText(message)
        self.job_failed.emit(message)

    def _poll_job(self) -> None:
        if self._shutting_down:
            self._poll_timer.stop()
            return
        if not self._job_id or not self._client:
            self._poll_timer.stop()
            return
        if self._poll_worker is not None and self._poll_worker.isRunning():
            return
        worker = _PollWorker(self._client, self._job_id, self)
        self._poll_worker = worker
        worker.ok.connect(self._on_poll_job_ok)
        worker.err.connect(self._on_poll_job_err)
        worker.start()

    def _on_poll_job_err(self, err_text: str) -> None:
        if self._shutting_down:
            return
        if "任务不存在" in err_text or "404" in err_text:
            self._stop_poll_as_failed("服务已重启或任务已丢失，请重新开始测试")
            return
        self._poll_fail_count += 1
        self._append(f"轮询失败：{err_text}")
        if self._poll_fail_count >= 5:
            self._stop_poll_as_failed("连续轮询失败，已停止（请检查服务是否仍在运行）")

    def _on_poll_job_ok(self, job: object) -> None:
        if self._shutting_down:
            return
        if not isinstance(job, dict):
            return
        self._poll_fail_count = 0
        status = job.get("status")
        events = job.get("events") or job.get("progress") or []
        progress_text = ""
        for ev in events:
            if not isinstance(ev, dict):
                continue
            # 增量消费：优先按 seq；无 seq 时用指纹防轮询重复刷日志
            seq = ev.get("seq")
            seq_n = None
            if seq is not None:
                try:
                    seq_n = int(seq)
                except (TypeError, ValueError):
                    seq_n = None
            if seq_n is not None:
                if seq_n <= self._last_event_seq:
                    continue
                self._last_event_seq = seq_n
            else:
                fp = (
                    str(ev.get("type") or ""),
                    str(ev.get("message") or ""),
                    ev.get("ts"),
                    str(ev.get("stableStateFile") or ev.get("stateFile") or ""),
                )
                if fp in self._seen_event_fps:
                    continue
                self._seen_event_fps.add(fp)

            ev_type = str(ev.get("type") or "")
            if ev_type == "auth.waiting":
                msg = str(ev.get("message") or "请在浏览器中完成登录…")
                self._append(msg)
                login_url = ev.get("loginUrl")
                if login_url:
                    self._append(f"登录页：{login_url}")
                progress_text = msg
            elif ev_type == "auth.probe" and ev.get("needsLogin") is False:
                msg = str(ev.get("message") or "探测通过：无需登录")
                self._append(msg)
                progress_text = msg
            elif ev_type == "measure.lighthouse_skipped":
                msg = str(ev.get("message") or "已跳过 Lighthouse")
                self._append(msg)
                progress_text = msg
            elif ev_type == "auth.invalid":
                msg = str(ev.get("message") or "登录态失效")
                self._append(msg)
                progress_text = msg
            elif ev_type in ("auth.ready", "auth.reused"):
                msg = str(ev.get("message") or "登录成功，开始测量…")
                self._append(msg)
                progress_text = msg
                stable = ev.get("stableStateFile") or ev.get("stateFile")
                reused = ev_type == "auth.reused" or bool(ev.get("reused"))
                if stable:
                    if reused:
                        self._append(f"登录态文件：{stable}")
                    else:
                        self._append(
                            f"登录态文件：{stable}（已保存；下次可勾选「复用已保存」）"
                        )
            elif ev_type in (
                "job.start",
                "auth.probe",
                "measure.group_start",
                "measure.group_end",
                "measure.lighthouse_start",
                "measure.lighthouse_done",
            ):
                progress_text = str(ev.get("message") or ev_type)

        if events and not progress_text:
            last = events[-1]
            if isinstance(last, dict):
                progress_text = str(last.get("message") or last.get("type") or last)
            else:
                progress_text = str(last)

        if progress_text:
            self.status_label.setText(progress_text or str(status))
            self.job_progress.emit(f"{status} — {progress_text}")

        if status in ("done", "failed"):
            self._poll_timer.stop()
            self._job_running = False
            self._set_run_enabled(True)
            if status == "done":
                self._append("测试完成")
                result = job.get("result") or {}
                passed = result.get("overallPassed")
                self.status_label.setText(
                    "完成 · 达标" if passed else "完成 · 未达标"
                )
                summary = result.get("summary") or {
                    "overallPassed": passed,
                    "results": [],
                    "meta": {},
                }
                report_url = (
                    self._client.report_url(self._job_id) if self._client and self._job_id else ""
                )
                self.report_ready.emit(summary, report_url)
            else:
                err = job.get("error") or "未知错误"
                self._append(f"任务失败：{err}")
                self.status_label.setText("任务失败")
                self.job_failed.emit(str(err))
            self._job_id = None

    def cleanup(self) -> None:
        self._shutting_down = True
        self._poll_timer.stop()
        self._job_running = False
        for attr in ("_poll_worker", "_health_worker", "_submit_worker", "_start_worker"):
            worker = getattr(self, attr, None)
            if worker is None:
                continue
            try:
                worker.disconnect()
            except Exception:
                pass
            if worker.isRunning():
                try:
                    worker.wait(1500)
                except Exception:
                    pass
            setattr(self, attr, None)
        try:
            self._launcher.stop()
        except Exception:
            pass
