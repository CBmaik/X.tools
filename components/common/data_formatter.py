from datetime import datetime


def format_timestamp(
    timestamp,
    *,
    empty: str = "",
    zero: str | None = None,
    assume_ms: bool | None = None,
    on_error: str = "empty",
    with_ms: bool = False,
) -> str:
    """将时间戳格式化为 ``%m-%d %H:%M:%S``（可选毫秒）。

    Args:
        timestamp: 秒或毫秒时间戳（或可转 float 的字符串）
        empty: 空/无法解析时的默认返回（表列常用 ``''``）
        zero: ``ts == 0`` 时的显示；``None`` 表示走 ``empty``（对话框常用 ``'-'``）
        assume_ms: ``True`` 始终按毫秒；``False`` 始终按秒；``None`` 用 ``>10**12`` 启发式
        on_error: 格式化失败时 ``\"empty\"`` 返回 empty，``\"str\"`` 返回 ``str(timestamp)``
        with_ms: ``True`` 时追加毫秒，形如 ``07-24 17:30:00.123``
    """
    if timestamp is None or timestamp is False:
        return empty
    if isinstance(timestamp, str) and not timestamp.strip():
        return empty

    try:
        ts = float(timestamp.strip()) if isinstance(timestamp, str) else float(timestamp)
    except Exception:
        return str(timestamp) if on_error == "str" else empty

    if ts == 0:
        return empty if zero is None else zero

    try:
        if assume_ms is True:
            ts = ts / 1000.0
        elif assume_ms is None and ts > 10**12:
            ts = ts / 1000.0
        dt = datetime.fromtimestamp(ts)
        if with_ms:
            return dt.strftime("%m-%d %H:%M:%S.") + f"{int(dt.microsecond / 1000):03d}"
        return dt.strftime("%m-%d %H:%M:%S")
    except Exception:
        return str(timestamp) if on_error == "str" else empty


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
            "Error": "故障",
            "ALARM": "告警",
            "FAULT": "故障",
            "INFO": "信息",
        }
    
    def format_timestamp(self, timestamp):
        """将时间戳转换为年月日时分秒格式（委托模块级 canonical）。"""
        return format_timestamp(timestamp)
    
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
    