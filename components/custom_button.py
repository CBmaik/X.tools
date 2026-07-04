from PyQt6.QtWidgets import QPushButton
from PyQt6.QtCore import Qt

from components.ui_core_abstract import UiCoreAbstract


class CustomButton(QPushButton, UiCoreAbstract):
    """自定义按钮基类，封装按钮的通用功能"""

    def __init__(self, parent=None, text="", style_category="button", style_name="default"):
        QPushButton.__init__(self, text, parent)
        UiCoreAbstract.__init__(self, parent)
        self.style_category = style_category
        self.style_name = style_name

        self.set_cursor(self)
        self.set_focus_policy(self)
        self.apply_style(self, style_category, style_name)
