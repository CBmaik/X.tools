from PyQt6.QtWidgets import QWidget
from utils.style_manager import global_style_manager
from components.background_blur_mixin import BackgroundBlurMixin
from components.publish_control_display import PublishControlDisplay
from components.publish_control_edit import PublishControlEdit
from components.publish_control_core import PublishControlCore
from components.publish_control_abstract import PublishControlAbstract

class PublishControl(QWidget, BackgroundBlurMixin):
    """发布控制组件"""
    
    def __init__(self, parent=None, tooltip=None, tab_manager=None):
        super().__init__(parent)
        self.parent = parent
        self.tooltip = tooltip
        self.tab_manager = tab_manager
        
        # 初始化编辑模式状态
        self.is_edit_mode = False
        
        # 初始化抽象核心功能
        self.abstract_core = PublishControlAbstract(parent, tooltip, tab_manager)
        
        # 设置样式
        self.setStyleSheet(global_style_manager.get_style('publish_control', 'container'))
        self.setFixedHeight(160)
        
        # 初始化核心组件
        self.init_core_components()
        
        # 初始化UI
        self.init_ui()
        
        # 初始化背景模糊层
        self.init_background_blur(parent=self, border_radius=10)
        
        # 加载发布控制配置
        self.load_publish_config()
    
    def init_core_components(self):
        """初始化核心组件"""
        # 初始化核心逻辑组件
        self.core = PublishControlCore(self, tooltip=self.tooltip, tab_manager=self.tab_manager)
        
        # 初始化展示模式组件
        self.display = PublishControlDisplay(self, on_edit_clicked=self.switch_to_edit_mode)
        
        # 初始化编辑模式组件
        self.edit = PublishControlEdit(
            self, 
            on_save=self.on_save_btn_clicked,
            on_cancel=self.on_cancel_btn_clicked
        )
    
    def init_ui(self):
        """初始化UI组件"""
        # 为发布控制容器添加垂直布局
        self.publish_control_layout = self.core.publish_control_layout
        self.setLayout(self.publish_control_layout)
        
        # 将展示组件插入到布局中
        self.publish_control_layout.insertWidget(1, self.display.fields_container)
        
        # 将编辑组件插入到布局中
        self.publish_control_layout.insertWidget(1, self.edit.edit_fields_container)
        self.publish_control_layout.insertWidget(4, self.edit.edit_bottom_container)
        
        # 初始隐藏编辑模式组件
        self.edit.edit_fields_container.hide()
        self.edit.edit_bottom_container.hide()
    
    def resizeEvent(self, event):
        """窗口大小变化时调整背景模糊层大小和编辑图标位置"""
        super().resizeEvent(event)
        if hasattr(self, 'background_blur'):
            self.background_blur.setGeometry(self.rect())
        # 更新编辑图标位置
        if hasattr(self.display, 'edit_icon') and hasattr(self.display, 'fields_container'):
            self.display.update_edit_icon_visibility()
    
    def switch_to_edit_mode(self):
        """切换到编辑模式"""
        # 检查是否已经在编辑模式
        if self.is_edit_mode:
            return
        
        # 更新编辑模式状态
        self.is_edit_mode = True
        self.core.set_edit_mode(True)
        
        # 调整组件高度
        self.setFixedHeight(240)
        
        # 将当前字段数据填充到输入框
        self.edit.set_field_data(self.core.get_field_data())
        
        # 根据当前发布模式更新编辑组件的整分钟控件可见性
        self.update_minute_visibility()
        
        # 隐藏展示模式组件
        self.display.fields_container.hide()
        self.core.bottom_container.hide()
        
        # 显示编辑模式组件
        self.edit.edit_fields_container.show()
        self.edit.edit_bottom_container.show()
    
    def switch_to_display_mode(self):
        """切换到展示模式"""
        if not self.is_edit_mode:
            return
        
        # 更新编辑模式状态
        self.is_edit_mode = False
        self.core.set_edit_mode(False)
        
        # 恢复组件高度
        self.setFixedHeight(160)
        
        # 隐藏编辑模式组件
        self.edit.edit_fields_container.hide()
        self.edit.edit_bottom_container.hide()
        
        # 显示展示模式组件
        self.display.fields_container.show()
        self.core.bottom_container.show()
    
    def on_publish_btn_clicked(self):
        """发布/停止按钮点击事件处理"""
        self.core.on_publish_btn_clicked()
    
    def on_cancel_btn_clicked(self):
        """取消按钮点击事件处理"""
        # 直接切换回展示模式，不保存数据
        self.switch_to_display_mode()
    
    def load_publish_config(self):
        """从配置文件加载发布控制配置"""
        # 调用抽象核心的方法加载配置
        publish_config, is_publishing = self.abstract_core.load_publish_config()
        
        # 更新核心组件和展示组件的字段数据
        self.core.set_field_data(publish_config)
        self.display.set_field_data(publish_config)
        
        # 根据加载的发布模式初始化整分钟控件可见性
        self.update_minute_visibility()
        
        # 根据当前页签的发布状态更新按钮图标和发布模式按钮的可用性
        if hasattr(self.core, 'publish_btn'):
            if is_publishing:
                self.core.publish_btn.update_icon("Stop.svg")
            else:
                self.core.publish_btn.update_icon("Release.svg")
            if hasattr(self.core, '_update_publish_btn_tooltip'):
                self.core._update_publish_btn_tooltip()

        # 发布模式按钮始终可用，确保发布过程中也可以修改配置
        if hasattr(self.core, 'loop_btn') and hasattr(self.core, 'interval_btn'):
            self.core.loop_btn.setEnabled(True)
            self.core.interval_btn.setEnabled(True)
    
    def update_minute_visibility(self):
        """更新整分钟控件的可见性，根据当前发布模式"""
        publish_mode = self.core.get_publish_mode()
        
        # 调用抽象核心的方法更新整分钟控件可见性
        self.abstract_core.update_minute_visibility(publish_mode)
        
        # 更新展示组件的整分钟控件可见性
        if hasattr(self.display, 'update_minute_visibility'):
            self.display.update_minute_visibility(publish_mode)
        
        # 更新编辑组件的整分钟控件可见性
        if hasattr(self.edit, 'update_minute_visibility'):
            self.edit.update_minute_visibility(publish_mode)
    
    def save_publish_config(self, field_data):
        """保存发布控制配置到文件"""
        # 调用抽象核心的方法保存配置
        self.abstract_core.save_publish_config(field_data)
    
    def on_save_btn_clicked(self, field_data):
        """保存按钮点击事件处理"""
        # 保存数据到核心组件
        self.core.set_field_data(field_data)
        
        # 更新展示组件的字段数据
        self.display.set_field_data(field_data)
        
        # 保存到配置文件
        self.save_publish_config(field_data)
        
        # 切换回展示模式
        self.switch_to_display_mode()
        
        # 显示修正提示（如果有），优先级高于保存成功提示
        if self.tooltip:
            correction_info = field_data.get('correction_info')
            if correction_info:
                corrected = correction_info.get('corrected')
                self.tooltip.show_tooltip(f"整分钟模式下，间隔已修正为 {corrected}s", status="info")
            else:
                # 没有修正时，显示保存成功提示
                self.tooltip.show_tooltip("保存成功", status="success")
    
    def on_mode_btn_clicked(self, mode):
        """发布模式按钮点击事件处理"""
        self.core.on_mode_btn_clicked(mode)
    
    # 以下是为了保持API兼容性而添加的属性和方法
    @property
    def is_publishing(self):
        """获取发布状态"""
        return self.core.get_publishing_status()
    
    @is_publishing.setter
    def is_publishing(self, value):
        """设置发布状态"""
        self.core.is_publishing = value
    
    @property
    def publish_mode(self):
        """获取发布模式"""
        return self.core.get_publish_mode()
    
    @publish_mode.setter
    def publish_mode(self, value):
        """设置发布模式"""
        self.core.set_publish_mode(value)
    
    @property
    def field_data(self):
        """获取字段数据"""
        return self.core.get_field_data()
    
    @field_data.setter
    def field_data(self, value):
        """设置字段数据"""
        self.core.set_field_data(value)
    
    # 为了保持兼容性，添加对原有组件的引用
    @property
    def publish_btn(self):
        """获取发布按钮"""
        return self.core.publish_btn
    
    @property
    def loop_btn(self):
        """获取循环按钮"""
        return self.core.loop_btn
    
    @property
    def interval_btn(self):
        """获取间隔按钮"""
        return self.core.interval_btn
    
    @property
    def fields_container(self):
        """获取字段容器"""
        return self.display.fields_container
    
    @property
    def bottom_container(self):
        """获取底部容器"""
        return self.core.bottom_container
    
    @property
    def edit_fields_container(self):
        """获取编辑字段容器"""
        return self.edit.edit_fields_container
    
    @property
    def edit_bottom_container(self):
        """获取编辑底部容器"""
        return self.edit.edit_bottom_container
    
    @property
    def edit_icon(self):
        """获取编辑图标"""
        return self.display.edit_icon
    
    def update_field_labels(self):
        """更新字段标签"""
        self.display.set_field_data(self.core.get_field_data())
    
    def update_edit_icon_position(self):
        """更新编辑图标位置"""
        self.display.update_edit_icon_position()
    
    def cleanup(self):
        """
        清理所有资源
        """
        try:
            from utils.logger import global_logger
            global_logger.debug("开始清理发布控制容器资源")
            
            # 清理子组件资源
            if hasattr(self, 'core') and self.core is not None:
                try:
                    if hasattr(self.core, 'cleanup'):
                        self.core.cleanup()
                except Exception as e:
                    global_logger.error(f"清理核心组件资源失败: {e}")
                self.core = None
            
            if hasattr(self, 'display') and self.display is not None:
                # 清理事件过滤器
                if hasattr(self.display, 'fields_container'):
                    try:
                        self.display.fields_container.removeEventFilter(self.display)
                    except Exception:
                        pass
                if hasattr(self.display, 'edit_icon'):
                    try:
                        self.display.edit_icon.removeEventFilter(self.display)
                    except Exception:
                        pass
                self.display = None
            
            if hasattr(self, 'edit') and self.edit is not None:
                # 清理按钮信号连接
                for btn_name in ['cancel_btn', 'save_btn']:
                    if hasattr(self.edit, btn_name) and getattr(self.edit, btn_name) is not None:
                        try:
                            getattr(self.edit, btn_name).clicked.disconnect()
                        except TypeError:
                            pass
                self.edit = None
            
            # 清理抽象核心资源
            if hasattr(self, 'abstract_core') and self.abstract_core is not None:
                try:
                    if hasattr(self.abstract_core, 'cleanup'):
                        self.abstract_core.cleanup()
                except Exception as e:
                    global_logger.error(f"清理抽象核心资源失败: {e}")
                self.abstract_core = None
            
            # 清理引用
            self.parent = None
            self.tooltip = None
            self.tab_manager = None
            
            global_logger.debug("发布控制容器资源清理完成")
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"清理发布控制容器资源失败: {e}")
