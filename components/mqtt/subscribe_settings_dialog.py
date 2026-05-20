from PyQt6.QtWidgets import (QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton, QWidget, QLineEdit, QFrame)
from components.dialogs.base_dialog import ModalDialog
from PyQt6.QtGui import QPalette, QColor
from PyQt6.QtCore import Qt
from components.toggle_switch import ToggleSwitch
from components.confirm_dialog import ConfirmDialog
from components.custom_scroll_area import CustomScrollArea
from utils.style_manager import global_style_manager
from utils.mqtt.subscribe_write_map_utils import normalize_subscribe_write_map_rows


class SubscribeSettingsDialog(ModalDialog):
    """订阅设置弹窗 - 订阅提示配置"""

    _WRITE_MAP_PH_TAG = "测点标识符"
    _WRITE_MAP_PH_VAL = "写入val值"

    _TOOLTIP_WRITE_MAP = (
        "写入映射\n"
        "• 订阅收到 opt=3 消息且含 inParams 时生效\n"
        "• 源侧：inParams 中测点 key 与 val 同时匹配左侧「测点标识符」「写入 val 值」时触发\n"
        "• 目标侧：将右侧「写入 val 值」以 ${fixed}:值 写入目标测点标识符对应测点\n"
        "• 有效行需填写源/目标测点标识符，且源侧写入 val 非空\n"
        "• 未命中映射的 inParams 仍按测点 key 同名写入 val"
    )

    def __init__(self, parent=None, config_data=None):
        super().__init__(parent)
        self.parent = parent
        self.config_data = config_data if config_data else {}

        self.setWindowTitle("订阅高级设置")
        self.setMinimumSize(560, 400)
        self.setMaximumSize(720, 620)
        self.setModal(True)

        self.write_map_row_entries = []

        dialog_style = """
            QDialog {
                background: #222222;
                color: rgba(255, 255, 255, 0.92);
            }
            QLabel {
                color: rgba(255, 255, 255, 0.88);
                background: transparent;
            }
            QLineEdit#SubscribeWriteMapInput {
                background: transparent;
                color: rgba(255, 255, 255, 0.95);
                border: none;
                border-radius: 0px;
                padding: 9px 11px;
                font-size: 13px;
                selection-background-color: rgba(57, 189, 139, 0.35);
                selection-color: #ffffff;
            }
            QLineEdit#SubscribeWriteMapInput:focus {
                border: none;
                background: rgba(57, 189, 139, 0.08);
            }
            QPushButton {
                background: #2c2c2c;
                color: rgba(255, 255, 255, 0.92);
                border: 1px solid rgba(255, 255, 255, 0.1);
                border-radius: 6px;
                padding: 8px 16px;
                font-size: 14px;
            }
            QPushButton:hover {
                background: #363636;
                border: 1px solid rgba(255, 255, 255, 0.14);
            }
            QPushButton:pressed {
                background: #242424;
            }
            QPushButton:disabled {
                background: #252525;
                color: #555555;
                border: 1px solid #2f2f2f;
            }
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollArea > QWidget > QWidget {
                background: transparent;
            }
            QWidget {
                background: transparent;
            }
            QFrame#SubscribeSettingsDivider {
                background: rgba(255, 255, 255, 0.07);
                border: none;
                max-height: 1px;
                min-height: 1px;
            }
        """

        base_style = global_style_manager.get_style('confirm_dialog', 'dialog')
        self.setStyleSheet(dialog_style if not base_style else base_style + "\n" + dialog_style)

        self.init_ui()
        self.load_config()
        self.check_editable_state()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(18)
        main_layout.setContentsMargins(22, 22, 22, 20)

        scroll_area = CustomScrollArea(self)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        scroll_content = QWidget()
        content_layout = QVBoxLayout(scroll_content)
        content_layout.setSpacing(0)
        content_layout.setContentsMargins(0, 0, 0, 0)

        self._create_tip_section(content_layout)
        divider = QFrame(scroll_content)
        divider.setObjectName("SubscribeSettingsDivider")
        divider.setFrameShape(QFrame.Shape.NoFrame)
        content_layout.addSpacing(18)
        content_layout.addWidget(divider)
        content_layout.addSpacing(18)
        self._create_write_mapping_section(content_layout)

        content_layout.addStretch(1)
        scroll_area.setWidget(scroll_content)
        main_layout.addWidget(scroll_area, 1)

        button_layout = QHBoxLayout()
        button_layout.setSpacing(15)
        button_layout.addStretch(1)

        self.cancel_btn = QPushButton("取消", self)
        self.cancel_btn.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'cancel_button'))
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.reject)
        self.cancel_btn.setFixedSize(100, 36)
        button_layout.addWidget(self.cancel_btn)

        self.confirm_btn = QPushButton("保存", self)
        self.confirm_btn.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'confirm_button'))
        self.confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.confirm_btn.clicked.connect(self.accept)
        self.confirm_btn.setFixedSize(100, 36)
        button_layout.addWidget(self.confirm_btn)

        main_layout.addLayout(button_layout)

    def _section_title_style(self):
        return (
            "font-size: 15px; font-weight: 600; color: rgba(255,255,255,0.96); "
            "padding: 0 0 0 11px; margin: 0; "
            "border: none; border-left: 3px solid rgba(57, 189, 139, 0.85); "
            "background: transparent;"
        )

    def _create_hint_icon(self, tooltip: str) -> QPushButton:
        btn = QPushButton("?", self)
        btn.setObjectName("SubscribeWriteMapHintIcon")
        btn.setFlat(True)
        btn.setFixedSize(14, 14)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setToolTip(tooltip)
        btn.setStyleSheet(
            "QPushButton#SubscribeWriteMapHintIcon {"
            "  background: transparent;"
            "  color: rgba(245, 197, 24, 0.92);"
            "  border: 1px solid rgba(245, 197, 24, 0.5);"
            "  border-radius: 7px;"
            "  font-size: 9px;"
            "  font-weight: 600;"
            "  padding: 0;"
            "  min-width: 14px; max-width: 14px;"
            "  min-height: 14px; max-height: 14px;"
            "}"
            "QPushButton#SubscribeWriteMapHintIcon:hover {"
            "  background: rgba(245, 197, 24, 0.14);"
            "  color: rgba(255, 214, 102, 1);"
            "  border-color: rgba(245, 197, 24, 0.75);"
            "}"
        )
        return btn

    def _section_title_row(self, title: str, hint_text: str | None = None) -> QWidget:
        row = QWidget(self)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 10)
        row_layout.setSpacing(6)

        title_label = QLabel(title, row)
        title_label.setStyleSheet(self._section_title_style())
        row_layout.addWidget(title_label, 0)

        if hint_text:
            row_layout.addWidget(
                self._create_hint_icon(hint_text),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )

        row_layout.addStretch(1)
        return row

    def _create_tip_section(self, parent_layout):
        tip_group = QWidget()
        tip_layout = QVBoxLayout(tip_group)
        tip_layout.setSpacing(10)
        tip_layout.setContentsMargins(0, 0, 0, 0)

        title_label = QLabel("订阅提示")
        title_label.setStyleSheet(self._section_title_style())
        tip_layout.addWidget(title_label)

        row1 = QHBoxLayout()
        row1.setSpacing(10)
        row1.setAlignment(Qt.AlignmentFlag.AlignLeft)

        tip_enable_label = QLabel("启用提示")
        tip_enable_label.setStyleSheet("color: rgba(255, 255, 255, 0.72); font-size: 13px;")
        row1.addWidget(tip_enable_label)

        self.tip_switch = ToggleSwitch(tip_group)
        self.tip_switch.setFixedSize(40, 20)
        self.tip_switch.state_changed.connect(self._on_tip_switch_changed)
        row1.addWidget(self.tip_switch)

        tip_layout.addLayout(row1)

        self.tip_type_widget = QWidget()
        tip_type_layout = QHBoxLayout(self.tip_type_widget)
        tip_type_layout.setSpacing(10)
        tip_type_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
        tip_type_layout.setContentsMargins(0, 0, 0, 0)

        type_label = QLabel("提示类型")
        type_label.setStyleSheet("color: rgba(255, 255, 255, 0.72); font-size: 13px;")
        tip_type_layout.addWidget(type_label)

        self.tooltip_btn = QPushButton("悬浮", self.tip_type_widget)
        self.tooltip_btn.setFixedSize(80, 30)
        self.tooltip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tooltip_btn.clicked.connect(lambda: self._on_tip_type_clicked(self.tooltip_btn))
        tip_type_layout.addWidget(self.tooltip_btn)

        self.popup_btn = QPushButton("弹窗", self.tip_type_widget)
        self.popup_btn.setFixedSize(80, 30)
        self.popup_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.popup_btn.clicked.connect(lambda: self._on_tip_type_clicked(self.popup_btn))
        tip_type_layout.addWidget(self.popup_btn)

        tip_layout.addWidget(self.tip_type_widget)

        parent_layout.addWidget(tip_group)

    def _create_write_mapping_section(self, parent_layout):
        self.mapping_group = QWidget()
        mapping_layout = QVBoxLayout(self.mapping_group)
        mapping_layout.setSpacing(10)
        mapping_layout.setContentsMargins(0, 0, 0, 0)

        mapping_layout.addWidget(
            self._section_title_row("写入映射", self._TOOLTIP_WRITE_MAP)
        )

        self.write_map_rows_host = QWidget(self.mapping_group)
        self.write_map_rows_layout = QVBoxLayout(self.write_map_rows_host)
        self.write_map_rows_layout.setSpacing(10)
        self.write_map_rows_layout.setContentsMargins(0, 0, 0, 0)
        mapping_layout.addWidget(self.write_map_rows_host)

        parent_layout.addWidget(self.mapping_group)

    def _apply_write_map_placeholder_palette(self, *edits):
        _ph_color = QColor(255, 255, 255, 58)
        _role = QPalette.ColorRole.PlaceholderText
        for _ed in edits:
            _pal = _ed.palette()
            _pal.setColor(QPalette.ColorGroup.Active, _role, _ph_color)
            _pal.setColor(QPalette.ColorGroup.Inactive, _role, _ph_color)
            _ed.setPalette(_pal)

    def _make_write_map_pair_frame(self, row_parent, left_edit, right_edit):
        frame = QFrame(row_parent)
        frame.setObjectName("SubscribeWriteMapPair")
        frame.setStyleSheet(
            "QFrame#SubscribeWriteMapPair {"
            "  background: #262626;"
            "  border: 1px solid rgba(255, 255, 255, 0.09);"
            "  border-radius: 8px;"
            "}"
        )
        inner = QHBoxLayout(frame)
        inner.setSpacing(0)
        inner.setContentsMargins(0, 0, 0, 0)

        sep = QFrame(frame)
        sep.setFixedWidth(1)
        sep.setStyleSheet("background: rgba(255, 255, 255, 0.08); border: none; max-width: 1px;")

        inner.addWidget(left_edit, 1)
        inner.addWidget(sep)
        inner.addWidget(right_edit, 1)
        return frame

    def _style_write_map_row_action_button(self, btn, is_add):
        if is_add:
            btn.setStyleSheet(
                "QPushButton {"
                "  background: rgba(45, 58, 52, 0.95);"
                "  color: rgba(127, 212, 174, 0.98);"
                "  border: 1px solid rgba(57, 189, 139, 0.38);"
                "  border-radius: 8px;"
                "  font-size: 20px; font-weight: 600; padding: 0;"
                "}"
                "QPushButton:hover {"
                "  background: rgba(57, 189, 139, 0.14);"
                "  border-color: rgba(57, 189, 139, 0.55);"
                "}"
                "QPushButton:pressed { background: rgba(57, 189, 139, 0.22); }"
                "QPushButton:disabled { color: #555; border-color: #333; background: #252525; }"
            )
        else:
            btn.setStyleSheet(
                "QPushButton {"
                "  background: rgba(52, 40, 40, 0.95);"
                "  color: rgba(232, 160, 160, 0.98);"
                "  border: 1px solid rgba(200, 90, 90, 0.35);"
                "  border-radius: 8px;"
                "  font-size: 20px; font-weight: 600; padding: 0;"
                "}"
                "QPushButton:hover {"
                "  background: rgba(200, 80, 80, 0.12);"
                "  border-color: rgba(220, 100, 100, 0.5);"
                "}"
                "QPushButton:pressed { background: rgba(200, 80, 80, 0.2); }"
                "QPushButton:disabled { color: #555; border-color: #333; background: #252525; }"
            )

    def _clear_write_map_rows_ui(self):
        while self.write_map_rows_layout.count():
            item = self.write_map_rows_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self.write_map_row_entries.clear()

    def _rebuild_write_map_rows(self, rows_list):
        self._clear_write_map_rows_ui()
        for rd in rows_list:
            self._append_write_map_row(rd)
        self._refresh_write_map_action_buttons()

    def _append_write_map_row(self, row_data):
        ph_tag = self._WRITE_MAP_PH_TAG
        ph_val = self._WRITE_MAP_PH_VAL

        row_w = QWidget(self.write_map_rows_host)
        row_layout = QHBoxLayout(row_w)
        row_layout.setSpacing(10)
        row_layout.setContentsMargins(0, 0, 0, 0)

        e_src_tag = QLineEdit(row_w)
        e_src_tag.setObjectName("SubscribeWriteMapInput")
        e_src_tag.setPlaceholderText(ph_tag)
        e_src_tag.setMinimumWidth(96)
        e_src_tag.setText(str(row_data.get('src_tag', '') or ''))

        e_src_val = QLineEdit(row_w)
        e_src_val.setObjectName("SubscribeWriteMapInput")
        e_src_val.setPlaceholderText(ph_val)
        e_src_val.setMinimumWidth(96)
        e_src_val.setText(str(row_data.get('src_val', '') or ''))

        src_frame = self._make_write_map_pair_frame(row_w, e_src_tag, e_src_val)
        src_frame.setMinimumHeight(38)
        row_layout.addWidget(src_frame, 1)

        arrow_label = QLabel("→", row_w)
        arrow_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        arrow_label.setStyleSheet(
            "color: rgba(57, 189, 139, 0.55); font-size: 15px; font-weight: 600; "
            "letter-spacing: 1px; padding: 0 4px; min-width: 22px; background: transparent;"
        )
        row_layout.addWidget(arrow_label, 0)

        e_dst_tag = QLineEdit(row_w)
        e_dst_tag.setObjectName("SubscribeWriteMapInput")
        e_dst_tag.setPlaceholderText(ph_tag)
        e_dst_tag.setMinimumWidth(96)
        e_dst_tag.setText(str(row_data.get('dst_tag', '') or ''))

        e_dst_val = QLineEdit(row_w)
        e_dst_val.setObjectName("SubscribeWriteMapInput")
        e_dst_val.setPlaceholderText(ph_val)
        e_dst_val.setMinimumWidth(96)
        e_dst_val.setText(str(row_data.get('dst_val', '') or ''))

        dst_frame = self._make_write_map_pair_frame(row_w, e_dst_tag, e_dst_val)
        dst_frame.setMinimumHeight(38)
        row_layout.addWidget(dst_frame, 1)

        action_btn = QPushButton("+", row_w)
        action_btn.setFixedSize(36, 36)
        action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        row_layout.addWidget(action_btn, 0)

        self._apply_write_map_placeholder_palette(e_src_tag, e_src_val, e_dst_tag, e_dst_val)

        entry = {
            'row_widget': row_w,
            'src_tag': e_src_tag,
            'src_val': e_src_val,
            'dst_tag': e_dst_tag,
            'dst_val': e_dst_val,
            'action_btn': action_btn,
        }
        self.write_map_row_entries.append(entry)
        self.write_map_rows_layout.addWidget(row_w)

    def _refresh_write_map_action_buttons(self):
        for i, entry in enumerate(self.write_map_row_entries):
            btn = entry['action_btn']
            try:
                btn.clicked.disconnect()
            except TypeError:
                pass
            if i == 0:
                btn.setText("+")
                self._style_write_map_row_action_button(btn, is_add=True)
                btn.clicked.connect(self._on_write_map_add_row)
            else:
                btn.setText("−")
                self._style_write_map_row_action_button(btn, is_add=False)
                ent = entry
                btn.clicked.connect(lambda checked=False, ent=ent: self._confirm_remove_write_map_row(ent))

    def _on_write_map_add_row(self):
        self._append_write_map_row({
            'src_tag': '', 'src_val': '', 'dst_tag': '', 'dst_val': '',
        })
        self._refresh_write_map_action_buttons()

    def _confirm_remove_write_map_row(self, entry):
        if len(self.write_map_row_entries) <= 1:
            ConfirmDialog.show_warning(self, "提示", "至少保留一行写入映射。")
            return
        if not ConfirmDialog.show_confirm(
            self, title="确认删除", message="确定删除该映射行吗？"
        ):
            return
        self._remove_write_map_row_entry(entry)

    def _remove_write_map_row_entry(self, entry):
        if entry not in self.write_map_row_entries:
            return
        row_w = entry['row_widget']
        self.write_map_rows_layout.removeWidget(row_w)
        self.write_map_row_entries.remove(entry)
        row_w.deleteLater()
        self._refresh_write_map_action_buttons()

    def load_config(self):
        self.tip_switch.is_on = self.config_data.get('subscribe_tip_enabled', False)
        self.tip_type = self.config_data.get('subscribe_tip_type', 'tooltip')

        if self.tip_type == 'popup':
            self._on_tip_type_clicked(self.popup_btn)
        else:
            self._on_tip_type_clicked(self.tooltip_btn)

        self._update_tip_visibility(self.tip_switch.is_on)

        rows = normalize_subscribe_write_map_rows(self.config_data)
        self._rebuild_write_map_rows(rows)

    def get_config_data(self):
        rows = []
        for entry in self.write_map_row_entries:
            rows.append({
                'src_tag': entry['src_tag'].text().strip(),
                'src_val': entry['src_val'].text().strip(),
                'dst_tag': entry['dst_tag'].text().strip(),
                'dst_val': entry['dst_val'].text().strip(),
            })
        return {
            'subscribe_tip_enabled': self.tip_switch.is_on,
            'subscribe_tip_type': self.tip_type,
            'subscribe_write_map_rows': rows,
        }

    def _on_tip_switch_changed(self, is_on):
        self._update_tip_visibility(is_on)

    def _update_tip_visibility(self, is_visible):
        self.tip_type_widget.setVisible(is_visible)

    def _on_tip_type_clicked(self, clicked_btn):
        default_style = global_style_manager.get_style('form', 'button')
        unselected_style = (
            "background: #262626; color: rgba(255,255,255,0.82); "
            "border: 1px solid rgba(255,255,255,0.1); border-radius: 6px; "
            "padding: 7px 14px; font-size: 13px; font-weight: 600;"
        )

        self.tooltip_btn.setStyleSheet(unselected_style)
        self.popup_btn.setStyleSheet(unselected_style)
        clicked_btn.setStyleSheet(default_style)

        if clicked_btn == self.tooltip_btn:
            self.tip_type = 'tooltip'
        elif clicked_btn == self.popup_btn:
            self.tip_type = 'popup'

    def check_editable_state(self):
        try:
            self.set_editable(True)
        except Exception:
            self.set_editable(True)

    def set_editable(self, is_editable):
        self.tip_switch.setEnabled(is_editable)
        self.tooltip_btn.setEnabled(True)
        self.popup_btn.setEnabled(True)

        if hasattr(self, 'cancel_btn'):
            self.cancel_btn.setEnabled(True)
        if hasattr(self, 'confirm_btn'):
            self.confirm_btn.setEnabled(is_editable)

        for entry in getattr(self, 'write_map_row_entries', []):
            for k in ('src_tag', 'src_val', 'dst_tag', 'dst_val'):
                entry[k].setEnabled(is_editable)
            entry['action_btn'].setEnabled(is_editable)

    def cleanup(self):
        try:
            if hasattr(self, 'tip_switch') and hasattr(self.tip_switch, 'state_changed'):
                try:
                    self.tip_switch.state_changed.disconnect()
                except TypeError:
                    pass
        except Exception:
            pass
