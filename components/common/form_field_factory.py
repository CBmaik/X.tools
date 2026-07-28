"""FormWidget 字段工厂：按模式创建样式化输入控件。"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QCheckBox, QDoubleSpinBox, QLabel, QLineEdit, QSpinBox, QTextEdit

from components.copyable_line_edit import CopyableLineEdit
from components.custom_combo_box import CustomComboBox
from components.trimmed_line_edit import TrimmedLineEdit
from utils.style_manager import global_style_manager


def create_label(form, text: str, use_mqtt_style: bool = False, **kwargs) -> QLabel:
    label = QLabel(form._field_parent())
    label.setTextFormat(Qt.TextFormat.RichText)

    if use_mqtt_style or form._mqtt_mode:
        style = global_style_manager.get_style("mqtt_page", "mqtt_form_label")
        label.setObjectName("MqttFormLabel")
        display_text = text
        if "<span" not in text:
            label.setProperty("_mqtt_plain", text)
            label.setProperty("_mqtt_required", False)
            display_text = form._build_mqtt_field_label_html(text)
        label.setText(display_text)
    elif getattr(form, "_gateway_mode", False):
        style = global_style_manager.get_style("gateway_dialog", "form_label")
        label.setText(text)
    else:
        style = global_style_manager.get_style("form", "label")
        label.setText(text)

    label.setStyleSheet(style)
    if use_mqtt_style or form._mqtt_mode:
        label.setMinimumWidth(96)
    elif getattr(form, "_gateway_mode", False):
        label.setMinimumWidth(88)

    return label


def create_line_edit(
    form,
    initial_value: str = "",
    placeholder: str = "",
    password: bool = False,
    use_mqtt_style: bool = False,
    **kwargs,
) -> TrimmedLineEdit:
    edit = TrimmedLineEdit(form._field_parent())
    edit.setText(str(initial_value))

    if placeholder:
        edit.setPlaceholderText(placeholder)
    if password:
        edit.setEchoMode(QLineEdit.EchoMode.Password)

    if use_mqtt_style or form._mqtt_mode:
        style = global_style_manager.get_style("mqtt_page", "mqtt_form_input")
    elif getattr(form, "_gateway_mode", False):
        style = global_style_manager.get_style("gateway_dialog", "form_input")
    else:
        style = global_style_manager.get_style("form", "input")

    edit.setStyleSheet(style)
    if use_mqtt_style or form._mqtt_mode:
        edit.setObjectName("MqttFormInput")

    return edit


def create_copyable_line_edit(
    form,
    placeholder: str = "",
    readonly: bool = False,
    use_mqtt_style: bool = False,
    show_edit_button: bool = False,
    **kwargs,
) -> CopyableLineEdit:
    use_gateway = getattr(form, "_gateway_mode", False) and not (
        use_mqtt_style or form._mqtt_mode
    )
    return CopyableLineEdit(
        form._field_parent(),
        readonly=readonly,
        placeholder=placeholder,
        use_gateway_style=use_gateway,
        show_edit_button=show_edit_button,
    )


def create_text_edit(
    form,
    initial_value: str = "",
    placeholder: str = "",
    use_mqtt_style: bool = False,
    **kwargs,
) -> QTextEdit:
    edit = QTextEdit(form.parent)
    edit.setPlainText(initial_value)

    if placeholder:
        edit.setPlaceholderText(placeholder)

    if use_mqtt_style or form._mqtt_mode:
        style = global_style_manager.get_style("mqtt_page", "mqtt_form_input")
    else:
        style = global_style_manager.get_style("form", "input")

    edit.setStyleSheet(style)
    if use_mqtt_style or form._mqtt_mode:
        edit.setObjectName("MqttFormInput")

    from components.scrollbar_helper import install_custom_scrollbars

    install_custom_scrollbars(edit)
    return edit


def create_combo_box(
    form,
    options: list | dict,
    initial_value: str = "",
    editable: bool = False,
    **kwargs,
) -> CustomComboBox:
    combo = CustomComboBox(form._field_parent(), editable=editable)

    form._combo_mappings = getattr(form, "_combo_mappings", {})
    combo_key = id(combo)
    form._combo_mappings[combo_key] = {}

    if isinstance(options, dict):
        for value, display_text in options.items():
            combo.addItem(display_text, value)
            form._combo_mappings[combo_key][display_text] = value
    else:
        combo.addItems(options)

    if initial_value:
        combo.setCurrentText(initial_value)

    if getattr(form, "_gateway_mode", False):
        combo.setStyleSheet(global_style_manager.get_style("gateway_dialog", "form_combo"))
    elif getattr(form, "_mqtt_mode", False):
        mqtt_combo = global_style_manager.get_style("mqtt_page", "mqtt_form_combo")
        if mqtt_combo:
            combo.setStyleSheet(mqtt_combo)
            combo.setObjectName("MqttFormCombo")
    else:
        combo_style = global_style_manager.get_style("form", "combo_box")
        if combo_style:
            combo.setStyleSheet(combo_style)

    from components.scrollbar_helper import install_combo_scrollbars

    install_combo_scrollbars(combo)
    return combo


def create_spin_box(
    form,
    initial_value: int = 0,
    min_value: int = 0,
    max_value: int = 9999,
    **kwargs,
) -> QSpinBox:
    spin = QSpinBox(form.parent)
    spin.setValue(initial_value)
    spin.setMinimum(min_value)
    spin.setMaximum(max_value)
    spin.setStyleSheet(global_style_manager.get_style("form", "input"))
    return spin


def create_double_spin_box(
    form,
    initial_value: float = 0.0,
    min_value: float = 0.0,
    max_value: float = 9999.0,
    decimals: int = 2,
    **kwargs,
) -> QDoubleSpinBox:
    spin = QDoubleSpinBox(form.parent)
    spin.setValue(initial_value)
    spin.setMinimum(min_value)
    spin.setMaximum(max_value)
    spin.setDecimals(decimals)
    spin.setStyleSheet(global_style_manager.get_style("form", "input"))
    return spin


def create_check_box(
    form,
    text: str = "",
    initial_checked: bool = False,
    **kwargs,
) -> QCheckBox:
    check = QCheckBox(text, form.parent)
    check.setChecked(initial_checked)
    check.setStyleSheet(global_style_manager.get_style("form", "input"))
    return check
