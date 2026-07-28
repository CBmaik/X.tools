from PyQt6.QtWidgets import QWidget, QHBoxLayout, QLabel, QSizePolicy
from PyQt6.QtCore import Qt
from components.common.close_x_button import CloseXButton
from utils.style_manager import global_style_manager
from utils.mqtt import MqttConnectionStatus
from utils.folder_manager import global_folder_manager
from utils.mqtt.mqtt_message_handler import global_tab_logs_manager

class TabUIManager(QWidget):
    """标签页UI管理器，负责标签页的UI创建、删除、样式管理和事件处理"""
    
    def __init__(self, parent=None, tooltip=None):
        super().__init__(parent)
        self.parent = parent
        self.tooltip = tooltip
        
        # 初始化MQTT业务逻辑管理器
        from utils.mqtt.mqtt_tab_logic import MqttTabLogic
        self.mqtt_tab_logic = MqttTabLogic()
        
        # 页签宽度配置
        self.max_tab_width = 250
        self.min_tab_width = 100
        self.separator_width = 12
        self.add_btn_width = 28
        self.layout_margins = 20

        self.max_tabs = 8

        self._cached_tab_widths = {}
        self._cached_window_width = 0
        self.max_cache_size = 20
        self._cache_access_order = []
    
    @staticmethod
    def tab_chrome_width(*, is_mqtt: bool = True) -> int:
        """页签内非标题区域占用宽度（margins + spacing + 状态点 + 关闭按钮）。"""
        margins = 16
        spacing = 4 if is_mqtt else 5
        status = 8 if is_mqtt else 0
        close_btn = 20
        return margins + spacing + status + close_btn

    def calculate_tab_widths(self, current_window_width, tabs, active_tab_index=0):
        """两阶段页签宽度：未占满时每页签 250px；占满后等分可用宽度。"""
        current_tab_count = len(tabs)

        cache_key = (current_window_width, current_tab_count, active_tab_index)
        if cache_key in self._cached_tab_widths:
            return self._cached_tab_widths[cache_key]

        if not tabs:
            return []

        from components.window_controls import WindowControls

        window_controls_width = WindowControls.chrome_width()
        available_width = max(
            0,
            current_window_width - window_controls_width - self.layout_margins,
        )

        n = current_tab_count
        sep_count = max(0, n - 1)
        total_at_max = (
            n * self.max_tab_width
            + sep_count * self.separator_width
            + self.add_btn_width
        )

        if total_at_max <= available_width:
            tab_widths = [self.max_tab_width] * n
        else:
            chrome = sep_count * self.separator_width + self.add_btn_width
            available_for_tabs = max(0, available_width - chrome)
            if n == 1:
                tab_width = max(
                    self.min_tab_width,
                    min(self.max_tab_width, available_for_tabs),
                )
            elif available_for_tabs <= 0:
                tab_width = self.min_tab_width
            else:
                tab_width = available_for_tabs // n
                tab_width = max(self.min_tab_width, min(self.max_tab_width, tab_width))
            tab_widths = [tab_width] * n

        tab_widths = [max(0, width) for width in tab_widths]
        
        # 更新缓存
        self._cached_tab_widths[cache_key] = tab_widths
        self._cached_window_width = current_window_width

        if cache_key in self._cache_access_order:
            self._cache_access_order.remove(cache_key)
        self._cache_access_order.append(cache_key)

        # LRU淘汰：如果超过限制，删除最久未访问的条目
        while len(self._cached_tab_widths) > self.max_cache_size:
            oldest_key = self._cache_access_order.pop(0)
            del self._cached_tab_widths[oldest_key]
        
        return tab_widths

    def invalidate_tab_width_cache(self):
        """使标签页宽度缓存失效，强制重新计算"""
        self._cached_tab_widths.clear()
        self._cached_window_width = 0
        self._cache_access_order.clear()
    
    def update_tab_widths(
        self,
        tabs,
        current_window_width,
        active_tab_index=0,
        tab_labels=None,
        *,
        is_mqtt: bool = True,
    ):
        """更新所有页签的固定宽度，压缩阶段限制标题宽度并省略。"""
        if not tabs:
            return

        new_widths = self.calculate_tab_widths(current_window_width, tabs, active_tab_index)
        chrome = self.tab_chrome_width(is_mqtt=is_mqtt)

        for i, (tab, new_width) in enumerate(zip(tabs, new_widths)):
            tab.setFixedWidth(new_width)
            if tab_labels is not None and i < len(tab_labels):
                label = tab_labels[i]
                full_text = label.property("fullText") or label.text()
                if not label.property("fullText"):
                    label.setProperty("fullText", full_text)
                if new_width < self.max_tab_width:
                    max_label_w = max(0, new_width - chrome)
                    label.setMaximumWidth(max_label_w)
                    elided = label.fontMetrics().elidedText(
                        full_text, Qt.TextElideMode.ElideRight, max_label_w
                    )
                    if label.text() != elided:
                        label.setText(elided)
                    label.setToolTip(full_text)
                else:
                    label.setMaximumWidth(16777215)
                    if label.text() != full_text:
                        label.setText(full_text)
                    label.setToolTip("")
    
    def update_add_tab_button_visibility(self, tabs, add_tab_btn):
        """根据当前页签数量显示或隐藏添加页签按钮"""
        if len(tabs) >= self.max_tabs:
            add_tab_btn.hide()
        else:
            add_tab_btn.show()
    
    def is_tab_title_exists(self, tab_pages, title):
        """检查页签名称是否已存在"""
        for page_data in tab_pages:
            if page_data['title'] == title:
                return True
        return False
    
    def add_new_tab(self, title, parent, is_mqtt=True):
        """添加新标签页"""
        # 检查页签名称是否已存在
        if self.is_tab_title_exists(parent.tab_pages, title):
            print(f'添加页签失败：名称 "{title}" 已存在')
            if self.tooltip:
                self.tooltip.show_tooltip(f'添加页签失败：名称 "{title}" 已存在', status="error")
            return False
        
        # 检查是否已达到最大页签数量
        if len(parent.tabs) >= self.max_tabs:
            print(f'添加页签失败：已达到最大页签数量 {self.max_tabs}')
            if self.tooltip:
                self.tooltip.show_tooltip(f'已达到最大页签数量 {self.max_tabs}', status="error")
            return False  # 已达到最大页签数量，不再添加
        
        # 创建标签页widget（先设置最小宽度占位，稍后会统一更新）
        tab = QWidget(parent.tab_container)
        # 使用弹性布局：设置 min/max width 而非 fixedSize
        tab.setMinimumWidth(self.min_tab_width)
        tab.setMaximumWidth(self.max_tab_width)
        tab.setFixedHeight(28)  # 高度固定
        tab.resize(self.min_tab_width, 28)  # 初始使用最小宽度
        tab.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        tab.setStyleSheet(global_style_manager.get_style('tab', 'normal'))
        tab.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # 标签页布局
        tab_layout = QHBoxLayout(tab)
        tab_layout.setSpacing(4 if is_mqtt else 5)
        tab_layout.setContentsMargins(8, 0, 8, 0)
        tab_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        # 只有MQTT页签才创建状态指示小圆点
        if is_mqtt:
            status_indicator = QLabel(tab)
            status_indicator.setFixedSize(8, 8)
            status_indicator.setStyleSheet(self.get_status_style(MqttConnectionStatus.DISCONNECTED))
            status_indicator.setAlignment(Qt.AlignmentFlag.AlignVCenter)
            status_indicator.setToolTip("MQTT状态：未连接")
            tab_layout.addWidget(
                status_indicator, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            parent.status_indicators.append(status_indicator)

            # 第一个 stretch：状态圆点保持靠左
            tab_layout.addStretch(1)

        else:
            # 非MQTT页签：添加stretch使标题居中
            tab_layout.addStretch(1)

        # 标签页文本
        tab_label = QLabel(title, tab)
        tab_label.setObjectName("MqttTabTitleLabel")
        tab_label.setAutoFillBackground(False)
        tab_label.setMinimumWidth(0)
        tab_label.setTextFormat(Qt.TextFormat.PlainText)
        tab_label.setWordWrap(False)
        new_tab_index = len(parent.tabs)
        label_style = (
            'label_active'
            if new_tab_index == parent.active_tab_index
            else 'label_inactive'
        )
        self._apply_widget_stylesheet(
            tab_label, global_style_manager.get_style('tab', label_style)
        )
        tab_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        tab_label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        tab_label.setProperty("fullText", title)
        tab_layout.addWidget(tab_label, 0, Qt.AlignmentFlag.AlignCenter)

        # 将标签页文本添加到列表
        parent.tab_labels.append(tab_label)

        # 两个 stretch：状态圆点靠左，标题居中，关闭按钮贴右
        tab_layout.addStretch(1)
        
        # 创建关闭按钮
        close_btn = CloseXButton(tab)
        close_btn.setFixedSize(20, 20)
        from utils.theme_styles import apply_themed_style

        apply_themed_style(close_btn, "tab_close_button")
        tab_layout.addWidget(close_btn)
        
        # 添加关闭按钮到列表
        parent.close_buttons.append(close_btn)
        
        # 默认隐藏关闭按钮，包括第一个标签页
        close_btn.hide()
        
        # 添加标签页到布局和列表
        parent.tabs.append(tab)
        add_btn_index = parent.tab_layout.indexOf(parent.add_tab_btn)
        if add_btn_index < 0:
            add_btn_index = parent.tab_layout.count()
        parent.tab_layout.insertWidget(add_btn_index, tab)

        separator = self.create_tab_separator(parent.tab_container)
        parent.tab_separators.append(separator)
        add_btn_index = parent.tab_layout.indexOf(parent.add_tab_btn)
        if add_btn_index < 0:
            add_btn_index = parent.tab_layout.count()
        parent.tab_layout.insertWidget(add_btn_index, separator)
        self.update_tab_separators(parent.tab_separators)
        
        # 为标签页安装事件过滤器
        tab.installEventFilter(parent)
        
        # 连接关闭按钮的点击事件
        # 使用工厂函数创建安全的关闭处理器（而非 partial 静态绑定）
        # 设计原则:
        #   1. 动态查找索引（避免 partial 静态绑定导致的索引过期问题）
        #   2. 异常处理（防止 ValueError/AttributeError 导致崩溃）
        #   3. 日志记录（便于调试和监控）
        #   4. 优雅降级（异常时安全返回，不影响用户体验）
        def create_close_handler(tab_widget, parent_ref):
            """
            创建安全的关闭按钮事件处理器

            Args:
                tab_widget: 标签页 widget 对象引用
                parent_ref: 父容器对象引用
            """
            def on_click(checked):
                try:
                    # 安全检查：确保父对象有效且具有 tabs 属性
                    if not parent_ref:
                        global_logger.debug("关闭按钮点击：父对象无效")
                        return

                    # 动态查找当前索引（核心改进点：避免静态绑定）
                    if tab_widget not in parent_ref.tabs:
                        global_logger.debug(
                            "关闭按钮对应的标签页不在列表中 "
                            "(可能已被其他方式移除，安全忽略)"
                        )
                        return

                    current_index = parent_ref.tabs.index(tab_widget)

                    # 调用关闭方法（由 TabCloseHandler 处理后续逻辑）
                    parent_ref.on_close_tab_clicked(current_index)

                except Exception as e:
                    # 捕获所有异常并记录，避免未处理异常导致崩溃
                    global_logger.warning(f"关闭按钮点击处理失败（已安全处理）: {e}")

            return on_click

        close_btn.clicked.connect(create_close_handler(tab, parent))
        
        # 提取纯文本标题（去除emoji）
        import re
        clean_title = re.sub('[\U00010000-\U0010ffff]', '', title).strip()
        
        # 初始化页面数据，不立即创建页面实例（懒加载）
        page_data = {
            'title': clean_title,
            'mqtt_page': None,
            'other_page': None,
            'is_mqtt_config_showing': True,
            'pages_created': False,
            'is_loading': False,
            'current_file': None,
            'focused_card': None,
            'is_publishing': False,
            'main_window': self.parent.main_window,
        }
        if not is_mqtt:
            page_data['is_mqtt_config_showing'] = False
        parent.tab_pages.append(page_data)
        
        # 无论是否是第一个标签页，都更新标签页样式
        parent.update_tab_style()
        
        # 标签页数量变化，使缓存失效
        self.invalidate_tab_width_cache()
        # 更新所有页签宽度
        self.update_tab_widths(
            parent.tabs,
            parent.parent.width(),
            getattr(parent, "active_tab_index", 0),
            tab_labels=parent.tab_labels,
            is_mqtt=is_mqtt,
        )
        # 恢复分块期间 active 尚未落到真实索引，避免胶囊先钉在 0
        state_mgr = getattr(parent, "tab_state_manager", None)
        if not getattr(state_mgr, "_restoring", False):
            sync_chrome = getattr(parent, "sync_tab_slide_chrome", None)
            if callable(sync_chrome):
                sync_chrome(animated=False)
        
        # 更新添加页签按钮的可见性
        self.update_add_tab_button_visibility(parent.tabs, parent.add_tab_btn)
        
        # 只有MQTT页签才需要创建MessageBody文件夹、启用日志记录和创建配置文件
        if is_mqtt:
            # 确保页签对应的MessageBody文件夹存在
            global_folder_manager.ensure_messagebody_folder(title)
            
            # 启用该页签的日志记录
            global_tab_logs_manager.enable_logging(title)
            
            # 检查配置文件是否已存在，只有不存在时才创建默认配置
            self.mqtt_tab_logic.create_default_config(title)

        # 保存页签状态
        parent.save_tab_state()

        return True
    
    def get_status_style(self, status):
        """根据连接状态返回对应的样式（token 色，避免霓虹硬编码）。"""
        from utils.mqtt_status_colors import mqtt_status_indicator_stylesheet

        return mqtt_status_indicator_stylesheet(status)
    
    def update_tab_title(self, tab_index, new_title, parent):
        """更新指定页签的标题"""
        if not (0 <= tab_index < len(parent.tabs)):
            return False

        page_data = parent.tab_pages[tab_index]
        current_title = page_data.get('title') or (
            parent.tab_labels[tab_index].property('fullText')
            or parent.tab_labels[tab_index].text()
        )
        if new_title == current_title:
            return True

        # 检查新名称是否与其他页签重复
        if self.is_tab_title_exists(parent.tab_pages, new_title):
            msg = f'更新页签标题失败：名称 "{new_title}" 已存在'
            print(msg)
            if self.tooltip:
                self.tooltip.show_tooltip(msg, status="error")
            return False

        old_title = current_title
        ok, error_msg = self.mqtt_tab_logic.update_tab_title(old_title, new_title)
        if not ok:
            msg = error_msg or f'更新页签标题失败："{old_title}" -> "{new_title}"'
            global_logger.warning(msg)
            if self.tooltip:
                self.tooltip.show_tooltip(msg, status="error")
            return False

        parent.tab_labels[tab_index].setProperty("fullText", new_title)
        parent.tab_labels[tab_index].setText(new_title)
        page_data['title'] = new_title

        mqtt_form = page_data.get('mqtt_form')
        if mqtt_form is not None:
            mqtt_form.title = new_title

        other_page = page_data.get('other_page')
        if other_page is not None:
            other_page.tab_title = new_title
            for i in range(other_page.layout.count()):
                widget = other_page.layout.itemAt(i).widget()
                if isinstance(widget, QLabel) and '-' in widget.text() and '其他页面' in widget.text():
                    widget.setText(f"{new_title} - 其他页面")
                    break

        parent.tab_changed.emit(new_title)

        self.invalidate_tab_width_cache()
        self.update_tab_widths(
            parent.tabs,
            parent.parent.width(),
            tab_labels=parent.tab_labels,
            is_mqtt=parent.page_type == "mqtt",
        )
        parent.save_tab_state()
        return True

    def create_tab_separator(self, parent):
        separator = QLabel("|", parent)
        separator.setObjectName("MqttTabSeparator")
        separator.setAlignment(Qt.AlignmentFlag.AlignCenter)
        separator.setFixedSize(self.separator_width, 28)
        separator.setStyleSheet(
            "QLabel#MqttTabSeparator { color: rgba(148, 163, 184, 0.55); "
            "background: transparent; padding: 0 2px; }"
        )
        return separator

    def update_tab_separators(self, tab_separators):
        for idx, separator in enumerate(tab_separators or []):
            separator.setVisible(idx < len(tab_separators) - 1)

    def update_close_buttons_visibility(self, close_buttons, active_tab_index, hovered_tab_index=-1):
        """Keep the close button visible only on the hovered active tab."""
        for idx, close_btn in enumerate(close_buttons or []):
            close_btn.setVisible(idx == active_tab_index and idx == hovered_tab_index)

    def on_tab_enter(self, tab_index, close_buttons, active_tab_index, hovered_tab_index):
        """标签页鼠标进入事件，保持关闭按钮只在活动页签显示"""
        self.update_close_buttons_visibility(close_buttons, active_tab_index, hovered_tab_index)
    
    def on_tab_leave(self, tab_index, close_buttons, active_tab_index, hovered_tab_index):
        """标签页鼠标离开事件，保持关闭按钮只在活动页签显示"""
        self.update_close_buttons_visibility(close_buttons, active_tab_index, hovered_tab_index)
    


    @staticmethod
    def _apply_widget_stylesheet(widget, qss: str) -> None:
        """强制应用 QSS 并触发重绘（避免初始化时相同样式不刷新背景）。"""
        if widget.styleSheet() == qss:
            widget.setStyleSheet("")
        widget.setStyleSheet(qss)
        style = widget.style()
        if style is not None:
            style.unpolish(widget)
            style.polish(widget)
        widget.update()

    def update_tab_style(
        self,
        tabs,
        tab_labels,
        active_tab_index,
        previous_index=None,
        close_buttons=None,
        hovered_tab_index=-1,
        tab_separators=None,
    ):
        """更新标签页样式，高亮当前活动标签页（仅刷新变化的两项）。"""
        indices = {active_tab_index}
        if previous_index is not None and previous_index != active_tab_index:
            indices.add(previous_index)
        elif previous_index is None:
            indices = set(range(len(tabs)))

        for idx in indices:
            if not (0 <= idx < len(tabs)):
                continue
            tab = tabs[idx]
            if idx == active_tab_index:
                self._apply_widget_stylesheet(
                    tab, global_style_manager.get_style('tab', 'active')
                )
                self._apply_widget_stylesheet(
                    tab_labels[idx],
                    global_style_manager.get_style('tab', 'label_active'),
                )
            else:
                self._apply_widget_stylesheet(
                    tab, global_style_manager.get_style('tab', 'normal')
                )
                self._apply_widget_stylesheet(
                    tab_labels[idx],
                    global_style_manager.get_style('tab', 'label_inactive'),
                )

        self.update_close_buttons_visibility(close_buttons, active_tab_index, hovered_tab_index)
        self.update_tab_separators(tab_separators)
    
    def cleanup(self):
        try:
            from utils.logger import global_logger

            global_logger.debug("开始清理TabUIManager资源")
            self._cached_tab_widths.clear()
            self.parent = None
            self.tooltip = None
            global_logger.debug("TabUIManager资源清理完成")
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"清理TabUIManager资源失败: {e}")
