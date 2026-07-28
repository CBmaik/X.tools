from PyQt6.QtWidgets import (
    QWidget, QLabel, QFormLayout, QFrame,
    QCheckBox, QSpinBox, QDoubleSpinBox, QTextEdit, QVBoxLayout,
    QHBoxLayout, QSizePolicy,
)
from components.custom_combo_box import CustomComboBox
from components.trimmed_line_edit import TrimmedLineEdit
from components.copyable_line_edit import CopyableLineEdit
from PyQt6.QtCore import Qt, pyqtSignal
import re
from utils.style_manager import global_style_manager
from utils.theme_styles import required_mark_html
from components.custom_scroll_area import CustomScrollArea
from components.common import form_field_factory as _field_factory


class FormWidget(QWidget):
    """表单控件组件，用于创建和管理样式化的表单控件"""
    
    # 信号定义
    value_changed = pyqtSignal(str, object)  # 当表单值改变时发射，参数：字段名，新值
    
    def __init__(self, parent=None):
        """初始化表单控件组件
        
        Args:
            parent: 父窗口
        """
        super().__init__(parent)
        self.parent = parent
        
        # 表单字段存储
        self.fields = {}
        self._field_labels = {}
        self.field_types = {}
        # 必填字段集合
        self.required_fields = set()
        
        # 初始化表单布局
        self.form_layout = QFormLayout()
        self.form_layout.setSpacing(10)
        self.form_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        
        self._mqtt_mode = False
        self._gateway_mode = False
        self._active_layout = None
        self.sections_layout = None
        self._scroll_content = None
    
    def configure_gateway_layout(self):
        """启用网关注册弹窗专用表单布局。"""
        self._gateway_mode = True
        self.form_layout.setLabelAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.form_layout.setSpacing(12)
        self.form_layout.setHorizontalSpacing(14)
        if self.layout() is None:
            self.setLayout(self.form_layout)

    def _field_parent(self) -> QWidget:
        """网关模式下字段挂在 FormWidget 内，避免与布局容器背景错位。"""
        if getattr(self, "_gateway_mode", False):
            return self
        return self.parent
    
    def configure_mqtt_layout(self):
        """启用 MQTT 配置页专用布局（分区卡片、左对齐标签）。"""
        self._mqtt_mode = True
        self.form_layout.setLabelAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.form_layout.setSpacing(12)
        self.form_layout.setHorizontalSpacing(16)
    
    def begin_section(self, title: str) -> QFormLayout:
        """创建 MQTT 分区卡片并返回内层表单布局。"""
        if self.sections_layout is None:
            raise RuntimeError('configure_mqtt_layout 或 create_scroll_area 须先于 begin_section 调用')
        
        card = QFrame(self._scroll_content or self.parent)
        card.setObjectName('MqttConfigSection')
        card.setStyleSheet(global_style_manager.get_style('mqtt_page', 'section_card'))
        
        card_layout = QVBoxLayout(card)
        card_layout.setSpacing(12)
        card_layout.setContentsMargins(16, 14, 16, 16)
        
        header_row = QWidget(card)
        header_row.setObjectName('MqttSectionHeaderRow')
        header_row_layout = QHBoxLayout(header_row)
        header_row_layout.setContentsMargins(0, 0, 0, 4)
        header_row_layout.setSpacing(10)

        accent = QFrame(header_row)
        accent.setObjectName('MqttSectionAccent')
        accent.setFixedWidth(3)
        accent.setFixedHeight(18)
        accent.setStyleSheet(global_style_manager.get_style('mqtt_page', 'section_accent'))
        header_row_layout.addWidget(accent, 0, Qt.AlignmentFlag.AlignVCenter)

        header = QLabel(title, header_row)
        header.setObjectName('MqttSectionHeader')
        header.setStyleSheet(global_style_manager.get_style('mqtt_page', 'section_header'))
        header_row_layout.addWidget(header, 1, Qt.AlignmentFlag.AlignVCenter)

        card_layout.addWidget(header_row)
        
        section_form = QFormLayout()
        section_form.setSpacing(12)
        section_form.setHorizontalSpacing(16)
        section_form.setLabelAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        card_layout.addLayout(section_form)
        
        self.sections_layout.addWidget(card)
        self._active_layout = section_form
        return section_form
    
    def end_section(self):
        """结束当前 MQTT 分区。"""
        self._active_layout = None
    
    def _target_form_layout(self) -> QFormLayout:
        if self._active_layout is not None:
            return self._active_layout
        return self.form_layout

    @staticmethod
    def _mqtt_form_label_color() -> str:
        from utils.theme_palette import is_app_dark

        return "rgba(255, 255, 255, 0.75)" if is_app_dark() else "#434343"

    def _build_mqtt_field_label_html(self, plain_text: str, *, required: bool = False) -> str:
        """RichText 标签须内联 color，否则 QSS 的 color 对 HTML 正文不生效。"""
        color = self._mqtt_form_label_color()
        body = f"<span style='color: {color};'>{plain_text}</span>"
        if required:
            return required_mark_html(body)
        return body

    @staticmethod
    def _parse_mqtt_label_html(html: str) -> tuple[str, bool]:
        """从 RichText 还原纯文本；用于主题切换后重建标签颜色。"""
        if not html:
            return "", False
        required = "#ff0000" in html.lower()
        plain = re.sub(r"<[^>]+>", "", html).strip()
        if plain.startswith("*"):
            plain = plain[1:].strip()
            required = True
        return plain, required

    def _refresh_mqtt_label_html(self, label: QLabel) -> None:
        plain = label.property("_mqtt_plain")
        required = bool(label.property("_mqtt_required"))
        if not plain:
            plain, parsed_required = self._parse_mqtt_label_html(label.text())
            if plain:
                required = required or parsed_required
                label.setProperty("_mqtt_plain", plain)
                label.setProperty("_mqtt_required", required)
        if plain:
            label.setText(
                self._build_mqtt_field_label_html(str(plain), required=required)
            )
    
    def create_label(self, text: str, use_mqtt_style: bool = False, **kwargs) -> QLabel:
        return _field_factory.create_label(self, text, use_mqtt_style=use_mqtt_style, **kwargs)

    def create_line_edit(
        self,
        initial_value: str = "",
        placeholder: str = "",
        password: bool = False,
        use_mqtt_style: bool = False,
        **kwargs,
    ) -> TrimmedLineEdit:
        return _field_factory.create_line_edit(
            self,
            initial_value=initial_value,
            placeholder=placeholder,
            password=password,
            use_mqtt_style=use_mqtt_style,
            **kwargs,
        )

    def create_copyable_line_edit(
        self,
        placeholder: str = "",
        readonly: bool = False,
        use_mqtt_style: bool = False,
        show_edit_button: bool = False,
        **kwargs,
    ) -> CopyableLineEdit:
        return _field_factory.create_copyable_line_edit(
            self,
            placeholder=placeholder,
            readonly=readonly,
            use_mqtt_style=use_mqtt_style,
            show_edit_button=show_edit_button,
            **kwargs,
        )

    def create_text_edit(
        self,
        initial_value: str = "",
        placeholder: str = "",
        use_mqtt_style: bool = False,
        **kwargs,
    ) -> QTextEdit:
        return _field_factory.create_text_edit(
            self,
            initial_value=initial_value,
            placeholder=placeholder,
            use_mqtt_style=use_mqtt_style,
            **kwargs,
        )

    def create_combo_box(
        self,
        options: list or dict,
        initial_value: str = "",
        editable: bool = False,
        **kwargs,
    ) -> CustomComboBox:
        return _field_factory.create_combo_box(
            self,
            options,
            initial_value=initial_value,
            editable=editable,
            **kwargs,
        )

    def create_spin_box(
        self,
        initial_value: int = 0,
        min_value: int = 0,
        max_value: int = 9999,
        **kwargs,
    ) -> QSpinBox:
        return _field_factory.create_spin_box(
            self,
            initial_value=initial_value,
            min_value=min_value,
            max_value=max_value,
            **kwargs,
        )

    def create_double_spin_box(
        self,
        initial_value: float = 0.0,
        min_value: float = 0.0,
        max_value: float = 9999.0,
        decimals: int = 2,
        **kwargs,
    ) -> QDoubleSpinBox:
        return _field_factory.create_double_spin_box(
            self,
            initial_value=initial_value,
            min_value=min_value,
            max_value=max_value,
            decimals=decimals,
            **kwargs,
        )

    def create_check_box(
        self,
        text: str = "",
        initial_checked: bool = False,
        **kwargs,
    ) -> QCheckBox:
        return _field_factory.create_check_box(
            self,
            text=text,
            initial_checked=initial_checked,
            **kwargs,
        )

    def add_field(self, 
                 field_name: str,
                 field_type: str,
                 label_text: str,
                 required: bool = False,
                 layout: QFormLayout = None,
                 max_width: int = None,
                 **kwargs) -> None:
        """添加表单字段
        
        Args:
            field_name: 字段名，用于标识字段
            field_type: 字段类型，支持：line_edit, copyable_line_edit, text_edit, combo_box, spin_box, double_spin_box, check_box
            label_text: 字段标签文本
            required: 是否为必填字段
            layout: 目标 QFormLayout（MQTT 分区）；默认使用 form_layout
            max_width: 输入控件最大宽度（适用于短字段）
            **kwargs: 字段的额外属性
        """
        target_layout = layout or self._target_form_layout()
        use_mqtt = self._mqtt_mode or layout is not None
        
        pop_keys = ('layout', 'max_width', 'use_mqtt_style', 'min_height')
        field_kwargs = {k: v for k, v in kwargs.items() if k not in pop_keys}
        min_height = kwargs.get('min_height')
        if use_mqtt:
            field_kwargs.setdefault('use_mqtt_style', True)
        
        plain_label = label_text
        # 如果是必填字段，在标签文本前添加红色星号（RichText 须内联正文颜色）
        if use_mqtt:
            label_text = self._build_mqtt_field_label_html(plain_label, required=required)
        elif required:
            label_text = required_mark_html(label_text)
        
        # 创建标签
        label = self.create_label(label_text, use_mqtt_style=use_mqtt)
        if use_mqtt:
            label.setProperty("_mqtt_plain", plain_label)
            label.setProperty("_mqtt_required", required)
        self._field_labels[field_name] = label
        
        # 创建对应类型的输入控件
        if field_type == 'line_edit':
            widget = self.create_line_edit(**field_kwargs)
            # 为ProductKey字段添加输入限制
            if field_name == 'product_key':
                # 连接textChanged信号，限制长度为5位
                def on_product_key_changed(text):
                    # 去除空格
                    text = text.strip()
                    # 限制长度为5位
                    if len(text) > 5:
                        # 截断为前5位
                        widget.blockSignals(True)
                        widget.setText(text[:5])
                        widget.blockSignals(False)
                    # 发射值改变信号
                    self._on_value_changed(field_name, widget.text())
                widget.textChanged.connect(on_product_key_changed)
            else:
                widget.textChanged.connect(lambda value, name=field_name: self._on_value_changed(name, value))
        elif field_type == 'copyable_line_edit':
            widget = self.create_copyable_line_edit(**field_kwargs)
            widget.textChanged.connect(lambda value, name=field_name: self._on_value_changed(name, value))
        elif field_type == 'text_edit':
            widget = self.create_text_edit(**field_kwargs)
            widget.textChanged.connect(lambda name=field_name: self._on_value_changed(name, widget.toPlainText()))
        elif field_type == 'combo_box':
            widget = self.create_combo_box(**field_kwargs)
            # 为combo_box添加特殊的信号处理
            def on_combo_changed(text, combo=widget, name=field_name):
                # 检查是否有映射关系
                combo_key = id(combo)
                mappings = getattr(self, '_combo_mappings', {}).get(combo_key, {})
                if text in mappings:
                    # 如果文本在映射中，使用实际值
                    actual_value = mappings[text]
                    # 更新输入框文本为实际值
                    combo.setCurrentText(actual_value)
                    # 发射实际值
                    self._on_value_changed(name, actual_value)
                else:
                    # 否则使用输入的文本
                    self._on_value_changed(name, text)
            widget.currentTextChanged.connect(on_combo_changed)
        elif field_type == 'spin_box':
            widget = self.create_spin_box(**field_kwargs)
            widget.valueChanged.connect(lambda value, name=field_name: self._on_value_changed(name, value))
        elif field_type == 'double_spin_box':
            widget = self.create_double_spin_box(**field_kwargs)
            widget.valueChanged.connect(lambda value, name=field_name: self._on_value_changed(name, value))
        elif field_type == 'check_box':
            widget = self.create_check_box(**field_kwargs)
            widget.stateChanged.connect(lambda value, name=field_name: self._on_value_changed(name, value == Qt.CheckState.Checked))
        else:
            raise ValueError(f"未知的字段类型: {field_type}")
        
        if min_height is not None and field_type == 'text_edit':
            widget.setMinimumHeight(min_height)
        
        if max_width is not None:
            widget.setMaximumWidth(max_width)
        if use_mqtt and max_width is None and field_type in ('line_edit', 'text_edit'):
            widget.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Fixed if field_type == 'line_edit' else QSizePolicy.Policy.Preferred,
            )
        
        # 存储字段信息
        self.fields[field_name] = widget
        self.field_types[field_name] = field_type
        
        # 如果是必填字段，添加到必填字段集合
        if required:
            self.required_fields.add(field_name)
        
        # 将字段添加到表单布局
        target_layout.addRow(label, widget)
    

    
    def get_value(self, field_name: str) -> object:
        """获取表单字段的值
        
        Args:
            field_name: 字段名
            
        Returns:
            字段的值
        """
        if field_name not in self.fields:
            return None
        
        widget = self.fields[field_name]
        field_type = self.field_types[field_name]
        
        if field_type in ('line_edit', 'copyable_line_edit'):
            return widget.text()
        elif field_type == 'combo_box':
            text = widget.currentText() or ""
            mappings = getattr(self, '_combo_mappings', {}).get(id(widget), {})
            if text in mappings:
                return mappings[text]
            data = widget.currentData()
            idx = widget.currentIndex()
            # 仍显示选项标签时用 itemData；已改写为真实值或自定义输入则用当前文本
            if data not in (None, "") and idx >= 0 and text == widget.itemText(idx):
                return data
            return text
        elif field_type == 'text_edit':
            return widget.toPlainText()
        elif field_type in ['spin_box', 'double_spin_box']:
            return widget.value()
        elif field_type == 'check_box':
            return widget.isChecked()
        
        return None
    
    def set_value(self, field_name: str, value: object) -> bool:
        """设置表单字段的值
        
        Args:
            field_name: 字段名
            value: 要设置的值
            
        Returns:
            设置成功返回 True，否则返回 False
        """
        if field_name not in self.fields:
            return False
        
        widget = self.fields[field_name]
        field_type = self.field_types[field_name]
        
        try:
            if field_type in ('line_edit', 'copyable_line_edit'):
                widget.setText(str(value))
            elif field_type == 'combo_box':
                # 对于combo_box，直接设置为实际值
                widget.setCurrentText(str(value))
            elif field_type == 'text_edit':
                widget.setPlainText(str(value))
            elif field_type in ['spin_box', 'double_spin_box']:
                widget.setValue(value)
            elif field_type == 'check_box':
                widget.setChecked(bool(value))
            
            return True
        except Exception as e:
            print(f"设置字段值失败: {e}")
            return False
    
    def get_all_values(self) -> dict:
        """获取所有表单字段的值
        
        Returns:
            所有字段名和值的字典
        """
        return {
            field_name: self.get_value(field_name)
            for field_name in self.fields
        }
    

    
    def clear(self) -> None:
        """清空所有表单字段的值"""
        for field_name in self.fields:
            self.set_value(field_name, '')
    

    
    def _on_value_changed(self, field_name: str, new_value: object) -> None:
        """当表单字段值改变时的回调函数
        
        Args:
            field_name: 字段名
            new_value: 新值
        """
        # 发射值改变信号
        self.value_changed.emit(field_name, new_value)
    
    def create_scroll_area(
        self,
        widget: QWidget = None,
        style_category: str = None,
        style_name: str = None,
    ) -> CustomScrollArea:
        """创建样式化的滚动区域，用于放置表单内容
        
        Args:
            widget: 要放入滚动区域的控件，如果为 None 则使用一个新的空白控件
            style_category: 样式分类（如 mqtt_page）
            style_name: 样式名称（如 scroll_area）
            
        Returns:
            样式化的CustomScrollArea实例
        """
        scroll_area = CustomScrollArea(self.parent)
        self._scroll_area = scroll_area
        
        if style_category and style_name:
            scroll_style = global_style_manager.get_style(style_category, style_name)
            if scroll_style:
                scroll_area.setStyleSheet(scroll_style)
        
        # 创建滚动区域的内容widget
        if widget is None:
            scroll_content = QWidget()
            scroll_content.setStyleSheet("background: transparent;")
            self._scroll_content = scroll_content
            scroll_layout = QVBoxLayout(scroll_content)
            scroll_layout.setSpacing(16 if self._mqtt_mode else 10)
            scroll_layout.setContentsMargins(0, 4, 0, 8)
            
            if self._mqtt_mode:
                self.sections_layout = scroll_layout
            else:
                scroll_layout.addLayout(self.form_layout)
            
            scroll_layout.addStretch(1)
            
            scroll_area.setWidget(scroll_content)
        else:
            scroll_area.setWidget(widget)
        
        return scroll_area

    def apply_theme(self) -> None:
        """主题切换后刷新表单控件样式（MQTT / 网关 / 默认 form）。"""
        if getattr(self, "_gateway_mode", False):
            self._apply_gateway_theme()
            return
        if getattr(self, "_mqtt_mode", False):
            self._apply_mqtt_theme()
            return
        self._apply_default_form_theme()

    def _apply_mqtt_theme(self) -> None:
        from PyQt6.QtWidgets import QComboBox, QFrame, QLabel, QLineEdit, QTextEdit, QWidget

        sm = global_style_manager
        root = self._scroll_content or self

        input_style = sm.get_style("mqtt_page", "mqtt_form_input")
        combo_style = sm.get_style("mqtt_page", "mqtt_form_combo")
        form_label_style = sm.get_style("mqtt_page", "mqtt_form_label")
        section_header_style = sm.get_style("mqtt_page", "section_header")

        for widget in root.findChildren(QWidget):
            if isinstance(widget, QFrame):
                name = widget.objectName()
                if name == "MqttConfigSection":
                    widget.setStyleSheet(sm.get_style("mqtt_page", "section_card"))
                elif name == "MqttSectionAccent":
                    widget.setStyleSheet(sm.get_style("mqtt_page", "section_accent"))
                elif name == "MqttSectionDivider":
                    widget.setStyleSheet(sm.get_style("mqtt_page", "section_divider"))
                elif name == "MqttActionSeparator":
                    widget.setStyleSheet(sm.get_style("mqtt_page", "action_separator"))
                continue

            if isinstance(widget, QLineEdit):
                if widget.objectName() in ("", "MqttFormInput"):
                    widget.setStyleSheet(input_style)
                continue

            if isinstance(widget, QTextEdit):
                if widget.objectName() in ("", "MqttFormInput"):
                    widget.setStyleSheet(input_style)
                continue

            if isinstance(widget, QComboBox):
                if widget.objectName() in ("", "MqttFormCombo"):
                    widget.setStyleSheet(combo_style)

        for label in root.findChildren(QLabel, "MqttSectionHeader"):
            label.setStyleSheet(section_header_style)

        for label in root.findChildren(QLabel, "MqttFormLabel"):
            label.setStyleSheet(form_label_style)
            self._refresh_mqtt_label_html(label)

        if hasattr(self, "_scroll_area") and self._scroll_area:
            scroll_style = sm.get_style("mqtt_page", "scroll_area")
            if scroll_style:
                self._scroll_area.setStyleSheet(scroll_style)

    def _apply_default_form_theme(self) -> None:
        """Refresh generic form/* fields (shared by perf and other non-MQTT forms)."""
        from PyQt6.QtWidgets import QComboBox, QLineEdit, QTextEdit

        sm = global_style_manager
        label_style = sm.get_style("form", "label")
        input_style = sm.get_style("form", "input")
        combo_style = sm.get_style("form", "combo_box") or input_style

        for label in getattr(self, "_field_labels", {}).values():
            if label is not None:
                label.setStyleSheet(label_style)

        for name, widget in self.fields.items():
            ftype = self.field_types.get(name)
            if isinstance(widget, CopyableLineEdit):
                widget.apply_theme()
                continue
            if ftype == "combo_box" or isinstance(widget, QComboBox):
                widget.setStyleSheet(combo_style)
            elif ftype in (
                "line_edit",
                "spin_box",
                "double_spin_box",
                "check_box",
                "text_edit",
            ) or isinstance(widget, (QLineEdit, QTextEdit)):
                widget.setStyleSheet(input_style)

    def _apply_gateway_theme(self) -> None:
        from PyQt6.QtWidgets import QComboBox, QLineEdit

        sm = global_style_manager
        self.setStyleSheet("background: transparent;")
        label_style = sm.get_style("gateway_dialog", "form_label")
        input_style = sm.get_style("gateway_dialog", "form_input")
        combo_style = sm.get_style("gateway_dialog", "form_combo")

        for label in getattr(self, "_field_labels", {}).values():
            if label is not None:
                label.setStyleSheet(label_style)

        for widget in self.fields.values():
            if isinstance(widget, CopyableLineEdit):
                widget.apply_theme()
            elif isinstance(widget, QComboBox):
                widget.setStyleSheet(combo_style)
            elif isinstance(widget, QLineEdit):
                widget.setStyleSheet(input_style)