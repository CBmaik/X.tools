import json
import re
import random
from utils.config_manager import global_config_manager

# CPUProcessTop10 测点：${cputop10}(min-max) 展开为固定 key 列表的 JSON 字符串
_CPU_PROCESS_TOP10_KEYS = (
    "dev_gw",
    "cloud_chint",
    "dev_modbusrtu",
    "dev_modbustcp",
    "dev_ble",
    "app_manager",
    "sdev_manager",
    "chint_lcd",
    "dev_canopen",
    "docker",
)


def _json_for_cputop10_placeholder(interval_min: float, interval_max: float, decimal_place: int) -> str:
    data = []
    for k in _CPU_PROCESS_TOP10_KEYS:
        v = round(random.uniform(interval_min, interval_max), decimal_place)
        data.append({"key": k, "value": v})
    return json.dumps({"data": data}, ensure_ascii=False, separators=(",", ":"))


class VariableProcessor:
    """
    变量处理器，负责处理MQTT消息中的变量替换
    - ${randominterval}(min-max)：随机区间
    - ${cputop10}(min-max)：CPUProcessTop10 测点专用，展开为 JSON 字符串
    - ${increment}：递增变量
    - ${incrementalmultiplier}*value：递增乘数变量
    - ${fixed}:value：固定值变量
    """
    
    def __init__(self, config=None):
        self.config = config if config else {}
    
    def replace_random_variables(self, data, tab_title=None):
        """
        递归替换数据中的 ${randominterval}(min-max)、${cputop10}(min-max) 等变量。

        Args:
            data: 要处理的数据，可以是字典、列表或字符串
            tab_title: 页签标题，用于获取小数位数配置

        Returns:
            处理后的数据；${cputop10}(...) 被替换为 JSON 字符串，其余规则同原实现。
        """
        # 获取小数位数配置
        decimal_place = 2  # 默认值
        if tab_title:
            tab_config = global_config_manager.load_config(tab_title, {})
            publish_control = tab_config.get('publish_control', {})
            decimal_place_config = publish_control.get('decimal_place', '2')
            try:
                decimal_place = int(decimal_place_config)
            except (ValueError, TypeError):
                decimal_place = 2
        
        # 非递归处理函数
        def process_data(item):
            if isinstance(item, dict):
                # 处理字典
                result = {}
                for key, value in item.items():
                    result[key] = process_data(value)
                return result
            elif isinstance(item, list):
                # 处理列表
                result = []
                for i in range(len(item)):
                    result.append(process_data(item[i]))
                return result
            elif isinstance(item, str):
                # ${cputop10}(min-max)：CPUProcessTop10 固定结构 JSON
                pattern_cpu = r"\$\{cputop10\}\(([-+]?\d*\.?\d+)-([-+]?\d*\.?\d+)\)"
                for match in re.findall(pattern_cpu, item):
                    interval_min = float(match[0])
                    interval_max = float(match[1])
                    payload = _json_for_cputop10_placeholder(interval_min, interval_max, decimal_place)
                    full_match = f"${{cputop10}}({match[0]}-{match[1]})"
                    item = item.replace(full_match, payload)

                # 处理字符串中的${randominterval}(min-max)变量
                # 匹配格式：${randominterval}(min-max)
                pattern = r'\$\{randominterval\}\(([-+]?\d*\.?\d+)-([-+]?\d*\.?\d+)\)'
                matches = re.findall(pattern, item)
                
                for match in matches:
                    # 提取min和max值
                    interval_min = float(match[0])
                    interval_max = float(match[1])
                    # 生成指定范围内的随机数
                    random_num = random.uniform(interval_min, interval_max)
                    # 按照小数位数格式化
                    formatted_random_num = round(random_num, decimal_place)
                    # 构建完整的匹配字符串并替换
                    full_match = f'${{randominterval}}({match[0]}-{match[1]})'
                    item = item.replace(full_match, str(formatted_random_num))
                return item
            else:
                return item
        
        return process_data(data)
    
    def replace_increment_variable(self, data, tab_title, increment_value=None):
        """
        递归替换数据中的${increment}变量
        
        Args:
            data: 要处理的数据，可以是字典、列表或字符串
            tab_title: 页签标题，用于获取和保存配置
            increment_value: 可选，统一的增量值，如果提供则使用该值，否则从配置中获取并更新
            
        Returns:
            处理后的数据，其中${increment}变量已被替换为递增的数值
        """
        # 先获取配置信息，避免重复读取
        formatted_new_value = None
        if increment_value is None:
            # 加载页签配置，使用空字典作为默认配置，避免默认值覆盖现有配置
            tab_config = global_config_manager.load_config(tab_title, {})
            
            # 确保publish_control字段存在
            if 'publish_control' not in tab_config:
                tab_config['publish_control'] = {}
            
            # 获取publish_control配置
            publish_control = tab_config['publish_control']
            
            # 获取当前值（incremental_value）和步长（step_size）
            # 优先从publish_control下读取，否则从顶层读取（兼容旧格式）
            current_value = publish_control.get('incremental_value')
            if current_value is None:
                # 尝试从顶层读取（兼容旧格式）
                current_value = publish_control.get('qos', tab_config.get('qos', 0))
                # 迁移到新格式
                publish_control['incremental_value'] = current_value
            current_value = float(current_value)
            
            step = publish_control.get('step_size')
            if step is None:
                # 尝试从顶层读取（兼容旧格式）
                step = publish_control.get('retain', tab_config.get('retain', 1))
                # 迁移到新格式
                publish_control['step_size'] = step
            step = float(step)
            
            # 获取配置的小数位数
            decimal_place = publish_control.get('decimal_place', '2')
            try:
                decimal_place = int(decimal_place)
            except (ValueError, TypeError):
                decimal_place = 2  # 默认值为2
            
            # 计算新值
            new_value = current_value + step
            # 按照小数位数格式化新值
            formatted_new_value = round(new_value, decimal_place)
            # 更新配置文件中的publish_control.incremental_value字段为格式化后的值
            publish_control['incremental_value'] = formatted_new_value
            
            # 保存配置
            global_config_manager.save_config(tab_title, tab_config)
            try:
                from utils.mqtt import global_mqtt_manager
                if global_mqtt_manager and hasattr(global_mqtt_manager, 'publish_config_changed'):
                    global_mqtt_manager.publish_config_changed.emit(tab_title, dict(publish_control))
            except Exception:
                pass
        else:
            # 使用提供的增量值
            decimal_place = 2
            if tab_title:
                tab_config = global_config_manager.load_config(tab_title, {})
                publish_control = tab_config.get('publish_control', {})
                decimal_place_config = publish_control.get('decimal_place', '2')
                try:
                    decimal_place = int(decimal_place_config)
                except (ValueError, TypeError):
                    decimal_place = 2
            formatted_new_value = round(increment_value, decimal_place)
        
        # 非递归处理函数
        def process_data(item):
            if isinstance(item, dict):
                # 处理字典
                result = {}
                for key, value in item.items():
                    result[key] = process_data(value)
                return result
            elif isinstance(item, list):
                # 处理列表
                result = []
                for i in range(len(item)):
                    result.append(process_data(item[i]))
                return result
            elif isinstance(item, str):
                # 处理字符串中的${increment}变量
                if '${increment}' in item:
                    # 替换所有${increment}变量，使用格式化后的值
                    item = item.replace('${increment}', str(formatted_new_value))
                return item
            else:
                return item
        
        return process_data(data)
    
    def replace_incrementalmultiplier_variable(self, data, tab_title):
        """
        递归替换数据中的${incrementalmultiplier}*value变量
        
        Args:
            data: 要处理的数据，可以是字典、列表或字符串
            tab_title: 页签标题，用于获取配置
            
        Returns:
            处理后的数据，其中${incrementalmultiplier}*value变量已被替换为计算结果
        """
        # 先获取配置信息，避免重复读取
        current_value = 0.0
        decimal_place = 2
        
        if tab_title:
            # 加载页签配置，使用空字典作为默认配置，避免默认值覆盖现有配置
            tab_config = global_config_manager.load_config(tab_title, {})
            
            # 确保publish_control字段存在
            if 'publish_control' not in tab_config:
                tab_config['publish_control'] = {}
            
            # 获取publish_control配置
            publish_control = tab_config['publish_control']
            
            # 获取当前增量值（incremental_value）
            current_value = publish_control.get('incremental_value')
            if current_value is None:
                current_value = 0.0
            current_value = float(current_value)
            
            # 获取小数位数配置
            decimal_place_config = publish_control.get('decimal_place', '2')
            try:
                decimal_place = int(decimal_place_config)
            except (ValueError, TypeError):
                decimal_place = 2
        
        # 非递归处理函数
        def process_data(item):
            if isinstance(item, dict):
                # 处理字典
                result = {}
                for key, value in item.items():
                    result[key] = process_data(value)
                return result
            elif isinstance(item, list):
                # 处理列表
                result = []
                for i in range(len(item)):
                    result.append(process_data(item[i]))
                return result
            elif isinstance(item, str):
                # 处理字符串中的${incrementalmultiplier}*value变量
                pattern = r'\$\{incrementalmultiplier\}\*(\d+(?:\.\d+)?)'
                matches = re.findall(pattern, item)
                
                if matches:
                    # 替换所有匹配的${incrementalmultiplier}*value
                    for match in matches:
                        multiplier = float(match)
                        # 计算最终值：current_value * multiplier
                        result = current_value * multiplier
                        # 按照小数位数格式化
                        formatted_result = round(result, decimal_place)
                        # 替换变量
                        item = item.replace(f'${{incrementalmultiplier}}*{match}', str(formatted_result))
                return item
            else:
                return item
        
        return process_data(data)
    
    def replace_fixed_variable(self, data):
        """
        递归替换数据中的${fixed}:value格式，仅保留value部分
        
        Args:
            data: 要处理的数据，可以是字典、列表或字符串
            
        Returns:
            处理后的数据，其中${fixed}:value格式已被替换为value
        """
        if isinstance(data, dict):
            # 处理字典
            for key, value in data.items():
                data[key] = self.replace_fixed_variable(value)
        elif isinstance(data, list):
            # 处理列表
            for i in range(len(data)):
                data[i] = self.replace_fixed_variable(data[i])
        elif isinstance(data, str):
            # 处理字符串中的${fixed}:value格式
            if data.startswith('${fixed}:'):
                # 提取:后面的值部分
                value_part = data[len('${fixed}:'):]
                # 尝试转换为数值类型
                try:
                    # 首先尝试直接转换为整数（避免浮点数精度问题）
                    data = int(value_part)
                except (ValueError, TypeError):
                    try:
                        # 如果不是整数，尝试转换为浮点数
                        data = float(value_part)
                    except (ValueError, TypeError):
                        # 如果无法转换为数值，保持为字符串类型
                        data = value_part
        
        return data
    
    def replace_timestamp_variable(self, data):
        """
        递归替换数据中的${Timestamp}变量为当前时间戳（毫秒）
        
        Args:
            data: 要处理的数据，可以是字典、列表或字符串
            
        Returns:
            处理后的数据，其中${Timestamp}变量已被替换为当前时间戳
        """
        import time
        
        # 获取当前时间戳（毫秒）
        current_timestamp = int(time.time() * 1000)
        
        def process_data(item):
            if isinstance(item, dict):
                # 处理字典
                result = {}
                for key, value in item.items():
                    result[key] = process_data(value)
                return result
            elif isinstance(item, list):
                # 处理列表
                result = []
                for i in range(len(item)):
                    result.append(process_data(item[i]))
                return result
            elif isinstance(item, str):
                # 处理字符串中的${Timestamp}变量
                if '${Timestamp}' in item:
                    # 替换所有${Timestamp}变量
                    item = item.replace('${Timestamp}', str(current_timestamp))
                return item
            else:
                return item
        
        return process_data(data)