from PyQt6.QtWidgets import QWidget
from utils.async_task import AsyncTaskManager
from utils.config_manager import global_config_manager

class PageConfigManager(QWidget):
    """页面配置管理器，负责页面配置的加载、保存和管理"""
    
    # 完整的默认配置，包含MQTT配置和publish_control配置
    FULL_DEFAULT_CONFIG = {
        # MQTT配置
        'server': '',
        'port': '',
        'username': '',
        'password': '',
        'client_id': '',
        'topic': '',
        'sub_topics': '',
        # 订阅主题配置
        'subscribe_topic_config': [],
        # 订阅提示配置
        'subscribe_tip_enabled': True,
        'subscribe_tip_type': 'tooltip',
        'subscribe_write_map_rows': [
            {'src_tag': '', 'src_val': '', 'dst_tag': '', 'dst_val': ''},
        ],
        # 发布控制配置
        'publish_control': {
            'publish_mode': '自动',
            'interval': '60',
            'decimal_place': '2',
            'incremental_value': '1',
            'step_size': '0.1',
            'whole_minute': True
        }
    }
    
    def __init__(self, parent=None, tooltip=None):
        super().__init__(parent)
        self.parent = parent
        self.tooltip = tooltip
        
        # 异步文件I/O相关
        self.async_task_manager = AsyncTaskManager()
        
        # 连接信号
        self.async_task_manager.signal.finished.connect(self.on_config_saved)
    
    def _get_default_config(self, title):
        """获取包含当前title的默认配置"""
        default_config = self.FULL_DEFAULT_CONFIG.copy()
        default_config['client_id'] = f'{title}-client'
        return default_config
    
    def load_mqtt_config(self, title):
        """从YAML文件加载MQTT配置"""
        # 使用全局配置管理器加载配置，确保返回完整配置
        return global_config_manager.load_config(title, self._get_default_config(title))
    
    def _save_config_async(self, title, config, update_func):
        """
        通用配置异步保存方法
        
        提取重复的配置保存逻辑，消除 save_mqtt_config 与 save_publish_config 中的重复代码
        
        Args:
            title: 页签标题
            config: 要保存的配置字典
            update_func: 配置更新函数，接收(full_config, config)作为参数
            
        Returns:
            bool: 是否提交成功
        """
        from utils.tab_config_store import load_tab_config

        full_config = load_tab_config(title)
        update_func(full_config, config)

        task = self.async_task_manager.create_save_task(
            global_config_manager.get_config_path(title),
            full_config,
        )
        self.async_task_manager.submit_task(task)

        return True
    
    def save_mqtt_config(self, title, config):
        """异步将MQTT配置保存到YAML文件"""
        def update_mqtt(full_config, config):
            # 更新MQTT配置（直接替换顶级配置项）
            full_config.update(config)
            full_config.pop('subscribe_reply_enabled', None)
            full_config.pop('subscribe_reply_config', None)
            # 确保publish_control配置存在
            if 'publish_control' not in full_config:
                full_config['publish_control'] = self.FULL_DEFAULT_CONFIG['publish_control']
        
        return self._save_config_async(title, config, update_mqtt)
    
    def load_publish_config(self, title):
        """从YAML文件加载发布控制配置"""
        # 加载完整配置
        full_config = global_config_manager.load_config(title, self._get_default_config(title))
        
        # 获取发布控制配置
        return full_config['publish_control']
    
    def save_publish_config(self, title, publish_config):
        """异步将发布控制配置保存到YAML文件"""
        def update_publish(full_config, config):
            # 确保publish_control字段存在
            if 'publish_control' not in full_config:
                full_config['publish_control'] = self.FULL_DEFAULT_CONFIG['publish_control']
            # 只更新传入的配置项，而不是整体替换
            full_config['publish_control'].update(config)
        
        return self._save_config_async(title, publish_config, update_publish)
    
    def on_config_saved(self, success, message):
        """MQTT配置异步保存完成后的回调"""
        if success and isinstance(message, str) and message:
            from utils.tab_config_store import invalidate_tab_config_cache
            import os

            basename = os.path.basename(message)
            tab_title = os.path.splitext(basename)[0]
            if tab_title:
                invalidate_tab_config_cache(tab_title)
        if not success and self.tooltip:
            self.tooltip.show_tooltip("保存配置失败", status="error")
    
    def cleanup(self):
        try:
            try:
                self.async_task_manager.signal.finished.disconnect(self.on_config_saved)
            except TypeError:
                pass
            self.async_task_manager.cleanup()
            self.async_task_manager = None
            self.parent = None
            self.tooltip = None
        except Exception:
            pass
