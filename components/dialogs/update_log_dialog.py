"""更新日志弹窗。"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QTextEdit, QVBoxLayout, QWidget

from components.dialogs.base_dialog import ModalDialog
from components.dialogs.dialog_chrome import DialogHeaderBar, install_dialog_chrome
from utils.style_manager import global_style_manager
from utils.theme_styles import apply_themed_style


class UpdateLogDialog(ModalDialog):
    """模态弹窗展示 update_log.txt（Markdown）。"""

    def __init__(self, parent=None, *, markdown: str | None = None, error_text: str | None = None):
        super().__init__(parent)
        self.setWindowTitle("更新日志")
        self.setModal(True)
        self.setMinimumSize(520, 420)
        self.resize(640, 520)

        sm = global_style_manager
        shell = sm.get_style("app_dialog", "shell")
        if shell:
            self.setStyleSheet(shell)

        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        install_dialog_chrome(self, main_layout, "更新日志", apply_shell=False)
        self._chrome_header = DialogHeaderBar("更新日志", self, show_close=True)
        main_layout.addWidget(self._chrome_header)

        body = QWidget(self)
        body.setObjectName("UpdateLogDialogBody")
        apply_themed_style(body, "update_log_page")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 12, 16, 16)
        body_layout.setSpacing(0)

        if error_text:
            err = QLabel(error_text, body)
            err.setObjectName("UpdateLogError")
            err.setAlignment(Qt.AlignmentFlag.AlignCenter)
            from utils.theme_palette import is_app_dark

            color = "#ff6b6b" if is_app_dark() else "#dc2626"
            err.setStyleSheet(
                f"color: {color}; font-size: 14px; font-weight: bold; background: transparent;"
            )
            body_layout.addWidget(err, 1)
        else:
            content_edit = QTextEdit(body)
            content_edit.setObjectName("UpdateLogBody")
            apply_themed_style(content_edit, "markdown_reader")
            content_edit.setMarkdown(markdown or "")
            content_edit.setReadOnly(True)
            from components.scrollbar_helper import install_custom_scrollbars

            install_custom_scrollbars(content_edit)
            body_layout.addWidget(content_edit, 1)

        main_layout.addWidget(body, 1)
