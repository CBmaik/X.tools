from PyQt6.QtWidgets import QComboBox
from PyQt6.QtCore import Qt
from utils.style_manager import global_style_manager

class CustomComboBox(QComboBox):
    """
    自定义下拉框组件，提供统一的样式和功能
    """
    
    def __init__(self, parent=None, editable=False):
        """
        初始化自定义下拉框
        
        Args:
            parent: 父窗口
            editable: 是否可编辑
        """
        super().__init__(parent)
        
        # 设置基本属性
        self.setEditable(editable)  # 支持输入功能
        
        # 应用样式
        self.setStyleSheet(global_style_manager.get_style('form', 'combo_box'))
    
    def wheelEvent(self, event):
        """
        重写滚轮事件，禁用滚轮切换选项
        
        Args:
            event: 滚轮事件
        """
        # 不调用父类的wheelEvent，阻止滚轮切换选项
        event.ignore()
    
    def add_items(self, items, initial_value=None):
        """
        添加下拉选项
        
        Args:
            items: 选项列表或字典（键为实际值，值为显示文本）
            initial_value: 初始选中值
        """
        if isinstance(items, dict):
            # 如果是字典，添加键值对映射
            for value, display_text in items.items():
                self.addItem(display_text, value)
        else:
            # 如果是列表，直接添加
            self.addItems(items)
        
        if initial_value:
            # 设置初始值
            self.setCurrentText(str(initial_value))
