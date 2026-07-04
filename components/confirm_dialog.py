from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QWidget, QLayout
from PyQt6.QtCore import Qt
from components.dialogs.base_dialog import ModalDialog
from components.dialogs.dialog_chrome import install_dialog_chrome
from utils.style_manager import global_style_manager

class ConfirmDialog(ModalDialog):
    _MESSAGE_WRAP_WIDTH = 320

    @staticmethod
    def _configure_message_label(label: QLabel, message: str, wrap_width: int) -> None:
        label.setWordWrap(True)
        label.setMinimumWidth(wrap_width)
        h = label.heightForWidth(wrap_width)
        label.setMinimumHeight(min(max(h + 16, 48), 800))

    def __init__(self, parent=None, title="确认操作", message="您确定要执行此操作吗？"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(self._MESSAGE_WRAP_WIDTH + 40)
        
        self.result = False
        self._extra_action = None
        
        sm = global_style_manager
        self.setStyleSheet(sm.get_style('confirm_dialog', 'dialog'))
        
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        self._chrome_header = install_dialog_chrome(
            self, main_layout, title, apply_shell=False,
        )

        content = QWidget(self)
        content_layout = QVBoxLayout(content)
        content_layout.setSpacing(20)
        content_layout.setContentsMargins(20, 16, 20, 20)
        
        self._message_label = QLabel(message, content)
        self._message_label.setStyleSheet(sm.get_style('confirm_dialog', 'message'))
        self._message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._configure_message_label(self._message_label, message, self._MESSAGE_WRAP_WIDTH)
        content_layout.addWidget(self._message_label)
        
        button_layout = QHBoxLayout()
        button_layout.setSpacing(15)
        button_layout.setContentsMargins(0, 0, 0, 0)
        
        self._cancel_btn = QPushButton("取消", content)
        self._cancel_btn.setStyleSheet(sm.get_style('confirm_dialog', 'cancel_button'))
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.clicked.connect(self.on_cancel)
        button_layout.addWidget(self._cancel_btn)
        
        self._confirm_btn = QPushButton("确认", content)
        self._confirm_btn.setStyleSheet(sm.get_style('confirm_dialog', 'confirm_button'))
        self._confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._confirm_btn.clicked.connect(self.on_confirm)
        self._confirm_btn.setDefault(True)
        button_layout.addWidget(self._confirm_btn)
        
        content_layout.addLayout(button_layout)
        main_layout.addWidget(content)
        self.adjustSize()

    def add_action_button(self, text: str, callback) -> QPushButton:
        """在确认按钮前插入额外操作按钮（如「打开日志文件夹」）。"""
        btn = QPushButton(text, self)
        btn.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'cancel_button'))
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(callback)
        content = self.layout().itemAt(1).widget()
        button_layout = content.layout().itemAt(1).layout()
        button_layout.insertWidget(button_layout.count() - 1, btn)
        self._extra_action = callback
        return btn

    def apply_theme(self) -> None:
        """主题切换后刷新确认弹窗样式。"""
        sm = global_style_manager
        dialog_style = sm.get_style('confirm_dialog', 'dialog')
        if dialog_style:
            self.setStyleSheet(dialog_style)
        if hasattr(self, '_chrome_header'):
            self._chrome_header.apply_theme()
        message_style = sm.get_style('confirm_dialog', 'message')
        cancel_style = sm.get_style('confirm_dialog', 'cancel_button')
        confirm_style = sm.get_style('confirm_dialog', 'confirm_button')
        if message_style and hasattr(self, '_message_label'):
            self._message_label.setStyleSheet(message_style)
        if cancel_style and hasattr(self, '_cancel_btn') and self._cancel_btn.isVisible():
            self._cancel_btn.setStyleSheet(cancel_style)
        if confirm_style and hasattr(self, '_confirm_btn'):
            self._confirm_btn.setStyleSheet(confirm_style)

    def on_cancel(self):
        self.result = False
        self.accept()
    
    def on_confirm(self):
        self.result = True
        self.accept()
    
    @staticmethod
    def _remove_cancel_button(dialog):
        if hasattr(dialog, '_cancel_btn'):
            dialog._cancel_btn.hide()
    
    @staticmethod
    def show_confirm(parent=None, title="确认删除", message="您确定要删除吗？"):
        dialog = ConfirmDialog(parent, title, message)
        dialog.exec()
        return dialog.result
    
    @staticmethod
    def show_warning(parent=None, title="警告", message="操作警告"):
        dialog = ConfirmDialog(parent, title, message)
        ConfirmDialog._remove_cancel_button(dialog)
        dialog._confirm_btn.setText("确定")
        dialog.exec()

    @staticmethod
    def show_info(parent=None, title="信息", message="操作信息", auto_close=True):
        dialog = ConfirmDialog(parent, title, message)
        ConfirmDialog._remove_cancel_button(dialog)
        dialog._confirm_btn.setText("确定")
        
        if auto_close:
            dialog.exec()
        else:
            dialog.setModal(False)
            dialog.show()
            return dialog
    
    @staticmethod
    def show_error(parent=None, title="错误", message="操作错误"):
        dialog = ConfirmDialog(parent, title, message)
        ConfirmDialog._remove_cancel_button(dialog)
        dialog._confirm_btn.setText("确定")
        dialog.exec()

    @staticmethod
    def show_error_with_action(
        parent=None,
        title="错误",
        message="操作错误",
        action_text="",
        on_action=None,
    ):
        dialog = ConfirmDialog(parent, title, message)
        ConfirmDialog._remove_cancel_button(dialog)
        dialog._confirm_btn.setText("确定")
        action_btn = None
        if action_text and on_action:
            action_btn = dialog.add_action_button(action_text, on_action)
        dialog.exec()
        return action_btn
