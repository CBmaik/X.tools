from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPainter, QColor, QPen, QBrush
from utils.style_manager import global_style_manager

class ToggleSwitch(QWidget):
    """现代化椭圆形开关按钮组件"""
    
    def __init__(self, parent=None, style_category="toggle_switch", style_name="default"):
        super().__init__(parent)
        self.parent = parent
        self.style_category = style_category
        self.style_name = style_name
        
        # 初始化开关状态
        self._is_on = False
        # 初始化编辑状态
        self._is_editable = True
        # 初始化亮度状态
        self._is_dimmed = False
        
        # 设置组件大小
        self.setFixedSize(30, 16)
        
        # 设置样式
        self.setStyleSheet(global_style_manager.get_style(style_category, style_name))
        
        # 设置鼠标指针样式
        self._update_cursor()
    
    @property
    def is_on(self):
        """获取开关状态"""
        return self._is_on
    
    @is_on.setter
    def is_on(self, value):
        """设置开关状态"""
        self._is_on = value
        self.update()
    
    @property
    def is_editable(self):
        """获取编辑状态"""
        return self._is_editable
    
    @is_editable.setter
    def is_editable(self, value):
        """设置编辑状态"""
        self._is_editable = value
        self._update_cursor()
    
    @property
    def is_dimmed(self):
        """获取亮度状态"""
        return self._is_dimmed
    
    @is_dimmed.setter
    def is_dimmed(self, value):
        """设置亮度状态"""
        self._is_dimmed = value
        self.update()
    
    def _update_cursor(self):
        """根据编辑状态更新鼠标指针样式"""
        if self._is_editable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
    
    def mousePressEvent(self, event):
        """处理鼠标点击事件，切换开关状态"""
        if event.button() == Qt.MouseButton.LeftButton and self._is_editable:
            self._is_on = not self._is_on
            self.update()
            # 发送状态变化信号
            self.state_changed.emit(self._is_on)
    
    def paintEvent(self, event):
        """绘制开关按钮"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # 绘制背景椭圆
        bg_rect = self.rect()
        bg_radius = bg_rect.height() / 2
        
        if self._is_on:
            # 打开状态：使用更现代的绿色背景
            bg_color = QColor(52, 199, 89)
        else:
            # 关闭状态：使用更现代的灰色背景
            bg_color = QColor(209, 213, 219)
        
        # 如果是暗淡状态，降低背景亮度
        if self._is_dimmed:
            bg_color = QColor(int(bg_color.red() * 0.6), 
                             int(bg_color.green() * 0.6), 
                             int(bg_color.blue() * 0.6))
        
        painter.setBrush(QBrush(bg_color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(bg_rect, bg_radius, bg_radius)
        
        # 绘制滑块
        slider_diameter = bg_rect.height() * 0.85
        slider_margin = (bg_rect.height() - slider_diameter) / 2
        
        if self._is_on:
            # 打开状态：滑块在右侧
            slider_x = bg_rect.width() - slider_diameter - slider_margin
        else:
            # 关闭状态：滑块在左侧
            slider_x = slider_margin
        
        slider_y = slider_margin
        
        # 滑块颜色
        slider_color = QColor(255, 255, 255)
        slider_border_color = QColor(229, 231, 235)
        
        # 如果是暗淡状态，降低滑块亮度
        if self._is_dimmed:
            slider_color = QColor(int(slider_color.red() * 0.6), 
                                int(slider_color.green() * 0.6), 
                                int(slider_color.blue() * 0.6))
            slider_border_color = QColor(int(slider_border_color.red() * 0.6), 
                                      int(slider_border_color.green() * 0.6), 
                                      int(slider_border_color.blue() * 0.6))
        
        # 绘制滑块阴影效果
        shadow_offset = 1
        shadow_color = QColor(0, 0, 0, 10)
        painter.setBrush(QBrush(shadow_color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(int(slider_x + shadow_offset), int(slider_y + shadow_offset), int(slider_diameter), int(slider_diameter))
        
        # 绘制滑块主体
        painter.setBrush(QBrush(slider_color))
        painter.setPen(QPen(slider_border_color, 1))
        painter.drawEllipse(int(slider_x), int(slider_y), int(slider_diameter), int(slider_diameter))
        
        # 添加滑块高光效果
        painter.window()
        highlight_radius = slider_diameter * 0.3
        highlight_x = slider_x + slider_diameter * 0.2
        highlight_y = slider_y + slider_diameter * 0.2
        highlight_color = QColor(255, 255, 255, 100)
        painter.setBrush(QBrush(highlight_color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(int(highlight_x), int(highlight_y), int(highlight_radius), int(highlight_radius))
    
    # 定义状态变化信号
    from PyQt6.QtCore import pyqtSignal
    state_changed = pyqtSignal(bool)
