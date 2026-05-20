from PyQt6.QtWidgets import QWidget
from utils.page_config_manager import PageConfigManager
from utils.logger import global_logger

class PublishControlAbstract(QWidget):
    """发布控制抽象基类，封装核心逻辑"""
    
    def __init__(self, parent=None, tooltip=None, tab_manager=None):
        super().__init__(parent)
        self.parent = parent
        self.tooltip = tooltip
        self.tab_manager = tab_manager
        
        # 初始化配置管理器
        self.config_manager = PageConfigManager(parent=parent, tooltip=tooltip)
        
        # 初始化字段数据存储
        self.field_data = {
            'publish_mode': '自动',
            'interval': '60',
            'decimal_place': '2',
            'incremental_value': '1',
            'step_size': '0.1',
            'whole_minute': False
        }
        
        # 初始化发布控制配置缓存，键为页签标题，值为配置字典
        self.publish_config_cache = {}
        
        # 初始化编辑模式状态
        self.is_edit_mode = False
        

    
    def get_current_tab_data(self):
        """获取当前活动页签数据"""
        if not self.tab_manager or self.tab_manager.active_tab_index >= len(self.tab_manager.tab_pages):
            return None
        return self.tab_manager.tab_pages[self.tab_manager.active_tab_index]
    
    def set_field_data(self, field_data):
        """设置字段数据"""
        # 检查是否更新了字段
        old_interval = self.field_data.get('interval', '60')
        old_publish_mode = self.field_data.get('publish_mode', '自动')
        
        self.field_data.update(field_data)
        
        new_interval = self.field_data.get('interval', '60')
        new_publish_mode = self.field_data.get('publish_mode', '自动')
        
        # 更新发布模式
        if old_publish_mode != new_publish_mode:
            self.publish_mode = new_publish_mode
            # 保持整分钟状态不变，确保切换模式时不影响其他配置
            # 不再根据发布模式强制更改整分钟状态
        
        # 如果interval发生变化，并且当前正在发布，更新发布间隔
        if old_interval != new_interval and self.get_publishing_status():
            current_tab_data = self.get_current_tab_data()
            if current_tab_data:
                from utils.mqtt import global_mqtt_manager
                # 转换为毫秒
                interval_seconds = int(new_interval)
                publish_interval = interval_seconds * 1000
                global_mqtt_manager.set_publish_interval(current_tab_data['title'], publish_interval)
    
    def get_field_data(self):
        """获取字段数据"""
        return self.field_data
    
    def set_edit_mode(self, is_edit_mode):
        """设置编辑模式状态"""
        self.is_edit_mode = is_edit_mode
    
    def get_publishing_status(self):
        """获取发布状态"""
        current_tab_data = self.get_current_tab_data()
        if current_tab_data:
            return current_tab_data.get('is_publishing', False)
        return False
    
    def set_publish_mode(self, mode):
        """设置发布模式"""
        self.publish_mode = mode
    
    def get_publish_mode(self):
        """获取发布模式"""
        return self.publish_mode
    

    
    def load_publish_config(self, tab_title=None):
        """从配置文件加载发布控制配置"""
        # 即使没有tab_manager，也加载默认配置
        publish_config = {}
        is_publishing = False
        
        if not tab_title and self.tab_manager and self.tab_manager.active_tab_index < len(self.tab_manager.tab_pages):
            # 获取当前活动页签
            current_tab_data = self.tab_manager.tab_pages[self.tab_manager.active_tab_index]
            tab_title = current_tab_data['title']
            
            # 检查缓存中是否存在该页签的配置
            if tab_title in self.publish_config_cache:
                # 使用缓存的配置
                publish_config = self.publish_config_cache[tab_title]
            else:
                # 从配置文件加载发布控制配置
                publish_config = self.config_manager.load_publish_config(tab_title)
                # 缓存配置
                self.publish_config_cache[tab_title] = publish_config
                # 打印发布控制配置日志（只在首次加载时打印）
                global_logger.info(f"程序启动时加载发布控制配置: {publish_config}，页签: {tab_title}")
            
            # 获取当前页签的发布状态
            is_publishing = current_tab_data.get('is_publishing', False)
        else:
            # 没有tab_manager或没有活动页签时，使用默认配置
            if 'default' in self.publish_config_cache:
                publish_config = self.publish_config_cache['default']
            else:
                publish_config = self.config_manager.load_publish_config('default')
                self.publish_config_cache['default'] = publish_config
        
        # 更新字段数据
        self.set_field_data(publish_config)
        
        return publish_config, is_publishing
    
    def save_publish_config(self, field_data, tab_title=None):
        """保存发布控制配置到文件"""
        if not tab_title and (not self.tab_manager or self.tab_manager.active_tab_index >= len(self.tab_manager.tab_pages)):
            return
        
        # 获取当前活动页签
        if not tab_title:
            current_tab_data = self.tab_manager.tab_pages[self.tab_manager.active_tab_index]
            tab_title = current_tab_data['title']
        
        # 保存发布控制配置到文件
        self.config_manager.save_publish_config(tab_title, field_data)
        
        # 更新缓存中的配置
        self.publish_config_cache[tab_title] = field_data
    
    def update_minute_visibility(self, publish_mode):
        """更新整分钟控件的可见性，根据当前发布模式"""
        # 调用子类实现的方法更新整分钟控件可见性
        if hasattr(self, 'update_minute_visibility_impl'):
            self.update_minute_visibility_impl(publish_mode)
    
    def cleanup(self):
        """
        清理所有资源
        """
        try:
            global_logger.debug("开始清理发布控制抽象资源")
            

            
            # 清理配置管理器
            if hasattr(self, 'config_manager') and self.config_manager is not None:
                self.config_manager = None
            
            # 清理引用
            self.parent = None
            self.tooltip = None
            self.tab_manager = None
            
            global_logger.debug("发布控制抽象资源清理完成")
        except Exception as e:
            global_logger.error(f"清理发布控制抽象资源失败: {e}")