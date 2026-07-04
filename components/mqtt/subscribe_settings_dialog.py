from PyQt6.QtWidgets import (QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton, QWidget, QLineEdit, QFrame)
from components.dialogs.base_dialog import ModalDialog
from components.dialogs.dialog_chrome import install_dialog_chrome, DialogHeaderBar
from PyQt6.QtGui import QPalette, QColor, QShowEvent, QIcon, QPixmap
from PyQt6.QtCore import Qt, QSize
from components.toggle_switch import ToggleSwitch
from components.confirm_dialog import ConfirmDialog
from components.custom_scroll_area import CustomScrollArea
from utils.style_manager import global_style_manager
from utils.path_manager import global_path_manager
from utils.mqtt.subscribe_write_map_utils import normalize_subscribe_write_map_rows
from utils.theme_palette import is_app_dark, surface_elevated, text_primary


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

    @classmethod
    def _ss_style(cls, name: str, fallback: str = "") -> str:
        return global_style_manager.get_style("subscribe_settings_dialog", name, fallback)

    def __init__(self, parent=None, config_data=None):
        super().__init__(parent)
        self.parent = parent
        self.config_data = config_data if config_data else {}

        self.setWindowTitle("订阅高级设置")
        self.setMinimumSize(560, 400)
        self.setMaximumSize(720, 620)
        self.setModal(True)
        self.setObjectName("SubscribeSettingsDialog")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(True)

        self.write_map_row_entries = []
        self.tip_type = "tooltip"

        self.init_ui()
        self.load_config()
        self.check_editable_state()
        self.apply_theme()

    def showEvent(self, event: QShowEvent) -> None:
        self.apply_theme()
        super().showEvent(event)

    @staticmethod
    def _apply_widget_surface(widget, bg) -> None:
        """Windows 原生弹窗需配合 QPalette 才能正确绘制浅色背景。"""
        color = QColor(bg)
        widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        widget.setAutoFillBackground(True)
        pal = widget.palette()
        pal.setColor(QPalette.ColorRole.Window, color)
        pal.setColor(QPalette.ColorRole.Base, color)
        widget.setPalette(pal)

    def apply_theme(self) -> None:
        try:
            sm = global_style_manager
            bg = surface_elevated()
            fg = text_primary()
            self._apply_widget_surface(self, bg)

            shell = (
                f"QDialog#SubscribeSettingsDialog {{\n"
                f"    background-color: {bg};\n"
                f"    color: {fg};\n"
                f"    border: none;\n"
                f"}}\n"
                f"QFrame#SubscribeSettingsRootPanel {{\n"
                f"    background-color: {bg};\n"
                f"    border: none;\n"
                f"}}\n"
                "QScrollArea {\n"
                "    background: transparent;\n"
                "    border: none;\n"
                "}\n"
                "QWidget {\n"
                "    background: transparent;\n"
                "}"
            )
            extras = self._ss_style("write_map_input")
            self.setStyleSheet(f"{shell}\n{extras}" if extras else shell)

            if hasattr(self, '_chrome_header'):
                self._chrome_header.apply_theme()

            if hasattr(self, '_close_btn') and self._close_btn:
                try:
                    self._close_btn.setStyleSheet(sm.get_style('gateway_dialog', 'close_button'))
                    icon_name = "close_icon.svg" if sm.is_dark_mode else "close_icon_dark.svg"
                    icon_path = global_path_manager.get_icon_path(icon_name)
                    self._close_btn.setIcon(QIcon(QPixmap(icon_path)))
                except Exception:
                    pass

            self._apply_widget_surface(self._root_panel, bg)
            self._root_panel.setStyleSheet(
                f"QFrame#SubscribeSettingsRootPanel {{"
                f" background-color: {bg}; border: none; }}"
            )

            scroll_style = sm.get_style("scrollbar", "custom_scroll_area")
            if scroll_style:
                self._scroll_area.setStyleSheet(scroll_style)
            self._apply_widget_surface(self._scroll_area.viewport(), bg)
            for bar in (
                getattr(self._scroll_area, "vertical_scrollbar", None),
                getattr(self._scroll_area, "horizontal_scrollbar", None),
            ):
                if bar is not None:
                    bar.apply_theme()
            self._apply_widget_surface(self._scroll_content, bg)

            self.cancel_btn.setStyleSheet(sm.get_style("confirm_dialog", "cancel_button"))
            self.confirm_btn.setStyleSheet(sm.get_style("confirm_dialog", "confirm_button"))

            for label in self.findChildren(QLabel, "SubscribeSettingsFormLabel"):
                label.setStyleSheet(self._ss_style("form_label"))
            for label in self.findChildren(QLabel, "SubscribeSettingsSectionTitle"):
                label.setStyleSheet(self._ss_style("section_title"))
            for btn in self.findChildren(QPushButton, "SubscribeWriteMapHintIcon"):
                style = self._ss_style("hint_icon")
                if style:
                    btn.setStyleSheet(style)
            self._divider.setStyleSheet(self._ss_style("divider"))

            clicked = self.popup_btn if self.tip_type == "popup" else self.tooltip_btn
            self._on_tip_type_clicked(clicked)

            self._refresh_write_map_row_styles()
        except Exception:
            from utils.logger import global_logger
            global_logger.exception("刷新订阅设置弹窗主题失败")

    def init_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        install_dialog_chrome(self, outer, "订阅高级设置")

        self._chrome_header = DialogHeaderBar("订阅高级设置", self, show_close=False)
        outer.addWidget(self._chrome_header)
        self._add_custom_close_button()

        self._root_panel = QFrame(self)
        self._root_panel.setObjectName("SubscribeSettingsRootPanel")
        self._root_panel.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(self._root_panel)

        main_layout = QVBoxLayout(self._root_panel)
        main_layout.setSpacing(18)
        main_layout.setContentsMargins(22, 22, 22, 20)

        scroll_area = CustomScrollArea(self)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area = scroll_area

        scroll_content = QWidget()
        scroll_content.setObjectName("SubscribeSettingsScrollContent")
        self._scroll_content = scroll_content
        content_layout = QVBoxLayout(scroll_content)
        content_layout.setSpacing(0)
        content_layout.setContentsMargins(0, 0, 0, 0)

        self._create_tip_section(content_layout)
        divider = QFrame(scroll_content)
        divider.setObjectName("SubscribeSettingsDivider")
        divider.setFrameShape(QFrame.Shape.NoFrame)
        self._divider = divider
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
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.reject)
        self.cancel_btn.setFixedSize(100, 36)
        button_layout.addWidget(self.cancel_btn)

        self.confirm_btn = QPushButton("保存", self)
        self.confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.confirm_btn.clicked.connect(self.accept)
        self.confirm_btn.setFixedSize(100, 36)
        button_layout.addWidget(self.confirm_btn)

        main_layout.addLayout(button_layout)

    def _add_custom_close_button(self):
        sm = global_style_manager
        self._close_btn = QPushButton()
        self._close_btn.setObjectName("GatewayCloseBtn")
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        icon_name = "close_icon.svg" if sm.is_dark_mode else "close_icon_dark.svg"
        icon_path = global_path_manager.get_icon_path(icon_name)
        self._close_btn.setIcon(QIcon(QPixmap(icon_path)))
        self._close_btn.setIconSize(QSize(16, 16))
        self._close_btn.setStyleSheet(sm.get_style('gateway_dialog', 'close_button'))
        self._close_btn.clicked.connect(self.reject)
        self._chrome_header.layout().addWidget(self._close_btn, 0, Qt.AlignmentFlag.AlignVCenter)

    def _form_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SubscribeSettingsFormLabel")
        label.setStyleSheet(self._ss_style("form_label"))
        return label

    def _section_title_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SubscribeSettingsSectionTitle")
        label.setStyleSheet(self._ss_style("section_title"))
        return label

    def _create_hint_icon(self, tooltip: str) -> QPushButton:
        btn = QPushButton("?", self)
        btn.setObjectName("SubscribeWriteMapHintIcon")
        btn.setFlat(True)
        btn.setFixedSize(14, 14)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setToolTip(tooltip)
        style = self._ss_style("hint_icon")
        if style:
            btn.setStyleSheet(style)
        return btn

    def _section_title_row(self, title: str, hint_text: str | None = None) -> QWidget:
        row = QWidget(self)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 10)
        row_layout.setSpacing(6)

        row_layout.addWidget(self._section_title_label(title), 0)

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

        tip_layout.addWidget(self._section_title_label("订阅提示"))

        row1 = QHBoxLayout()
        row1.setSpacing(10)
        row1.setAlignment(Qt.AlignmentFlag.AlignLeft)

        row1.addWidget(self._form_label("启用提示"))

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

        tip_type_layout.addWidget(self._form_label("提示类型"))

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
        if is_app_dark():
            ph_color = QColor(255, 255, 255, 58)
        else:
            ph_color = QColor(0, 0, 0, 90)
        role = QPalette.ColorRole.PlaceholderText
        for ed in edits:
            pal = ed.palette()
            pal.setColor(QPalette.ColorGroup.Active, role, ph_color)
            pal.setColor(QPalette.ColorGroup.Inactive, role, ph_color)
            ed.setPalette(pal)

    def _make_write_map_pair_frame(self, row_parent, left_edit, right_edit):
        frame = QFrame(row_parent)
        frame.setObjectName("SubscribeWriteMapPair")
        frame.setStyleSheet(self._ss_style("write_map_pair"))
        inner = QHBoxLayout(frame)
        inner.setSpacing(0)
        inner.setContentsMargins(0, 0, 0, 0)

        sep = QFrame(frame)
        sep.setFixedWidth(1)
        sep.setObjectName("SubscribeWriteMapSep")
        sep.setStyleSheet(self._ss_style("write_map_sep"))

        inner.addWidget(left_edit, 1)
        inner.addWidget(sep)
        inner.addWidget(right_edit, 1)
        return frame

    def _style_write_map_row_action_button(self, btn, is_add):
        key = "write_map_add_btn" if is_add else "write_map_remove_btn"
        style = self._ss_style(key)
        if style:
            btn.setStyleSheet(style)

    def _refresh_write_map_row_styles(self):
        input_style = self._ss_style("write_map_input")
        pair_style = self._ss_style("write_map_pair")
        sep_style = self._ss_style("write_map_sep")
        arrow_style = self._ss_style("write_map_arrow")

        for frame in self.findChildren(QFrame, "SubscribeWriteMapPair"):
            if pair_style:
                frame.setStyleSheet(pair_style)
        for sep in self.findChildren(QFrame, "SubscribeWriteMapSep"):
            if sep_style:
                sep.setStyleSheet(sep_style)
        for edit in self.findChildren(QLineEdit, "SubscribeWriteMapInput"):
            if input_style:
                edit.setStyleSheet(input_style)
        for label in self.findChildren(QLabel, "SubscribeWriteMapArrow"):
            if arrow_style:
                label.setStyleSheet(arrow_style)

        edits = []
        for entry in self.write_map_row_entries:
            for k in ("src_tag", "src_val", "dst_tag", "dst_val"):
                edits.append(entry[k])
        if edits:
            self._apply_write_map_placeholder_palette(*edits)

        self._refresh_write_map_action_buttons()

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
        arrow_label.setObjectName("SubscribeWriteMapArrow")
        arrow_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        arrow_label.setStyleSheet(self._ss_style("write_map_arrow"))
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

        input_style = self._ss_style("write_map_input")
        if input_style:
            for edit in (e_src_tag, e_src_val, e_dst_tag, e_dst_val):
                edit.setStyleSheet(input_style)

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
        selected = self._ss_style("tip_type_selected") or global_style_manager.get_style(
            "form", "button"
        )
        unselected = self._ss_style("tip_type_unselected")

        self.tooltip_btn.setStyleSheet(unselected)
        self.popup_btn.setStyleSheet(unselected)
        clicked_btn.setStyleSheet(selected)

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

        self.cancel_btn.setEnabled(True)
        self.confirm_btn.setEnabled(is_editable)

        for entry in getattr(self, 'write_map_row_entries', []):
            for k in ('src_tag', 'src_val', 'dst_tag', 'dst_val'):
                entry[k].setEnabled(is_editable)
            entry['action_btn'].setEnabled(is_editable)

    def cleanup(self):
        try:
            try:
                self.tip_switch.state_changed.disconnect()
            except TypeError:
                pass
        except Exception:
            pass
