from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QComboBox, QTextEdit,
    QLineEdit, QLabel, QFrame, QButtonGroup, QSizePolicy, QAbstractItemView,
)
from PyQt6.QtCore import Qt, QObject, QEvent
from components.custom_scrollbar import CustomScrollBar
from utils.logger import global_logger, debug_log  # ✅ 修复：添加全局导入（解决NameError）
from utils.style_manager import global_style_manager


class _LogToolbarComboScrollbarFilter(QObject):
    """下拉列表悬停时常显自定义滚动条。"""

    def __init__(self, vertical: CustomScrollBar, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._vertical = vertical

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Enter:
            self._vertical.set_container_has_cursor(True)
        elif event.type() == QEvent.Type.Leave:
            self._vertical.set_container_has_cursor(False)
        return False


class LogContainerUI:
    """日志容器UI管理器，负责UI创建和布局管理"""

    # 设备筛选器常量
    DISPLAY_ALL_DEVICES_TEXT = "全部设备"  # UI显示文本
    INTERNAL_ALL_VALUE = "全部"             # 内部逻辑值（保持不变）

    # 工具栏控件高度（圆角 = 高度的一半，胶囊形）
    _TOOLBAR_H = 24
    _TOOLBAR_R = 12
    _TOOLBAR_FORMAT_SEGMENT_H = 24
    _TOOLBAR_FORMAT_SEGMENT_R = 12
    _TOOLBAR_FORMAT_BTN_H = 20
    _TOOLBAR_FORMAT_BTN_R = 10

    # 日志工具栏内「✕」类小按钮（搜索清空、设备筛选重置）样式见 mqtt_page / log_clear_chip

    def __init__(self):
        """初始化UI管理器"""
        pass

    @staticmethod
    def _log_style(name: str, default: str = "") -> str:
        return global_style_manager.get_style("mqtt_page", name, default)

    @classmethod
    def log_text_edit_stylesheet(cls) -> str:
        # 滚动条由 CustomScrollBar 绘制，不再叠加 QSS 原生滚动条样式
        return cls._log_style("log_text_edit")

    @staticmethod
    def _is_widget_alive(widget) -> bool:
        if widget is None:
            return False
        try:
            from sip import isdeleted
            return not isdeleted(widget)
        except ImportError:
            pass
        try:
            widget.testAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
            return True
        except (RuntimeError, AttributeError):
            return False

    @classmethod
    def _safe_set_stylesheet(cls, widget, style: str) -> None:
        if not widget or not style or not cls._is_widget_alive(widget):
            return
        try:
            widget.setStyleSheet(style)
        except RuntimeError:
            pass

    @classmethod
    def _resolve_log_toolbar_divider(cls, page_data: dict):
        divider = page_data.get("log_toolbar_divider")
        if cls._is_widget_alive(divider):
            return divider

        page_data.pop("log_toolbar_divider", None)
        log_container = page_data.get("log_container")
        if not cls._is_widget_alive(log_container):
            return None

        divider = log_container.findChild(QFrame, "MqttLogToolbarDivider")
        if divider is not None:
            page_data["log_toolbar_divider"] = divider
        return divider

    @classmethod
    def apply_theme(cls, page_data: dict) -> None:
        """切换主题后刷新日志容器及工具栏控件样式。"""
        if not page_data or not isinstance(page_data, dict):
            return

        log_container = page_data.get("log_container")
        if cls._is_widget_alive(log_container):
            cls._safe_set_stylesheet(log_container, cls._log_style("log_container"))
        else:
            page_data.pop("log_container", None)

        toolbar = page_data.get("toolbar")
        if cls._is_widget_alive(toolbar):
            cls._safe_set_stylesheet(toolbar, cls._log_style("log_toolbar"))

        toolbar_divider = cls._resolve_log_toolbar_divider(page_data)
        if toolbar_divider is not None:
            cls._safe_set_stylesheet(toolbar_divider, cls._log_style("log_toolbar_hdivider"))

        combo_style = cls._log_style("log_toolbar_combo")
        for key in ("log_filter_combo", "search_filter_combo"):
            combo = page_data.get(key)
            if combo_style:
                cls._safe_set_stylesheet(combo, combo_style)
            cls._refresh_toolbar_combo_scrollbar(combo)

        badge_style = cls._log_style("log_count_badge")
        log_count_label = page_data.get("log_count_label")
        if badge_style:
            cls._safe_set_stylesheet(log_count_label, badge_style)

        search_style = cls._log_style("log_search_line")
        search_box = page_data.get("search_box")
        if search_style:
            cls._safe_set_stylesheet(search_box, search_style)

        chip_style = cls._log_style("log_clear_chip")
        for key in ("search_filter_reset_btn", "search_clear_btn"):
            btn = page_data.get(key)
            if chip_style:
                cls._safe_set_stylesheet(btn, chip_style)

        icon_style = cls._log_style("log_icon_btn")
        clear_btn = page_data.get("clear_btn")
        if icon_style:
            cls._safe_set_stylesheet(clear_btn, icon_style)

        log_editor = page_data.get("log_editor")
        if cls._is_widget_alive(log_editor):
            if hasattr(log_editor, "apply_theme"):
                try:
                    log_editor.apply_theme()
                except RuntimeError:
                    pass
            else:
                cls._safe_set_stylesheet(log_editor, cls.log_text_edit_stylesheet())
                from utils.log.ui.log_scrollbar_helper import refresh_log_scrollbar

                refresh_log_scrollbar(log_editor)

        virtual_list = page_data.get("virtual_log_list")
        if (
            virtual_list is not log_editor
            and cls._is_widget_alive(virtual_list)
            and hasattr(virtual_list, "apply_theme")
        ):
            try:
                virtual_list.apply_theme()
            except RuntimeError:
                pass

    def _toolbar_divider(self, parent: QWidget) -> QFrame:
        divider = QFrame(parent)
        divider.setFixedWidth(1)
        divider.setFixedHeight(self._TOOLBAR_H)
        divider.setStyleSheet(self._log_style("log_toolbar_vdivider"))
        return divider

    def create_log_container(self, tab_container, page_data):
        """
        创建日志容器
        
        Args:
            tab_container: 页签容器
            page_data: 页签数据字典
            
        Returns:
            QWidget: 日志容器
        """
        # 创建log容器（背景色不变，仅顶部分隔线区分主内容区）
        log_container = QWidget(tab_container)
        log_container.setObjectName("MqttLogContainer")
        log_container.setStyleSheet(self._log_style("log_container"))
        log_layout = QVBoxLayout(log_container)
        log_layout.setContentsMargins(0, 0, 0, 0)
        log_layout.setSpacing(0)

        # 创建顶部工具栏
        toolbar = self._create_toolbar(log_container, page_data)
        log_layout.addWidget(toolbar)

        toolbar_divider = QFrame(log_container)
        toolbar_divider.setObjectName("MqttLogToolbarDivider")
        toolbar_divider.setFixedHeight(1)
        toolbar_divider.setStyleSheet(self._log_style("log_toolbar_hdivider"))
        log_layout.addWidget(toolbar_divider)
        page_data["log_toolbar_divider"] = toolbar_divider
        
        # 创建日志显示组件
        log_text_edit = self._create_log_display(log_container, page_data)
        log_layout.addWidget(log_text_edit)
        
        # 保存引用
        page_data['log_container'] = log_container
        page_data['toolbar'] = toolbar  # 保存工具栏引用
        page_data['log_text_edit'] = log_text_edit
        # 初始化容器显示状态
        page_data['is_log_container_visible'] = False
        
        return log_container
    
    def _create_toolbar(self, log_container, page_data):
        """
        创建日志工具栏
        
        Args:
            log_container: 日志容器
            page_data: 页签数据字典
            
        Returns:
            QWidget: 工具栏
        """
        toolbar = QWidget(log_container)
        toolbar.setObjectName("MqttLogToolbar")
        toolbar.setStyleSheet(self._log_style("log_toolbar"))
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(12, 9, 12, 9)
        toolbar_layout.setSpacing(8)
        toolbar_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        log_filter_combo = self._create_log_filter_combo(toolbar, page_data)
        toolbar_layout.addWidget(log_filter_combo)
        toolbar_layout.addWidget(self._toolbar_divider(toolbar))

        log_count_label = self._create_log_count_label(toolbar)
        toolbar_layout.addWidget(log_count_label)
        toolbar_layout.addStretch(1)

        search_filter_combo = self._create_search_filter_combo(toolbar, page_data)
        toolbar_layout.addWidget(search_filter_combo)

        search_filter_reset_btn = self._create_search_filter_reset_button(toolbar, page_data)
        toolbar_layout.addWidget(search_filter_reset_btn)

        search_box = self._create_search_box(toolbar, page_data)
        toolbar_layout.addWidget(search_box)

        search_clear_btn = self._create_search_clear_button(toolbar, page_data)
        toolbar_layout.addWidget(search_clear_btn)

        toolbar_layout.addWidget(self._toolbar_divider(toolbar))
        clear_btn = self._create_clear_button(toolbar, page_data)
        toolbar_layout.addWidget(clear_btn)

        page_data['log_filter_combo'] = log_filter_combo
        page_data['search_filter_combo'] = search_filter_combo
        page_data['search_filter_reset_btn'] = search_filter_reset_btn
        page_data['log_count_label'] = log_count_label
        page_data['search_box'] = search_box
        page_data['search_clear_btn'] = search_clear_btn
        page_data['clear_btn'] = clear_btn

        self.sync_device_filter_reset_btn_size(page_data)
        self.update_search_filter_reset_btn_visibility(page_data)

        return toolbar
    
    def _create_log_filter_combo(self, toolbar, page_data):
        """
        创建日志类型过滤器下拉框
        
        Args:
            toolbar: 工具栏
            page_data: 页签数据字典
            
        Returns:
            QComboBox: 过滤器下拉框
        """
        log_filter_combo = QComboBox(toolbar)
        self._configure_toolbar_combo(log_filter_combo)
        log_filter_combo.setMinimumWidth(96)
        # 设置手形光标
        log_filter_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # 添加下拉选项
        log_filter_combo.addItems(["全部日志", "发布日志", "订阅日志"])
        
        # 初始化日志类型
        page_data['current_log_type'] = "全部日志"
        
        return log_filter_combo

    def _configure_toolbar_combo(self, combo: QComboBox) -> None:
        """统一日志工具栏下拉框尺寸，避免 QSS padding 撑高控件。"""
        combo.setObjectName("MqttLogToolbarCombo")
        combo.setFixedHeight(self._TOOLBAR_H)
        combo.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        combo_style = self._log_style("log_toolbar_combo")
        if combo_style:
            combo.setStyleSheet(combo_style)
        self._install_toolbar_combo_scrollbar(combo)

    @classmethod
    def _install_toolbar_combo_scrollbar(cls, combo: QComboBox | None) -> None:
        """为工具栏下拉列表替换为项目 CustomScrollBar。"""
        if not cls._is_widget_alive(combo):
            return
        if getattr(combo, "_log_toolbar_v_scroll", None) is not None:
            cls._refresh_toolbar_combo_scrollbar(combo)
            return

        view = combo.view()
        if view is None:
            return

        view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)

        vbar = CustomScrollBar(Qt.Orientation.Vertical, view)
        view.setVerticalScrollBar(vbar)
        combo._log_toolbar_v_scroll = vbar  # type: ignore[attr-defined]

        hover_filter = _LogToolbarComboScrollbarFilter(vbar, view)
        combo._log_toolbar_scroll_filter = hover_filter  # type: ignore[attr-defined]
        viewport = view.viewport()
        if viewport is not None:
            viewport.installEventFilter(hover_filter)

    @classmethod
    def _refresh_toolbar_combo_scrollbar(cls, combo: QComboBox | None) -> None:
        if not cls._is_widget_alive(combo):
            return
        vbar = getattr(combo, "_log_toolbar_v_scroll", None)
        if vbar is not None and hasattr(vbar, "apply_theme"):
            try:
                vbar.apply_theme()
            except RuntimeError:
                pass
    
    def _create_search_filter_combo(self, toolbar, page_data):
        """
        创建搜索过滤器下拉菜单（样式与搜索框一致，动态显示设备devKey）

        Args:
            toolbar: 工具栏
            page_data: 页签数据字典（包含main_window等引用）

        Returns:
            QComboBox: 搜索过滤器下拉框
        """
        search_filter_combo = QComboBox(toolbar)

        # 🆕 优化：使用自适应宽度策略
        search_filter_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents
        )

        # 设置合理的尺寸约束
        search_filter_combo.setMinimumWidth(120)   # 最小宽度：确保"全部设备"+箭头能完整显示
        search_filter_combo.setMaximumWidth(250)   # 最大宽度：防止过长时占用过多空间
        self._configure_toolbar_combo(search_filter_combo)
        # 设置手形光标
        search_filter_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        search_filter_combo.setToolTip("按设备筛选")

        # 动态获取设备信息（名称列表 + 映射字典）
        device_names, name_to_devkey_map = self._get_device_info(page_data)

        # 保存映射字典到page_data供事件处理使用
        page_data['device_name_to_devkey'] = name_to_devkey_map

        # 构建下拉选项："全部设备" + 所有设备名称
        options = [self.DISPLAY_ALL_DEVICES_TEXT] + device_names if device_names else [self.DISPLAY_ALL_DEVICES_TEXT]
        search_filter_combo.addItems(options)

        # 🆕 新增：初始化时计算并设置最优宽度
        self._optimize_combo_width(search_filter_combo, options)

        # 初始化搜索过滤器（内部存储仍使用"全部"）
        page_data['current_search_filter'] = self.INTERNAL_ALL_VALUE

        return search_filter_combo

    def _get_device_info(self, page_data):
        """
        ✅ 减法优化：统一的设备信息获取入口（合并原3个重复方法）

        Args:
            page_data: 页签数据字典

        Returns:
            tuple: (device_names_list, name_to_devkey_dict)
        """
        try:
            # 提取设备信息
            names, mapping = self._extract_device_items(page_data)

            if not mapping:
                return [], {}

            global_logger.debug(f"_get_device_info: 成功获取{len(names)}个设备信息")
            return names, mapping

        except Exception as e:
            global_logger.warning(f"获取设备信息失败: {e}")
            return [], {}

    def _extract_device_items(self, page_data):
        """
        ✅ 新增：核心设备数据提取逻辑（从file_card_list.items中提取）

        Returns:
            tuple: (device_names_list, name_to_devkey_dict)
        """
        # 安全检查
        if not page_data or not isinstance(page_data, dict):
            return [], {}

        main_window = page_data.get('main_window')
        if not main_window or not hasattr(main_window, 'left_container_manager'):
            return [], {}

        file_card_list = main_window.left_container_manager.file_card_list
        if not file_card_list or not hasattr(file_card_list, 'items') or not file_card_list.items:
            return [], {}

        # 核心提取逻辑（只执行一次）
        device_names = []
        name_to_devkey_map = {}
        seen_names = set()

        for item in file_card_list.items:
            if item and len(item) > 4:
                raw_file_name = str(item[0]).strip() if item[0] else ""
                dev_key = str(item[4]).strip() if item[4] else ""

                if raw_file_name and dev_key:
                    display_name = self._remove_file_extension(raw_file_name)

                    if display_name not in seen_names:
                        device_names.append(display_name)
                        name_to_devkey_map[display_name] = dev_key
                        seen_names.add(display_name)

        return device_names, name_to_devkey_map

    def _remove_file_extension(self, file_name):
        """去除文件名的扩展名（如 .db）"""
        if not file_name:
            return ""
        import os
        name_without_ext = os.path.splitext(file_name)[0]
        return name_without_ext if name_without_ext else file_name

    def _find_device_name_by_devkey(self, dev_key, name_to_devkey_map):
        """根据devKey反向查找设备名称"""
        if not dev_key or not name_to_devkey_map:
            return None
        for name, key in name_to_devkey_map.items():
            if key == dev_key:
                return name
        return None

    def _get_device_dev_keys(self, page_data):
        """
        ✅ 减法优化：轻量级包装器（复用_get_device_info）

        Returns:
            list: devKey字符串列表
        """
        _, mapping = self._get_device_info(page_data)
        return list(mapping.values()) if mapping else []

    def update_search_filter_options(self, page_data):
        """
        更新搜索过滤器下拉选项（供外部调用）

        当设备列表变化时调用此方法，实现逻辑闭环

        Args:
            page_data: 页签数据字典
        """
        try:
            # 获取下拉组件
            search_filter_combo = page_data.get('search_filter_combo')
            if not search_filter_combo:
                return

            # 记录当前选中项（可能是设备名称或devKey）
            current_text = search_filter_combo.currentText()
            current_filter_value = page_data.get('current_search_filter', '全部')

            # 获取新的设备信息（名称列表 + 映射字典）
            new_device_names, new_name_to_devkey_map = self._get_device_info(page_data)

            # 更新映射字典到page_data
            page_data['device_name_to_devkey'] = new_name_to_devkey_map

            # 构建新选项列表（使用设备名称）
            new_options = [self.DISPLAY_ALL_DEVICES_TEXT] + new_device_names if new_device_names else [self.DISPLAY_ALL_DEVICES_TEXT]

            # 阻止信号（避免触发不必要的回调）
            search_filter_combo.blockSignals(True)

            try:
                # 清空并重新填充选项
                search_filter_combo.clear()
                search_filter_combo.addItems(new_options)

                # 智能恢复之前的选择状态
                if current_text == self.DISPLAY_ALL_DEVICES_TEXT or current_filter_value == self.INTERNAL_ALL_VALUE:
                    # 之前选中的是"全部设备"
                    search_filter_combo.setCurrentIndex(0)
                elif current_filter_value in new_name_to_devkey_map.values():
                    # 当前current_search_filter存储的是devKey，需要反向查找设备名称
                    device_name = self._find_device_name_by_devkey(current_filter_value, new_name_to_devkey_map)
                    if device_name and device_name in new_options:
                        search_filter_combo.setCurrentText(device_name)
                        debug_log(f"恢复选中状态: devKey {current_filter_value} → 设备名称 {device_name}")
                    else:
                        search_filter_combo.setCurrentIndex(0)  # 找不到则默认"全部设备"
                elif current_text in new_options:
                    # 正常情况：当前选中的是设备名称且仍在列表中
                    search_filter_combo.setCurrentText(current_text)
                else:
                    # 兜底：默认选择"全部设备"
                    search_filter_combo.setCurrentIndex(0)
            finally:
                # 恢复信号
                search_filter_combo.blockSignals(False)

            # 🆕 新增：选项更新后重新优化宽度
            self._optimize_combo_width(search_filter_combo, new_options)

            self.sync_device_filter_reset_btn_size(page_data)
            self.update_search_filter_reset_btn_visibility(page_data)

            debug_log(f"搜索过滤器选项已更新: {len(new_options)}项")

        except Exception as e:
            global_logger.warning(f"更新搜索过滤器失败: {e}")

    def _device_filter_combo_height(self, combo: QComboBox | None = None) -> int:
        """设备下拉框有效高度（与工具栏胶囊控件一致）。"""
        if combo is not None:
            h = combo.height() or combo.minimumHeight() or combo.sizeHint().height()
            if h > 0:
                return int(h)
        return self._TOOLBAR_H

    def sync_device_filter_reset_btn_size(self, page_data) -> None:
        """清除按钮宽高 = 设备下拉框高度，圆角为高度一半（样式表内已设）。"""
        btn = page_data.get("search_filter_reset_btn")
        combo = page_data.get("search_filter_combo")
        if btn is None or combo is None:
            return
        side = self._device_filter_combo_height(combo)
        btn.setFixedSize(side, side)

    def update_search_filter_reset_btn_visibility(self, page_data):
        """设备筛选为「全部设备」时隐藏重置按钮，否则显示。"""
        btn = page_data.get('search_filter_reset_btn')
        combo = page_data.get('search_filter_combo')
        if not btn or not combo:
            return
        self.sync_device_filter_reset_btn_size(page_data)
        btn.setVisible(combo.currentText() != self.DISPLAY_ALL_DEVICES_TEXT)

    def _create_search_filter_reset_button(self, toolbar, page_data):
        """
        设备筛选下拉框右侧的重置按钮（样式见 mqtt_page / log_clear_chip）。

        仅在选择具体设备时显示，点击后恢复为「全部设备」。
        """
        btn = QPushButton("×", toolbar)
        btn.setObjectName("MqttLogDeviceFilterResetBtn")
        btn.setVisible(False)
        side = self._TOOLBAR_H
        btn.setFixedSize(side, side)
        chip_style = self._log_style("log_clear_chip")
        if chip_style:
            btn.setStyleSheet(chip_style)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip("重置为全部设备")
        return btn

    def _optimize_combo_width(self, combo_box, options):
        """
        优化QComboBox的宽度，使其完美适配内容

        基于字体度量精确计算文本像素宽度，确保所有选项都能完整显示

        Args:
            combo_box: QComboBox实例
            options: 选项列表
        """
        try:
            if not options:
                return

            # 使用字体度量计算文本宽度
            font_metrics = combo_box.fontMetrics()

            max_width = 0
            for text in options:
                # 计算文本像素宽度
                text_width = font_metrics.horizontalAdvance(text)
                if text_width > max_width:
                    max_width = text_width

            # 加上内边距和下拉箭头的空间
            # padding: 左右各10px (来自样式表的padding: 0 10px)
            # dropdown_arrow: 约20px (来自样式表width: 20px)
            # extra_padding: 额外8px的视觉缓冲
            optimal_width = max_width + 20 + 20 + 8  # text + padding*2 + arrow + buffer

            # 应用计算的宽度（确保在min-max范围内）
            current_min = combo_box.minimumWidth()
            current_max = combo_box.maximumWidth()

            final_width = max(current_min, min(optimal_width, current_max))

            # 设置固定宽度（避免频繁resize）
            combo_box.setFixedWidth(final_width)

            debug_log(f"下拉框宽度优化: {final_width}px (基于{len(options)}个选项)")

        except Exception as e:
            global_logger.warning(f"优化下拉框宽度失败: {e}")

    def _create_log_count_label(self, toolbar):
        """
        创建日志数量标签
        
        Args:
            toolbar: 工具栏
            
        Returns:
            QLabel: 日志数量标签
        """
        log_count_label = QLabel("日志: 0 条", toolbar)
        log_count_label.setObjectName("MqttLogCountBadge")
        log_count_label.setFixedHeight(self._TOOLBAR_H)
        log_count_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter
        )
        badge_style = self._log_style("log_count_badge")
        if badge_style:
            log_count_label.setStyleSheet(badge_style)
        log_count_label.setToolTip("当前显示的日志条数")
        
        return log_count_label
    
    def _create_search_box(self, toolbar, page_data):
        """
        创建日志搜索框
        
        Args:
            toolbar: 工具栏
            page_data: 页签数据字典
            
        Returns:
            QLineEdit: 搜索框
        """
        search_box = QLineEdit(toolbar)
        search_box.setObjectName("MqttLogSearchLine")
        search_box.setPlaceholderText("搜索日志内容… (F3 下一处)")
        search_box.setFixedHeight(self._TOOLBAR_H)
        search_style = self._log_style("log_search_line")
        if search_style:
            search_box.setStyleSheet(search_style)
        # 设置文本光标
        search_box.setCursor(Qt.CursorShape.IBeamCursor)
        
        # 初始化搜索关键词
        page_data['current_search_keyword'] = ""
        
        return search_box
    
    def _create_search_clear_button(self, toolbar, page_data):
        """
        创建搜索清除按钮
        
        Args:
            toolbar: 工具栏
            page_data: 页签数据字典
            
        Returns:
            QPushButton: 搜索清除按钮
        """
        search_clear_btn = QPushButton("×", toolbar)
        search_clear_btn.setFixedSize(self._TOOLBAR_H, self._TOOLBAR_H)
        search_clear_btn.setVisible(False)
        chip_style = self._log_style("log_clear_chip")
        if chip_style:
            search_clear_btn.setStyleSheet(chip_style)
        # 设置手形光标
        search_clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        search_clear_btn.setToolTip("清空搜索")
        
        return search_clear_btn
    
    def _create_clear_button(self, toolbar, page_data):
        """
        创建清除日志按钮
        
        Args:
            toolbar: 工具栏
            page_data: 页签数据字典
            
        Returns:
            QPushButton: 清除按钮
        """
        clear_btn = QPushButton("🗑", toolbar)
        clear_btn.setObjectName("MqttLogIconBtn")
        clear_btn.setFixedSize(self._TOOLBAR_H, self._TOOLBAR_H)
        icon_style = self._log_style("log_icon_btn")
        if icon_style:
            clear_btn.setStyleSheet(icon_style)
        # 设置手形光标
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.setToolTip("清除日志")
        
        return clear_btn
    
    def _create_log_display(self, log_container, page_data):
        """创建 VirtualLogList 作为唯一日志展示组件。"""
        from components.log.qt_virtual_log_list import VirtualLogList

        virtual_list = VirtualLogList(log_container, buffer_size=5)
        virtual_list.bind_page_data(page_data)
        page_data["virtual_log_list"] = virtual_list
        page_data["log_editor"] = virtual_list
        page_data["log_text_edit"] = virtual_list.scroll_area
        return virtual_list