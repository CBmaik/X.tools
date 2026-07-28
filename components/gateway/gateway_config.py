from utils.config_manager import global_config_manager
from utils.app_tooltip import get_main_window


class GatewayConfigManager:
    """网关配置管理器
    
    负责处理网关配置的持久化和读取
    """
    
    CONFIG_KEY = 'gateway_config'
    
    def __init__(self, parent):
        """
        初始化网关配置管理器
        
        Args:
            parent: 父组件
        """
        self.parent = parent

    def _resolve_main_window(self):
        """解析应用主窗口（QDialog.window() 会返回对话框自身，不能用于查找页签）。"""
        container = self.parent
        parent_widget = getattr(container, '_parent_widget', None)
        if parent_widget is not None:
            return parent_widget
        return get_main_window(container)
    
    def load_config(self):
        """
        加载缓存的配置
        
        Returns:
            dict: 配置字典
        """
        try:
            # 从配置文件加载缓存的配置
            cached_config = global_config_manager.load_config(self.CONFIG_KEY)
            return cached_config or {}
        except Exception as e:
            print(f"加载缓存配置失败: {str(e)}")
            return {}
    
    def save_config(self, form_values, display_content=""):
        """
        保存配置到缓存
        
        Args:
            form_values: 表单值
            display_content: 展示内容
        
        Returns:
            bool: 保存是否成功
        """
        try:
            # 过滤掉空值字段
            filtered_values = {}
            for key, value in form_values.items():
                if value not in (None, ''):
                    filtered_values[key] = value
            
            # 添加展示内容到配置
            if display_content:
                filtered_values['display_content'] = display_content
            
            # 保存配置到文件
            global_config_manager.save_config(self.CONFIG_KEY, filtered_values)
            print(f"保存配置: {filtered_values}")
            return True
        except Exception as e:
            print(f"保存配置失败: {str(e)}")
            return False
    
    def get_current_tab_gateway_sn(self):
        """
        获取当前活动页签的config文件中的gateway_sn值
        
        Returns:
            str: gateway_sn值，如果不存在则返回None
        """
        try:
            main_window = self._resolve_main_window()
            if not main_window:
                return None

            from utils.tab_helper import get_active_tab_manager, get_active_tab_title
            tab_manager = get_active_tab_manager(main_window)
            if not tab_manager:
                return None

            current_tab_title = get_active_tab_title(tab_manager)
            if not current_tab_title:
                return None

            tab_config = global_config_manager.load_config(current_tab_title)
            if tab_config and tab_config.get('gateway_sn'):
                return tab_config['gateway_sn']

            return None
        except Exception as e:
            print(f"获取当前页签gateway_sn失败：{str(e)}")
            return None
    
    def get_current_tab_sync_state(self):
        """
        获取当前活动页签的同步开关状态
        
        Returns:
            bool: 同步开关状态
        """
        try:
            main_window = self._resolve_main_window()
            if not main_window:
                return False

            from utils.tab_helper import get_active_tab_manager, get_active_tab_title
            tab_manager = get_active_tab_manager(main_window)
            if not tab_manager:
                return False

            current_tab_title = get_active_tab_title(tab_manager)
            if not current_tab_title:
                return False

            tab_config = global_config_manager.load_config(current_tab_title)
            
            if tab_config and 'sync_cloud' in tab_config:
                return tab_config['sync_cloud']
            
            return False
        except Exception as e:
            print(f"获取当前页签同步状态失败：{str(e)}")
            return False
    
    def save_current_tab_sync_state(self, sync_state):
        """
        保存当前活动页签的同步开关状态
        
        Args:
            sync_state: 同步开关状态
        
        Returns:
            bool: 保存是否成功
        """
        try:
            main_window = self._resolve_main_window()
            if not main_window:
                return False

            from utils.tab_helper import get_active_tab_manager, get_active_tab_title
            tab_manager = get_active_tab_manager(main_window)
            if not tab_manager:
                return False

            current_tab_title = get_active_tab_title(tab_manager)
            if not current_tab_title:
                return False

            from utils.tab_config_store import patch_tab_config

            if not patch_tab_config(current_tab_title, {'sync_cloud': sync_state}):
                return False
            return True
        except Exception as e:
            print(f"保存当前页签同步状态失败：{str(e)}")
            return False

    def save_current_tab_gateway_sn(self, gateway_sn: str) -> bool:
        """
        保存当前活动页签的 gateway_sn 到页签配置文件。

        Args:
            gateway_sn: 网关 SN

        Returns:
            bool: 保存是否成功
        """
        try:
            main_window = self._resolve_main_window()
            if not main_window:
                return False

            from utils.tab_helper import get_active_tab_manager, get_active_tab_title
            tab_manager = get_active_tab_manager(main_window)
            if not tab_manager:
                return False

            current_tab_title = get_active_tab_title(tab_manager)
            if not current_tab_title:
                return False

            from utils.tab_config_store import patch_tab_config

            cleaned = (gateway_sn or '').strip()
            if not patch_tab_config(current_tab_title, {'gateway_sn': cleaned}):
                return False
            global_config_manager.invalidate_cache(current_tab_title)
            return True
        except Exception as e:
            print(f"保存当前页签 gateway_sn 失败：{str(e)}")
            return False
