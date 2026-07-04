from utils.config_manager import global_config_manager

class MessageFormatter:
    """
    消息格式化器，负责处理MQTT消息的格式化
    - 小数位数格式化
    - 消息结构整理
    """
    
    def __init__(self, config=None):
        self.config = config if config else {}
    
    def format_val_decimal_places(self, data, tab_title):
        """
        递归格式化数据中所有points的val值，使其符合配置的小数位数
        
        Args:
            data: 要处理的数据，可以是字典、列表或其他类型
            tab_title: 页签标题，用于获取配置
            
        Returns:
            处理后的数据，其中所有val值已按照配置的小数位数格式化
        """
        # 加载页签配置，获取decimal_place值，使用空字典作为默认配置，避免默认值覆盖现有配置
        decimal_place = 2
        if tab_title:
            tab_config = global_config_manager.load_config(tab_title, {})
            publish_control = tab_config.get('publish_control', {})
            decimal_place_config = publish_control.get('decimal_place', '2')
            
            # 将decimal_place转换为整数
            try:
                decimal_place = int(decimal_place_config)
            except (ValueError, TypeError):
                decimal_place = 2  # 默认值为2
        
        # 非递归处理函数
        def process_data(item):
            if isinstance(item, dict):
                # 处理字典
                result = {}
                for key, value in item.items():
                    if key == 'points' and isinstance(value, list):
                        # 处理points列表
                        processed_points = []
                        for point in value:
                            if isinstance(point, dict):
                                processed_point = {}
                                for point_key, point_value in point.items():
                                    if point_key == 'val':
                                        # 检查val是否为数值类型或可以转换为数值的字符串
                                        try:
                                            # 如果是${fixed}:value格式，跳过小数位数格式化
                                            if isinstance(point_value, str) and point_value.startswith('${fixed}:'):
                                                # 固定值，保持原样，不进行格式化
                                                processed_point[point_key] = point_value
                                            else:
                                                # 尝试转换为浮点数
                                                val_float = float(point_value)
                                                # 格式化小数位数
                                                formatted_val = round(val_float, decimal_place)
                                                # 检查是否为整数
                                                if formatted_val.is_integer():
                                                    formatted_val = int(formatted_val)
                                                # 更新val值
                                                processed_point[point_key] = formatted_val
                                        except (ValueError, TypeError):
                                            # 如果无法转换为数值，保持原样（非数值类型固定值情况）
                                            processed_point[point_key] = point_value
                                    else:
                                        processed_point[point_key] = point_value
                                processed_points.append(processed_point)
                            else:
                                processed_points.append(point)
                        result[key] = processed_points
                    elif key == 'event' and isinstance(value, list):
                        # 处理event列表
                        processed_events = []
                        for event in value:
                            if isinstance(event, dict):
                                processed_event = {}
                                for event_key, event_value in event.items():
                                    if event_key == 'outParams' and isinstance(event_value, list):
                                        # 处理event中的outParams数组
                                        processed_out_params = []
                                        for out_param in event_value:
                                            if isinstance(out_param, dict):
                                                processed_out_param = {}
                                                for out_param_key, out_param_value in out_param.items():
                                                    if out_param_key == 'val':
                                                        # 检查val是否为数值类型或可以转换为数值的字符串
                                                        try:
                                                            # 如果是${fixed}:value格式，跳过小数位数格式化
                                                            if isinstance(out_param_value, str) and out_param_value.startswith('${fixed}:'):
                                                                # 固定值，保持原样，不进行格式化
                                                                processed_out_param[out_param_key] = out_param_value
                                                            else:
                                                                # 尝试转换为浮点数
                                                                val_float = float(out_param_value)
                                                                # 格式化小数位数
                                                                formatted_val = round(val_float, decimal_place)
                                                                # 检查是否为整数
                                                                if formatted_val.is_integer():
                                                                    formatted_val = int(formatted_val)
                                                                # 更新val值
                                                                processed_out_param[out_param_key] = formatted_val
                                                        except (ValueError, TypeError):
                                                            # 如果无法转换为数值，保持原样（非数值类型固定值情况）
                                                            processed_out_param[out_param_key] = out_param_value
                                                    else:
                                                        processed_out_param[out_param_key] = out_param_value
                                                processed_out_params.append(processed_out_param)
                                            else:
                                                processed_out_params.append(out_param)
                                        processed_event[event_key] = processed_out_params
                                    else:
                                        processed_event[event_key] = event_value
                                processed_events.append(processed_event)
                            else:
                                processed_events.append(event)
                        result[key] = processed_events
                    else:
                        # 处理其他字段
                        result[key] = process_data(value)
                return result
            elif isinstance(item, list):
                # 处理列表
                result = []
                for i in range(len(item)):
                    result.append(process_data(item[i]))
                return result
            else:
                return item
        
        return process_data(data)
    
    def clean_message_structure(self, message):
        """
        清理消息结构，移除不需要的字段
        
        Args:
            message: 要清理的消息
            
        Returns:
            dict: 清理后的消息
        """
        # 删除param字段，确保发布时不包含
        if 'data' in message and 'param' in message['data']:
            del message['data']['param']
        
        # 处理devs中的字段
        if 'data' in message and 'devs' in message['data']:
            for dev in message['data']['devs']:
                # 去除json数组中所有points的_name键值
                if 'points' in dev and isinstance(dev['points'], list):
                    for point in dev['points']:
                        if '_name' in point:
                            del point['_name']
                
                # 发布时剔除devSn字段
                if 'devSn' in dev:
                    del dev['devSn']
        
        # 也检查并剔除根级别的devSn字段
        if 'devSn' in message:
            del message['devSn']
        
        return message