import math
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QSizePolicy
from components.trimmed_line_edit import TrimmedLineEdit
from PyQt6.QtCore import Qt
from utils.style_manager import global_style_manager
from components.custom_button import CustomButton
from components.toggle_switch import ToggleSwitch
from utils.theme_palette import is_app_dark, text_primary


def _input_error_style() -> str:
    from utils.glass_styles import glass_inset_background

    bg = glass_inset_background(dark=True) if is_app_dark() else "rgba(255, 255, 255, 0.98)"
    return (
        f"background: {bg}; color: {text_primary()}; border: 2px solid #e74c3c; "
        "border-radius: 8px; padding: 5px;"
    )


class PublishControlEdit(QWidget):
    """发布控制编辑模式组件"""

    _EDIT_ACTION_BTN_W = 80
    _EDIT_ACTION_BTN_H = 36
    
    def __init__(self, parent=None, on_save=None, on_cancel=None):
        super().__init__(parent)
        self.parent = parent
        self.on_save = on_save
        self.on_cancel = on_cancel
        
        self._validation_errors = {}
        
        self.init_ui()
    
    def init_ui(self):
        """初始化编辑模式UI组件"""
        self.edit_fields_container = QWidget(self)
        self.edit_fields_container.setFixedHeight(126)
        self.edit_fields_container.setStyleSheet("background: transparent;")
        
        self.edit_fields_layout = QVBoxLayout(self.edit_fields_container)
        self.edit_fields_layout.setSpacing(8)
        self.edit_fields_layout.setContentsMargins(0, 0, 0, 0)
        
        label_style = global_style_manager.get_style('publish_control', 'edit_field_label')
        input_style = global_style_manager.get_style('publish_control', 'field_input')
        self.label_style = label_style
        self._disabled_input_style = global_style_manager.get_style(
            'publish_control', 'field_input_disabled'
        )
        
        edit_row1_layout = QHBoxLayout()
        edit_row1_layout.setSpacing(12)
        edit_row1_layout.setContentsMargins(12, 0, 12, 0)
        
        interval_layout = QHBoxLayout()
        interval_layout.setSpacing(4)
        interval_label = QLabel("间隔：")
        interval_label.setStyleSheet(label_style)
        interval_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        interval_layout.addWidget(interval_label)
        self.input_interval = TrimmedLineEdit()
        self.input_interval.setStyleSheet(input_style)
        self.input_normal_style = input_style
        self.input_interval.setPlaceholderText("1-86400")
        self.input_interval.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.input_interval.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.input_interval.textChanged.connect(self._validate_all)
        interval_layout.addWidget(self.input_interval)
        edit_row1_layout.addLayout(interval_layout, 1)
        
        start_value_layout = QHBoxLayout()
        start_value_layout.setSpacing(4)
        start_value_label = QLabel("起始值：")
        start_value_label.setStyleSheet(label_style)
        start_value_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        start_value_layout.addWidget(start_value_label)
        self.input_incremental_value = TrimmedLineEdit()
        self.input_incremental_value.setStyleSheet(input_style)
        self.input_incremental_value.setPlaceholderText("如：1")
        self.input_incremental_value.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.input_incremental_value.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.input_incremental_value.textChanged.connect(self._validate_all)
        start_value_layout.addWidget(self.input_incremental_value)
        edit_row1_layout.addLayout(start_value_layout, 1)
        
        self.edit_fields_layout.addLayout(edit_row1_layout)
        
        edit_row2_layout = QHBoxLayout()
        edit_row2_layout.setSpacing(12)
        edit_row2_layout.setContentsMargins(12, 0, 12, 0)
        
        step_layout = QHBoxLayout()
        step_layout.setSpacing(4)
        step_label = QLabel("步长：")
        step_label.setStyleSheet(label_style)
        step_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        step_layout.addWidget(step_label)
        self.input_step_size = TrimmedLineEdit()
        self.input_step_size.setStyleSheet(input_style)
        self.input_step_size.setPlaceholderText("如：0.1")
        self.input_step_size.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.input_step_size.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.input_step_size.textChanged.connect(self._validate_all)
        step_layout.addWidget(self.input_step_size)
        edit_row2_layout.addLayout(step_layout, 1)
        
        decimal_layout = QHBoxLayout()
        decimal_layout.setSpacing(4)
        decimal_label = QLabel("小数位：")
        decimal_label.setStyleSheet(label_style)
        decimal_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        decimal_layout.addWidget(decimal_label)
        self.input_decimal_place = TrimmedLineEdit()
        self.input_decimal_place.setStyleSheet(input_style)
        self.input_decimal_place.setPlaceholderText("0-10")
        self.input_decimal_place.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.input_decimal_place.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.input_decimal_place.textChanged.connect(self._validate_all)
        decimal_layout.addWidget(self.input_decimal_place)
        edit_row2_layout.addLayout(decimal_layout, 1)
        
        self.edit_fields_layout.addLayout(edit_row2_layout)
        
        edit_row3_layout = QHBoxLayout()
        edit_row3_layout.setSpacing(12)
        edit_row3_layout.setContentsMargins(12, 0, 12, 0)
        
        self.whole_minute_layout = QHBoxLayout()
        self.whole_minute_layout.setSpacing(4)
        self.whole_minute_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.whole_minute_layout.setContentsMargins(0, 0, 0, 0)
        
        self.whole_minute_label = QLabel("整分钟:")
        self.whole_minute_label.setStyleSheet(label_style)
        self.whole_minute_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.whole_minute_layout.addWidget(self.whole_minute_label)
        
        self.input_whole_minute = ToggleSwitch()
        self.input_whole_minute.setFixedSize(38, 22)
        self.whole_minute_layout.addWidget(self.input_whole_minute)
        self.whole_minute_layout.addStretch(1)
        
        edit_row3_layout.addLayout(self.whole_minute_layout, 1)
        
        self.mode_display_label = QLabel("", self.edit_fields_container)
        self.mode_display_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        edit_row3_layout.addWidget(self.mode_display_label, 1)
        
        self.edit_fields_layout.addLayout(edit_row3_layout)
        
        self.edit_bottom_container = QWidget(self)
        self.edit_bottom_container.setFixedHeight(60)
        self.edit_bottom_container.setStyleSheet("background: transparent;")
        
        self.edit_bottom_layout = QHBoxLayout(self.edit_bottom_container)
        self.edit_bottom_layout.setSpacing(10)
        self.edit_bottom_layout.setContentsMargins(12, 8, 12, 12)
        self.edit_bottom_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        
        self.edit_bottom_layout.addStretch(1)
        
        self.cancel_btn = CustomButton(
            self.edit_bottom_container,
            "取消",
            "publish_control",
            "edit_cancel_btn",
        )
        self.cancel_btn.setFixedSize(self._EDIT_ACTION_BTN_W, self._EDIT_ACTION_BTN_H)
        self.cancel_btn.clicked.connect(self.on_cancel_clicked)
        self.edit_bottom_layout.addWidget(self.cancel_btn)
        
        self.save_btn = CustomButton(
            self.edit_bottom_container,
            "保存",
            "publish_control",
            "edit_save_btn",
        )
        self.save_btn.setFixedSize(self._EDIT_ACTION_BTN_W, self._EDIT_ACTION_BTN_H)
        self.save_btn.clicked.connect(self.on_save_clicked)
        self.edit_bottom_layout.addWidget(self.save_btn)
    
    def _validate_interval(self, text):
        """验证间隔输入：正整数，范围1-86400"""
        if not text:
            return False
        try:
            val = int(text)
            return 1 <= val <= 86400
        except ValueError:
            return False
    
    def _validate_decimal_place(self, text):
        """验证小数位输入：非负整数，范围0-10"""
        if not text:
            return False
        try:
            val = int(text)
            return 0 <= val <= 10
        except ValueError:
            return False
    
    def _validate_numeric(self, text):
        """验证数值输入：必须为数字"""
        if not text:
            return False
        try:
            float(text)
            return True
        except ValueError:
            return False
    
    def _validate_all(self):
        """验证所有输入框，更新样式和保存按钮状态"""
        errors = {}
        
        current_publish_mode = None
        if self.parent and hasattr(self.parent, 'core'):
            current_publish_mode = self.parent.core.get_publish_mode()
        
        if current_publish_mode != "自动":
            interval_text = self.input_interval.text().strip()
            if not self._validate_interval(interval_text):
                errors['interval'] = True
                self.input_interval.setStyleSheet(_input_error_style())
            else:
                self.input_interval.setStyleSheet(self.input_normal_style)
        elif not self.input_interval.isEnabled():
            self.input_interval.setStyleSheet(self._disabled_input_style)
        
        start_value_text = self.input_incremental_value.text().strip()
        if not self._validate_numeric(start_value_text):
            errors['incremental_value'] = True
            self.input_incremental_value.setStyleSheet(_input_error_style())
        else:
            self.input_incremental_value.setStyleSheet(self.input_normal_style)
        
        step_text = self.input_step_size.text().strip()
        if not self._validate_numeric(step_text):
            errors['step_size'] = True
            self.input_step_size.setStyleSheet(_input_error_style())
        else:
            self.input_step_size.setStyleSheet(self.input_normal_style)
        
        decimal_text = self.input_decimal_place.text().strip()
        if not self._validate_decimal_place(decimal_text):
            errors['decimal_place'] = True
            self.input_decimal_place.setStyleSheet(_input_error_style())
        else:
            self.input_decimal_place.setStyleSheet(self.input_normal_style)
        
        self._validation_errors = errors
        self.save_btn.setEnabled(len(errors) == 0)
    
    def on_cancel_clicked(self):
        """取消按钮点击事件处理"""
        if self.on_cancel:
            self.on_cancel()
    
    def on_save_clicked(self):
        """保存按钮点击事件处理"""
        if self._validation_errors:
            return
        
        current_publish_mode = None
        if self.parent and hasattr(self.parent, 'core'):
            current_publish_mode = self.parent.core.get_publish_mode()
        
        if current_publish_mode == "自动":
            original_interval = "60"
            interval = "60"
        else:
            original_interval = self.input_interval.text().strip()
            interval = original_interval
        
        decimal_place = self.input_decimal_place.text().strip()
        incremental_value = self.input_incremental_value.text().strip()
        step_size = self.input_step_size.text().strip()
        whole_minute = self.input_whole_minute.is_on
        
        correction_info = None
        
        if current_publish_mode == "自动":
            whole_minute = False
        
        if whole_minute and current_publish_mode != "自动":
            try:
                interval_int = int(interval) if interval else 60
                corrected = math.ceil(interval_int / 60) * 60
                corrected_interval = str(max(corrected, 60))
                
                if corrected_interval != interval:
                    interval = corrected_interval
                    correction_info = {
                        'original': original_interval,
                        'corrected': interval
                    }
            except ValueError:
                interval = '60'
                if original_interval:
                    correction_info = {
                        'original': original_interval,
                        'corrected': interval
                    }
        
        if self.on_save:
            self.on_save({
                'publish_mode': current_publish_mode,
                'interval': interval,
                'decimal_place': decimal_place,
                'incremental_value': incremental_value,
                'step_size': step_size,
                'whole_minute': whole_minute,
                'correction_info': correction_info
            })
    
    def set_field_data(self, field_data):
        """设置字段数据到输入框"""
        publish_mode = field_data.get('publish_mode', '自动')
        
        if publish_mode == "自动":
            self.input_interval.setText("上报策略")
            self.input_interval.setEnabled(False)
            self.input_interval.setStyleSheet(self._disabled_input_style)
        else:
            self.input_interval.setText(str(field_data['interval']))
            self.input_interval.setEnabled(True)
            self.input_interval.setStyleSheet(self.input_normal_style)
        
        self.input_decimal_place.setText(str(field_data.get('decimal_place', '2')))
        self.input_incremental_value.setText(str(field_data.get('incremental_value', '1')))
        self.input_step_size.setText(str(field_data.get('step_size', '0.1')))
        self.input_whole_minute.is_on = field_data.get('whole_minute', False)
        
        if publish_mode == "自动":
            from utils.theme_styles import publish_mode_auto_stylesheet

            self.mode_display_label.setStyleSheet(publish_mode_auto_stylesheet())
        else:
            from utils.theme_styles import publish_mode_manual_stylesheet

            self.mode_display_label.setStyleSheet(publish_mode_manual_stylesheet())
        self.mode_display_label.setText(f"模式：{publish_mode}")
        
        self._validation_errors = {}
        self.save_btn.setEnabled(True)
    
    def update_minute_visibility(self, publish_mode):
        """根据发布模式更新整分钟控件的可见性"""
        is_visible = (publish_mode == "手动")
        self.whole_minute_label.setVisible(is_visible)
        self.input_whole_minute.setVisible(is_visible)
        if not is_visible:
            self.input_whole_minute.is_on = False

    def apply_theme(self) -> None:
        """主题切换后刷新编辑模式控件样式。"""
        sm = global_style_manager
        self.label_style = sm.get_style("publish_control", "edit_field_label")
        self.input_normal_style = sm.get_style("publish_control", "field_input")
        self._disabled_input_style = sm.get_style("publish_control", "field_input_disabled")

        if getattr(self, "whole_minute_label", None):
            self.whole_minute_label.setStyleSheet(self.label_style)

        for widget in self.edit_fields_container.findChildren(QLabel):
            if widget is self.mode_display_label:
                continue
            text = widget.text()
            if text.endswith("：") or text.endswith(":"):
                widget.setStyleSheet(self.label_style)

        for field in (
            self.input_interval,
            self.input_incremental_value,
            self.input_step_size,
            self.input_decimal_place,
        ):
            if not field.isEnabled():
                field.setStyleSheet(self._disabled_input_style)
            elif "#e74c3c" in field.styleSheet():
                field.setStyleSheet(_input_error_style())
            else:
                field.setStyleSheet(self.input_normal_style)

        for btn in (getattr(self, "cancel_btn", None), getattr(self, "save_btn", None)):
            if btn is not None and hasattr(btn, "apply_theme"):
                btn.apply_theme()

        publish_mode = "自动"
        if self.parent and hasattr(self.parent, "core"):
            publish_mode = self.parent.core.get_publish_mode()
        if publish_mode == "自动":
            from utils.theme_styles import publish_mode_auto_stylesheet

            self.mode_display_label.setStyleSheet(publish_mode_auto_stylesheet())
        else:
            from utils.theme_styles import publish_mode_manual_stylesheet

            self.mode_display_label.setStyleSheet(publish_mode_manual_stylesheet())
