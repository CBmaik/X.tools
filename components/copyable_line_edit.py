from PyQt6.QtWidgets import QWidget, QHBoxLayout, QPushButton, QApplication
from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QIcon, QKeyEvent

from components.trimmed_line_edit import TrimmedLineEdit
from utils.style_manager import global_style_manager
from utils.path_manager import global_path_manager
from utils.theme_palette import is_app_dark


class _CopyLineEdit(TrimmedLineEdit):
    """双击触发复制。"""

    copy_requested = pyqtSignal()
    escape_pressed = pyqtSignal()

    def mouseDoubleClickEvent(self, event):
        if self.text().strip():
            self.copy_requested.emit()
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.escape_pressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class CopyableLineEdit(QWidget):
    """单行输入 + 可选编辑/复制按钮；双击文本可复制。"""

    textChanged = pyqtSignal(str)
    copied = pyqtSignal(str)
    editCommitted = pyqtSignal(str)

    def __init__(
        self,
        parent=None,
        readonly: bool = False,
        placeholder: str = '',
        use_gateway_style: bool = False,
        show_edit_button: bool = False,
    ):
        super().__init__(parent)
        self.setObjectName('CopyableLineEdit')
        self._show_edit_button = show_edit_button
        self._editing = False
        self._original_text = ''
        self._use_gateway_style = use_gateway_style

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._edit = _CopyLineEdit(self)
        if placeholder:
            self._edit.setPlaceholderText(placeholder)
        self._edit.setReadOnly(readonly)
        self._edit.copy_requested.connect(self._copy_to_clipboard)
        self._edit.escape_pressed.connect(self._cancel_edit)
        self._edit.returnPressed.connect(self._commit_edit)
        self._edit.editingFinished.connect(self._commit_edit)

        self._edit_btn = None
        if show_edit_button:
            self._edit_btn = QPushButton(self)
            self._edit_btn.setObjectName('GatewaySnEditButton')
            self._edit_btn.setFixedWidth(28)
            self._edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._edit_btn.setToolTip('编辑')
            self._edit_btn.setIconSize(QSize(12, 12))
            self._edit_btn.clicked.connect(self._on_edit_button_clicked)

        self._copy_btn = QPushButton(self)
        self._copy_btn.setObjectName('GatewaySnCopyButton')
        self._copy_btn.setFixedWidth(28)
        self._copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_btn.setToolTip('复制')
        self._copy_btn.setIconSize(QSize(12, 12))
        self._copy_btn.clicked.connect(self._copy_to_clipboard)

        layout.addWidget(self._edit, 1)
        if self._edit_btn is not None:
            layout.addWidget(self._edit_btn, 0)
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
            if self._edit_btn is not None:
                self._edit_btn.setStyleSheet(
                    global_style_manager.get_style('gateway_dialog', 'form_copyable_edit_btn')
                )
            self._copy_btn.setStyleSheet(
                global_style_manager.get_style('gateway_dialog', 'form_copyable_btn')
            )
        else:
            self.setStyleSheet(global_style_manager.get_style('form', 'input'))
            self._edit.setStyleSheet('border: none; background: transparent;')
            if self._edit_btn is not None:
                self._edit_btn.setStyleSheet('border: none; border-left: 1px solid #ccc;')
            self._copy_btn.setStyleSheet('border: none; border-left: 1px solid #ccc;')

    def apply_theme(self) -> None:
        """主题切换后刷新样式。"""
        self._apply_styles(getattr(self, '_use_gateway_style', False))

    def _refresh_icon(self) -> None:
        """根据当前主题切换复制/编辑图标。"""
        dark = is_app_dark() is not False
        copy_icon = 'copy.svg' if dark else 'copy_dark.svg'
        self._copy_btn.setIcon(QIcon(global_path_manager.get_icon_path(copy_icon)))
        if self._edit_btn is not None:
            edit_icon = 'Edit.svg' if dark else 'edit_dark.svg'
            self._edit_btn.setIcon(QIcon(global_path_manager.get_icon_path(edit_icon)))

    def _on_edit_button_clicked(self) -> None:
        if self._editing:
            self._commit_edit()
        else:
            self.enter_edit_mode()

    def enter_edit_mode(self) -> None:
        """进入行内编辑态。"""
        if self._editing:
            return
        self._editing = True
        self._original_text = self.text()
        self._edit.setReadOnly(False)
        self._edit.setFocus()
        self._edit.selectAll()

    def _commit_edit(self) -> None:
        if not self._editing:
            return
        self._editing = False
        self._edit.setReadOnly(True)
        self.editCommitted.emit(self.text().strip())

    def _cancel_edit(self) -> None:
        if not self._editing:
            return
        self._editing = False
        self._edit.setText(self._original_text)
        self._edit.setReadOnly(True)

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
        if not self._editing:
            self._edit.setReadOnly(readonly)

    def setPlaceholderText(self, text: str) -> None:
        self._edit.setPlaceholderText(text)
