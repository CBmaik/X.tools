from PyQt6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QWidget, QScrollArea,
)
from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from datetime import datetime

from utils.style_manager import global_style_manager
from utils.theme_palette import surface_primary, text_primary
from components.trimmed_line_edit import TrimmedLineEdit
from components.dialogs.base_dialog import ModalDialog
from components.dialogs.dialog_chrome import install_dialog_chrome


class EventDetailDialog(ModalDialog):

    data_saved = pyqtSignal(dict)

    def __init__(self, parent=None, event_data=None):
        super().__init__(parent)
        
        self.original_data = {}
        if event_data:
            self.original_data = event_data.copy()
        
        self.event_data = event_data or {}
        
        self.is_edit_mode = False
        self.edit_fields = {}
        self.out_param_edit_fields = []
        
        self.setWindowTitle("事件详情")
        self.setFixedSize(520, 500)
        self.setModal(True)
        
        dialog_style = global_style_manager.get_style(
            "point_detail_dialog", "dialog"
        ) or global_style_manager.get_style("window", "detail_dialog")
        if dialog_style:
            self.setStyleSheet(dialog_style)

        self.center_on_screen()
        self.init_layout()

    def showEvent(self, event):
        self.apply_theme()
        super().showEvent(event)

    def apply_theme(self) -> None:
        """主题切换后刷新事件详情弹窗样式。"""
        sm = global_style_manager
        dialog_style = sm.get_style("point_detail_dialog", "dialog")
        if dialog_style:
            self.setStyleSheet(dialog_style)
        if hasattr(self, '_chrome_header'):
            self._chrome_header.apply_theme()
        section_bg = "background: transparent;"
        if hasattr(self, "title_label") and self.title_label:
            self.title_label.setStyleSheet(sm.get_style("point_detail_dialog", "title"))
        for container in (
            getattr(self, "title_container", None),
            getattr(self, "content_container", None),
            getattr(self, "button_container", None),
        ):
            if container is not None:
                container.setStyleSheet(section_bg)
        if hasattr(self, "content_scroll") and self.content_scroll:
            scroll_style = sm.get_style("point_detail_dialog", "scroll_area")
            if scroll_style:
                self.content_scroll.setStyleSheet(scroll_style)
        content_widget = getattr(self, "_content_widget", None)
        if content_widget is not None:
            panel_style = sm.get_style("point_detail_dialog", "content_panel")
            if panel_style:
                content_widget.setStyleSheet(panel_style)
        if hasattr(self, "edit_toggle_btn") and hasattr(self, "close_save_btn"):
            self._apply_button_styles()
    
    def init_layout(self):
        self.layout = QVBoxLayout(self)
        self.layout.setSpacing(15)
        self.layout.setContentsMargins(0, 0, 0, 15)
        install_dialog_chrome(self, self.layout, "事件详情")
        
        self.title_container = QWidget(self)
        title_layout = QHBoxLayout(self.title_container)
        title_layout.setContentsMargins(15, 10, 15, 5)
        title_layout.setSpacing(0)
        
        self.title_label = QLabel("事件详情")
        self.title_label.setStyleSheet(
            global_style_manager.get_style("point_detail_dialog", "title")
        )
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
        
        self.button_container = self._create_button_area()
        self.layout.addWidget(self.button_container)
    
    def _create_button_area(self):
        button_container = QWidget(self)
        button_layout = QHBoxLayout(button_container)
        button_layout.setContentsMargins(15, 0, 15, 0)
        button_layout.setSpacing(10)
        
        button_layout.addStretch()
        
        self.edit_toggle_btn = QPushButton("编辑")
        self.edit_toggle_btn.setFixedHeight(36)
        self.edit_toggle_btn.setFixedWidth(80)
        self.edit_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_toggle_btn.clicked.connect(self._on_edit_toggle_clicked)
        button_layout.addWidget(self.edit_toggle_btn)
        
        self.close_save_btn = QPushButton("关闭")
        self.close_save_btn.setFixedHeight(36)
        self.close_save_btn.setFixedWidth(80)
        self.close_save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_save_btn.clicked.connect(self._on_close_save_clicked)
        button_layout.addWidget(self.close_save_btn)
        
        self._apply_button_styles()
        
        return button_container
    
    def _apply_button_styles(self):
        if self.is_edit_mode:
            edit_style = global_style_manager.get_style('form', 'detail_edit_secondary')
            close_style = global_style_manager.get_style('form', 'button')
        else:
            edit_style = global_style_manager.get_style('form', 'detail_edit_primary')
            close_style = global_style_manager.get_style('form', 'detail_close')
        
        self.edit_toggle_btn.setStyleSheet(edit_style)
        self.close_save_btn.setStyleSheet(close_style)
    
    def _on_edit_toggle_clicked(self):
        if not self.is_edit_mode:
            self._enter_edit_mode()
        else:
            self._cancel_edit_mode()
    
    def _dismiss_dialog(self) -> None:
        self.reject()

    def _on_close_save_clicked(self):
        if self.is_edit_mode:
            self._save_and_exit()
        else:
            self._dismiss_dialog()
    
    def _enter_edit_mode(self):
        self.is_edit_mode = True
        self.backup_data = self.event_data.copy() if self.event_data else {}
        
        self._populate_edit_fields()
        self.view_content_widget.setVisible(False)
        self.edit_content_widget.setVisible(True)
        
        self.edit_toggle_btn.setText("取消")
        self.close_save_btn.setText("保存")
        self._apply_button_styles()
        
        self.title_label.setText("编辑事件")
    
    def _cancel_edit_mode(self):
        self.is_edit_mode = False
        self.event_data = self.backup_data.copy() if self.backup_data else (self.original_data.copy() if self.original_data else {})
        
        self._populate_view_content()
        self.edit_content_widget.setVisible(False)
        self.view_content_widget.setVisible(True)
        
        self.edit_toggle_btn.setText("编辑")
        self.close_save_btn.setText("关闭")
        self._apply_button_styles()
        
        self.title_label.setText("事件详情")
    
    def _save_and_exit(self):
        edited_data = self._collect_current_data()
        
        if not edited_data.get('code') or not edited_data.get('code').strip():
            from components.confirm_dialog import ConfirmDialog
            ConfirmDialog.show_warning(self, "验证失败", "事件标识符不能为空！")
            return
        
        if not edited_data.get('expression') or not edited_data.get('expression').strip():
            ConfirmDialog.show_warning(self, "验证失败", "输出条件不能为空！")
            return
        
        self.event_data = edited_data
        self.original_data = edited_data.copy()
        
        self.is_edit_mode = False
        
        self._populate_view_content()
        self.edit_content_widget.setVisible(False)
        self.view_content_widget.setVisible(True)
        
        self.edit_toggle_btn.setText("编辑")
        self.close_save_btn.setText("关闭")
        self._apply_button_styles()
        
        self.title_label.setText("事件详情")

        self.close_save_btn.setFocus(Qt.FocusReason.OtherFocusReason)
        QTimer.singleShot(0, lambda d=edited_data: self.data_saved.emit(d))
    
    def _create_content_area(self):
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_style = global_style_manager.get_style("point_detail_dialog", "scroll_area")
        if scroll_style:
            scroll_area.setStyleSheet(scroll_style)
        else:
            scroll_area.setStyleSheet("""
                QScrollArea { background: transparent; border: none; }
            """)
        
        content_widget = QWidget()
        content_widget.setObjectName('content_widget')
        panel_style = global_style_manager.get_style("point_detail_dialog", "content_panel")
        if panel_style:
            content_widget.setStyleSheet(panel_style)
        else:
            content_widget.setStyleSheet(f"""
                QWidget#content_widget {{
                    background-color: {surface_primary()};
                    border-radius: 10px;
                }}
            """)
        self._content_widget = content_widget
        
        self.content_layout = QVBoxLayout(content_widget)
        self.content_layout.setContentsMargins(20, 18, 20, 18)
        self.content_layout.setSpacing(12)
        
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
        self._build_edit_content()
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
            ('事件类型', self._format_event_type(self.event_data.get('type', self.event_data.get('eventType', '-')))),
            ('事件标识符', self.event_data.get('code', '-')),
            ('输出条件', self.event_data.get('expression', '-')),
            ('发布时间', self.format_timestamp(self.event_data.get('ts', 0))),
        ])
        self.view_layout.addWidget(basic_group)
        
        in_params = self.event_data.get('inParams', [])
        if in_params:
            in_params_group = self._create_params_section('输入参数', in_params, editable=False)
            self.view_layout.addWidget(in_params_group)
        
        out_params = self.event_data.get('outParams', [])
        if out_params:
            out_params_group = self._create_params_section('输出参数', out_params, editable=False)
            self.view_layout.addWidget(out_params_group)
    
    def _build_edit_content(self):
        while self.edit_layout.count():
            item = self.edit_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        
        form_widget = QWidget()
        form_layout = QVBoxLayout(form_widget)
        form_layout.setContentsMargins(0, 0, 0, 0)
        form_layout.setSpacing(12)
        
        label_style = global_style_manager.get_style('form', 'label')
        
        fields_config = [
            ('type', '事件类型', True, self.event_data.get('type', 'Alert'), '请选择事件类型'),
            ('code', '事件标识符', True, self.event_data.get('code', ''), '请输入事件标识符'),
            ('expression', '输出条件', True, self.event_data.get('expression', ''), '请输入输出条件，如：key==1'),
        ]
        
        self.edit_fields = {}
        
        for field_name, label_text, required, value, placeholder in fields_config:
            row_widget = QWidget()
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 2, 0, 2)
            row_layout.setSpacing(12)
            
            label = QLabel(f'{label_text}:')
            if required:
                label.setText(f'* {label_text}:')
            label.setStyleSheet(label_style)
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row_layout.addWidget(label, 0)
            
            input_field = TrimmedLineEdit(str(value))
            input_field.setPlaceholderText(placeholder)
            input_field.setStyleSheet(global_style_manager.get_style('form', 'input'))
            row_layout.addWidget(input_field, 1)
            
            self.edit_fields[field_name] = input_field
            form_layout.addWidget(row_widget)
        
        self.edit_layout.addWidget(form_widget)
        
        out_params = self.event_data.get('outParams', [])
        if out_params:
            out_params_group = self._create_params_section('输出参数', out_params, editable=True)
            self.edit_layout.addWidget(out_params_group)
    
    def _populate_edit_fields(self):
        self.edit_fields.get('type', TrimmedLineEdit()).setText(str(self.event_data.get('type', 'Alert')))
        self.edit_fields.get('code', TrimmedLineEdit()).setText(str(self.event_data.get('code', '')))
        self.edit_fields.get('expression', TrimmedLineEdit()).setText(str(self.event_data.get('expression', '')))
        
        out_params = self.event_data.get('outParams', [])
        if out_params and self.out_param_edit_fields:
            for i, param in enumerate(out_params):
                if i < len(self.out_param_edit_fields):
                    param_fields = self.out_param_edit_fields[i]
                    output_point = param.get('point', '-')
                    if output_point == '-' or output_point == '':
                        output_point = param.get('val', '-')
                    param_fields.get('key', TrimmedLineEdit()).setText(str(param.get('key', '')))
                    param_fields.get('point', TrimmedLineEdit()).setText(str(output_point))
    
    def _create_info_section(self, title, fields):
        section_widget = QWidget()
        section_layout = QVBoxLayout(section_widget)
        section_layout.setContentsMargins(0, 0, 0, 0)
        section_layout.setSpacing(10)
        
        title_label = QLabel(title)
        title_label.setStyleSheet("""
            color: rgba(13, 148, 136, 0.9);
            font-size: 14px;
            font-weight: bold;
            padding-bottom: 4px;
            border-bottom: 1px solid rgba(13, 148, 136, 0.3);
        """)
        section_layout.addWidget(title_label)
        
        for label_text, value in fields:
            row_widget = self._create_info_row(label_text, value)
            section_layout.addWidget(row_widget)
        
        return section_widget
    
    def _create_params_section(self, title, params, editable=False):
        section_widget = QWidget()
        section_layout = QVBoxLayout(section_widget)
        section_layout.setContentsMargins(0, 14, 0, 0)
        section_layout.setSpacing(10)
        
        title_label = QLabel(title)
        title_label.setStyleSheet("""
            color: rgba(13, 148, 136, 0.9);
            font-size: 14px;
            font-weight: bold;
            padding-bottom: 4px;
            border-bottom: 1px solid rgba(13, 148, 136, 0.3);
        """)
        section_layout.addWidget(title_label)
        
        if editable:
            self.out_param_edit_fields = []
        
        for idx, param in enumerate(params, 1):
            param_widget = QWidget()
            param_layout = QVBoxLayout(param_widget)
            param_layout.setContentsMargins(0, 4, 0, 4)
            param_layout.setSpacing(6)
            
            index_label = QLabel(f'参数 #{idx}')
            index_label.setStyleSheet("""
                color: rgba(13, 148, 136, 0.85);
                font-size: 13px;
                font-weight: bold;
            """)
            param_layout.addWidget(index_label)
            
            output_point = param.get('point', '-')
            if output_point == '-' or output_point == '':
                output_point = param.get('val', '-')
            
            condition = param.get('condition', '-')
            if condition == '-' or condition == '':
                condition = self.event_data.get('expression', '-')
            
            if editable:
                label_style = global_style_manager.get_style('form', 'label')
                param_fields_config = [
                    ('key', '测点标识符', param.get('key', '')),
                    ('point', '输出测点', output_point),
                ]
                
                param_edit_fields = {'idx': idx}
                
                for field_name, field_label, field_value in param_fields_config:
                    row_widget = QWidget()
                    row_layout = QHBoxLayout(row_widget)
                    row_layout.setContentsMargins(0, 2, 0, 2)
                    row_layout.setSpacing(12)
                    
                    label = QLabel(f'{field_label}:')
                    label.setStyleSheet(label_style)
                    label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    row_layout.addWidget(label, 0)
                    
                    input_field = TrimmedLineEdit(str(field_value))
                    input_field.setStyleSheet(global_style_manager.get_style('form', 'input'))
                    row_layout.addWidget(input_field, 1)
                    
                    param_edit_fields[field_name] = input_field
                    row_widget.setStyleSheet("margin-left: 12px;")
                    param_layout.addWidget(row_widget)
                
                self.out_param_edit_fields.append(param_edit_fields)
            else:
                param_fields = [
                    ('测点标识符', param.get('key', '-')),
                    ('输出测点', output_point),
                    ('更新时间', self.format_timestamp(param.get('ts', 0))),
                ]
                
                for field_label, field_value in param_fields:
                    row_widget = self._create_info_row(field_label, field_value)
                    row_widget.setStyleSheet("margin-left: 12px;")
                    param_layout.addWidget(row_widget)
            
            section_layout.addWidget(param_widget)
        
        return section_widget
    
    def _create_info_row(self, label_text, value_text):
        row_widget = QWidget()
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0, 4, 0, 4)
        row_layout.setSpacing(12)
        
        label = QLabel(f'{label_text}:')
        label.setStyleSheet(global_style_manager.get_style('form', 'label'))
        label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row_layout.addWidget(label, 0)
        
        value = QLabel(str(value_text))
        info_style = global_style_manager.get_style("point_detail_dialog", "info_value")
        if info_style:
            value.setStyleSheet(info_style)
        else:
            value.setStyleSheet(
                f"color: {text_primary()}; font-size: 14px;"
                "font-family: Consolas, 'Segoe UI', monospace;"
            )
        value.setWordWrap(True)
        value.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        row_layout.addWidget(value, 1)
        
        return row_widget
    
    def _collect_current_data(self):
        data = {}
        
        if self.is_edit_mode:
            data['type'] = self.edit_fields.get('type', TrimmedLineEdit()).text().strip() or 'Alert'
            data['code'] = self.edit_fields.get('code', TrimmedLineEdit()).text().strip()
            data['expression'] = self.edit_fields.get('expression', TrimmedLineEdit()).text().strip()
            
            data['ts'] = self.original_data.get('ts', 0)
            data['inParams'] = self.original_data.get('inParams', [])
            
            out_params = []
            if hasattr(self, 'out_param_edit_fields') and self.out_param_edit_fields:
                for param_fields in self.out_param_edit_fields:
                    key = param_fields.get('key', TrimmedLineEdit()).text().strip()
                    point = param_fields.get('point', TrimmedLineEdit()).text().strip()
                    
                    if key:
                        out_param = {'key': key}
                        if point:
                            out_param['point'] = point
                        out_params.append(out_param)
            
            if not out_params:
                out_params = self.original_data.get('outParams', [])
            
            data['outParams'] = out_params
        else:
            data = self.event_data.copy()
        
        return data
    
    @staticmethod
    def _format_event_type(event_type):
        mapping = {
            'Info': '信息',
            'Alert': '告警',
            'Error': '故障',
            'INFO': '信息',
            'ALERT': '告警',
            'ERROR': '故障',
        }
        return mapping.get(event_type, event_type)
    
    @staticmethod
    def format_timestamp(ts):
        if ts and ts > 0:
            try:
                if ts > 10**12:
                    ts = ts / 1000
                return datetime.fromtimestamp(ts).strftime('%m-%d %H:%M:%S')
            except (ValueError, OSError):
                return str(ts)
        elif ts == 0:
            return '-'
        else:
            return str(ts)
