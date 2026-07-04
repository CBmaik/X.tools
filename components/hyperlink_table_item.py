from PyQt6.QtWidgets import QTableWidgetItem
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

class HyperlinkTableItem(QTableWidgetItem):
    """支持超链接样式的表格项"""
    
    def __init__(self, text):
        super().__init__(text)
        # 设置超链接颜色
        self.setForeground(QColor(13, 148, 136))  # #0D9488 蓝色
        # 设置鼠标悬停样式
        self.setFlags(self.flags() & ~Qt.ItemFlag.ItemIsEditable)
        # 标记为超链接项
        self.setData(Qt.ItemDataRole.UserRole, "hyperlink")
