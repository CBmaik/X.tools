from utils.logger import global_logger
from utils.mqtt_processing.variable_processor import VariableProcessor
from utils.mqtt_processing.timestamp_manager import TimestampManager
from utils.mqtt_processing.message_formatter import MessageFormatter
from utils.mqtt_processing.file_reader import FileReader

class MqttMessageProcessor:
    """
    MQTT消息处理器，负责MQTT消息的内容处理
    - 协调各个子模块完成消息处理
    - 保持与现有接口的兼容性
    """
    
    def __init__(self, config=None):
        self.config = config if config else {}
        # 初始化各个子模块
        self.variable_processor = VariableProcessor(config)
        self.timestamp_manager = TimestampManager(config)
        self.message_formatter = MessageFormatter(config)
        self.file_reader = FileReader(config)
    
    def get_message_from_file(self, file_path, tab_title, is_whole_minute=False, increment_value=None, target_point_keys=None, period_group_ms=None):
        """
        从文件中读取并处理消息
        
        Args:
            file_path: 文件路径
            tab_title: 页签标题
            is_whole_minute: 是否为整分钟发布模式
            increment_value: 可选，统一的增量值，如果提供则使用该值，否则从配置中获取并更新
            target_point_keys: 可选，只组装指定key的测点子集
            period_group_ms: 可选，自动模式当前周期组（毫秒），用于 @ 系统测点并入判定
            
        Returns:
            处理后的消息内容，或None如果文件不存在或处理失败
        """
        try:
            # 从文件读取消息
            message_copy = self.file_reader.get_message_from_file(
                file_path, tab_title, target_point_keys, period_group_ms
            )
            
            if message_copy:
                # 更新时间戳
                message_copy = self.timestamp_manager.update_message_timestamps(message_copy, is_whole_minute)
                
                # 清理消息结构
                message_copy = self.message_formatter.clean_message_structure(message_copy)
                
                # 替换变量
                # 1. 替换 ${randominterval}、${cputop10} 等占位符
                message_copy = self.variable_processor.replace_random_variables(message_copy, tab_title)
                
                # 2. 替换${increment}变量
                message_copy = self.variable_processor.replace_increment_variable(message_copy, tab_title, increment_value)
                
                # 3. 替换${incrementalmultiplier}*value变量
                message_copy = self.variable_processor.replace_incrementalmultiplier_variable(message_copy, tab_title)
                
                # 4. 替换${Timestamp}变量
                message_copy = self.variable_processor.replace_timestamp_variable(message_copy)
                
                # 5. 格式化小数位数
                message_copy = self.message_formatter.format_val_decimal_places(message_copy, tab_title)
                
                # 6. 处理${fixed}:value格式
                message_copy = self.variable_processor.replace_fixed_variable(message_copy)
                
                return message_copy
        except Exception as e:
            global_logger.error(f"处理消息失败: {file_path}, 错误: {e}")
        
        return None
    
    def cleanup(self):
        """
        清理所有资源
        """
        try:
            # 清理配置引用
            self.config = None
            # 清理子模块
            self.variable_processor = None
            self.timestamp_manager = None
            self.message_formatter = None
            self.file_reader = None
        except Exception as e:
            global_logger.error(f"清理MQTT消息处理器子模块资源失败: {e}", exc_info=True)
