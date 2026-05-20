from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QWidget, QLayout
from PyQt6.QtCore import Qt
from components.dialogs.base_dialog import ModalDialog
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
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        
        self.result = False
        
        self.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'dialog'))
        
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(20)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        
        title_label = QLabel(title, self)
        title_label.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'title'))
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(title_label)
        
        message_label = QLabel(message, self)
        message_label.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'message'))
        message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._configure_message_label(message_label, message, self._MESSAGE_WRAP_WIDTH)
        main_layout.addWidget(message_label)
        
        button_layout = QHBoxLayout()
        button_layout.setSpacing(15)
        button_layout.setContentsMargins(0, 0, 0, 0)
        
        cancel_btn = QPushButton("取消", self)
        cancel_btn.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'cancel_button'))
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.on_cancel)
        button_layout.addWidget(cancel_btn)
        
        confirm_btn = QPushButton("确认", self)
        confirm_btn.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'confirm_button'))
        confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm_btn.clicked.connect(self.on_confirm)
        confirm_btn.setDefault(True)
        button_layout.addWidget(confirm_btn)
        
        main_layout.addLayout(button_layout)
        self.adjustSize()

    def on_cancel(self):
        self.result = False
        self.accept()
    
    def on_confirm(self):
        self.result = True
        self.accept()
    
    @staticmethod
    def _remove_cancel_button(dialog):
        for i in reversed(range(dialog.layout().count())):
            widget = dialog.layout().itemAt(i).widget()
            if widget and isinstance(widget, QWidget) and widget.layout():
                button_layout = widget.layout()
                if button_layout.count() > 0:
                    cancel_btn = button_layout.itemAt(0).widget()
                    if cancel_btn:
                        button_layout.removeWidget(cancel_btn)
                        cancel_btn.deleteLater()
                break
    
    @staticmethod
    def show_confirm(parent=None, title="确认删除", message="您确定要删除吗？"):
        dialog = ConfirmDialog(parent, title, message)
        dialog.exec()
        return dialog.result
    
    @staticmethod
    def show_warning(parent=None, title="警告", message="操作警告"):
        dialog = ConfirmDialog(parent, title, message)
        ConfirmDialog._remove_cancel_button(dialog)
        dialog.exec()

    @staticmethod
    def show_confirm_with_options(parent=None, title="请选择", message="请选择操作", buttons=["确认", "取消"], default_button=0):
        dialog = ModalDialog(parent)
        dialog.setWindowTitle(title)
        dialog.setModal(True)
        dialog.setMinimumWidth(380)
        dialog.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        dialog.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'dialog'))

        result = [-1]

        main_layout = QVBoxLayout(dialog)
        main_layout.setSpacing(20)
        main_layout.setContentsMargins(25, 25, 25, 25)
        main_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        title_label = QLabel(title, dialog)
        title_label.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'title'))
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(title_label)

        message_label = QLabel(message, dialog)
        message_label.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'message'))
        message_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        ConfirmDialog._configure_message_label(message_label, message, 310)
        main_layout.addWidget(message_label)

        button_layout = QHBoxLayout()
        button_layout.setSpacing(12)
        button_layout.setContentsMargins(0, 10, 0, 0)

        for i, button_text in enumerate(buttons):
            btn = QPushButton(button_text, dialog)

            if i == 0:
                btn.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'confirm_button'))
            else:
                btn.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'cancel_button'))

            btn.setCursor(Qt.CursorShape.PointingHandCursor)

            if i == default_button:
                btn.setDefault(True)
                btn.setFocus()

            idx = i
            btn.clicked.connect(lambda checked, x=idx: result.__setitem__(0, x) or dialog.accept())

            button_layout.addWidget(btn)

        main_layout.addLayout(button_layout)
        dialog.adjustSize()

        dialog.exec()

        return result[0]

    
    @staticmethod
    def show_info(parent=None, title="信息", message="操作信息", auto_close=True):
        dialog = ConfirmDialog(parent, title, message)
        ConfirmDialog._remove_cancel_button(dialog)
        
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
        dialog.exec()
