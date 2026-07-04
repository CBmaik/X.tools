from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLayout
from PyQt6.QtCore import Qt
from components.dialogs.base_dialog import ModalDialog
from utils.style_manager import global_style_manager

class ConfirmDialog(ModalDialog):
    _MESSAGE_WRAP_WIDTH = 400

    @staticmethod
    def _configure_message_label(label: QLabel, message: str, wrap_width: int) -> None:
        rich_text = message.lstrip().startswith("<")
        label.setWordWrap(True)
        label.setMinimumWidth(wrap_width)
        if rich_text:
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setOpenExternalLinks(False)
            label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        elif "\n" in message:
            label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        else:
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h = label.heightForWidth(wrap_width)
        label.setMinimumHeight(min(max(h + 16, 48), 800))

    def __init__(self, parent=None, title="确认操作", message="您确定要执行此操作吗？"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(self._MESSAGE_WRAP_WIDTH + 40)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        
        self.result = False
        
        self.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'dialog'))
        from utils.theme_manager import global_theme_manager

        global_theme_manager.theme_changed.connect(self._apply_confirm_theme)

        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(20)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        
        self._title_label = QLabel(title, self)
        self._title_label.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'title'))
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(self._title_label)

        self._message_label = QLabel(message, self)
        self._message_label.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'message'))
        self._configure_message_label(self._message_label, message, self._MESSAGE_WRAP_WIDTH)
        main_layout.addWidget(self._message_label)

        button_layout = QHBoxLayout()
        button_layout.setSpacing(15)
        button_layout.setContentsMargins(0, 0, 0, 0)

        self._cancel_btn = QPushButton("取消", self)
        self._cancel_btn.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'cancel_button'))
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.clicked.connect(self.on_cancel)
        button_layout.addWidget(self._cancel_btn)

        confirm_btn = QPushButton("确认", self)
        self._confirm_btn = confirm_btn
        confirm_btn.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'confirm_button'))
        confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm_btn.clicked.connect(self.on_confirm)
        confirm_btn.setDefault(True)
        button_layout.addWidget(confirm_btn)
        
        main_layout.addLayout(button_layout)
        self.adjustSize()

    def _apply_confirm_theme(self, _theme: str = "") -> None:
        self.setStyleSheet(global_style_manager.get_style("confirm_dialog", "dialog"))
        if hasattr(self, "_title_label"):
            self._title_label.setStyleSheet(global_style_manager.get_style("confirm_dialog", "title"))
        if hasattr(self, "_message_label"):
            self._message_label.setStyleSheet(global_style_manager.get_style("confirm_dialog", "message"))
        if hasattr(self, "_cancel_btn"):
            self._cancel_btn.setStyleSheet(global_style_manager.get_style("confirm_dialog", "cancel_button"))
        if hasattr(self, "_confirm_btn"):
            self._confirm_btn.setStyleSheet(global_style_manager.get_style("confirm_dialog", "confirm_button"))

    def on_cancel(self):
        self.result = False
        self.accept()
    
    def on_confirm(self):
        self.result = True
        self.accept()

    @staticmethod
    def show_confirm(parent=None, title="确认删除", message="您确定要删除吗？"):
        dialog = ConfirmDialog(parent, title, message)
        dialog.exec()
        return dialog.result
