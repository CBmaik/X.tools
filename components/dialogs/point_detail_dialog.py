from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QSize
from PyQt6.QtGui import QIcon, QPixmap
from datetime import datetime

from utils.style_manager import global_style_manager
from utils.path_manager import global_path_manager
from utils.theme_palette import required_field_label_html
from components.trimmed_line_edit import TrimmedLineEdit
from components.custom_combo_box import CustomComboBox
from components.value_edit_widget import ValueEditWidget
from components.dialogs.base_dialog import ModalDialog
from components.dialogs.dialog_chrome import install_dialog_chrome, DialogHeaderBar


class PointDetailDialog(ModalDialog):

    data_saved = pyqtSignal(dict)

    SYNC_STRATEGY_MAP = {
        'loop': '周期',
        'change': '变位',
    }

    _TOOLTIP_SYNC_STRATEGY = (
        "上报策略\n"
        "• 周期（loop）：按参数中的毫秒间隔定时上报\n"
        "• 变位（change）：数值变化时触发上报\n"
        "• 只读测点缺省为周期 60000ms；读写测点缺省为周期+变位各 60000ms\n"
        "• 自动发布模式下，按各测点 loop 周期分组调度（界面显示「上报策略」）"
    )

    _LABEL_MIN_WIDTH = 88

    @classmethod
    def _pd_style(cls, name: str, fallback: str = "") -> str:
        return global_style_manager.get_style("point_detail_dialog", name, fallback)

    def _create_field_label(self, text: str, required: bool = False) -> QLabel:
        label = QLabel(self)
        if required:
            label.setText(required_field_label_html(text))
        else:
            label.setText(text)
        label.setStyleSheet(self._pd_style("form_label"))
        label.setMinimumWidth(self._LABEL_MIN_WIDTH)
        label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        return label

    def _create_form_row(self, label_text: str, widget: QWidget, required: bool = False) -> QWidget:
        row = QWidget(self)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(self._create_field_label(label_text, required), 0)
        layout.addWidget(widget, 1)
        return row

    def _apply_input_style(self, widget: QWidget) -> None:
        style = self._pd_style("form_input")
        if style:
            widget.setStyleSheet(style)

    def _apply_combo_style(self, combo: CustomComboBox) -> None:
        style = self._pd_style("form_combo")
        if style:
            combo.setStyleSheet(style)

    def _section_header(self, title: str) -> QLabel:
        header = QLabel(title, self)
        header.setObjectName("PointDetailSectionHeader")
        header.setStyleSheet(self._pd_style("section_header"))
        return header

    def _create_hint_icon(self, tooltip: str) -> QPushButton:
        btn = QPushButton("?", self)
        btn.setObjectName("PointDetailSyncHintIcon")
        btn.setFlat(True)
        btn.setFixedSize(14, 14)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setToolTip(tooltip)
        style = self._pd_style("sync_hint_icon")
        if style:
            btn.setStyleSheet(style)
        return btn

    def _section_header_row(
        self, title: str, hint_text: str | None = None
    ) -> QWidget:
        row = QWidget(self)
        row.setObjectName("PointDetailSectionHeaderRow")
        row_style = self._pd_style("section_header_row")
        if row_style:
            row.setStyleSheet(row_style)

        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        header = QLabel(title, row)
        header.setObjectName("PointDetailSectionHeader")
        label_style = self._pd_style("section_header_label") or self._pd_style(
            "section_header"
        )
        if label_style:
            header.setStyleSheet(label_style)
        layout.addWidget(header, 0)

        if hint_text:
            layout.addWidget(self._create_hint_icon(hint_text), 0, Qt.AlignmentFlag.AlignVCenter)

        layout.addStretch(1)
        return row

    def __init__(self, parent=None, point_data=None):
        super().__init__(parent)
        
        self.original_data = {}
        if point_data:
            self.original_data = point_data.copy()
        
        self.point_data = point_data or {}
        
        self.is_edit_mode = False
        self.edit_fields = {}
        self.sync_edit_items = []
        
        self.setWindowTitle("测点详情")
        self.setFixedSize(540, 520)
        self.setModal(True)
        
        dialog_style = self._pd_style("dialog") or global_style_manager.get_style(
            "window", "detail_dialog"
        )
        if dialog_style:
            self.setStyleSheet(dialog_style)

        self.center_on_screen()
        self.init_layout()
    
    def init_layout(self):
        self.layout = QVBoxLayout(self)
        self.layout.setSpacing(12)
        self.layout.setContentsMargins(0, 0, 0, 14)
        install_dialog_chrome(self, self.layout, "测点详情")

        self._chrome_header = DialogHeaderBar("测点详情", self, show_close=False)
        self.layout.addWidget(self._chrome_header)
        self._add_custom_close_button()
        
        self.title_container = QWidget(self)
        title_layout = QHBoxLayout(self.title_container)
        title_layout.setContentsMargins(15, 10, 15, 5)
        title_layout.setSpacing(0)
        
        self.title_label = QLabel("测点详情")
        self.title_label.setStyleSheet(self._pd_style("title"))
        title_layout.addWidget(self.title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        title_layout.addStretch()
        
        self.layout.addWidget(self.title_container)
        
        self.content_container = QWidget(self)
        content_container_layout = QVBoxLayout(self.content_container)
        content_container_layout.setContentsMargins(15, 0, 15, 0)
        content_container_layout.setSpacing(0)
        
        self.content_scroll = self._create_content_area()
        content_container_layout.addWidget(self.content_scroll)
        
        self.layout.addWidget(self.content_container)

        separator = QFrame(self)
        separator.setObjectName("PointDetailActionSeparator")
        separator.setFixedHeight(1)
        separator.setStyleSheet(self._pd_style("action_separator"))
        self.layout.addWidget(separator)

        self.button_container = self._create_button_area()
        self.layout.addWidget(self.button_container)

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
        self._close_btn.clicked.connect(self._dismiss_dialog)
        self._chrome_header.layout().addWidget(self._close_btn, 0, Qt.AlignmentFlag.AlignVCenter)
    
    def _create_button_area(self):
        button_container = QWidget(self)
        button_layout = QHBoxLayout(button_container)
        button_layout.setContentsMargins(15, 0, 15, 0)
        button_layout.setSpacing(10)
        
        button_layout.addStretch()
        
        self.edit_toggle_btn = QPushButton("编辑")
        self.edit_toggle_btn.setFixedHeight(38)
        self.edit_toggle_btn.setMinimumWidth(88)
        self.edit_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_toggle_btn.clicked.connect(self._on_edit_toggle_clicked)
        button_layout.addWidget(self.edit_toggle_btn)

        self.close_save_btn = QPushButton("关闭")
        self.close_save_btn.setFixedHeight(38)
        self.close_save_btn.setMinimumWidth(88)
        self.close_save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_save_btn.clicked.connect(self._on_close_save_clicked)
        button_layout.addWidget(self.close_save_btn)
        
        self._apply_button_styles()
        
        return button_container
    
    def _apply_button_styles(self):
        if self.is_edit_mode:
            self.edit_toggle_btn.setStyleSheet(self._pd_style("btn_link"))
            self.close_save_btn.setStyleSheet(self._pd_style("btn_save"))
        else:
            self.edit_toggle_btn.setStyleSheet(self._pd_style("btn_edit"))
            self.close_save_btn.setStyleSheet(self._pd_style("btn_link"))
    
    def _on_edit_toggle_clicked(self):
        if not self.is_edit_mode:
            self._enter_edit_mode()
        else:
            self._cancel_edit_mode()
    
    def _dismiss_dialog(self) -> None:
        """经 ModalDialog.reject 关闭，确保蒙版与 exec() 正确结束。"""
        self.reject()

    def _on_close_save_clicked(self):
        if self.is_edit_mode:
            self._save_and_exit()
        else:
            self._dismiss_dialog()
    
    def _enter_edit_mode(self):
        self.is_edit_mode = True
        self.backup_data = self.point_data.copy() if self.point_data else {}
        
        self._build_edit_content()
        self._populate_edit_fields()
        self.view_content_widget.setVisible(False)
        self.edit_content_widget.setVisible(True)
        
        self.edit_toggle_btn.setText("取消")
        self.close_save_btn.setText("保存")
        self._apply_button_styles()
        
        self.title_label.setText("编辑测点")
    
    def _cancel_edit_mode(self):
        self.is_edit_mode = False
        self.point_data = self.backup_data.copy() if self.backup_data else (self.original_data.copy() if self.original_data else {})
        
        self._populate_view_content()
        self.edit_content_widget.setVisible(False)
        self.view_content_widget.setVisible(True)
        
        self.edit_toggle_btn.setText("编辑")
        self.close_save_btn.setText("关闭")
        self._apply_button_styles()
        
        self.title_label.setText("测点详情")
    
    def _save_and_exit(self):
        edited_data = self._collect_current_data()
        
        if not edited_data.get("_name") or not edited_data.get("_name").strip():
            self._show_validation_hint("测点名称不能为空", "_name")
            return

        if not edited_data.get("key") or not edited_data.get("key").strip():
            self._show_validation_hint("标识符不能为空", "key")
            return
        
        self.point_data = edited_data
        self.original_data = edited_data.copy()
        
        self.is_edit_mode = False
        
        self._populate_view_content()
        self.edit_content_widget.setVisible(False)
        self.view_content_widget.setVisible(True)
        
        self.edit_toggle_btn.setText("编辑")
        self.close_save_btn.setText("关闭")
        self._apply_button_styles()
        
        self.title_label.setText("测点详情")

        self.close_save_btn.setFocus(Qt.FocusReason.OtherFocusReason)
        # 延迟发射，避免保存回调同步刷新表格时打断关闭动画/蒙版释放
        QTimer.singleShot(0, lambda d=edited_data: self.data_saved.emit(d))
    
    def _create_content_area(self):
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_area.setStyleSheet(self._pd_style("scroll_area"))
        
        content_widget = QWidget()
        content_widget.setObjectName('content_widget')
        content_widget.setStyleSheet(self._pd_style("content_panel"))
        self._content_widget = content_widget
        
        self.content_layout = QVBoxLayout(content_widget)
        self.content_layout.setContentsMargins(18, 16, 18, 16)
        self.content_layout.setSpacing(14)
        
        self.view_content_widget = QWidget()
        self.view_content_widget.setObjectName('view_content')
        self.view_layout = QVBoxLayout(self.view_content_widget)
        self.view_layout.setContentsMargins(0, 0, 0, 0)
        self.view_layout.setSpacing(12)
        self._populate_view_content()
        self.content_layout.addWidget(self.view_content_widget)
        
        self.edit_content_widget = QWidget()
        self.edit_content_widget.setObjectName('edit_content')
        self.edit_layout = QVBoxLayout(self.edit_content_widget)
        self.edit_layout.setContentsMargins(0, 0, 0, 0)
        self.edit_layout.setSpacing(12)
        self.edit_content_widget.setVisible(False)
        self.content_layout.addWidget(self.edit_content_widget)
        
        self.content_layout.addStretch()
        scroll_area.setWidget(content_widget)
        
        return scroll_area
    
    def _populate_view_content(self):
        while self.view_layout.count():
            item = self.view_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        
        basic_group = self._create_info_section('基本信息', [
            ('测点名称', self.point_data.get('_name', '-')),
            ('标识符', self.point_data.get('key', '-')),
            ('当前值', self._format_value_display(self.point_data.get('val', '-'))),
            ('单位', self.point_data.get('unit', '-') or '-'),
            ('读写权限', self._format_read_write(self.point_data.get('readWrite', '-'))),
            ('更新时间', self.format_timestamp(self.point_data.get('ts', 0))),
        ])
        self.view_layout.addWidget(basic_group)
        
        sync_data = self.point_data.get('sync', [])
        if sync_data:
            sync_group = self._create_sync_view_section(sync_data)
            self.view_layout.addWidget(sync_group)
    
    def _show_validation_hint(self, message: str, field_name: str) -> None:
        widget = self.edit_fields.get(field_name)
        if widget is None:
            return
        widget.setFocus(Qt.FocusReason.OtherFocusReason)
        err = self._pd_style("form_field_error")
        if err and field_name not in getattr(self, "_field_base_styles", {}):
            if not hasattr(self, "_field_base_styles"):
                self._field_base_styles = {}
            self._field_base_styles[field_name] = widget.styleSheet()
        if err and field_name in getattr(self, "_field_base_styles", {}):
            widget.setStyleSheet(f"{self._field_base_styles[field_name]}\n{err}")
        from utils.rounded_tooltip import show_hover_hint_at

        global_pos = widget.mapToGlobal(widget.rect().bottomLeft())
        show_hover_hint_at(global_pos, message, 2500)

    def _build_edit_content(self):
        while self.edit_layout.count():
            item = self.edit_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        self.sync_edit_items = []
        self._field_base_styles = {}

        form_widget = QWidget(self)
        form_layout = QVBoxLayout(form_widget)
        form_layout.setContentsMargins(0, 0, 0, 0)
        form_layout.setSpacing(14)

        form_layout.addWidget(self._section_header("基本信息"))

        fields_config = [
            ("_name", "测点名称", True, self.point_data.get("_name", ""), "请输入测点名称"),
            ("key", "标识符", True, self.point_data.get("key", ""), "请输入标识符"),
            ("unit", "单位", False, self.point_data.get("unit", ""), "请输入单位"),
        ]

        self.edit_fields = {}

        for field_name, label_text, required, value, placeholder in fields_config:
            input_field = TrimmedLineEdit(self)
            input_field.setText(str(value))
            input_field.setPlaceholderText(placeholder)
            self._apply_input_style(input_field)
            self.edit_fields[field_name] = input_field
            form_layout.addWidget(
                self._create_form_row(label_text, input_field, required)
            )

        _dt = self.point_data.get("dataType") or self.point_data.get("modelPointDataType")
        _pk = self.point_data.get("key") or self.point_data.get("identifier")
        self.val_edit_widget = ValueEditWidget(self, data_type=_dt, point_key=_pk)
        self.val_edit_widget.set_value(str(self.point_data.get("val", "")))
        form_layout.addWidget(self._create_form_row("当前值", self.val_edit_widget))

        self.rw_combo = CustomComboBox(self, editable=False)
        self.rw_combo.add_items({"r": "只读", "w": "只写", "rw": "读写"})
        self._apply_combo_style(self.rw_combo)
        current_rw = self.point_data.get("readWrite", "r")
        index = self.rw_combo.findData(current_rw)
        if index >= 0:
            self.rw_combo.setCurrentIndex(index)
        form_layout.addWidget(self._create_form_row("读写权限", self.rw_combo))

        self.edit_layout.addWidget(form_widget)
        self._create_sync_edit_section(self.edit_layout)
    
    def _populate_edit_fields(self):
        for field_name, input_field in self.edit_fields.items():
            value = self.point_data.get(field_name, '')
            input_field.setText(str(value))
        
        if hasattr(self, 'val_edit_widget'):
            self.val_edit_widget.set_value(str(self.point_data.get('val', '')))
        
        if hasattr(self, 'rw_combo'):
            current_rw = self.point_data.get('readWrite', 'r')
            index = self.rw_combo.findData(current_rw)
            if index >= 0:
                self.rw_combo.setCurrentIndex(index)
    
    def _format_value_display(self, value):
        if not value or not isinstance(value, str):
            return str(value) if value else '-'
        
        value_mapping = {
            '${fixed}': '固定',
            '${increment}': '增量',
            '${incrementalmultiplier}': '增量倍率',
            '${randominterval}': '随机区间',
            '${cputop10}': 'CPUtop10',
            '${Timestamp}': '时间戳'
        }
        
        if value == '${random}':
            return '随机区间(0-100)'

        if value.startswith('${randominterval}(') and value.endswith(')'):
            return '随机区间' + value[len('${randominterval}'):]

        if value.startswith('${cputop10}(') and value.endswith(')'):
            return 'CPUtop10' + value[len('${cputop10}'):]
        
        if value.startswith('${incrementalmultiplier}*'):
            return '增量倍率' + value[len('${incrementalmultiplier}'):]
        
        if value.startswith('${fixed}:'):
            return value[len('${fixed}:'):]
        
        for backend_name, frontend_name in value_mapping.items():
            if value == backend_name:
                return frontend_name
        
        return value
    
    def _create_sync_edit_section(self, parent_layout):
        section_widget = QWidget(self)
        section_layout = QVBoxLayout(section_widget)
        section_layout.setContentsMargins(0, 8, 0, 0)
        section_layout.setSpacing(10)

        section_layout.addWidget(
            self._section_header_row("上报策略", self._TOOLTIP_SYNC_STRATEGY)
        )

        self.sync_list_container = QWidget(self)
        self.sync_list_layout = QVBoxLayout(self.sync_list_container)
        self.sync_list_layout.setContentsMargins(0, 2, 0, 0)
        self.sync_list_layout.setSpacing(8)

        sync_data = self.point_data.get("sync", [])
        for sync_item in sync_data:
            self._add_sync_edit_item(
                sync_item.get("strategy", ""),
                str(sync_item.get("param", "")),
            )

        add_sync_btn = QPushButton("+ 添加上报策略", self)
        add_sync_btn.setObjectName("PointDetailAddSyncBtn")
        add_sync_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_sync_btn.setStyleSheet(self._pd_style("add_sync_btn"))
        add_sync_btn.clicked.connect(self._on_add_sync_clicked)
        self.sync_list_layout.addWidget(add_sync_btn)
        
        self.add_sync_btn_ref = add_sync_btn
        self._update_add_btn_visibility()
        
        section_layout.addWidget(self.sync_list_container)
        parent_layout.addWidget(section_widget)
    
    def _add_sync_edit_item(self, strategy="", param=""):
        item_widget = QWidget(self)
        item_widget.setObjectName("PointDetailSyncRow")
        item_widget.setStyleSheet(self._pd_style("sync_row"))
        item_layout = QHBoxLayout(item_widget)
        item_layout.setContentsMargins(10, 8, 10, 8)
        item_layout.setSpacing(10)

        index_label = QLabel(f"#{len(self.sync_edit_items) + 1}", item_widget)
        index_label.setStyleSheet(self._pd_style("sync_index"))
        index_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        item_layout.addWidget(index_label, 0)

        strategy_input = CustomComboBox(item_widget, editable=False)
        strategy_input.add_items(self.SYNC_STRATEGY_MAP)
        self._apply_combo_style(strategy_input)
        if strategy:
            idx = strategy_input.findData(strategy)
            if idx >= 0:
                strategy_input.setCurrentIndex(idx)
        item_layout.addWidget(strategy_input, 1)

        param_input = TrimmedLineEdit(item_widget)
        param_input.setText(param)
        param_input.setPlaceholderText("间隔 (ms)")
        self._apply_input_style(param_input)
        item_layout.addWidget(param_input, 1)

        delete_btn = QPushButton("×", item_widget)
        delete_btn.setObjectName("PointDetailDeleteSyncBtn")
        delete_btn.setFixedSize(30, 30)
        delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_btn.setStyleSheet(self._pd_style("delete_sync_btn"))
        
        item_ref = {'widget': item_widget, 'strategy': strategy_input, 'param': param_input}
        
        def make_delete_handler(ref):
            def delete_item():
                self.sync_list_layout.removeWidget(ref['widget'])
                ref['widget'].deleteLater()
                if ref in self.sync_edit_items:
                    self.sync_edit_items.remove(ref)
                self._update_sync_indices()
                self._update_add_btn_visibility()
            return delete_item
        
        delete_btn.clicked.connect(make_delete_handler(item_ref))
        item_layout.addWidget(delete_btn)
        
        self.sync_edit_items.append(item_ref)
        
        insert_index = self.sync_list_layout.count() - 1
        self.sync_list_layout.insertWidget(insert_index, item_widget)
        self._update_add_btn_visibility()
    
    def _on_add_sync_clicked(self):
        if len(self.sync_edit_items) >= 2:
            return
        self._add_sync_edit_item('', '')
    
    def _update_add_btn_visibility(self):
        try:
            if hasattr(self, 'add_sync_btn_ref') and self.add_sync_btn_ref:
                self.add_sync_btn_ref.setVisible(len(self.sync_edit_items) < 2)
        except RuntimeError:
            pass
    
    def _update_sync_indices(self):
        for idx, item in enumerate(self.sync_edit_items, 1):
            layout = item['widget'].layout()
            if layout and layout.itemAt(0) and layout.itemAt(0).widget():
                layout.itemAt(0).widget().setText(f'#{idx}')
    
    def _collect_current_data(self):
        data = {}
        
        if self.is_edit_mode:
            data['_name'] = self.edit_fields.get('_name', TrimmedLineEdit()).text().strip()
            data['key'] = self.edit_fields.get('key', TrimmedLineEdit()).text().strip()
            data['val'] = self.val_edit_widget.get_value() if hasattr(self, 'val_edit_widget') else ''
            data['unit'] = self.edit_fields.get('unit', TrimmedLineEdit()).text().strip() or ''
            
            if hasattr(self, 'rw_combo'):
                data['readWrite'] = self.rw_combo.currentData() or 'r'
            else:
                data['readWrite'] = self.point_data.get('readWrite', 'r')
            
            data['ts'] = self.original_data.get('ts', 0)
            
            sync_data = []
            for item in self.sync_edit_items:
                if item['widget'].isVisible():
                    strategy = item['strategy'].currentData() or ''
                    param_str = item['param'].text().strip()
                    
                    if strategy and param_str:
                        try:
                            param_val = int(param_str)
                            sync_data.append({
                                'strategy': strategy,
                                'param': param_val
                            })
                        except ValueError:
                            pass
            
            data['sync'] = sync_data
        else:
            data = self.point_data.copy()
        
        return data
    
    def _create_info_section(self, title, fields):
        section_widget = QWidget(self)
        section_layout = QVBoxLayout(section_widget)
        section_layout.setContentsMargins(0, 0, 0, 0)
        section_layout.setSpacing(10)

        section_layout.addWidget(self._section_header(title))
        
        for label_text, value in fields:
            row_widget = self._create_info_row(label_text, value)
            section_layout.addWidget(row_widget)
        
        return section_widget
    
    def _create_info_row(self, label_text, value_text):
        row_widget = QWidget(self)
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0, 3, 0, 3)
        row_layout.setSpacing(14)

        label = self._create_field_label(label_text, required=False)
        row_layout.addWidget(label, 0)

        value = QLabel(str(value_text), row_widget)
        value.setStyleSheet(self._pd_style("info_value"))
        value.setWordWrap(True)
        value.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        row_layout.addWidget(value, 1)

        return row_widget
    
    def _create_sync_view_section(self, sync_data):
        section_widget = QWidget(self)
        section_layout = QVBoxLayout(section_widget)
        section_layout.setContentsMargins(0, 8, 0, 0)
        section_layout.setSpacing(8)

        section_layout.addWidget(
            self._section_header_row("上报策略", self._TOOLTIP_SYNC_STRATEGY)
        )

        value_style = self._pd_style("info_value")

        for idx, sync_item in enumerate(sync_data, 1):
            strategy = sync_item.get("strategy", "-")
            param = sync_item.get("param", "-")

            item_widget = QWidget(section_widget)
            item_widget.setObjectName("PointDetailSyncRow")
            item_widget.setStyleSheet(self._pd_style("sync_row"))
            item_layout = QHBoxLayout(item_widget)
            item_layout.setContentsMargins(10, 8, 10, 8)
            item_layout.setSpacing(12)

            index_label = QLabel(f"#{idx}", item_widget)
            index_label.setStyleSheet(self._pd_style("sync_index"))
            index_label.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            item_layout.addWidget(index_label, 0)

            display_strategy = self.SYNC_STRATEGY_MAP.get(strategy, strategy)

            strategy_label = QLabel(f"策略：{display_strategy}", item_widget)
            strategy_label.setStyleSheet(value_style)
            strategy_label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            item_layout.addWidget(strategy_label, 1)

            param_str = f"{param}ms" if isinstance(param, int) else str(param)
            param_label = QLabel(f"参数：{param_str}", item_widget)
            param_label.setStyleSheet(value_style)
            param_label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            item_layout.addWidget(param_label, 1)

            section_layout.addWidget(item_widget)
        
        return section_widget
    
    @staticmethod
    def format_timestamp(ts):
        if ts and ts > 0:
            try:
                return datetime.fromtimestamp(ts / 1000).strftime('%m-%d %H:%M:%S')
            except (ValueError, OSError):
                return str(ts)
        elif ts == 0:
            return '-'
        else:
            return str(ts)
    
    @staticmethod
    def _format_read_write(read_write):
        mapping = {'r': '只读', 'w': '只写', 'rw': '读写', '-': '-'}
        return mapping.get(read_write, read_write)

    def showEvent(self, event):
        self.apply_theme()
        super().showEvent(event)

    def apply_theme(self) -> None:
        try:
            sm = global_style_manager
            section_bg = "background: transparent;"
            dialog_style = self._pd_style("dialog") or sm.get_style(
                "window", "detail_dialog"
            )
            if dialog_style:
                self.setStyleSheet(dialog_style)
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

            self.title_label.setStyleSheet(self._pd_style("title"))
            for container in (
                getattr(self, "title_container", None),
                getattr(self, "content_container", None),
                getattr(self, "button_container", None),
            ):
                if container is not None:
                    container.setStyleSheet(section_bg)
            if hasattr(self, "content_scroll") and self.content_scroll:
                self.content_scroll.setStyleSheet(self._pd_style("scroll_area"))
            if hasattr(self, "_content_widget") and self._content_widget:
                self._content_widget.setStyleSheet(self._pd_style("content_panel"))
            self._apply_button_styles()
        except Exception:
            from utils.logger import global_logger
            global_logger.exception("刷新测点详情弹窗主题失败")
