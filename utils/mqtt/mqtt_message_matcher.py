from utils.logger import global_logger

class MqttMessageMatcher:
    """
    MQTT消息匹配器，负责MQTT消息的匹配和搜索
    - 消息结构搜索
    - 配置匹配（key-val对匹配）
    """
    
    def __init__(self):
        pass
    
    def _search_message(self, data, search_func):
        """
        迭代搜索消息结构，对每个键值对和对象执行搜索逻辑
        
        Args:
            data: 要搜索的数据（字典、列表或基本类型）
            search_func: 搜索函数，接收key和val，返回是否匹配
            
        Returns:
            list: 匹配结果列表，每个元素为匹配到的key-val对
        """
        matches = []
        stack = [data]
        
        while stack:
            current = stack.pop()
            
            if isinstance(current, dict):
                # 情况1：检查整个字典是否包含key和val字段（如points中的对象）
                if "key" in current and "val" in current:
                    # 直接将current作为val传递，key使用特殊标记
                    match_result = search_func("__whole_object__", current)
                    if match_result:
                        matches.append(match_result)
                
                # 情况2：搜索字典中的所有键值对
                for key, val in current.items():
                    # 检查当前键值对是否匹配
                    match_result = search_func(key, val)
                    if match_result:
                        matches.append(match_result)
                    # 将值入栈，以便后续处理
                    stack.append(val)
            
            elif isinstance(current, list):
                # 搜索列表中的所有元素，逆序入栈保证处理顺序
                for item in reversed(current):
                    stack.append(item)
        
        # 基本类型，直接返回匹配结果
        return matches
    
    def _match_message(self, message, configs):
        """
        检查消息是否匹配配置的key-val对
        
        Args:
            message: 接收到的MQTT消息（字典格式）
            configs: 配置的key-val对列表，格式为[{"key": "xxx", "val": "xxx"}, ...]
            
        Returns:
            tuple: (匹配状态, 匹配到的key-val对列表)，匹配状态为bool，匹配到的key-val对列表为列表
        """
        if not configs:
            global_logger.debug("配置列表为空，跳过消息匹配")
            return False, []
        
        # 验证message参数
        if not message or not isinstance(message, dict):
            global_logger.warning("message参数为空或不是字典格式，无法匹配")
            return False, []
        
        global_logger.debug(f"开始匹配消息，配置规则数量: {len(configs)}")
        
        # 预处理配置，按key分组，提高匹配速度
        # 分组结构：{key: [config1, config2, ...], "__any_key__": [config_without_key1, ...]}
        config_groups = {}
        valid_config_count = 0
        
        for config in configs:
            config_key = config.get("key", "").strip()
            config_val = config.get("val", "").strip()
            
            # 如果配置的key和val都为空，跳过
            if not config_key and not config_val:
                global_logger.debug("跳过空配置")
                continue
            
            valid_config_count += 1
            # 按key分组，空key放入"__any_key__"组
            group_key = config_key if config_key else "__any_key__"
            if group_key not in config_groups:
                config_groups[group_key] = []
            config_groups[group_key].append({"key": config_key, "val": config_val})
        
        if valid_config_count == 0:
            global_logger.warning("没有有效的配置规则，无法匹配消息")
            return False, []
        
        global_logger.debug(f"有效配置规则数量: {valid_config_count}, 分组结果: {list(config_groups.keys())}")
        
        # 定义数值比较辅助函数
        def is_value_match(config_val, actual_val_str):
            """检查值是否匹配，支持数值类型比较"""
            try:
                # 尝试将配置值转换为数值类型
                config_num = float(config_val)
                # 尝试将实际值转换为数值类型
                actual_num = float(actual_val_str)
                # 数值相等比较
                return abs(config_num - actual_num) < 0.0001
            except (ValueError, TypeError):
                # 转换失败，使用字符串比较
                return actual_val_str == config_val
        
        # 定义搜索函数，使用闭包访问config_groups
        def search_func(key, val):
            # 转换为字符串进行比较
            key_str = str(key)
            val_str = str(val)
            
            # 收集所有可能匹配的配置
            matched_configs = []
            
            # 1. 检查key对应的配置组
            if key_str in config_groups:
                matched_configs.extend(config_groups[key_str])
            
            # 2. 检查任意key的配置组
            if "__any_key__" in config_groups:
                matched_configs.extend(config_groups["__any_key__"])
            
            # 没有匹配的配置，直接返回None
            if not matched_configs:
                return None
            
            # 遍历匹配的配置
            for config in matched_configs:
                ck = config["key"]
                cv = config["val"]
                match_result = None
                
                # 情况1：直接匹配键值对（如 {"devKey": "chix2iqfikjxrxf"}）
                if ck and cv:
                    # 同时匹配key和val
                    if key_str == ck and (val_str == cv or is_value_match(cv, val_str)):
                        match_result = {"key": ck, "val": cv}
                elif ck:
                    # 只匹配key
                    if key_str == ck:
                        match_result = {"key": ck, "val": val_str}
                else:
                    # 只匹配val
                    if val_str == cv or is_value_match(cv, val_str):
                        match_result = {"key": key_str, "val": cv}
                
                # 情况2：匹配point对象（如 {"key": "test", "val": "1"}）
                if isinstance(val, dict) and "key" in val and "val" in val:
                    point_key = str(val.get("key", ""))
                    point_val = str(val.get("val", ""))
                    
                    if ck and cv:
                        # 同时匹配key和val
                        if point_key == ck and (point_val == cv or is_value_match(cv, point_val)):
                            match_result = {"key": ck, "val": cv}
                    elif ck:
                        # 只匹配key
                        if point_key == ck:
                            match_result = {"key": ck, "val": point_val}
                    else:
                        # 只匹配val
                        if point_val == cv or is_value_match(cv, point_val):
                            match_result = {"key": point_key, "val": cv}
                
                if match_result:
                    return match_result
            
            return None
        
        # 搜索消息中是否有匹配项
        all_matches = self._search_message(message, search_func)
        
        # 去重，避免相同的key-val对重复匹配
        unique_matches = []
        seen = set()
        for match in all_matches:
            if match:
                match_key = match.get("key", "")
                match_val = match.get("val", "")
                match_tuple = (match_key, match_val)
                if match_tuple not in seen:
                    seen.add(match_tuple)
                    unique_matches.append(match)
        
        # 记录匹配结果
        if unique_matches:
            global_logger.debug(f"消息匹配成功，匹配到 {len(unique_matches)} 个结果: {unique_matches}")
        else:
            global_logger.debug(f"消息匹配失败，未找到匹配的配置规则")
        
        return len(unique_matches) > 0, unique_matches
    
    def match_message(self, message, configs):
        """
        检查消息是否匹配配置的key-val对（对外接口）
        
        Args:
            message: 接收到的MQTT消息（字典格式）
            configs: 配置的key-val对列表，格式为[{"key": "xxx", "val": "xxx"}, ...]
            
        Returns:
            tuple: (匹配状态, 匹配到的key-val对)，匹配状态为bool，匹配到的key-val对为字典
        """
        return self._match_message(message, configs)
