"""FS / BI 等工作区右侧内容页（独立控件树，互不影响）。"""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from components.common.cursor_helper import apply_pointer_cursor
from components.http.alm_surface_styles import (
    alm_page_header_label_style,
    alm_page_header_style,
    http_section_label_style,
    workspace_body_style,
)
from utils.style_manager import global_style_manager


class AppWorkspacePage(QWidget):
    """可复用的 HTTP 预览式工作区；FS 与 BI 各持有一个实例。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        workspace_id: str,
        header_title: str,
        main_window: QWidget | None = None,
        empty_body: bool = False,
    ) -> None:
        super().__init__(parent)
        self.workspace_id = str(workspace_id)
        self._empty_body = empty_body
        self.setObjectName(f"AppWorkspacePage_{self.workspace_id}")
        self.setStyleSheet(global_style_manager.get_style("window", "right_container"))

        self._main_window = main_window
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_page_header(header_title))

        body = QWidget(self)
        body.setObjectName("AppWorkspaceBody")
        body.setStyleSheet(workspace_body_style())
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 18, 18, 18)
        body_layout.setSpacing(14)

        if not empty_body:
            request_bar = QHBoxLayout()
            self.method_combo = QComboBox(body)
            self.method_combo.addItems(["GET", "POST", "PUT", "DELETE"])
            self.method_combo.setStyleSheet(global_style_manager.get_style("input", "default"))
            self.url_input = QLineEdit("https://example.local/api/preview", body)
            self.url_input.setStyleSheet(global_style_manager.get_style("input", "default"))
            self.send_button = QPushButton("Send", body)
            self.send_button.setStyleSheet(global_style_manager.get_style("button", "default"))
            apply_pointer_cursor(self.send_button)
            self.send_button.setToolTip("Pure UI preview: no request is sent")
            request_bar.addWidget(self.method_combo, 0)
            request_bar.addWidget(self.url_input, 1)
            request_bar.addWidget(self.send_button, 0)
            body_layout.addLayout(request_bar)

            grid = QGridLayout()
            self.request_body_editor = QTextEdit(body)
            self.request_body_editor.setPlainText('{\n  "mode": "frontend-only"\n}')
            self.request_body_editor.setStyleSheet(global_style_manager.get_style("input", "default"))
            self.response_preview_editor = QTextEdit(body)
            self.response_preview_editor.setPlainText(
                "No backend request is executed in ST preview."
            )
            self.response_preview_editor.setStyleSheet(
                global_style_manager.get_style("input", "default")
            )
            grid.addWidget(self._section_label("Request Body"), 0, 0)
            grid.addWidget(self._section_label("Response Preview"), 0, 1)
            grid.addWidget(self.request_body_editor, 1, 0)
            grid.addWidget(self.response_preview_editor, 1, 1)
            body_layout.addLayout(grid, 1)
        else:
            self.method_combo = None
            self.url_input = None
            self.send_button = None
            self.request_body_editor = None
            self.response_preview_editor = None

        layout.addWidget(body, 1)

    def _build_page_header(self, title: str) -> QWidget:
        host = self._main_window
        if host is not None and hasattr(host, "_build_header"):
            return host._build_header(title)

        from components.common.app_page_header import AppPageHeader

        header = AppPageHeader(self, main_window=self._main_window)
        header.setStyleSheet(alm_page_header_style())
        row = QHBoxLayout(header)
        row.setContentsMargins(12, 4, 4, 4)
        label = QLabel(title)
        label.setObjectName("AppPageHeaderLabel")
        label.setStyleSheet(alm_page_header_label_style())
        row.addWidget(label)
        row.addStretch(1)
        return header

    def _section_label(self, text: str) -> QLabel:
        host = self._main_window
        if host is not None and hasattr(host, "_section_label"):
            return host._section_label(text)
        label = QLabel(text)
        label.setObjectName("HttpSectionLabel")
        label.setStyleSheet(http_section_label_style())
        return label

    def apply_theme(self) -> None:
        self.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        header = self.findChild(QWidget, "AppPageHeader")
        if header is not None:
            header.setStyleSheet(alm_page_header_style())
            header_label = header.findChild(QLabel, "AppPageHeaderLabel")
            if header_label is not None:
                header_label.setStyleSheet(alm_page_header_label_style())
            host = self._main_window
            if host is not None and hasattr(host, "_refresh_app_page_header_window_controls"):
                host._refresh_app_page_header_window_controls(header)
        body = self.findChild(QWidget, "AppWorkspaceBody")
        if body is not None:
            body.setStyleSheet(workspace_body_style())
        if self._empty_body:
            return
        for label in self.findChildren(QLabel, "HttpSectionLabel"):
            label.setStyleSheet(http_section_label_style())
        for control in (
            self.method_combo,
            self.url_input,
            self.request_body_editor,
            self.response_preview_editor,
        ):
            control.setStyleSheet(global_style_manager.get_style("input", "default"))
        self.send_button.setStyleSheet(global_style_manager.get_style("button", "default"))

    def request_snapshot(self) -> dict[str, str]:
        if self._empty_body:
            return {
                "method": "",
                "url": "",
                "request_body": "",
                "response_preview": "",
            }
        return {
            "method": self.method_combo.currentText(),
            "url": self.url_input.text(),
            "request_body": self.request_body_editor.toPlainText(),
            "response_preview": self.response_preview_editor.toPlainText(),
        }

    # 兼容仍通过 MainWindow 属性访问 FS 控件的旧代码
    @property
    def http_method_combo(self) -> QComboBox | None:
        return self.method_combo

    @property
    def http_url_input(self) -> QLineEdit | None:
        return self.url_input

    @property
    def http_send_button(self) -> QPushButton | None:
        return self.send_button

    @property
    def http_request_body_editor(self) -> QTextEdit | None:
        return self.request_body_editor

    @property
    def http_response_preview_editor(self) -> QTextEdit | None:
        return self.response_preview_editor
