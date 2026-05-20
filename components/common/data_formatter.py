from datetime import datetime

class DataFormatter:
    """通用数据格式化器，提供各种数据格式转换功能"""
    
    def __init__(self):
        """初始化数据格式化器"""
        # 事件类型映射
        self.event_type_mapping = {
            "信息": "Info",
            "告警": "Alert",
            "故障": "Error"
        }
        # 后端值 -> 前端显示
        self.reverse_event_type_mapping = {
            "Info": "信息",
            "Alert": "告警",
            "Error": "故障"
        }
    
    def format_timestamp(self, timestamp):
        """将时间戳转换为年月日时分秒格式
        
        参数:
        timestamp: 时间戳
        
        返回:
        str: 格式化后的时间字符串
        """
        if not timestamp:
            return ''
        
        try:
            if isinstance(timestamp, str):
                ts = float(timestamp.strip())
            else:
                ts = float(timestamp)
            # 处理毫秒时间戳
            if ts > 10**12:
                ts = ts / 1000.0
            
            dt = datetime.fromtimestamp(ts)
            return dt.strftime('%m-%d %H:%M:%S')
        except Exception:
            return ''
    
    def get_display_text(self, mapped_value):
        """从映射值解析出前端显示文本
        
        参数:
        mapped_value: 映射值
        
        返回:
        str: 前端显示文本
        """
        display_text = ''
        # 确保mapped_value是字符串类型
        if not isinstance(mapped_value, str):
            return str(mapped_value)
        
        if mapped_value == '${fixed}':
            display_text = '固定'
        elif mapped_value == '${increment}':
            display_text = '增量'
        elif mapped_value == '${incrementalmultiplier}':
            display_text = '增量倍率'
        elif mapped_value == '${random}':
            display_text = '随机区间(0-100)'
        elif mapped_value == '${randominterval}':
            display_text = '随机区间'
        elif mapped_value == '${cputop10}':
            display_text = 'CPUtop10'
        elif mapped_value == '${Timestamp}':
            display_text = '时间戳'
        elif mapped_value.startswith('${fixed}:'):
            # 固定值：表格/实时刷新只展示数值，不展示「固定:」前缀（类型由编辑控件表达）
            display_text = mapped_value.split(':', 1)[1]
        elif mapped_value.startswith('${randominterval}:'):
            # 随机区间旧格式：${randominterval}:value
            display_text = f"随机区间{mapped_value.split(':', 1)[1]}"
        elif mapped_value.startswith('${randominterval}(') and mapped_value.endswith(')'):
            # 随机区间新格式：与 point_detail_dialog 一致，保留括号区间
            display_text = '随机区间' + mapped_value[len('${randominterval}'):]
        elif mapped_value.startswith('${cputop10}(') and mapped_value.endswith(')'):
            display_text = 'CPUtop10' + mapped_value[len('${cputop10}'):]
        elif mapped_value.startswith('${incrementalmultiplier}*'):
            # 增量倍率格式：${incrementalmultiplier}*value
            multiplier_value = mapped_value.split('*', 1)[1]
            display_text = f"增量倍率*{multiplier_value}"
        else:
            # 直接数值，显示实际值
            display_text = mapped_value
        return display_text

    def format_display_value(self, value, field_name='', table_type='normal'):
        """RealtimeUpdater / CacheManager 使用的统一显示入口。

        field_name: 与 CacheManager 约定一致，测点表场景下为 unit（可能为空）。
        table_type: 'normal' | 'event' | 'service'
        """
        if value is None:
            return '--'
        val_str = value if isinstance(value, str) else str(value)
        if val_str == '' or val_str == 'None':
            return '--'

        display_text = self.get_display_text(val_str)
        if table_type == 'normal' and field_name and str(field_name) != 'None':
            display_text = f"{display_text}  {field_name}"
        return display_text
    
    def get_event_type_display(self, event_type):
        """获取事件类型的前端显示文本
        
        参数:
        event_type: 事件类型后端值
        
        返回:
        str: 前端显示文本
        """
        return self.reverse_event_type_mapping.get(event_type, event_type)
    
    def get_event_type_backend(self, display_type):
        """获取事件类型的后端值
        
        参数:
        display_type: 事件类型前端显示文本
        
        返回:
        str: 后端值
        """
        return self.event_type_mapping.get(display_type, display_type)
    
    def format_event_data(self, event_data):
        """格式化事件数据
        
        参数:
        event_data: 事件数据
        
        返回:
        dict: 格式化后的事件数据
        """
        if not event_data:
            return {}
        
        formatted_data = event_data.copy()
        
        # 格式化事件类型
        if 'type' in formatted_data:
            formatted_data['type_display'] = self.get_event_type_display(formatted_data['type'])
        
        # 格式化时间戳
        if 'ts' in formatted_data:
            formatted_data['ts_display'] = self.format_timestamp(formatted_data['ts'])
        
        # 格式化outParams中的时间戳
        if 'outParams' in formatted_data:
            for param in formatted_data['outParams']:
                if 'ts' in param:
                    param['ts_display'] = self.format_timestamp(param['ts'])
        
        return formatted_data
    
    def format_point_data(self, point_data):
        """格式化测点数据
        
        参数:
        point_data: 测点数据
        
        返回:
        dict: 格式化后的测点数据
        """
        if not point_data:
            return {}
        
        formatted_data = point_data.copy()
        
        # 格式化时间戳
        if 'ts' in formatted_data:
            formatted_data['ts_display'] = self.format_timestamp(formatted_data['ts'])
        
        # 格式化值
        if 'val' in formatted_data:
            formatted_data['val_display'] = self.get_display_text(formatted_data['val'])
        
        return formatted_data
    
    def parse_value_config(self, value_text):
        """解析值配置文本
        
        参数:
        value_text: 值配置文本
        
        返回:
        str: 解析后的映射值
        """
        # 这里可以根据需要实现值配置的解析逻辑
        # 例如从前端显示文本解析回后端映射值
        return value_text
    
    def format_table_row(self, row_data, data_type='point'):
        """格式化表格行数据
        
        参数:
        row_data: 行数据
        data_type: 数据类型，'point' 或 'event'
        
        返回:
        dict: 格式化后的行数据
        """
        if data_type == 'event':
            return self.format_event_data(row_data)
        elif data_type == 'point':
            return self.format_point_data(row_data)
        return row_data
