from .mqtt_config_validator import MqttConfigValidator
from utils.config_manager import global_config_manager
from utils.db_manager import global_db_manager

class MqttConfigManager:
    """
    MQTT配置管理器，用于管理MQTT配置的加载、保存和更新
    """
    
    def __init__(self):
        """
        初始化配置管理器
        """
        self.validator = MqttConfigValidator
    
    def _default_stored_config(self, tab_title):
        """与 load_config 默认项对齐，并包含校验所需的 name（缺省为页签名）。"""
        return {
            'name': tab_title,
            'server': '',
            'port': '',
            'username': '',
            'password': '',
            'client_id': f'{tab_title}-client',
            'topic': '',
            'subscribe_tip_enabled': True,
            'subscribe_tip_type': 'tooltip',
            'subscribe_write_map_rows': [
                {'src_tag': '', 'src_val': '', 'dst_tag': '', 'dst_val': ''},
            ],
            'subscribe_topic_config': [],
            'data_storage_enabled': True,
            'data_retention_size': '50',
            'point_batch_size': '50',
        }

    def load_config(self, tab_title, default_config=None):
        """
        加载MQTT配置
        
        Args:
            tab_title: 页签标题
            default_config: 默认配置
            
        Returns:
            dict: 加载的配置
        """
        if default_config is None:
            default_config = self._default_stored_config(tab_title)
        
        # 从配置管理器加载配置
        return global_config_manager.load_config(tab_title, default_config)

    def load_stored_config_validated(self, tab_title):
        """
        从磁盘加载当前页签配置并用 MqttConfigValidator 校验（与 update_config / 配置页「连接」相同规则）。

        Returns:
            tuple: (是否通过, 错误信息, 配置 dict 或 None)
        """
        base = self._default_stored_config(tab_title)
        config = global_config_manager.load_config(tab_title, base)
        if not (config.get('name') and str(config.get('name', '')).strip()):
            config = dict(config)
            config['name'] = tab_title
        is_valid, missing_fields, error_msg = self.validator.validate_config(config)
        if not is_valid:
            formatted = self.validator.format_error_message(missing_fields, error_msg)
            return False, formatted, None
        return True, "", config

    def try_connect_with_stored_config(self, tab_title, mqtt_manager, tooltip=None):
        """
        在已通过「与配置页相同」的校验后，使用已存配置发起连接（不写盘）。
        行为对齐 update_config 中的 connect_tab + reload_storage_config。

        Returns:
            tuple: (成功, 错误信息)
        """
        ok, err, config = self.load_stored_config_validated(tab_title)
        if not ok:
            return False, err
        if mqtt_manager:
            mqtt_manager.connect_tab(tab_title, config, tooltip)
        global_db_manager.reload_storage_config(tab_title)
        return True, ""
    
    def save_config(self, tab_title, config):
        """
        保存MQTT配置
        
        Args:
            tab_title: 页签标题
            config: 要保存的配置
            
        Returns:
            tuple: (保存结果, 错误信息)
        """
        # 验证配置
        is_valid, missing_fields, error_msg = self.validator.validate_config(config)
        if not is_valid:
            formatted_error = self.validator.format_error_message(missing_fields, error_msg)
            return False, formatted_error
        
        # 合并写入页签 yaml，保留 card_order / gateway_* 等扩展字段
        try:
            from utils.tab_config_store import patch_tab_config

            if not patch_tab_config(tab_title, config):
                return False, "保存配置失败"
            return True, ""
        except Exception as e:
            return False, f"保存配置失败：{str(e)}"
    
    def update_config(self, tab_title, new_config, mqtt_manager=None, tooltip=None):
        """
        更新MQTT配置并应用到MQTT客户端
        
        Args:
            tab_title: 页签标题
            new_config: 新配置
            mqtt_manager: MQTT管理器实例
            tooltip: 悬浮提示组件实例
            
        Returns:
            tuple: (更新结果, 错误信息)
        """
        # 验证配置
        is_valid, missing_fields, error_msg = self.validator.validate_config(new_config)
        if not is_valid:
            formatted_error = self.validator.format_error_message(missing_fields, error_msg)
            return False, formatted_error
        
        # 保存配置
        success, error_msg = self.save_config(tab_title, new_config)
        if not success:
            return False, error_msg
        
        # 如果提供了MQTT管理器，应用配置到MQTT客户端
        if mqtt_manager:
            mqtt_manager.connect_tab(tab_title, new_config, tooltip)
        
        # 重新加载数据库管理器的存储配置，传递页签标题
        global_db_manager.reload_storage_config(tab_title)
        
        return True, ""
    
    def build_client_config(self, form_data, existing_config=None):
        """
        构建MQTT客户端配置
        
        Args:
            form_data: 表单数据
            existing_config: 现有配置，用于保留未在表单中修改的字段
            
        Returns:
            dict: MQTT客户端配置
        """
        # 构建客户端配置
        client_config = {
            'name': form_data['name'],
            'server': form_data['server'],
            'port': int(form_data['port']) if form_data['port'].isdigit() else 1883,
            'username': form_data.get('username', ''),
            'password': form_data['password'],
            'client_id': form_data.get('client_id', ''),
            'topic': form_data['topic'],
            'sub_topics': form_data.get('sub_topics', ''),
            'subscribe_topic_config': form_data.get('subscribe_topic_config', []),
        }
        
        # 添加订阅提示相关配置
        if 'subscribe_tip_enabled' in form_data:
            client_config['subscribe_tip_enabled'] = form_data['subscribe_tip_enabled']
        
        if 'subscribe_tip_type' in form_data:
            client_config['subscribe_tip_type'] = form_data['subscribe_tip_type']

        if 'subscribe_write_map_rows' in form_data:
            client_config['subscribe_write_map_rows'] = form_data['subscribe_write_map_rows']
        
        # 添加数据储存相关配置
        if 'data_storage_enabled' in form_data:
            client_config['data_storage_enabled'] = form_data['data_storage_enabled']
        
        if 'data_retention_size' in form_data:
            client_config['data_retention_size'] = form_data['data_retention_size']
        
        if 'point_batch_size' in form_data:
            client_config['point_batch_size'] = form_data['point_batch_size']
        
        # 保留现有配置中的gateway_sn字段
        if existing_config and 'gateway_sn' in existing_config:
            client_config['gateway_sn'] = existing_config['gateway_sn']
        
        # 保留现有配置中的publish_control字段
        if existing_config and 'publish_control' in existing_config:
            client_config['publish_control'] = existing_config['publish_control']
        
        return client_config

# 创建全局配置管理器实例
global_mqtt_config_manager = MqttConfigManager()
