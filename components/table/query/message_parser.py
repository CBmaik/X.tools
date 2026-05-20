from utils.logger import debug_log


class MessageParser:
    """消息解析器 - 统一处理数据库返回的消息格式

    职责：
    1. 解析消息并提取指定keys的数据
    2. 支持置信度计数机制（v2.1特性）
    3. 支持两阶段查询（正常查找 + 扩展补查）
    """

    @staticmethod
    def parse_messages_for_keys(messages, keys, confidence_threshold=2):
        """解析消息列表并提取指定keys的数据（第一阶段正常查找）

        Args:
            messages: 数据库返回的消息列表
            keys: 待查找的key集合（set）
            confidence_threshold: 置信度阈值（默认2，要求至少出现2次才确认）

        Returns:
            tuple: (key_index dict, remaining_keys set)
                - key_index: {key: (val, ts)} 或包含置信度计数
                - remaining_keys: 未找到的keys集合
        """
        key_index = {}
        remaining_keys = keys.copy()

        for msg in messages:
            if not remaining_keys:
                break

            try:
                message_data = msg.get('message', {})
                if 'data' not in message_data or 'devs' not in message_data['data']:
                    continue

                for dev in message_data['data']['devs']:
                    if not remaining_keys:
                        break

                    MessageParser._parse_points_from_dev(
                        dev, remaining_keys, key_index, confidence_threshold
                    )

                    MessageParser._parse_events_from_dev(
                        dev, remaining_keys, key_index, confidence_threshold
                    )

            except Exception as e:
                debug_log(
                    f"[MessageParser] 消息解析异常: "
                    f"type={type(e).__name__}, error={str(e)[:200]}"
                )
                continue

        return key_index, remaining_keys

    @staticmethod
    def _parse_points_from_dev(dev, remaining_keys, key_index, confidence_threshold):
        """从设备的points中解析数据"""
        points = dev.get('points', [])
        if not isinstance(points, list):
            return

        for point in points:
            if not remaining_keys:
                break

            key = point.get('key', '')
            if key in remaining_keys:
                current_ts = point.get('ts', 0)
                if key not in key_index or current_ts > key_index[key][1]:
                    key_index[key] = (point.get('val', ''), current_ts)

                count_key = f'{key}_conf_count'
                key_index[count_key] = key_index.get(count_key, 0) + 1
                if key_index[count_key] >= confidence_threshold:
                    remaining_keys.discard(key)

    @staticmethod
    def _parse_events_from_dev(dev, remaining_keys, key_index, confidence_threshold):
        """从设备的events中解析数据"""
        events = dev.get('event', [])
        if not isinstance(events, list):
            return

        for event in events:
            if not remaining_keys:
                break

            out_params = event.get('outParams', [])
            if not isinstance(out_params, list):
                continue

            for param in out_params:
                if not remaining_keys:
                    break

                key = param.get('key', '')
                if key in remaining_keys:
                    current_ts = param.get('ts', event.get('ts', 0))
                    if key not in key_index or current_ts > key_index[key][1]:
                        key_index[key] = (param.get('val', ''), current_ts)

                    count_key = f'{key}_conf_count'
                    key_index[count_key] = key_index.get(count_key, 0) + 1
                    if key_index[count_key] >= confidence_threshold:
                        remaining_keys.discard(key)

    @staticmethod
    def extended_search(messages, original_messages, unfound_keys, key_index):
        """第二阶段扩展搜索（扩大范围补查未找到的keys）

        Args:
            messages: 扩展后的消息列表（更大limit）
            original_messages: 第一阶段使用的消息列表（用于去重）
            unfound_keys: 第一阶段未找到的keys列表
            key_index: 第一阶段已找到的结果字典

        Returns:
            int: 第二阶段新找到的数量
        """
        still_unfound = list(unfound_keys)
        scanned_in_phase2 = 0

        for msg in messages:
            if not still_unfound:
                break

            # 避免重复扫描第一阶段已处理的消息
            if scanned_in_phase2 < len(original_messages):
                if msg == original_messages[scanned_in_phase2]:
                    scanned_in_phase2 += 1
                    continue

            try:
                message_data = msg.get('message', {})
                if 'data' not in message_data or 'devs' not in message_data['data']:
                    continue

                for dev in message_data['data']['devs']:
                    points = dev.get('points', [])
                    if isinstance(points, list):
                        for point in points:
                            if not still_unfound:
                                break
                            key = point.get('key', '')
                            if key in still_unfound and key not in key_index:
                                current_ts = point.get('ts', 0)
                                key_index[key] = (point.get('val', ''), current_ts)
                                still_unfound.remove(key)

                    events = dev.get('event', [])
                    if isinstance(events, list):
                        for event in events:
                            out_params = event.get('outParams', [])
                            if isinstance(out_params, list):
                                for param in out_params:
                                    if not still_unfound:
                                        break
                                    key = param.get('key', '')
                                    if key in still_unfound and key not in key_index:
                                        current_ts = param.get('ts', event.get('ts', 0))
                                        key_index[key] = (param.get('val', ''), current_ts)
                                        still_unfound.remove(key)
            except Exception as e:
                debug_log(f"[MessageParser] 第二阶段解析异常: {e}")
                continue

        found_in_phase2 = len(unfound_keys) - len(still_unfound)

        if found_in_phase2 > 0:
            debug_log(
                f"[MessageParser] 第二阶段完成: 补找到 {found_in_phase2} 个key, "
                f"仍缺失 {len(still_unfound)} 个"
            )

        return found_in_phase2

    @staticmethod
    def simple_parse_for_original(messages, uncached_keys, result, best_timestamps, match_counts, table, current_time):
        """简单解析逻辑（用于原始版本实现）

        这个方法保留原始实现的逻辑，不使用置信度计数。

        Args:
            messages: 消息列表
            uncached_keys: 未缓存的keys列表
            result: 结果字典（会被修改）
            best_timestamps: 最佳时间戳字典（会被修改）
            match_counts: 匹配计数字典（会被修改）
            table: 表对象（用于写入缓存）
            current_time: 当前时间戳
        """
        for msg in messages:
            try:
                message_data = msg['message']
                if 'data' not in message_data or 'devs' not in message_data['data']:
                    continue

                for dev in message_data['data']['devs']:
                    if 'points' in dev and isinstance(dev['points'], list):
                        for point in dev['points']:
                            key = point.get('key', '')
                            if key in uncached_keys and key not in result:
                                match_counts[key] = match_counts.get(key, 0) + 1
                                current_ts = point.get('ts', 0)
                                if current_ts > best_timestamps.get(key, 0):
                                    result[key] = {
                                        'publish_val': point.get('val', ''),
                                        'ts': current_ts
                                    }
                                    best_timestamps[key] = current_ts
                                    table.data_cache[key] = (
                                        result[key]['publish_val'],
                                        result[key]['ts'],
                                        current_time
                                    )

                    if 'event' in dev and isinstance(dev['event'], list):
                        for event in dev['event']:
                            if 'outParams' not in event or not isinstance(event['outParams'], list):
                                continue
                            for out_param in event['outParams']:
                                key = out_param.get('key', '')
                                if key in uncached_keys and key not in result:
                                    match_counts[key] = match_counts.get(key, 0) + 1
                                    current_ts = out_param.get('ts', event.get('ts', 0))
                                    if current_ts > best_timestamps.get(key, 0):
                                        result[key] = {
                                            'publish_val': out_param.get('val', ''),
                                            'ts': current_ts
                                        }
                                        best_timestamps[key] = current_ts
                                        table.data_cache[key] = (
                                            result[key]['publish_val'],
                                            result[key]['ts'],
                                            current_time
                                        )
            except Exception:
                continue
