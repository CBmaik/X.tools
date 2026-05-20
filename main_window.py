from __future__ import annotations

import base64
import json
import os
import time
from datetime import datetime

from PyQt6.QtCore import QEvent, QTimer, Qt, QThreadPool
from PyQt6.QtGui import QCloseEvent, QIcon
from PyQt6.QtGui import QTextOption
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QLayout,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from components.custom_scrollbar import CustomScrollBar
from components.dialogs.base_dialog import ModalDialog
from components.http.alm_credentials_store import load_alm_credentials
from components.http.alm_browser_auth import AlmBrowserAuthTask
from components.http.alm_request_worker import (
    ALM_POST_BODY,
    ALM_POST_URL,
    AlmRequestTask,
    normalize_authorization_header,
)
from components.http.alm_session_dialog import ALMLoginDialog
from components.http.alm_session_store import (
    load_alm_session,
    save_alm_session,
)
from components.http.http_request_log_popup import HttpRequestLogPopup
from sidebar import Sidebar
from utils.frontend_stub import PREVIEW_RECORDS
from utils.logger import global_logger
from utils.path_manager import global_path_manager
from utils.style_manager import global_style_manager
from window_base import WindowBase


AUTHORIZATION_INPUT_MIN_HEIGHT = 52
AUTHORIZATION_INPUT_MAX_HEIGHT = 126

AUTHORIZATION_SCROLLBAR_STYLE = """
QScrollBar:vertical {
    background: #20262d;
    width: 6px;
    margin: 8px 5px 8px 0;
    border: none;
    border-radius: 3px;
}
QScrollBar::handle:vertical {
    background: #5c6b7d;
    border-radius: 3px;
    min-height: 22px;
}
QScrollBar::handle:vertical:hover {
    background: #74859a;
}
QScrollBar::handle:vertical:pressed {
    background: #8ca0b8;
}
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {
    height: 0;
    background: transparent;
}
QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {
    background: transparent;
}
"""


def get_authorization_config_path() -> str:
    return os.path.join(global_path_manager.get_config_path(), "alm_session.json")


def load_authorization() -> str:
    return load_alm_session().get("authorization", "")


def save_authorization(value: str) -> None:
    save_alm_session(authorization=value, source="authorization-dialog")


class LoginDialog(ModalDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("登录")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setFixedWidth(360)
        self.setStyleSheet(
            """
            QDialog {
                background: #202328;
                border: 1px solid #3a3d42;
                border-radius: 10px;
            }
            QLabel {
                color: white;
                background: transparent;
            }
            QLabel#LoginTitle {
                font-size: 18px;
                font-weight: 700;
            }
            QLabel#LoginHint {
                color: rgba(255,255,255,0.58);
                font-size: 12px;
            }
            QCheckBox {
                color: rgba(255,255,255,0.72);
                background: transparent;
                spacing: 8px;
            }
            QCheckBox::indicator {
                width: 14px;
                height: 14px;
            }
            QLineEdit {
                background: #24272c;
                color: white;
                border: 1px solid #3a3d42;
                border-radius: 6px;
                padding: 8px 10px;
                min-height: 18px;
            }
            QLineEdit:focus {
                border-color: #2f9bff;
            }
            QPushButton {
                background: rgba(255,255,255,0.08);
                color: white;
                border: none;
                border-radius: 6px;
                padding: 8px 14px;
            }
            QPushButton:hover {
                background: rgba(255,255,255,0.16);
            }
            QPushButton#LoginPrimary {
                background: #1677ff;
                font-weight: 600;
            }
            QPushButton#LoginPrimary:hover {
                background: #2b86ff;
            }
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        title = QLabel("登录")
        title.setObjectName("LoginTitle")
        layout.addWidget(title)

        hint = QLabel("请输入账号信息以进入工作区。")
        hint.setObjectName("LoginHint")
        layout.addWidget(hint)

        form = QFormLayout()
        form.setContentsMargins(0, 4, 0, 0)
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.account_input = QLineEdit()
        self.account_input.setPlaceholderText("账号")
        form.addRow("账号", self.account_input)

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("密码")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("密码", self.password_input)
        layout.addLayout(form)

        self.remember_check = QCheckBox("记住登录状态")
        layout.addWidget(self.remember_check)

        actions = QHBoxLayout()
        actions.addStretch(1)
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        actions.addWidget(cancel_btn)

        login_btn = QPushButton("登录")
        login_btn.setObjectName("LoginPrimary")
        login_btn.setDefault(True)
        login_btn.clicked.connect(self.accept)
        actions.addWidget(login_btn)
        layout.addLayout(actions)


class AuthorizationDialog(ModalDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("鉴权")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setFixedWidth(440)
        self.setStyleSheet(
            """
            QDialog {
                background: #202328;
                border: 1px solid #3a3d42;
                border-radius: 10px;
            }
            QLabel {
                color: white;
                background: transparent;
            }
            QLabel#AuthorizationTitle {
                font-size: 17px;
                font-weight: 700;
            }
            QLabel#AuthorizationFieldLabel {
                color: rgba(255,255,255,0.76);
                font-size: 12px;
                font-weight: 600;
            }
            QTextEdit#AuthorizationInput {
                background: #12171d;
                color: white;
                border: 1px solid #596575;
                border-radius: 8px;
                padding: 0;
                selection-background-color: #1677ff;
                selection-color: white;
            }
            QTextEdit#AuthorizationInput:hover {
                border-color: #718092;
                background: #171d24;
            }
            QTextEdit#AuthorizationInput:focus {
                border: 1px solid #2f9bff;
                background: #171d24;
            }
            QPushButton {
                background: rgba(255,255,255,0.08);
                color: white;
                border: none;
                border-radius: 6px;
                padding: 8px 14px;
                min-width: 44px;
            }
            QPushButton:hover {
                background: rgba(255,255,255,0.16);
            }
            QPushButton#AuthorizationPrimary {
                background: #1677ff;
                font-weight: 600;
            }
            QPushButton#AuthorizationPrimary:hover {
                background: #2b86ff;
            }
            """
        )

        layout = QVBoxLayout(self)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(0)

        title = QLabel("鉴权")
        title.setObjectName("AuthorizationTitle")
        layout.addWidget(title)

        field_layout = QVBoxLayout()
        field_layout.setContentsMargins(0, 18, 0, 0)
        field_layout.setSpacing(7)

        field_label = QLabel("ALM-authorization")
        field_label.setObjectName("AuthorizationFieldLabel")
        field_layout.addWidget(field_label)

        self.authorization_input = QTextEdit()
        self.authorization_input.setObjectName("AuthorizationInput")
        self.authorization_input.setAcceptRichText(False)
        self.authorization_input.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        text_option = self.authorization_input.document().defaultTextOption()
        text_option.setWrapMode(QTextOption.WrapMode.WrapAnywhere)
        self.authorization_input.document().setDefaultTextOption(text_option)
        self.authorization_input.document().setDocumentMargin(10)
        self.authorization_input.setPlaceholderText("ALM-authorization")
        self.authorization_input.setPlainText(load_authorization())
        self.authorization_input.setMinimumHeight(AUTHORIZATION_INPUT_MIN_HEIGHT)
        self.authorization_input.setMaximumHeight(AUTHORIZATION_INPUT_MAX_HEIGHT)
        self.authorization_input.setFixedHeight(AUTHORIZATION_INPUT_MIN_HEIGHT)
        self.authorization_input.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.authorization_input.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.authorization_input.viewport().installEventFilter(self)
        self.authorization_scrollbar = CustomScrollBar(Qt.Orientation.Vertical, self.authorization_input)
        self.authorization_scrollbar.setStyleSheet(AUTHORIZATION_SCROLLBAR_STYLE)
        self.authorization_input.setVerticalScrollBar(self.authorization_scrollbar)
        self.authorization_input.textChanged.connect(self._remove_authorization_spaces)
        self.authorization_input.document().contentsChanged.connect(self._sync_authorization_input_height)
        field_layout.addWidget(self.authorization_input)
        layout.addLayout(field_layout)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 14, 0, 0)
        actions.setSpacing(12)
        actions.addStretch(1)
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        actions.addWidget(cancel_btn)

        save_btn = QPushButton("保存")
        save_btn.setObjectName("AuthorizationPrimary")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self.accept)
        actions.addWidget(save_btn)
        layout.addLayout(actions)

    def accept(self):
        save_authorization(self.authorization_input.toPlainText().strip())
        super().accept()

    def _remove_authorization_spaces(self) -> None:
        self._sync_authorization_input_height()

    def _sync_authorization_input_height(self) -> None:
        self.authorization_input.document().setTextWidth(max(1, self.authorization_input.viewport().width()))
        document_height = int(self.authorization_input.document().size().height())
        frame_padding = 8
        target_height = max(
            AUTHORIZATION_INPUT_MIN_HEIGHT,
            min(AUTHORIZATION_INPUT_MAX_HEIGHT, document_height + frame_padding),
        )
        if self.authorization_input.height() != target_height:
            self.authorization_input.setFixedHeight(target_height)
            QTimer.singleShot(0, self._resize_to_content)

        scrollbar = self.authorization_input.verticalScrollBar()
        if scrollbar.maximum() > 0:
            scrollbar.show()
        else:
            scrollbar.hide()

    def _resize_to_content(self) -> None:
        self.resize(440, self.sizeHint().height())

    def eventFilter(self, watched, event):
        if watched is self.authorization_input.viewport() and event.type() == QEvent.Type.Resize:
            self._sync_authorization_input_height()
        return super().eventFilter(watched, event)


class MainWindow(WindowBase):
    def __init__(self, boot_hook=None, app_icon: QIcon | None = None):
        super().__init__()
        self._tray_manager = None
        self.setWindowTitle("ST Frontend Preview")
        self.setMinimumSize(980, 640)
        self.resize(1220, 760)
        self.setStyleSheet(global_style_manager.get_style("window", "main_window"))
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        if app_icon and not app_icon.isNull():
            self.setWindowIcon(app_icon)

        self._alm_task_pool = QThreadPool.globalInstance()
        self._alm_tasks: list[AlmRequestTask] = []
        self._alm_auth_tasks: list[AlmBrowserAuthTask] = []
        self._alm_auth_in_progress = False
        self._alm_retry_after_auth = False
        self.alm_status_label: QLabel | None = None
        self.alm_result_table: QTableWidget | None = None

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.sidebar = Sidebar(self)
        root.addWidget(self.sidebar)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setStyleSheet("QSplitter::handle { background: #0c0c0c; width: 4px; }")
        root.addWidget(splitter, 1)

        self.left_stack = QStackedWidget(self)
        self.left_stack.setMinimumWidth(320)
        self.left_stack.addWidget(self._build_left_panel("ALM", ["Gateway preview", "Topic editor", "Point table"]))
        self.left_stack.addWidget(self._build_left_panel("HTTP", ["API interface", "Headers", "Params"]))
        splitter.addWidget(self.left_stack)

        self.right_stack = QStackedWidget(self)
        self.right_stack.addWidget(self._build_mqtt_page())
        self.right_stack.addWidget(self._build_http_page())
        splitter.addWidget(self.right_stack)
        splitter.setSizes([340, 880])

        self.sidebar.set_mqtt_icon_clicked_callback(self._handle_alm_icon_clicked)
        self.sidebar.set_http_icon_clicked_callback(lambda: self._switch_page(1, "http"))
        self.sidebar.set_log_icon_clicked_callback(self._show_http_request_log_popup)
        self._sync_alm_auth_status_label()

    def set_tray_manager(self, manager) -> None:
        self._tray_manager = manager

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._tray_manager is not None and self._tray_manager.handle_close_event(event):
            return
        super().closeEvent(event)

    def _switch_page(self, index: int, button_type: str) -> None:
        self.left_stack.setCurrentIndex(index)
        self.right_stack.setCurrentIndex(index)
        self.sidebar.set_active_button(button_type)

    def _handle_alm_icon_clicked(self) -> None:
        self._switch_page(0, "mqtt")
        self._sync_alm_auth_status_label()
        self._start_alm_request()

    def _is_alm_session_locally_valid(self) -> bool:
        session = load_alm_session()
        authorization = session.get("authorization", "")
        if not authorization:
            return False

        expiry = self._get_authorization_expiry(authorization)
        return bool(expiry is not None and expiry > int(time.time()))

    def _set_alm_online_status(self, online: bool) -> None:
        if self.alm_status_label is None:
            return

        if online:
            self.alm_status_label.setText("在线")
            self.alm_status_label.setStyleSheet(
                """
                QLabel {
                    color: #48d597;
                    background: rgba(72,213,151,0.12);
                    border: 1px solid rgba(72,213,151,0.45);
                    border-radius: 4px;
                    padding: 1px 7px;
                    font-size: 11px;
                    font-weight: 600;
                }
                """
            )
        else:
            self.alm_status_label.setText("离线")
            self.alm_status_label.setStyleSheet(
                """
                QLabel {
                    color: #ff6b6b;
                    background: rgba(255,107,107,0.10);
                    border: 1px solid rgba(255,107,107,0.42);
                    border-radius: 4px;
                    padding: 1px 7px;
                    font-size: 11px;
                    font-weight: 600;
                }
                """
            )

    def _sync_alm_auth_status_label(self) -> None:
        self._set_alm_online_status(self._is_alm_session_locally_valid())

    def _build_left_panel(self, title: str, items: list[str]) -> QWidget:
        panel = QWidget(self)
        panel.setStyleSheet(global_style_manager.get_style("window", "left_container"))
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        title_bar = QHBoxLayout()
        title_bar.setContentsMargins(0, 0, 0, 0)
        title_bar.setSpacing(8)

        heading = QLabel(title)
        heading.setStyleSheet("color: white; font-size: 18px; font-weight: 600;")
        title_bar.addWidget(heading)
        if title == "ALM":
            self.alm_status_label = QLabel()
            self.alm_status_label.setFixedHeight(20)
            self.alm_status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            title_bar.addWidget(self.alm_status_label)
        title_bar.addStretch(1)

        login_btn = QPushButton("登录")
        login_btn.setFixedSize(48, 28)
        login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        login_btn.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                color: rgba(255,255,255,0.86);
                border: 1px solid rgba(255,255,255,0.24);
                border-radius: 4px;
                font-size: 12px;
            }
            QPushButton:hover {
                background: rgba(255,255,255,0.10);
                border-color: rgba(255,255,255,0.42);
            }
            QPushButton:pressed {
                background: rgba(255,255,255,0.16);
            }
            """
        )
        login_btn.clicked.connect(self._show_login_dialog)
        title_bar.addWidget(login_btn)

        layout.addLayout(title_bar)

        search = QLineEdit()
        search.setPlaceholderText("Search UI preview")
        search.setStyleSheet(global_style_manager.get_style("input", "default"))
        layout.addWidget(search)

        for item in items:
            card = QFrame()
            card.setStyleSheet("QFrame { background: #2b2e33; border-radius: 6px; }")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(12, 10, 12, 10)
            name = QLabel(item)
            name.setStyleSheet("color: white; font-size: 14px; font-weight: 600;")
            state = QLabel("Pure UI preview")
            state.setStyleSheet("color: rgba(255,255,255,0.55); font-size: 12px;")
            card_layout.addWidget(name)
            card_layout.addWidget(state)
            layout.addWidget(card)

        layout.addStretch(1)
        return panel

    def _build_header(self, title: str) -> QWidget:
        header = QWidget(self)
        header.setFixedHeight(38)
        header.setStyleSheet("background: #111215;")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(12, 4, 4, 4)
        label = QLabel(title)
        label.setStyleSheet("color: white; font-weight: 600;")
        layout.addWidget(label)
        layout.addStretch(1)
        for text, callback in (("—", self.showMinimized), ("□", self._toggle_maximized), ("×", self.close)):
            btn = QPushButton(text)
            btn.setFixedSize(30, 28)
            style = "window_control_close" if text == "×" else "window_control"
            btn.setStyleSheet(global_style_manager.get_style("button", style))
            btn.clicked.connect(callback)
            layout.addWidget(btn)
        return header

    def _build_mqtt_page(self) -> QWidget:
        page = QWidget(self)
        page.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_header("ALM workspace"))

        body = QWidget(page)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 18, 18, 18)
        body_layout.setSpacing(14)

        toolbar = QHBoxLayout()
        for text in ("Connect", "Publish", "Subscribe", "Import"):
            btn = QPushButton(text)
            btn.setStyleSheet(global_style_manager.get_style("button", "default"))
            btn.setToolTip("Pure UI preview: backend action disabled")
            toolbar.addWidget(btn)
        toolbar.addStretch(1)
        body_layout.addLayout(toolbar)

        self.alm_result_table = self._preview_table(["assign.name", "tasks.name", "createTime", "Status"])
        for row, record in enumerate(PREVIEW_RECORDS):
            self.alm_result_table.insertRow(row)
            self.alm_result_table.setItem(row, 0, QTableWidgetItem(record.name))
            self.alm_result_table.setItem(row, 1, QTableWidgetItem(record.kind))
            self.alm_result_table.setItem(row, 2, QTableWidgetItem(""))
            self.alm_result_table.setItem(row, 3, QTableWidgetItem(record.status))
        body_layout.addWidget(self.alm_result_table, 1)

        layout.addWidget(body, 1)
        return page

    def _build_http_page(self) -> QWidget:
        page = QWidget(self)
        page.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_header("HTTP workspace"))

        body = QWidget(page)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 18, 18, 18)
        body_layout.setSpacing(14)

        request_bar = QHBoxLayout()
        self.http_method_combo = QComboBox()
        self.http_method_combo.addItems(["GET", "POST", "PUT", "DELETE"])
        self.http_method_combo.setStyleSheet(global_style_manager.get_style("input", "default"))
        self.http_url_input = QLineEdit("https://example.local/api/preview")
        self.http_url_input.setStyleSheet(global_style_manager.get_style("input", "default"))
        self.http_send_button = QPushButton("Send")
        self.http_send_button.setStyleSheet(global_style_manager.get_style("button", "default"))
        self.http_send_button.setToolTip("Pure UI preview: no request is sent")
        request_bar.addWidget(self.http_method_combo, 0)
        request_bar.addWidget(self.http_url_input, 1)
        request_bar.addWidget(self.http_send_button, 0)
        body_layout.addLayout(request_bar)

        grid = QGridLayout()
        self.http_request_body_editor = QTextEdit()
        self.http_request_body_editor.setPlainText('{\n  "mode": "frontend-only"\n}')
        self.http_request_body_editor.setStyleSheet(global_style_manager.get_style("input", "default"))
        self.http_response_preview_editor = QTextEdit()
        self.http_response_preview_editor.setPlainText("No backend request is executed in ST preview.")
        self.http_response_preview_editor.setStyleSheet(global_style_manager.get_style("input", "default"))
        grid.addWidget(self._section_label("Request Body"), 0, 0)
        grid.addWidget(self._section_label("Response Preview"), 0, 1)
        grid.addWidget(self.http_request_body_editor, 1, 0)
        grid.addWidget(self.http_response_preview_editor, 1, 1)
        body_layout.addLayout(grid, 1)

        layout.addWidget(body, 1)
        return page

    def _section_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet("color: white; font-weight: 600;")
        return label

    def _preview_table(self, headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers), self)
        table.setHorizontalHeaderLabels(headers)
        table.setStyleSheet(global_style_manager.get_style("table", "default"))
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setAlternatingRowColors(False)
        return table

    def _has_alm_credentials(self) -> bool:
        credentials = load_alm_credentials()
        return bool(credentials.get("username") and credentials.get("password"))

    def _show_login_dialog(self) -> None:
        self._prompt_alm_login_and_refresh(reason="manual-login")

    def _show_authorization_dialog(self) -> None:
        self._prompt_alm_login_and_refresh(reason="manual-session")

    def _prompt_alm_login_and_refresh(self, *, reason: str, on_success=None) -> None:
        dialog = ALMLoginDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._start_alm_browser_auth(
            retry_request=True,
            reason=reason,
            on_success=on_success or (lambda: self._start_alm_request(allow_browser_refresh=False)),
        )

    def _refresh_alm_auth_or_prompt(self, *, reason: str, on_success=None) -> None:
        if self._has_alm_credentials():
            self._start_alm_browser_auth(
                retry_request=True,
                reason=reason,
                on_success=on_success or (lambda: self._start_alm_request(allow_browser_refresh=False)),
            )
            return
        self._prompt_alm_login_and_refresh(reason=reason, on_success=on_success)

    def _show_http_request_log_popup(self) -> None:
        snapshot = self._get_http_request_snapshot()
        global_logger.info(
            "[HTTP Log] method=%s url=%s",
            snapshot.get("method", ""),
            snapshot.get("url", ""),
        )
        request_body = snapshot.get("request_body", "").strip()
        response_preview = snapshot.get("response_preview", "").strip()
        if request_body:
            global_logger.debug("[HTTP Log] request_body=%s", request_body)
        if response_preview:
            global_logger.debug("[HTTP Log] response_preview=%s", response_preview)
        HttpRequestLogPopup.show_popup(self.sidebar.download_icon, snapshot, "HTTP 请求日志")

    def _start_alm_request(self, allow_browser_refresh: bool = True) -> None:
        if not self.sidebar.mqtt_icon.isEnabled():
            return

        session = load_alm_session()
        cookie = session.get("cookie", "")
        authorization = session.get("authorization", "")
        credential_type = "cookie" if cookie else "authorization"
        request_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        request_snapshot = {
            "method": "POST",
            "url": ALM_POST_URL,
            "request_body": json.dumps(ALM_POST_BODY, ensure_ascii=False, indent=2),
            "request_time": request_time,
        }
        global_logger.info("[ALM] POST %s", ALM_POST_URL)
        global_logger.debug("[ALM] request_body=%s", request_snapshot["request_body"])
        if cookie:
            global_logger.debug("[ALM] cookie=present")
        elif authorization:
            global_logger.debug("[ALM] authorization=present")
        else:
            global_logger.warning("[ALM] ALM session is empty")
            self._set_alm_online_status(False)
            if allow_browser_refresh:
                self._refresh_alm_auth_or_prompt(
                    reason="session-missing",
                    on_success=lambda: self._start_alm_request(allow_browser_refresh=False),
                )
                return

            snapshot = {
                **request_snapshot,
                "status": "AUTH_REQUIRED",
                "response_preview": "未获取到 ALM 会话，请先通过浏览器刷新登录态。",
            }
            HttpRequestLogPopup.show_popup(self.sidebar.mqtt_icon, snapshot, "ALM 会话缺失", toggle=False)
            return

        if not cookie:
            expiry = self._get_authorization_expiry(authorization)
            if expiry is not None and expiry <= int(time.time()):
                expires_at = datetime.fromtimestamp(expiry).strftime("%Y-%m-%d %H:%M:%S")
                global_logger.warning("[ALM] authorization token expired before request, exp=%s", expires_at)
                self._set_alm_online_status(False)
                if allow_browser_refresh:
                    self._refresh_alm_auth_or_prompt(
                        reason="authorization-expired",
                        on_success=lambda: self._start_alm_request(allow_browser_refresh=False),
                    )
                    return

                snapshot = {
                    **request_snapshot,
                    "status": "AUTH_EXPIRED",
                    "response_preview": f"ALM Authorization 已过期，过期时间：{expires_at}。请通过浏览器刷新会话后重试。",
                }
                HttpRequestLogPopup.show_popup(self.sidebar.mqtt_icon, snapshot, "ALM 认证过期", toggle=False)
                return

        self.sidebar.mqtt_icon.setEnabled(False)
        task = AlmRequestTask(ALM_POST_URL, ALM_POST_BODY, authorization if not cookie else "", cookie if cookie else "")
        task.credential_type = credential_type
        task.allow_browser_refresh = allow_browser_refresh
        task.signals.finished.connect(lambda result, t=task: self._on_alm_request_finished(t, result))
        task.signals.error.connect(lambda error_text, t=task: self._on_alm_request_error(t, error_text))
        self._alm_tasks.append(task)
        self._alm_task_pool.start(task)

    def _remove_alm_task(self, task: AlmRequestTask) -> None:
        try:
            self._alm_tasks.remove(task)
        except ValueError:
            pass

    def _restore_alm_button(self) -> None:
        self.sidebar.mqtt_icon.setEnabled(True)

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
        global_logger.info("[ALM] browser auth start: %s", reason)

        task = AlmBrowserAuthTask()
        task.signals.finished.connect(lambda result, t=task: self._on_alm_browser_auth_finished(t, result, on_success))
        task.signals.error.connect(lambda error_text, t=task: self._on_alm_browser_auth_error(t, error_text))
        self._alm_auth_tasks.append(task)
        self._alm_task_pool.start(task)

    def _on_alm_browser_auth_finished(self, task: AlmBrowserAuthTask, result: dict, on_success=None) -> None:
        self._alm_auth_in_progress = False
        self._remove_alm_auth_task(task)
        global_logger.info(
            "[ALM] browser auth finished source=%s cookie_count=%s",
            result.get("source", ""),
            result.get("cookie_count", ""),
        )
        self._sync_alm_auth_status_label()
        if self._alm_retry_after_auth and callable(on_success):
            self._alm_retry_after_auth = False
            QTimer.singleShot(0, on_success)

    def _on_alm_browser_auth_error(self, task: AlmBrowserAuthTask, error_text: str) -> None:
        self._alm_auth_in_progress = False
        self._alm_retry_after_auth = False
        self._remove_alm_auth_task(task)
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
        HttpRequestLogPopup.show_popup(self.sidebar.mqtt_icon, snapshot, "ALM 浏览器登录失败", toggle=False)

    def _remove_alm_auth_task(self, task: AlmBrowserAuthTask) -> None:
        try:
            self._alm_auth_tasks.remove(task)
        except ValueError:
            pass

    def _get_authorization_expiry(self, authorization: str) -> int | None:
        normalized = normalize_authorization_header(authorization)
        if not normalized or not normalized.startswith("Bearer "):
            return None

        token = normalized.split(" ", 1)[1].strip()
        parts = token.split(".")
        if len(parts) < 2:
            return None

        payload = parts[1]
        payload += "=" * (-len(payload) % 4)
        try:
            decoded = base64.urlsafe_b64decode(payload.encode("ascii"))
            data = json.loads(decoded.decode("utf-8"))
        except Exception:
            return None

        exp = data.get("exp")
        return int(exp) if isinstance(exp, (int, float)) else None

    def _is_alm_auth_failure(self, result: dict) -> bool:
        status = str(result.get("status", "")).strip()
        if status in {"401", "403"}:
            return True

        response_preview = str(result.get("response_preview", "")).strip()
        if not response_preview:
            return False

        try:
            data = json.loads(response_preview)
        except json.JSONDecodeError:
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

    def _extract_alm_task_rows(self, result: dict) -> list[tuple[str, str, str]]:
        response_preview = str(result.get("response_preview", "")).strip()
        if not response_preview:
            return []

        try:
            payload = json.loads(response_preview)
        except json.JSONDecodeError:
            return []

        data = payload.get("data")
        if not isinstance(data, dict):
            return []

        buckets = data.get("buckets")
        if not isinstance(buckets, list):
            return []

        rows: list[tuple[str, str, str]] = []
        for bucket in buckets:
            if not isinstance(bucket, dict):
                continue
            tasks = bucket.get("tasks")
            if not isinstance(tasks, list):
                continue
            for task in tasks:
                if not isinstance(task, dict):
                    continue
                assign = task.get("assign")
                if not isinstance(assign, dict):
                    continue
                assign_name = str(assign.get("name", "")).strip()
                task_name = str(task.get("name", "")).strip()
                create_time = str(task.get("createTime", "")).strip()
                if assign_name or task_name or create_time:
                    rows.append((assign_name, task_name, create_time))
        return rows

    def _update_alm_task_table(self, rows: list[tuple[str, str, str]]) -> None:
        if self.alm_result_table is None or not rows:
            return

        self.alm_result_table.setRowCount(0)
        for row, (assign_name, task_name, create_time) in enumerate(rows):
            self.alm_result_table.insertRow(row)
            self.alm_result_table.setItem(row, 0, QTableWidgetItem(assign_name))
            self.alm_result_table.setItem(row, 1, QTableWidgetItem(task_name))
            self.alm_result_table.setItem(row, 2, QTableWidgetItem(self._format_alm_timestamp(create_time)))
            self.alm_result_table.setItem(row, 3, QTableWidgetItem("在线"))

    def _format_alm_timestamp(self, value: str) -> str:
        normalized = str(value).strip()
        if not normalized:
            return ""

        try:
            timestamp = int(normalized)
        except ValueError:
            return normalized

        if timestamp > 10_000_000_000:
            timestamp = timestamp // 1000

        try:
            return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")
        except (OSError, OverflowError, ValueError):
            return normalized

    def _on_alm_request_finished(self, task: AlmRequestTask, result: dict) -> None:
        self._restore_alm_button()
        global_logger.info("[ALM] response status=%s", result.get("status", ""))
        global_logger.debug("[ALM] response_preview=%s", result.get("response_preview", ""))
        if self._is_alm_auth_failure(result):
            result = self._with_auth_failure_hint(result)
            global_logger.warning("[ALM] session expired or rejected")
            self._set_alm_online_status(False)
            if getattr(task, "allow_browser_refresh", True):
                self._refresh_alm_auth_or_prompt(
                    reason="request-rejected",
                    on_success=lambda: self._start_alm_request(allow_browser_refresh=False),
                )
            HttpRequestLogPopup.show_popup(self.sidebar.mqtt_icon, result, "ALM 会话失效", toggle=False)
            self._remove_alm_task(task)
            return

        self._set_alm_online_status(True)
        task_rows = self._extract_alm_task_rows(result)
        self._update_alm_task_table(task_rows)
        global_logger.info("[ALM] task_rows_count=%s", len(task_rows))
        HttpRequestLogPopup.show_popup(self.sidebar.mqtt_icon, result, "ALM 请求结果", toggle=False)
        self._remove_alm_task(task)

    def _on_alm_request_error(self, task: AlmRequestTask, error_text: str) -> None:
        self._restore_alm_button()
        global_logger.error("[ALM] request failed: %s", error_text)
        snapshot = {
            "method": "POST",
            "url": ALM_POST_URL,
            "request_body": json.dumps(ALM_POST_BODY, ensure_ascii=False, indent=2),
            "request_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "ERROR",
            "response_preview": error_text,
        }
        HttpRequestLogPopup.show_popup(self.sidebar.mqtt_icon, snapshot, "ALM 请求失败", toggle=False)
        self._remove_alm_task(task)

    def _get_http_request_snapshot(self) -> dict[str, str]:
        method = self.http_method_combo.currentText() if hasattr(self, "http_method_combo") else "GET"
        url = self.http_url_input.text() if hasattr(self, "http_url_input") else ""
        request_body = self.http_request_body_editor.toPlainText() if hasattr(self, "http_request_body_editor") else ""
        response_preview = self.http_response_preview_editor.toPlainText() if hasattr(self, "http_response_preview_editor") else ""
        return {
            "method": method,
            "url": url,
            "request_body": request_body,
            "response_preview": response_preview,
        }

    def _toggle_maximized(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
