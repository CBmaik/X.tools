from PyQt6.QtWidgets import QWidget, QVBoxLayout, QScrollArea
from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtGui import QPainter, QColor, QPen
import time


class DraggableListBase(QWidget):
    """
    可拖拽排序列表的基类，提供通用的拖拽排序功能
    """
    
    # 排序完成信号
    order_changed = pyqtSignal()
    
    def __init__(self, parent=None, tooltip=None):
        super().__init__(parent)
        self.parent = parent
        self.tooltip = tooltip
        
        # 拖拽相关属性
        self.dragged_item = None
        self.drag_index = -1
        self.placeholder_widget = None
        self._drop_indicator_index = -1
        self._drop_indicator_type = None
        
        # 拖拽节流
        self._last_drag_time = 0
        self._drag_threshold = 30  # 30ms节流阈值
        
        # 防抖定时器
        self._debounce_delay = 500  # 500ms防抖延迟
        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.timeout.connect(self._on_debounce_timer_timeout)
        
        # UI防抖定时器
        self._ui_debounce_timer = QTimer(self)
        self._ui_debounce_timer.setSingleShot(True)
        self._ui_debounce_timer.timeout.connect(self._on_ui_debounce_timer_timeout)
        
        # 初始化UI
        self.init_ui()
    
    def init_ui(self):
        """初始化UI"""
        # 主布局
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # 滚动区域
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollArea QWidget {
                background: transparent;
            }
            QScrollBar:vertical {
                background: rgba(34, 36, 39, 0.8);
                width: 8px;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical {
                background: rgba(128, 128, 128, 0.5);
                border-radius: 4px;
            }
            QScrollBar::handle:vertical:hover {
                background: rgba(128, 128, 128, 0.8);
            }
            QScrollBar::sub-line:vertical, QScrollBar::add-line:vertical {
                background: none;
            }
        """)
        self.scroll_area.setWidgetResizable(True)
        
        # 滚动内容
        self.scroll_content = QWidget()
        self.scroll_content.setStyleSheet("background: transparent;")
        
        # 滚动布局
        self.scroll_layout = QVBoxLayout(self.scroll_content)
        self.scroll_layout.setSpacing(10)
        self.scroll_layout.setContentsMargins(0, 0, 0, 0)
        
        self.scroll_area.setWidget(self.scroll_content)
        main_layout.addWidget(self.scroll_area)
    
    def on_drag_started(self, item, pos):
        """拖拽开始事件处理"""
        try:
            self.dragged_item = item
            self.drag_index = self._get_item_index(item)
            
            # 创建占位符widget
            self.placeholder_widget = QWidget()
            self.placeholder_widget.setFixedHeight(self._get_item_height(item))
            self.placeholder_widget.setStyleSheet("""
                background: rgba(52, 152, 219, 0.3);
                border: 2px dashed rgba(52, 152, 219, 0.8);
                border-radius: 6px;
                margin: 0 6px;
            """)
            
            # 在拖拽卡片的位置插入占位符
            self.scroll_layout.insertWidget(self.drag_index, self.placeholder_widget)
            # 隐藏拖拽的卡片
            item.hide()
        except Exception as e:
            # 记录错误并重置拖拽状态
            from utils.logger import global_logger
            global_logger.error(f"拖拽开始失败: {e}")
            self.reset_drag_state()
    
    def on_drag_moved(self, item, pos):
        """拖拽移动事件处理"""
        if not self.dragged_item or not self.placeholder_widget:
            return
        
        # 节流处理，避免过于频繁的处理
        current_time = time.time() * 1000  # 转换为毫秒
        if current_time - self._last_drag_time < self._drag_threshold:
            return
        self._last_drag_time = current_time
        
        # 获取鼠标在scroll_content中的位置
        global_pos = item.mapTo(self.scroll_content, pos)
        
        # 计算当前应该插入的位置
        current_index = self._calculate_drop_position(global_pos)
        
        # 更新占位符位置
        if current_index != self.drag_index:
            # 移除占位符
            self.scroll_layout.removeWidget(self.placeholder_widget)
            # 重新插入占位符
            self.scroll_layout.insertWidget(current_index, self.placeholder_widget)
            # 更新拖拽索引
            self.drag_index = current_index
            
            # 更新拖拽指示器
            self._update_drop_indicator(current_index, global_pos)
    
    def on_drag_ended(self, item):
        """拖拽结束事件处理"""
        try:
            if not self.dragged_item or not self.placeholder_widget:
                return
            
            # 显示拖拽的卡片
            item.show()
            # 移除占位符
            self.remove_placeholder()
            
            # 重新排列卡片
            if self.drag_index != -1:
                # 从列表中移除拖拽的卡片
                original_index = self._get_item_index(item)
                if original_index != -1 and original_index != self.drag_index:
                    # 重新排列项目
                    self._rearrange_items(original_index, self.drag_index)
                    # 保存排序结果
                    self._debounce_save_order()
        except Exception as e:
            # 记录错误并显示用户友好的提示
            from utils.logger import global_logger
            global_logger.error(f"拖拽结束失败: {e}")
            # 显示错误提示
            if self.tooltip:
                self.tooltip.show_tooltip(
                    text=f"排序失败: {str(e)}",
                    position=self.rect().center(),
                    status="error",
                    duration=3000
                )
        finally:
            # 重置拖拽状态
            self.reset_drag_state()
    
    def _get_item_index(self, item):
        """获取项目在布局中的索引"""
        for i in range(self.scroll_layout.count()):
            widget = self.scroll_layout.itemAt(i).widget()
            if widget == item:
                return i
        return -1
    
    def _get_item_height(self, item):
        """获取项目的高度"""
        return item.sizeHint().height() if item.sizeHint().height() > 0 else 100
    
    def _calculate_drop_position(self, pos):
        """计算放置位置"""
        current_index = self.scroll_layout.count() - 1  # 默认在最后
        for i in range(self.scroll_layout.count()):
            widget = self.scroll_layout.itemAt(i).widget()
            if widget != self.placeholder_widget and widget.isVisible():
                widget_rect = widget.geometry()
                if pos.y() < widget_rect.top() + widget_rect.height() / 2:
                    current_index = i
                    break
        return current_index
    
    def _update_drop_indicator(self, index, pos):
        """更新拖拽指示器"""
        # 计算指示器类型（在项目前或项目后）
        if index < self.scroll_layout.count() - 1:
            widget = self.scroll_layout.itemAt(index).widget()
            if widget and widget != self.placeholder_widget:
                widget_rect = widget.geometry()
                if pos.y() < widget_rect.top() + widget_rect.height() / 2:
                    self._drop_indicator_type = 'before'
                else:
                    self._drop_indicator_type = 'after'
        else:
            self._drop_indicator_type = 'after'
        
        self._drop_indicator_index = index
        # 使用UI防抖触发重绘，减少频繁更新
        self._debounce_ui_update()
    
    def _rearrange_items(self, original_index, new_index):
        """重新排列项目"""
        # 子类实现具体的重排列逻辑
        pass
    
    def _save_order(self):
        """保存排序结果"""
        # 子类实现具体的保存逻辑
        pass
    
    def _debounce_save_order(self):
        """使用防抖功能保存排序顺序"""
        try:
            # 重启防抖定时器
            if self._debounce_timer:
                self._debounce_timer.stop()
                self._debounce_timer.start(self._debounce_delay)
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"防抖保存排序失败: {e}")
    
    def _on_debounce_timer_timeout(self):
        """防抖定时器超时处理"""
        try:
            # 保存排序结果
            self._save_order()
            # 发送排序完成信号
            self.order_changed.emit()
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"防抖定时器处理失败: {e}")
    
    def _debounce_ui_update(self):
        """使用防抖功能更新UI"""
        try:
            # 重启UI防抖定时器
            if self._ui_debounce_timer:
                self._ui_debounce_timer.stop()
                self._ui_debounce_timer.start(self._debounce_delay)
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"防抖UI更新失败: {e}")
    
    def _on_ui_debounce_timer_timeout(self):
        """UI更新防抖定时器超时处理"""
        try:
            # 触发重绘以显示指示器
            self.scroll_content.update()
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"UI防抖定时器处理失败: {e}")
    
    def remove_placeholder(self):
        """移除占位符"""
        if self.placeholder_widget:
            self.scroll_layout.removeWidget(self.placeholder_widget)
            self.placeholder_widget.deleteLater()
            self.placeholder_widget = None
    
    def reset_drag_state(self):
        """重置拖拽状态"""
        self.dragged_item = None
        self.drag_index = -1
        self.remove_placeholder()
        self._drop_indicator_index = -1
        self._drop_indicator_type = None
        # 触发重绘以清除指示器
        self.scroll_content.update()
    
    def _draw_drop_indicator(self, event):
        """绘制拖拽指示器"""
        # 如果没有指示器，直接返回
        if self._drop_indicator_index == -1 or self._drop_indicator_type is None:
            return
        
        # 计算指示器的位置
        item_height_with_spacing = self._get_item_height(self.dragged_item) + self.scroll_layout.spacing()
        item_start = self._drop_indicator_index * item_height_with_spacing
        if self._drop_indicator_type == 'before':
            indicator_y = item_start
        else:  # 'after'
            indicator_y = item_start + self._get_item_height(self.dragged_item)
        
        # 创建画家
        painter = QPainter(self.scroll_content)
        painter.setPen(QPen(QColor(52, 152, 219), 2))
        painter.drawLine(6, indicator_y, self.scroll_content.width() - 6, indicator_y)
        painter.end()
    
    def paintEvent(self, event):
        """绘制事件"""
        super().paintEvent(event)
        self._draw_drop_indicator(event)
