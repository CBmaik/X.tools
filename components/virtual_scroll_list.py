from PyQt6.QtWidgets import QWidget, QVBoxLayout, QScrollArea, QFrame
from PyQt6.QtCore import QEvent, Qt, QTimer
from components.custom_scrollbar import CustomScrollBar
from components.list_widget_pool import ListWidgetPool

class VirtualScrollList(QWidget):
    """虚拟滚动列表组件，用于高效渲染大量数据项"""
    
    def __init__(self, parent=None, item_height=50, buffer_size=5, item_spacing=8):
        """
        初始化虚拟滚动列表
        
        Args:
            parent: 父窗口
            item_height: 每个项目的高度
            buffer_size: 可见区域外的缓冲区大小
            item_spacing: 项目之间的间距
        """
        super().__init__(parent)
        self.parent = parent
        self.item_height = item_height
        self.item_spacing = item_spacing
        self.buffer_size = buffer_size
        self.items = []
        self.visible_items = []
        self.item_widgets = {}
        self._widget_pool = None
        
        self.setStyleSheet("background: transparent;")
        self.setAutoFillBackground(False)

        # 初始化UI
        self.init_ui()

        # 初始化resize防抖定时器（优化版：合并多次resize事件）
        self._resize_debounce_timer = QTimer(self)
        self._resize_debounce_timer.setSingleShot(True)
        self._resize_debounce_timer.timeout.connect(self._batch_update_widget_widths)
        self._pending_width = None

        # 连接信号
        self.scroll_area.verticalScrollBar().valueChanged.connect(self._update_visible_items)
        self.scroll_area.resizeEvent = self._on_resize
    
    def init_ui(self):
        """初始化UI组件"""
        # 创建主布局
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # 创建滚动区域
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setLineWidth(0)
        self.scroll_area.setAutoFillBackground(True)
        self._apply_scroll_area_styles()
        # 与 setFixedHeight + 绝对定位子控件配合；True 时会把内容区拉高至视口，缩小窗口后无法滚动
        self.scroll_area.setWidgetResizable(False)
        self.scroll_area.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        
        # 创建自定义滚动条
        self.vertical_scrollbar = CustomScrollBar(Qt.Orientation.Vertical, self)
        self.scroll_area.setVerticalScrollBar(self.vertical_scrollbar)
        
        # 创建滚动区域内的容器
        self.scroll_content = QWidget()
        self.scroll_content.setObjectName("DeviceListScrollContent")
        self.scroll_content.setStyleSheet("background: transparent;")
        
        # 创建滚动内容布局
        self.scroll_layout = QVBoxLayout(self.scroll_content)
        self.scroll_layout.setSpacing(0)
        self.scroll_layout.setContentsMargins(0, 0, 0, 0)
        
        # 设置滚动区域的Widget
        self.scroll_area.setWidget(self.scroll_content)
        self.scroll_area.viewport().installEventFilter(self)

        # 初始设置scroll_content的宽度
        self.scroll_content.setFixedWidth(self.scroll_area.viewport().width())
        
        # 添加到主布局
        main_layout.addWidget(self.scroll_area)

    def _apply_scroll_area_styles(self) -> None:
        from utils.theme_palette import device_list_panel_stylesheet

        self.scroll_area.setStyleSheet(device_list_panel_stylesheet())

    def apply_theme(self) -> None:
        """主题切换后刷新滚动区域与滚动条。"""
        self.setStyleSheet("background: transparent;")
        self._apply_scroll_area_styles()
        if getattr(self, "scroll_content", None) is not None:
            if not self.scroll_content.objectName():
                self.scroll_content.setObjectName("DeviceListScrollContent")
            # 深色模式由 QSS 选择器着色；浅色保持透明
            self.scroll_content.setStyleSheet("background: transparent;")
        scrollbar = getattr(self, "vertical_scrollbar", None)
        if scrollbar is not None and hasattr(scrollbar, "apply_theme"):
            scrollbar.apply_theme()

    def eventFilter(self, obj, event):
        if obj is self.scroll_area.viewport():
            et = event.type()
            if et == QEvent.Type.Enter:
                self.vertical_scrollbar.set_container_has_cursor(True)
            elif et == QEvent.Type.Leave:
                self.vertical_scrollbar.set_container_has_cursor(False)
        return False
    
    def _widget_pool_max_size(self):
        """子类可覆盖：对象池容量上限。"""
        visible_est = 12
        try:
            vh = max(1, self.scroll_area.viewport().height())
            row = max(1, int(getattr(self, "item_height", 50) or 50))
            visible_est = max(1, vh // row)
        except Exception:
            pass
        buf = int(getattr(self, "buffer_size", 5) or 5)
        return min(32, max(20, visible_est + 2 * buf + 4))

    def _enable_widget_pool(self, max_size=None, *, can_pool=None):
        """启用 Widget 对象池（Phase A 滚动优化）。"""
        if max_size is None:
            max_size = self._widget_pool_max_size()
        self._widget_pool = ListWidgetPool(max_size, can_pool=can_pool)

    def clear_widget_pool(self):
        if self._widget_pool is not None:
            self._widget_pool.clear()

    def rebind_item_widget(self, widget, index, item):
        """子类实现：将池中 widget 绑定到新索引数据。成功返回 True。"""
        return False

    def _acquire_item_widget(self, index, item):
        """从对象池获取或新建 item widget。"""
        if self._widget_pool is None:
            return self.create_item_widget(index, item)

        widget, reused = self._widget_pool.acquire(
            lambda: self.create_item_widget(index, item)
        )
        if reused and not self.rebind_item_widget(widget, index, item):
            self._widget_pool.release(widget)
            widget = self.create_item_widget(index, item)
        return widget
    
    def set_items(self, items):
        """
        设置列表数据
        
        Args:
            items: 列表数据
        """
        # 清空旧的项目widget
        self._clear_visible_items()
        # 设置新的项目列表
        self.items = items
        self._update_scroll_content_height()
        self._update_visible_items()
    
    def add_item(self, item):
        """
        添加单个项目
        
        Args:
            item: 项目数据
        """
        self.items.append(item)
        self._update_scroll_content_height()
        self._update_visible_items()
    
    def remove_item(self, index):
        """
        移除指定索引的项目
        
        Args:
            index: 项目索引
        """
        if 0 <= index < len(self.items):
            self.items.pop(index)
            self._update_scroll_content_height()
            self._update_visible_items()
    
    def clear_items(self):
        """
        清空所有项目
        """
        self.items.clear()
        self._clear_visible_items()
        self.clear_widget_pool()
        self._update_scroll_content_height()
    
    def _update_scroll_content_height(self):
        """
        更新滚动内容的高度
        """
        if len(self.items) == 0:
            total_height = 0
        else:
            # 计算总高度：项目高度总和 + 项目之间的间距总和
            total_height = len(self.items) * self.item_height + (len(self.items) - 1) * self.item_spacing
        self.scroll_content.setFixedHeight(total_height)
        self._sync_scrollbar_range()

    def _sync_scrollbar_range(self):
        """视口尺寸变化但内容高度未变时，Qt 可能不刷新滚动条范围。"""
        viewport_height = self.scroll_area.viewport().height()
        content_height = self.scroll_content.height()
        maximum = max(0, content_height - viewport_height)
        vbar = self.scroll_area.verticalScrollBar()
        vbar.setRange(0, maximum)
        vbar.setPageStep(max(1, viewport_height))
        vbar.setValue(min(vbar.value(), maximum))
    
    def _update_visible_items(self):
        """
        更新可见项目
        """
        if not self.items:
            self._clear_visible_items()
            return
        
        # 获取滚动条的当前值
        scroll_value = self.scroll_area.verticalScrollBar().value()
        
        # 获取滚动区域的高度
        viewport_height = self.scroll_area.viewport().height()
        
        # 计算可见区域的起始和结束位置
        visible_start = scroll_value
        visible_end = scroll_value + viewport_height
        
        # 计算可见项目的起始和结束索引，考虑缓冲区
        item_height_with_spacing = self.item_height + self.item_spacing
        start_index = max(0, int(visible_start / item_height_with_spacing) - self.buffer_size)
        end_index = min(len(self.items), int(visible_end / item_height_with_spacing) + self.buffer_size + 1)
        
        # 计算新的可见项目列表
        new_visible_items = list(range(start_index, end_index))
        
        # 优化：批量处理widget的创建和销毁
        # 移除不在可见范围内的项目
        items_to_remove = [index for index in self.visible_items if index not in new_visible_items]
        if items_to_remove:
            for index in items_to_remove:
                self._remove_item_widget(index)
        
        # 添加新的可见项目
        items_to_add = [index for index in new_visible_items if index not in self.visible_items]
        if items_to_add:
            # 批量创建widget，减少GUI线程阻塞
            for index in items_to_add:
                self._add_item_widget(index)
        
        # 更新可见项目列表
        self.visible_items = new_visible_items
    
    def _add_item_widget(self, index):
        """
        添加项目 widget
        
        Args:
            index: 项目索引
        """
        if 0 <= index < len(self.items):
            item_widget = self._acquire_item_widget(index, self.items[index])
            if item_widget:
                # 计算项目的实际起始位置，考虑项目之间的间距
                item_start = index * (self.item_height + self.item_spacing)
                # 设置 widget 位置和宽度
                item_widget.setGeometry(0, item_start, self.scroll_content.width(), self.item_height)
                item_widget.setFixedWidth(self.scroll_content.width())
                item_widget.setParent(self.scroll_content)
                item_widget.show()
                # 保存 widget 引用
                self.item_widgets[index] = item_widget
    
    def _remove_item_widget(self, index):
        """
        移除项目 widget
        
        Args:
            index: 项目索引
        """
        if index in self.item_widgets:
            widget = self.item_widgets[index]
            if self._widget_pool is not None:
                self._widget_pool.release(widget)
            else:
                widget.hide()
                widget.deleteLater()
            del self.item_widgets[index]
    
    def _clear_visible_items(self):
        """
        清空可见项目
        """
        indices = set(self.visible_items) | set(self.item_widgets.keys())
        for index in list(indices):
            self._remove_item_widget(index)
        self.visible_items.clear()
    
    def _on_resize(self, event):
        """
        窗口大小变化事件（优化版：100ms防抖批量更新）
        """
        # 调用原始 resizeEvent
        super(QScrollArea, self.scroll_area).resizeEvent(event)
        # 更新scroll_content的宽度为滚动区域的宽度
        new_width = self.scroll_area.viewport().width()
        self.scroll_content.setFixedWidth(new_width)
        self._update_scroll_content_height()
        # 更新可见项目
        self._update_visible_items()

        # ✅ 防抖：100ms内只执行最后一次（合并多次resize事件）
        self._pending_width = new_width
        self._resize_debounce_timer.start(100)

    def _batch_update_widget_widths(self):
        """批量更新widget宽度（防抖定时器回调）"""
        if self._pending_width is None:
            return

        width = self._pending_width
        self._pending_width = None

        # 单次批量设置（减少layout计算次数）
        for index in list(self.visible_items):  # 使用list()副本防止迭代中修改
            if index in self.item_widgets:
                widget = self.item_widgets[index]
                widget.setFixedWidth(width)
    
    def create_item_widget(self, index, item):
        """
        创建项目 widget（需要子类实现）
        
        Args:
            index: 项目索引
            item: 项目数据
        
        Returns:
            QWidget: 项目 widget
        """
        raise NotImplementedError("Subclass must implement create_item_widget method")
    
    def scroll_to_index(self, index):
        """
        滚动到指定索引
        
        Args:
            index: 项目索引
        """
        if 0 <= index < len(self.items):
            # 计算滚动位置，考虑项目之间的间距
            scroll_value = index * (self.item_height + self.item_spacing)
            # 设置滚动条的值
            self.scroll_area.verticalScrollBar().setValue(scroll_value)
            # 手动调用_update_visible_items方法
            self._update_visible_items()
