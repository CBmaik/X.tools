from PyQt6.QtWidgets import QWidget, QHBoxLayout, QPushButton, QApplication
from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QIcon

from components.trimmed_line_edit import TrimmedLineEdit
from utils.style_manager import global_style_manager
from utils.path_manager import global_path_manager
from utils.theme_palette import is_app_dark


class _CopyLineEdit(TrimmedLineEdit):
    """双击触发复制。"""

    copy_requested = pyqtSignal()

    def mouseDoubleClickEvent(self, event):
        if self.text().strip():
            self.copy_requested.emit()
        super().mouseDoubleClickEvent(event)


class CopyableLineEdit(QWidget):
    """单行输入 + 右侧复制按钮；双击文本可复制。"""

    textChanged = pyqtSignal(str)
    copied = pyqtSignal(str)

    def __init__(
        self,
        parent=None,
        readonly: bool = False,
        placeholder: str = '',
        use_gateway_style: bool = False,
    ):
        super().__init__(parent)
        self.setObjectName('CopyableLineEdit')

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._edit = _CopyLineEdit(self)
        if placeholder:
            self._edit.setPlaceholderText(placeholder)
        self._edit.setReadOnly(readonly)
        self._edit.copy_requested.connect(self._copy_to_clipboard)

        self._copy_btn = QPushButton(self)
        self._copy_btn.setObjectName('GatewaySnCopyButton')
        self._copy_btn.setFixedWidth(28)
        self._copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_btn.setToolTip('复制')
        self._copy_btn.setIconSize(QSize(12, 12))
        self._copy_btn.clicked.connect(self._copy_to_clipboard)

        layout.addWidget(self._edit, 1)
        layout.addWidget(self._copy_btn, 0)

        self._apply_styles(use_gateway_style)
        self._edit.textChanged.connect(self.textChanged.emit)

    def _apply_styles(self, use_gateway_style: bool) -> None:
        self._use_gateway_style = use_gateway_style
        self._refresh_icon()
        if use_gateway_style:
            self.setStyleSheet(global_style_manager.get_style('gateway_dialog', 'form_copyable'))
            self._edit.setStyleSheet(
                global_style_manager.get_style('gateway_dialog', 'form_copyable_edit')
            )
            self._copy_btn.setStyleSheet(
                global_style_manager.get_style('gateway_dialog', 'form_copyable_btn')
            )
        else:
            self.setStyleSheet(global_style_manager.get_style('form', 'input'))
            self._edit.setStyleSheet('border: none; background: transparent;')
            self._copy_btn.setStyleSheet('border: none; border-left: 1px solid #ccc;')

    def apply_theme(self) -> None:
        """主题切换后刷新样式。"""
        self._apply_styles(getattr(self, '_use_gateway_style', False))

    def _refresh_icon(self) -> None:
        """根据当前主题切换复制图标（浅色模式用深色图标，深色模式用白色图标）。"""
        icon_name = 'copy_dark.svg' if is_app_dark() is False else 'copy.svg'
        self._copy_btn.setIcon(QIcon(global_path_manager.get_icon_path(icon_name)))

    def _copy_to_clipboard(self) -> None:
        text = self.text().strip()
        if not text:
            return
        QApplication.clipboard().setText(text)
        self.copied.emit(text)

    def text(self) -> str:
        return self._edit.text()

    def setText(self, value: str) -> None:
        self._edit.setText(str(value))

    def setReadOnly(self, readonly: bool) -> None:
        self._edit.setReadOnly(readonly)

    def setPlaceholderText(self, text: str) -> None:
        self._edit.setPlaceholderText(text)
