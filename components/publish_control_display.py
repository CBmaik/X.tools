from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtCore import Qt, QEvent
from utils.style_manager import global_style_manager
from utils.path_manager import global_path_manager
from components.toggle_switch import ToggleSwitch

class PublishControlDisplay(QWidget):
    """发布控制展示模式组件"""
    
    def __init__(self, parent=None, on_edit_clicked=None):
        super().__init__(parent)
        self.parent = parent
        self.on_edit_clicked = on_edit_clicked
        
        self.field_data = {
            'publish_mode': '自动',
            'interval': '60',
            'decimal_place': '2',
            'incremental_value': '1',
            'step_size': '0.1',
            'whole_minute': False
        }
        
        self.init_ui()
    
    def init_ui(self):
        """初始化展示模式UI组件"""
        self.fields_container = QWidget(self)
        self.fields_container.setFixedHeight(64)
        self.fields_container.setStyleSheet("background: transparent;")
        
        self.fields_container_layout = QVBoxLayout(self.fields_container)
        self.fields_container_layout.setSpacing(4)
        self.fields_container_layout.setContentsMargins(0, 0, 0, 0)
        
        first_row = QWidget(self.fields_container)
        first_row.setFixedHeight(30)
        first_row.setStyleSheet("background: transparent;")
        first_row_layout = QHBoxLayout(first_row)
        first_row_layout.setSpacing(16)
        first_row_layout.setContentsMargins(15, 0, 15, 0)
        first_row_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        
        self.mode_label = QLabel("", first_row)
        self.mode_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        first_row_layout.addWidget(self.mode_label)
        
        self.interval_label = QLabel("", first_row)
        self.interval_label.setStyleSheet(global_style_manager.get_style('publish_control', 'field_label'))
        self.interval_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        first_row_layout.addWidget(self.interval_label)
        
        self.decimal_label = QLabel("", first_row)
        self.decimal_label.setStyleSheet(global_style_manager.get_style('publish_control', 'field_label'))
        self.decimal_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        first_row_layout.addWidget(self.decimal_label)
        first_row_layout.addStretch(1)
        
        second_row = QWidget(self.fields_container)
        second_row.setFixedHeight(30)
        second_row.setStyleSheet("background: transparent;")
        second_row_layout = QHBoxLayout(second_row)
        second_row_layout.setSpacing(16)
        second_row_layout.setContentsMargins(15, 0, 15, 0)
        second_row_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        
        self.start_value_label = QLabel("", second_row)
        self.start_value_label.setStyleSheet(global_style_manager.get_style('publish_control', 'field_label'))
        self.start_value_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        second_row_layout.addWidget(self.start_value_label)
        
        self.step_label = QLabel("", second_row)
        self.step_label.setStyleSheet(global_style_manager.get_style('publish_control', 'field_label'))
        self.step_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        second_row_layout.addWidget(self.step_label)
        
        self.minute_layout = QHBoxLayout()
        self.minute_layout.setSpacing(4)
        self.minute_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.minute_layout.setContentsMargins(0, 0, 0, 0)
        
        self.minute_label = QLabel("整分钟:", second_row)
        self.minute_label.setStyleSheet(global_style_manager.get_style('publish_control', 'field_label'))
        self.minute_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.minute_layout.addWidget(self.minute_label)
        
        self.whole_minute_switch = ToggleSwitch(second_row)
        self.whole_minute_switch.setFixedSize(30, 16)
        self.whole_minute_switch.is_editable = False
        self.minute_layout.addWidget(self.whole_minute_switch)
        
        second_row_layout.addLayout(self.minute_layout)
        second_row_layout.addStretch(1)
        
        self.fields_container_layout.addWidget(first_row)
        self.fields_container_layout.addWidget(second_row)
        
        edit_icon_path = global_path_manager.get_icon_path("Edit.svg")
        self.edit_icon = QSvgWidget(edit_icon_path, self.fields_container)
        self.edit_icon.setFixedSize(40, 40)
        self.edit_icon.setStyleSheet("background: transparent;")
        self.edit_icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.edit_icon.hide()
        
        self.update_edit_icon_position()
        
        self.fields_container.installEventFilter(self)
        self.edit_icon.installEventFilter(self)
        
        self.update_field_labels()
    
    def _get_mode_style(self, publish_mode):
        """根据发布模式返回对应的样式"""
        from utils.theme_styles import publish_mode_auto_stylesheet, publish_mode_manual_stylesheet

        if publish_mode == "自动":
            return publish_mode_auto_stylesheet()
        return publish_mode_manual_stylesheet()
    
    def update_edit_icon_position(self):
        """更新编辑图标的位置，使其居中显示在字段容器上"""
        container_rect = self.fields_container.rect()
        icon_rect = self.edit_icon.rect()
        x = (container_rect.width() - icon_rect.width()) // 2
        y = (container_rect.height() - icon_rect.height()) // 2
        self.edit_icon.move(x, y)
    
    def _get_all_labels(self):
        """获取所有可变样式的标签列表"""
        return [self.interval_label, self.decimal_label, self.start_value_label, self.step_label, self.minute_label]
    
    def eventFilter(self, obj, event):
        """事件过滤器，处理鼠标进入/离开和点击事件"""
        if obj == self.fields_container:
            if event.type() == QEvent.Type.Enter:
                self.edit_icon.show()
                dimmed_style = global_style_manager.get_style('publish_control', 'field_label_dimmed')
                if dimmed_style:
                    for field in self._get_all_labels():
                        field.setStyleSheet(dimmed_style)
                    self.mode_label.setStyleSheet(
                        self._get_mode_style(self.field_data.get('publish_mode', '自动')).replace("font-weight: bold;", "font-weight: bold; opacity: 0.5;")
                    )
                    self.whole_minute_switch.is_dimmed = True
                return True
            elif event.type() == QEvent.Type.Leave:
                self.edit_icon.hide()
                normal_style = global_style_manager.get_style('publish_control', 'field_label')
                for field in self._get_all_labels():
                    field.setStyleSheet(normal_style)
                self.mode_label.setStyleSheet(self._get_mode_style(self.field_data.get('publish_mode', '自动')))
                self.whole_minute_switch.is_dimmed = False
                return True
            elif event.type() == QEvent.Type.MouseButtonPress:
                if self.on_edit_clicked:
                    self.on_edit_clicked()
                return True
        elif obj == self.edit_icon:
            if event.type() == QEvent.Type.MouseButtonPress:
                if self.on_edit_clicked:
                    self.on_edit_clicked()
                return True
        return super().eventFilter(obj, event)
    
    def update_field_labels(self):
        """根据字段数据更新展示标签"""
        publish_mode = self.field_data.get('publish_mode', '自动')
        self.mode_label.setText(f"模式：{publish_mode}")
        self.mode_label.setStyleSheet(self._get_mode_style(publish_mode))

        if publish_mode == "自动":
            self.interval_label.setText("间隔：上报策略")
        else:
            self.interval_label.setText(f"间隔：{self.field_data['interval']}s")
        self.decimal_label.setText(f"小数位：{self.field_data.get('decimal_place', '2')}")
        self.start_value_label.setText(f"起始值：{self.field_data.get('incremental_value', '1')}")
        self.step_label.setText(f"步长：{self.field_data.get('step_size', '0.1')}")
        self.whole_minute_switch.is_on = self.field_data.get('whole_minute', False)
    
    def set_field_data(self, field_data):
        """设置字段数据"""
        self.field_data.update(field_data)
        self.update_field_labels()
    
    def get_field_data(self):
        """获取字段数据"""
        return self.field_data
    
    def update_edit_icon_visibility(self):
        """更新编辑图标的可见性"""
        self.update_edit_icon_position()
    
    def update_minute_visibility(self, publish_mode):
        """根据发布模式更新整分钟控件的可见性"""
        is_visible = (publish_mode == "手动")
        self.minute_label.setVisible(is_visible)
        self.whole_minute_switch.setVisible(is_visible)

    def apply_theme(self) -> None:
        """主题切换后刷新展示模式标签样式。"""
        normal_style = global_style_manager.get_style("publish_control", "field_label")
        for field in self._get_all_labels():
            field.setStyleSheet(normal_style)
        self.update_field_labels()
