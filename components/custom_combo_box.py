from PyQt6.QtWidgets import QComboBox
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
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
    
    def set_http_method_colors(self):
        """
        为HTTP请求方式设置不同的颜色
        """
        # 定义HTTP请求方式对应的颜色
        method_colors = {
            "GET": QColor(0, 255, 0),      # 绿色
            "POST": QColor(255, 165, 0),    # 橙色
            "PUT": QColor(0, 0, 255),       # 蓝色
            "DELETE": QColor(255, 0, 0),    # 红色
            "PATCH": QColor(128, 0, 128)    # 紫色
        }
        
        # 设置下拉项的颜色
        for i in range(self.count()):
            method = self.itemText(i)
            if method in method_colors:
                self.setItemData(i, method_colors[method], Qt.ItemDataRole.ForegroundRole)
        
        # 连接当前索引变化信号，更新显示文本的颜色
        self.currentIndexChanged.connect(self._update_current_text_color)
        
        # 初始化当前文本颜色
        self._update_current_text_color(self.currentIndex())
    
    def _update_current_text_color(self, index):
        """
        更新当前显示文本的颜色
        
        Args:
            index: 当前选中的索引
        """
        if index >= 0:
            method = self.itemText(index)
            # 定义HTTP请求方式对应的颜色
            method_colors = {
                "GET": "#00ff00",      # 绿色
                "POST": "#ffa500",    # 橙色
                "PUT": "#0000ff",       # 蓝色
                "DELETE": "#ff0000",    # 红色
                "PATCH": "#800080"    # 紫色
            }
            
            if method in method_colors:
                # 更新下拉框的样式，设置当前文本颜色和背景颜色（20%透明度）
                current_color = method_colors[method]
                # 定义HTTP请求方式对应的背景颜色（20%透明度）
                method_bg_colors = {
                    "GET": "rgba(0, 255, 0, 0.2)",      # 绿色，20%透明度
                    "POST": "rgba(255, 165, 0, 0.2)",    # 橙色，20%透明度
                    "PUT": "rgba(0, 0, 255, 0.2)",       # 蓝色，20%透明度
                    "DELETE": "rgba(255, 0, 0, 0.2)",    # 红色，20%透明度
                    "PATCH": "rgba(128, 0, 128, 0.2)"    # 紫色，20%透明度
                }
                current_bg_color = method_bg_colors.get(method, "rgba(51, 51, 51, 0.2)")
                style = f"""
                    QComboBox {{
                        background-color: {current_bg_color};
                        color: {current_color};
                        border: 1px solid #555555;
                        border-right: none;
                        border-top-left-radius: 4px;
                        border-bottom-left-radius: 4px;
                        border-top-right-radius: 0;
                        border-bottom-right-radius: 0;
                        padding: 0 6px;
                        font-size: 14px;
                        font-weight: bold;
                        text-align: center;
                    }}
                    QComboBox:focus {{
                        border: 1px solid #0078d7;
                        border-right: none;
                    }}
                    QComboBox::drop-down {{
                        subcontrol-origin: padding;
                        subcontrol-position: top right;
                        width: 20px;
                        border-left: none;
                    }}
                    QComboBox::down-arrow {{
                        image: url(:/icons/down_arrow.png);
                        width: 8px;
                        height: 8px;
                    }}
                    QComboBox QAbstractItemView {{
                        background-color: #333333;
                        color: #ffffff;
                        border: 1px solid #555555;
                        selection-background-color: #0078d7;
                        font-size: 14px;
                    }}
                """
                self.setStyleSheet(style)
