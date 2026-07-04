from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import Qt
from utils.style_manager import global_style_manager
from utils.qt_scale import scaled
from components.publish_control_display import PublishControlDisplay
from components.publish_control_edit import PublishControlEdit
from components.publish_control_core import PublishControlCore
from utils.logger import global_logger

class PublishControl(QWidget):
    """发布控制组件"""
    
    def __init__(self, parent=None, tooltip=None, tab_manager=None):
        super().__init__(parent)
        self.parent = parent
        self.tooltip = tooltip
        self.tab_manager = tab_manager
        
        self.is_edit_mode = False
        
        self.setStyleSheet(global_style_manager.get_style('publish_control', 'container'))
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._display_height = scaled(160, self)
        self._edit_height = scaled(240, self)
        self.setFixedHeight(self._display_height)
        
        self.init_core_components()
        self.init_ui()
        
        self.load_publish_config()
    
    def init_core_components(self):
        """初始化核心组件"""
        self.core = PublishControlCore(self, tooltip=self.tooltip, tab_manager=self.tab_manager)
        self.display = PublishControlDisplay(self, on_edit_clicked=self.switch_to_edit_mode)
        self.edit = PublishControlEdit(
            self, 
            on_save=self.on_save_btn_clicked,
            on_cancel=self.on_cancel_btn_clicked
        )
    
    def init_ui(self):
        """初始化UI组件"""
        self.publish_control_layout = self.core.publish_control_layout
        self.setLayout(self.publish_control_layout)
        
        self.publish_control_layout.insertWidget(1, self.display.fields_container)
        self.publish_control_layout.insertWidget(1, self.edit.edit_fields_container)
        self.publish_control_layout.insertWidget(4, self.edit.edit_bottom_container)
        
        self.edit.edit_fields_container.hide()
        self.edit.edit_bottom_container.hide()
    
    def resizeEvent(self, event):
        """窗口大小变化时调整背景模糊层大小和编辑图标位置"""
        super().resizeEvent(event)
        self.display.update_edit_icon_visibility()
    
    def switch_to_edit_mode(self):
        """切换到编辑模式"""
        if self.is_edit_mode:
            return
        
        self.is_edit_mode = True
        self.setFixedHeight(self._edit_height)
        self.edit.set_field_data(self.core.get_field_data())
        self.update_minute_visibility()
        
        self.display.fields_container.hide()
        self.core.bottom_container.hide()
        self.edit.edit_fields_container.show()
        self.edit.edit_bottom_container.show()
    
    def switch_to_display_mode(self):
        """切换到展示模式"""
        if not self.is_edit_mode:
            return
        
        self.is_edit_mode = False
        self.setFixedHeight(self._display_height)
        
        self.edit.edit_fields_container.hide()
        self.edit.edit_bottom_container.hide()
        self.display.fields_container.show()
        self.core.bottom_container.show()
    
    def on_cancel_btn_clicked(self):
        """取消按钮点击事件处理"""
        self.switch_to_display_mode()
    
    def load_publish_config(self):
        """从配置文件加载发布控制配置"""
        publish_config, is_publishing = self.core.load_publish_config()

        self.display.set_field_data(publish_config)
        self.update_minute_visibility()
        
        if is_publishing:
            self.core.publish_btn.update_icon("Stop.svg")
        else:
            self.core.publish_btn.update_icon("Release.svg")
        self.core._update_publish_btn_tooltip()

        self.core.loop_btn.setEnabled(True)
        self.core.interval_btn.setEnabled(True)
    
    def update_minute_visibility(self):
        """更新整分钟控件的可见性，根据当前发布模式"""
        publish_mode = self.core.get_publish_mode()

        self.display.update_minute_visibility(publish_mode)
        self.edit.update_minute_visibility(publish_mode)
    
    def on_save_btn_clicked(self, field_data):
        """保存按钮点击事件处理"""
        self.core.set_field_data(field_data)
        self.display.set_field_data(field_data)
        self.core.save_publish_config(field_data)
        self.switch_to_display_mode()
        
        if self.tooltip:
            correction_info = field_data.get('correction_info')
            if correction_info:
                corrected = correction_info.get('corrected')
                self.tooltip.show_tooltip(f"整分钟模式下，间隔已修正为 {corrected}s", status="info")
            else:
                self.tooltip.show_tooltip("保存成功", status="success")
    
    def update_field_labels(self):
        """更新字段标签"""
        self.display.set_field_data(self.core.get_field_data())

    def apply_theme(self) -> None:
        """主题切换后刷新发布控制面板样式。"""
        sm = global_style_manager

        self.setStyleSheet(sm.get_style("publish_control", "container"))
        self.core.apply_theme()
        self.display.apply_theme()
        self.edit.apply_theme()
    
    def cleanup(self):
        """清理所有资源"""
        try:
            global_logger.debug("开始清理发布控制容器资源")

            if self.core is not None:
                try:
                    self.core.cleanup()
                except Exception as e:
                    global_logger.error(f"清理核心组件资源失败: {e}")
                self.core = None

            if self.display is not None:
                try:
                    self.display.fields_container.removeEventFilter(self.display)
                except Exception:
                    pass
                try:
                    self.display.edit_icon.removeEventFilter(self.display)
                except Exception:
                    pass
                self.display = None

            if self.edit is not None:
                for btn_name in ("cancel_btn", "save_btn"):
                    btn = getattr(self.edit, btn_name, None)
                    if btn is None:
                        continue
                    try:
                        btn.clicked.disconnect()
                    except TypeError:
                        pass
                self.edit = None

            self.parent = None
            self.tooltip = None
            self.tab_manager = None

            global_logger.debug("发布控制容器资源清理完成")
        except Exception as e:
            global_logger.error(f"清理发布控制容器资源失败: {e}")
