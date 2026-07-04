class MqttConfigValidator:
    """
    MQTT配置验证器，用于验证MQTT配置的合法性
    """
    
    @staticmethod
    def validate_config(config):
        """
        验证MQTT配置
        
        Args:
            config: MQTT配置字典
            
        Returns:
            tuple: (验证结果, 未填写的必填字段列表, 错误信息)
        """
        # 必填字段列表
        required_fields = ['server', 'port', 'password', 'topic', 'name']
        
        # 检查必填字段
        missing_fields = []
        for field in required_fields:
            if field not in config or not config[field]:
                missing_fields.append(field)
        
        if missing_fields:
            return False, missing_fields, ""
        
        # 检查端口格式
        try:
            port = int(config['port'])
            if port < 1 or port > 65535:
                return False, [], f"端口号必须在1-65535之间，当前值：{port}"
        except ValueError:
            return False, [], f"端口号必须是数字，当前值：{config['port']}"
        
        # 验证通过
        return True, [], ""
    
    @staticmethod
    def get_field_names_map():
        """
        获取字段名称映射，用于错误信息显示
        
        Returns:
            dict: 字段名到显示名称的映射
        """
        return {
            'name': '名称',
            'server': '服务器地址',
            'port': '端口',
            'password': '密码',
            'topic': '主题',
            'sub_topics': '订阅主题',
        }
    
    @staticmethod
    def format_error_message(missing_fields, error_msg):
        """
        格式化错误信息
        
        Args:
            missing_fields: 未填写的必填字段列表
            error_msg: 其他错误信息
            
        Returns:
            str: 格式化的错误信息
        """
        if missing_fields:
            field_names_map = MqttConfigValidator.get_field_names_map()
            missing_field_names = [field_names_map.get(field, field) for field in missing_fields]
            return f'请填写必填字段：{"、".join(missing_field_names)}'
        elif error_msg:
            return error_msg
        return ""
