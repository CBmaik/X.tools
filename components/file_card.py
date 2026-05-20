from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel, QHBoxLayout, QSizePolicy
from PyQt6.QtCore import Qt, pyqtSignal, QPoint, QTimer, QElapsedTimer
from utils.safe_logger import safe_debug, safe_error
from components.card_edit_menu import CardEditMenu

class FileCard(QWidget):
    """设备卡片组件，用于显示单个设备文件信息"""

    _active_highlights = set()

    # 添加点击信号，传递文件名
    clicked = pyqtSignal(str)
    # 添加菜单操作信号，传递文件名和操作类型
    menu_clicked = pyqtSignal(str, str)
    # 添加拖拽相关信号
    drag_started = pyqtSignal(QPoint)
    drag_moved = pyqtSignal(QPoint)
    drag_ended = pyqtSignal()
    
    _GATEWAY_PREFIX_STYLES = {
        "vega": (
            "background-color: rgba(56, 189, 248, 0.12);"
            "color: rgba(186, 230, 253, 0.95);"
            "font-size: 10px;"
            "font-weight: 600;"
            "padding: 1px 5px;"
            "border-radius: 4px;"
            "border: 1px solid rgba(56, 189, 248, 0.55);"
        ),
        "echo": (
            "background-color: rgba(167, 139, 250, 0.12);"
            "color: rgba(221, 214, 254, 0.95);"
            "font-size: 10px;"
            "font-weight: 600;"
            "padding: 1px 5px;"
            "border-radius: 4px;"
            "border: 1px solid rgba(167, 139, 250, 0.55);"
        ),
    }

    def __init__(self, parent=None, file_name=None, points_count=0, events_count=0, services_count=0, dev_key="", dev_sn="", is_disabled=False, opt=1, tooltip=None, full_file_name=None, gateway_prefix_tag=None):
        super().__init__(parent)
        self.parent = parent
        self.file_name = file_name
        self.full_file_name = full_file_name or file_name
        self.gateway_prefix_tag = gateway_prefix_tag
        self.points_count = points_count
        self.events_count = events_count
        self.services_count = services_count
        self.dev_key = dev_key
        self.dev_sn = dev_sn
        self.is_focused = False
        self.is_disabled = is_disabled
        self.opt = opt

        self.is_dragging = False
        self.is_long_press = False
        self.drag_start_pos = QPoint()

        self.long_press_timer = QTimer(self)
        self.long_press_timer.setSingleShot(True)
        self.long_press_timer.timeout.connect(self.on_long_press)

        self._highlight_timer = None  # 高亮定时器引用（用于取消）
        self._opt3_blink_timer = None
        self._opt3_blink_active = False

        self.setFixedHeight(100)
        self.setStyleSheet("margin: 0 8px;")
        # 设置水平拉伸策略，确保卡片宽度充满父容器
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        
        # 设置鼠标跟踪和光标样式
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # 获取tooltip引用
        self.tooltip = tooltip
        if not self.tooltip and parent:
            # 尝试从父组件获取tooltip
            if hasattr(parent, 'tooltip'):
                self.tooltip = parent.tooltip
            elif parent.parent() and hasattr(parent.parent(), 'tooltip'):
                self.tooltip = parent.parent().tooltip
        
        # 初始化UI
        self.init_ui()

        # 初始化卡片编辑菜单（根据文件类型动态生成选项）
        menu_options = self._build_menu_options()
        self.card_edit_menu = CardEditMenu(self.background_widget, options=menu_options)
        self.card_edit_menu.option_clicked.connect(self.on_menu_option_clicked)
        dots_btn = self.card_edit_menu.get_dots_button()
        dots_btn.raise_()

    def _build_menu_options(self):
        """根据文件类型构建菜单选项列表"""
        base_options = ["编辑", "复制"]

        if self.is_disabled:
            base_options.append("启用")
        else:
            base_options.append("禁用")

        base_options.append("删除")
        return base_options
    
    def init_ui(self):
        """初始化UI组件"""
        # 创建主布局
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # 创建背景widget，确保背景色覆盖整个卡片
        self.background_widget = QWidget(self)
        self.background_widget.setStyleSheet("""
            background: rgba(149, 165, 166, 0.1);
            border-radius: 6px;
        """)
        
        # 背景widget布局 - 使用水平布局嵌套垂直布局，以便在右上角放置标签
        self.background_layout = QVBoxLayout(self.background_widget)
        self.background_layout.setSpacing(0)
        self.background_layout.setContentsMargins(12, 12, 12, 10)  # 增加内边距，提升呼吸感
        
        # 创建左侧内容布局（文件名 + devKey）
        self.left_content_layout = QVBoxLayout()
        self.left_content_layout.setSpacing(6)  # 增加元素间距，提升可读性
        self.left_content_layout.setContentsMargins(0, 0, 0, 0)
        
        # 网关 EdgeSync 格式前缀（Vega / Echo）
        self.gateway_prefix_label = QLabel(self.background_widget)
        self.gateway_prefix_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.gateway_prefix_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.gateway_prefix_label.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self.title_row_layout = QHBoxLayout()
        self.title_row_layout.setSpacing(2)
        self.title_row_layout.setContentsMargins(0, 0, 0, 0)
        self.title_row_layout.addWidget(self.gateway_prefix_label, 0)

        display_file_name = self.file_name
        self.file_name_label = QLabel(display_file_name, self.background_widget)
        self.file_name_label.setStyleSheet("""
            background: transparent;
            color: white;
            font-size: 14px;
            font-weight: bold;
        """)
        self.file_name_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.file_name_label.setWordWrap(False)
        self.file_name_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.title_row_layout.addWidget(self.file_name_label, 1)

        self.set_gateway_prefix_tag(self.gateway_prefix_tag)

        # devKey标签 - 添加文本截断支持
        self.dev_key_label = QLabel(self.background_widget)
        self.dev_key_label.setStyleSheet("""
            background: transparent;
            color: rgba(255, 255, 255, 0.6);
            font-size: 12px;
            font-weight: normal;
            margin-top: 2px;
        """)
        self.dev_key_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.dev_key_label.setWordWrap(False)
        self.dev_key_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        # devSn标签 - 添加文本截断支持
        self.dev_sn_label = QLabel(self.background_widget)
        self.dev_sn_label.setStyleSheet("""
            background: transparent;
            color: rgba(255, 255, 255, 0.6);
            font-size: 12px;
            font-weight: normal;
            margin-top: 1px;
        """)
        self.dev_sn_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.dev_sn_label.setWordWrap(False)
        self.dev_sn_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        
        # 添加标题行、devKey和devSn到左侧内容布局
        self.left_content_layout.addLayout(self.title_row_layout)
        self.left_content_layout.addWidget(self.dev_key_label)
        self.left_content_layout.addWidget(self.dev_sn_label)
        
        # 创建顶部区域布局（左侧内容 + 右侧标签）
        top_layout = QHBoxLayout()
        top_layout.setSpacing(0)
        top_layout.setContentsMargins(0, 0, 0, 0)
        
        # 创建右侧布局，用于放置测点标签和三点标签
        self.right_layout = QVBoxLayout()
        self.right_layout.setSpacing(3)  # 精致紧凑的标签间距
        self.right_layout.setContentsMargins(0, 0, 0, 0)
        self.right_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)  # 顶部右侧对齐
        
        # 测点标签 - 精致化设计（极简而不简单）
        self.points_tag = QLabel(self.background_widget)
        self.points_tag.setStyleSheet("""
            background: rgba(52, 152, 219, 0.12);
            color: rgba(255, 255, 255, 0.85);
            font-size: 10px;
            font-weight: normal;
            padding: 1px 5px;
            border-radius: 2px;
            border-left: 2px solid rgba(52, 152, 219, 0.6);
        """)
        self.points_tag.setAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignTop)
        
        # 事件标签（延迟创建）
        self.event_tag = None
        
        # 服务标签（延迟创建）
        self.services_tag = None
        
        # 禁用标签 - 精致化设计（红色警示）
        self.disabled_tag = QLabel(self.background_widget)
        self.disabled_tag.setText("禁用")
        self.disabled_tag.setStyleSheet("""
            background: rgba(231, 76, 60, 0.15);
            color: rgba(255, 255, 255, 0.85);
            font-size: 10px;
            font-weight: normal;
            padding: 1px 5px;
            border-radius: 2px;
            border-left: 2px solid rgba(231, 76, 60, 0.6);
        """)
        self.disabled_tag.setAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignTop)
        self.disabled_tag.hide()  # 默认隐藏

        # 添加右侧标签到右侧布局 - 禁用标签在最上方，然后是测点、事件、服务标签
        if self.is_disabled:
            self.right_layout.addWidget(self.disabled_tag)
        # 始终添加测点、事件和服务标签，根据数据显示或隐藏
        # 测点标签在最上，事件标签在中，服务标签在最下，保持4px间距
        self.right_layout.addWidget(self.points_tag)
        # 事件和服务标签延迟创建，按需插入
        
        # 添加到顶部布局
        top_layout.addLayout(self.left_content_layout, 1)  # 左侧内容占主要空间
        top_layout.addLayout(self.right_layout)  # 右侧标签布局
        
        # 添加顶部布局到背景布局
        self.background_layout.addLayout(top_layout)
        
        # 设置devKey标签内容
        self.set_dev_key(self.dev_key)
        
        # 设置devSn标签内容
        self.set_dev_sn(self.dev_sn)
        
        # 添加伸缩项，确保内容靠上
        self.background_layout.addStretch(1)

        # 创建拖拽提示文字标签（改为绝对定位，不占用布局空间）
        self.drag_hint_label = QLabel("长按拖动排序", self.background_widget)
        self.drag_hint_label.setStyleSheet("""
            background: transparent;
            color: rgba(255, 255, 255, 0.5);
            font-size: 10px;
            padding: 2px 0;
        """)
        self.drag_hint_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.drag_hint_label.hide()  # 默认隐藏
        # 不再添加到background_layout中，改为绝对定位

        # 将背景widget添加到主布局
        main_layout.addWidget(self.background_widget)
        
        # 设置标签内容
        self.set_tag(self.points_count, self.events_count, self.services_count)
    
    def update_tags_text(self):
        """更新标签文本"""
        if self.points_count > 0:
            self.points_tag.setText(f"测点{self.points_count}")
        if self.events_count > 0 and self.event_tag:
            self.event_tag.setText(f"事件{self.events_count}")
        if self.services_count > 0 and self.services_tag:
            self.services_tag.setText(f"服务{self.services_count}")
    
    def show_tags(self):
        """显示标签（支持延迟创建）"""
        self.points_tag.hide()
        self.disabled_tag.hide()
        
        if self.event_tag:
            self.event_tag.hide()
        if self.services_tag:
            self.services_tag.hide()
        
        if self.is_disabled:
            if self.right_layout.indexOf(self.disabled_tag) < 0:
                self.right_layout.insertWidget(0, self.disabled_tag)
            self.disabled_tag.show()
        else:
            if self.points_count > 0:
                self.points_tag.show()
            
            # 延迟创建事件标签
            if self.events_count > 0 and not self.event_tag:
                self._create_event_tag()
            if self.events_count > 0 and self.event_tag:
                self.event_tag.show()
            
            # 延迟创建服务标签
            if self.services_count > 0 and not self.services_tag:
                self._create_services_tag()
            if self.services_count > 0 and self.services_tag:
                self.services_tag.show()
    
    def _create_event_tag(self):
        """延迟创建事件标签"""
        try:
            self.event_tag = QLabel(self.background_widget)
            self.event_tag.setStyleSheet("""
                background: rgba(255, 165, 0, 0.12);
                color: rgba(255, 255, 255, 0.85);
                font-size: 10px;
                font-weight: normal;
                padding: 1px 5px;
                border-radius: 2px;
                border-left: 2px solid rgba(255, 165, 0, 0.6);
            """)
            self.event_tag.setAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignTop)
            # 插入到测点标签之后
            self.right_layout.insertWidget(1, self.event_tag)
            self.update_tags_text()  # 设置文本
        except Exception as e:
            safe_error(f"创建事件标签失败: {e}")
    
    def _create_services_tag(self):
        """延迟创建服务标签"""
        try:
            self.services_tag = QLabel(self.background_widget)
            self.services_tag.setStyleSheet("""
                background: rgba(46, 204, 113, 0.12);
                color: rgba(255, 255, 255, 0.85);
                font-size: 10px;
                font-weight: normal;
                padding: 1px 5px;
                border-radius: 2px;
                border-left: 2px solid rgba(46, 204, 113, 0.6);
            """)
            self.services_tag.setAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignTop)
            # 插入到事件标签之后或测点标签之后
            insert_pos = 2 if self.event_tag else 1
            self.right_layout.insertWidget(insert_pos, self.services_tag)
            self.update_tags_text()  # 设置文本
        except Exception as e:
            safe_error(f"创建服务标签失败: {e}")
    
    def set_tag(self, points_count, events_count=None, services_count=None):
        """设置标签内容，根据opt值显示不同的标签"""
        self.points_count = points_count
        if events_count is not None:
            self.events_count = events_count
        if services_count is not None:
            self.services_count = services_count
        
        # 更新标签文本
        self.update_tags_text()
        
        # 只有当鼠标不在卡片上时才显示标签
        if not self.underMouse():
            self.show_tags()
    
    def set_gateway_prefix_tag(self, tag):
        """设置网关卡片标题前的 Vega/Echo 胶囊标签（tag: 'vega' | 'echo' | None）。"""
        self.gateway_prefix_tag = tag
        if not hasattr(self, "gateway_prefix_label"):
            return
        style = self._GATEWAY_PREFIX_STYLES.get(tag)
        if style:
            label_text = "Vega" if tag == "vega" else "Echo"
            self.gateway_prefix_label.setText(label_text)
            self.gateway_prefix_label.setStyleSheet(f"QLabel {{ {style} }}")
            self.gateway_prefix_label.show()
        else:
            self.gateway_prefix_label.hide()

    def refresh_gateway_prefix_for_tab(self, tab_title):
        """重命名或列表增量刷新后，按页签网关设备身份恢复 Vega/Echo 前缀。"""
        if not tab_title or not getattr(self, "full_file_name", None):
            self.set_gateway_prefix_tag(None)
            return
        from utils.gateway_edgesync_format import (
            gateway_prefix_tag_for_tab,
            is_gateway_device_file,
        )

        if is_gateway_device_file(tab_title, self.full_file_name):
            self.set_gateway_prefix_tag(gateway_prefix_tag_for_tab(tab_title))
        else:
            self.set_gateway_prefix_tag(None)

    def apply_item_identity(self, display_name_without_ext, full_file_name):
        """与列表数据元组同步：重命名后更新显示名、物理文件名及标题标签。"""
        old_display = getattr(self, "file_name", None)
        if (
            self.file_name == display_name_without_ext
            and getattr(self, "full_file_name", None) == full_file_name
        ):
            return
        self.file_name = display_name_without_ext
        self.full_file_name = full_file_name or display_name_without_ext
        if hasattr(self, "file_name_label") and self.file_name_label:
            self.file_name_label.setText(display_name_without_ext)
        if old_display and old_display in FileCard._active_highlights:
            FileCard._active_highlights.discard(old_display)
            FileCard._active_highlights.add(display_name_without_ext)

    def set_dev_key(self, dev_key):
        """设置devKey标签内容"""
        self.dev_key = dev_key
        if dev_key:
            self.dev_key_label.setText(f"devKey: {dev_key}")
            self.dev_key_label.show()
        else:
            self.dev_key_label.hide()
    
    def set_dev_sn(self, dev_sn):
        """设置devSn标签内容"""
        self.dev_sn = dev_sn
        if dev_sn:
            self.dev_sn_label.setText(f"devSn: {dev_sn}")
            self.dev_sn_label.show()
        else:
            self.dev_sn_label.hide()
    
    def set_focused(self, focused):
        """设置卡片焦点状态"""
        self.is_focused = focused
        self.update_background_color()

    def set_disabled(self, disabled):
        """设置卡片禁用状态 - 支持动态切换（增强版：同步更新菜单）"""
        self.is_disabled = disabled
        self._update_menu_option()

        if disabled:
            if self.right_layout.indexOf(self.disabled_tag) < 0:
                self.right_layout.insertWidget(0, self.disabled_tag)
            self.disabled_tag.show()
            self.points_tag.hide()
            if self.event_tag:
                self.event_tag.hide()
            if self.services_tag:
                self.services_tag.hide()

            if self.is_focused:
                self.set_focused(False)

            self.setCursor(Qt.CursorShape.ForbiddenCursor)
        else:
            self.disabled_tag.hide()
            self.show_tags()
            self.setCursor(Qt.CursorShape.PointingHandCursor)

        safe_debug(f"FileCard {self.file_name} 禁用状态更新为: {self.is_disabled}")

    def _update_menu_option(self):
        """动态更新菜单中的禁用/启用选项文字"""
        try:
            if hasattr(self, 'card_edit_menu') and self.card_edit_menu:
                new_options = self._build_menu_options()
                self.card_edit_menu.update_options(new_options)
                safe_debug(f"FileCard {self.file_name} 菜单选项已同步更新")
        except Exception as e:
            safe_error(f"更新菜单选项失败: {e}")
        safe_debug(f"FileCard {self.file_name} 禁用状态更新为: {self.is_disabled}")

    def _apply_opt3_blink_visuals(self):
        """opt=3 闪烁态：与复制成功相同的外框 + 内层铺色。"""
        self.setStyleSheet(
            """
            margin: 0 8px;
            border: 2px solid rgba(46, 204, 113, 0.9);
            border-radius: 6px;
            background: transparent;
        """
        )
        self.background_widget.setStyleSheet(
            """
            background: rgba(46, 204, 113, 0.35);
            border-radius: 6px;
            border: none;
        """
        )

    def _restore_opt3_saved_styles(self):
        """恢复到 opt3 闪烁开始前的样式。"""
        card = getattr(self, "_opt3_saved_card", None)
        bg = getattr(self, "_opt3_saved_bg", None)
        if card is not None:
            self.setStyleSheet(card if str(card).strip() else "margin: 0 8px;")
        if bg is not None and str(bg).strip():
            self.background_widget.setStyleSheet(bg)
        else:
            self.update_background_color()

    def _cancel_opt3_blink(self, force=False):
        """停止 opt3 闪烁并恢复样式（幂等）。force=True 时用于 cleanup。"""
        if not force and not getattr(self, "_opt3_blink_active", False):
            return
        self._opt3_blink_active = False
        try:
            if self._opt3_blink_timer is not None:
                self._opt3_blink_timer.stop()
                try:
                    self._opt3_blink_timer.timeout.disconnect()
                except TypeError:
                    pass
                self._opt3_blink_timer = None
        except Exception:
            self._opt3_blink_timer = None
        try:
            self._restore_opt3_saved_styles()
        except Exception:
            try:
                self.update_background_color()
            except Exception:
                pass
        fn = getattr(self, "file_name", None)
        if fn:
            FileCard._active_highlights.discard(fn)
        for attr in (
            "_opt3_saved_bg",
            "_opt3_saved_card",
            "_opt3_blink_elapsed",
            "_opt3_blink_total_ms",
            "_opt3_blink_phase_ms",
        ):
            if hasattr(self, attr):
                try:
                    delattr(self, attr)
                except Exception:
                    setattr(self, attr, None)
        self._opt3_blink_showing = False

    def _on_opt3_blink_tick(self):
        """每 phase_ms 切换亮/灭，总时长 total_ms 后结束并恢复常态。"""
        try:
            et = getattr(self, "_opt3_blink_elapsed", None)
            if et is None:
                self._cancel_opt3_blink(force=True)
                return
            elapsed = et.elapsed()
            if elapsed >= self._opt3_blink_total_ms:
                self._cancel_opt3_blink()
                return
            if self._opt3_blink_showing:
                self._restore_opt3_saved_styles()
                self._opt3_blink_showing = False
            else:
                self._apply_opt3_blink_visuals()
                self._opt3_blink_showing = True
        except Exception as e:
            safe_error(f"opt3 闪烁 tick 失败: {e}")
            self._cancel_opt3_blink(force=True)

    def highlight_opt3_blink(self, total_ms=10000, phase_ms=500, restart_if_active=True):
        """opt=3：phase_ms 高亮 + phase_ms 恢复，循环至 total_ms 结束。"""
        file_name = getattr(self, "file_name", None)
        try:
            if (
                file_name
                and file_name in FileCard._active_highlights
                and not restart_if_active
            ):
                safe_debug(f"FileCard {file_name} opt3 闪烁跳过（已有活跃高亮）")
                return
            if hasattr(self, "_is_cleanup_scheduled") and self._is_cleanup_scheduled:
                safe_debug(f"FileCard {file_name} opt3 闪烁跳过（widget待销毁）")
                return

            self._cancel_opt3_blink()

            if self._highlight_timer is not None:
                try:
                    self._highlight_timer.stop()
                    if file_name:
                        FileCard._active_highlights.discard(file_name)
                except Exception:
                    pass
                self._highlight_timer = None

            if file_name:
                FileCard._active_highlights.add(file_name)

            self._opt3_saved_bg = self.background_widget.styleSheet() or ""
            self._opt3_saved_card = self.styleSheet() or ""
            self._opt3_blink_total_ms = max(phase_ms * 2, int(total_ms))
            self._opt3_blink_phase_ms = max(1, int(phase_ms))
            self._opt3_blink_showing = True
            self._opt3_blink_elapsed = QElapsedTimer()
            self._opt3_blink_elapsed.start()
            self._opt3_blink_active = True

            self._apply_opt3_blink_visuals()

            self._opt3_blink_timer = QTimer(self)
            self._opt3_blink_timer.setSingleShot(False)
            self._opt3_blink_timer.setInterval(self._opt3_blink_phase_ms)
            self._opt3_blink_timer.timeout.connect(self._on_opt3_blink_tick)
            self._opt3_blink_timer.start()

            safe_debug(
                f"FileCard {file_name} opt3 闪烁开始 total={self._opt3_blink_total_ms}ms phase={self._opt3_blink_phase_ms}ms"
            )
        except Exception as e:
            safe_error(f"opt3 闪烁失败: {e}")
            self._cancel_opt3_blink(force=True)

    def highlight_temporarily(self, duration_ms=1500, restart_if_active=False):
        """短暂高亮显示（与复制成功相同的外框样式）。

        Args:
            duration_ms: 高亮持续时间（毫秒），用于复制等单次常亮提示。
            restart_if_active: 为 True 时，同一张卡片在计时中再次高亮会重新开始计时（用于 MQTT）。
        """
        file_name = getattr(self, 'file_name', None)

        try:
            self._cancel_opt3_blink()

            if (
                file_name
                and file_name in FileCard._active_highlights
                and not restart_if_active
            ):
                safe_debug(f"FileCard {file_name} 高亮跳过（已有活跃高亮）")
                return

            if hasattr(self, '_is_cleanup_scheduled') and self._is_cleanup_scheduled:
                safe_debug(f"FileCard {file_name} 高亮跳过（widget待销毁）")
                return

            if self._highlight_timer is not None:
                try:
                    self._highlight_timer.stop()
                    if file_name:
                        FileCard._active_highlights.discard(file_name)
                except Exception:
                    pass

            if file_name:
                FileCard._active_highlights.add(file_name)

            original_bg_style = self.background_widget.styleSheet() or ""
            # 外框画在卡片根 widget 上，内层仅铺色、无边框，避免圆角+半透明填充与 border 叠成双线
            original_card_style = self.styleSheet() or ""

            self._apply_opt3_blink_visuals()

            def restore_with_cleanup():
                """恢复样式并清理"""
                self._highlight_timer = None
                if file_name:
                    FileCard._active_highlights.discard(file_name)
                self.setStyleSheet(
                    original_card_style if original_card_style.strip() else "margin: 0 8px;"
                )
                self._restore_original_style(original_bg_style)

            self._highlight_timer = QTimer.singleShot(duration_ms, restore_with_cleanup)

            safe_debug(
                f"FileCard {file_name} 开始短暂高亮 {duration_ms}ms（restart_if_active={restart_if_active}）"
            )
        except Exception as e:
            safe_error(f"短暂高亮失败: {e}")
            self._highlight_timer = None
            if file_name:
                FileCard._active_highlights.discard(file_name)

    def _restore_original_style(self, original_style):
        """恢复原始样式（高亮结束后调用）"""
        try:
            if original_style:
                self.background_widget.setStyleSheet(original_style)
            else:
                self.update_background_color()
        except Exception as e:
            safe_error(f"恢复样式失败: {e}")
    
    def update_background_color(self):
        """更新背景色，根据焦点状态和鼠标状态"""
        if self.is_focused:
            # 焦点状态，使用蓝色调背景更明显
            bg_color = "rgba(52, 152, 219, 0.3)"
        elif self.underMouse():
            # 鼠标悬停状态，略微加深
            bg_color = "rgba(149, 165, 166, 0.25)"
        else:
            # 正常状态
            bg_color = "rgba(149, 165, 166, 0.1)"
        
        self.background_widget.setStyleSheet(f"""
            background: {bg_color};
            border-radius: 6px;
        """)
    
    def enterEvent(self, event):
        """鼠标进入事件，改变背景色和显示三个点"""
        self.update_background_color()
        # 隐藏所有标签，显示三个点
        self.points_tag.hide()
        if self.event_tag:
            self.event_tag.hide()
        if self.services_tag:
            self.services_tag.hide()
        self.disabled_tag.hide()
        self.card_edit_menu.show_dots(True)
        # 显示拖拽提示文字
        self.drag_hint_label.show()

        # 动态调整内边距以腾出更多空间给文件名
        self.background_layout.setContentsMargins(10, 12, 10, 10)  # 左右各减2px
        self.left_content_layout.setSpacing(4)  # 减少元素间距

        # 立即更新绝对定位组件位置（确保三点按钮和拖拽提示文字正确定位）
        self.update_absolute_positions()

        super().enterEvent(event)

    def leaveEvent(self, event):
        """鼠标离开事件，恢复背景色和显示标签"""
        self.update_background_color()

        # 更新标签文本并显示
        self.update_tags_text()
        self.show_tags()

        self.card_edit_menu.show_dots(False)
        # 隐藏拖拽提示文字
        self.drag_hint_label.hide()

        # 恢复原始内边距和间距
        self.background_layout.setContentsMargins(12, 12, 12, 10)
        self.left_content_layout.setSpacing(6)

        super().leaveEvent(event)

    def update_absolute_positions(self):
        """更新绝对定位组件的位置（三点按钮和拖拽提示文字）"""
        bg_width = self.background_widget.width()
        bg_height = self.background_widget.height()

        # 更新三点按钮位置（右上角）
        dots_btn = self.card_edit_menu.get_dots_button()
        if dots_btn.isVisible():
            btn_width = dots_btn.width()
            if btn_width > 0:  # 确保宽度有效
                dots_btn.move(bg_width - btn_width - 8, 8)  # 距右边距8px，距上边距8px

        # 更新拖拽提示文字位置（右下角）
        if self.drag_hint_label.isVisible():
            hint_width = self.drag_hint_label.width()
            hint_height = self.drag_hint_label.height()
            if hint_width > 0 and hint_height > 0:  # 确保尺寸有效
                self.drag_hint_label.move(
                    bg_width - hint_width - 12,  # 距右边距12px
                    bg_height - hint_height - 8   # 距底边距8px
                )

    def resizeEvent(self, event):
        """窗口大小改变事件，更新绝对定位组件的位置"""
        super().resizeEvent(event)
        self.update_absolute_positions()  # 调用统一定位方法

    def showEvent(self, event):
        """组件显示事件，确保绝对定位组件位置正确（保险机制）"""
        super().showEvent(event)
        # 使用 QTimer.singleShot 延迟一帧，确保布局完成后再定位
        QTimer.singleShot(0, self.update_absolute_positions)

    def get_disabled(self):
        """获取禁用状态"""
        return self.is_disabled
    
    def on_menu_option_clicked(self, option):
        """菜单选项点击处理"""
        # 发射菜单操作信号，传递文件名和操作类型
        self.menu_clicked.emit(self.file_name, option)
    
    def on_long_press(self):
        """长按事件处理，开始拖拽"""
        if not self.is_disabled:
            self.is_long_press = True
            self.is_dragging = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            # 发射拖拽开始信号
            self.drag_started.emit(self.drag_start_pos)
            # 改变背景色表示拖拽状态
            self.background_widget.setStyleSheet("""
                background: rgba(52, 152, 219, 0.6);
                border-radius: 6px;
            """)
    
    def mousePressEvent(self, event):
        """鼠标按下事件，启动长按定时器"""
        if event.button() == Qt.MouseButton.LeftButton:
            # 检查点击是否在三点标签上
            if not self.card_edit_menu.check_dots_click(event):
                # 记录鼠标按下位置
                self.drag_start_pos = event.pos()
                # 启动长按定时器（500ms）
                self.long_press_timer.start(500)
                # 改变背景色
                self.background_widget.setStyleSheet("""
                    background: rgba(149, 165, 166, 0.3);
                    border-radius: 6px;
                """)
        super().mousePressEvent(event)
    
    def mouseMoveEvent(self, event):
        """鼠标移动事件，处理拖拽"""
        if self.is_dragging:
            # 发射拖拽移动信号
            self.drag_moved.emit(event.pos())
        super().mouseMoveEvent(event)
    
    def mouseReleaseEvent(self, event):
        """鼠标释放事件，结束拖拽或发射点击信号"""
        # 停止长按定时器
        self.long_press_timer.stop()
        
        if event.button() == Qt.MouseButton.LeftButton:
            if self.is_dragging:
                # 结束拖拽状态
                self.is_dragging = False
                self.is_long_press = False
                self.setCursor(Qt.CursorShape.PointingHandCursor)
                self.update_background_color()
                # 发射拖拽结束信号
                self.drag_ended.emit()
            else:
                # 普通点击
                self.update_background_color()
                # 检查点击是否在三点标签上
                if self.card_edit_menu.check_dots_click(event):
                    # 点击在三点标签上，显示下拉菜单
                    self.card_edit_menu.show_menu()
                else:
                    # 发射点击信号，传递文件名
                    self.clicked.emit(self.file_name)
        super().mouseReleaseEvent(event)
    

    
    def cleanup(self):
        """
        清理所有资源（增强版：标记待销毁状态 + 幂等性保护）
        """
        try:
            if getattr(self, '_is_cleanup_scheduled', False):
                return
        except RuntimeError:
            return

        try:
            self._is_cleanup_scheduled = True
        except RuntimeError:
            return

        try:
            file_name = getattr(self, 'file_name', 'unknown')

            try:
                if hasattr(self, 'clicked'):
                    self.clicked.disconnect()
            except Exception:
                pass
            try:
                if hasattr(self, 'menu_clicked'):
                    self.menu_clicked.disconnect()
            except Exception:
                pass
            try:
                if hasattr(self, 'drag_started'):
                    self.drag_started.disconnect()
            except Exception:
                pass
            try:
                if hasattr(self, 'drag_moved'):
                    self.drag_moved.disconnect()
            except Exception:
                pass
            try:
                if hasattr(self, 'drag_ended'):
                    self.drag_ended.disconnect()
            except Exception:
                pass

            try:
                if hasattr(self, 'long_press_timer') and self.long_press_timer:
                    try:
                        self.long_press_timer.stop()
                    except Exception:
                        pass
                    try:
                        self.long_press_timer.timeout.disconnect()
                    except Exception:
                        pass
                    self.long_press_timer = None
            except Exception:
                pass

            try:
                if hasattr(self, '_highlight_timer') and self._highlight_timer is not None:
                    try:
                        if hasattr(self._highlight_timer, 'stop'):
                            self._highlight_timer.stop()
                    except Exception:
                        pass
                    self._highlight_timer = None
            except Exception:
                pass

            try:
                self._cancel_opt3_blink(force=True)
            except Exception:
                pass

            try:
                if hasattr(self, 'tooltip'):
                    self.tooltip = None
            except Exception:
                pass

            try:
                if hasattr(self, 'card_edit_menu') and self.card_edit_menu:
                    try:
                        self.card_edit_menu.option_clicked.disconnect()
                    except Exception:
                        pass
                    try:
                        self.card_edit_menu.cleanup()
                    except Exception:
                        pass
                    self.card_edit_menu = None
            except Exception:
                pass

            attributes_to_clean = [
                'file_name', 'points_count', 'events_count', 'services_count',
                'dev_key', 'dev_sn', 'is_focused', 'is_disabled', 'opt',
                'is_dragging', 'is_long_press', 'drag_start_pos',
                'background_widget', 'gateway_prefix_label', 'title_row_layout',
                'file_name_label', 'dev_key_label', 'dev_sn_label',
                'points_tag', 'event_tag', 'services_tag', 'disabled_tag', 'right_layout',
                '_signal_connections'
            ]
            for attr in attributes_to_clean:
                try:
                    if hasattr(self, attr):
                        setattr(self, attr, None)
                except Exception:
                    pass

            safe_debug(f"FileCard {file_name} 资源已清理（含信号断开）")
        except Exception as e:
            safe_debug(f"清理FileCard资源时发生异常: {e}")
    
    def __del__(self):
        """
        析构函数，确保资源被清理
        """
        self.cleanup()
