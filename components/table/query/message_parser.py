from utils.logger import debug_log
from utils.service_publish_keys import make_service_publish_key


class MessageParser:
    """消息解析器 - 统一处理数据库返回的消息格式

    职责：
    1. 解析消息并提取指定keys的数据
    2. 支持置信度计数机制（v2.1特性）
    3. 支持两阶段查询（正常查找 + 扩展补查）
    """

    @staticmethod
    def parse_messages_for_keys(
        messages, keys, confidence_threshold=2, *, data_type="point"
    ):
        """解析消息列表并提取指定keys的数据（第一阶段正常查找）

        Args:
            messages: 数据库返回的消息列表
            keys: 待查找的key集合（set）
            confidence_threshold: 置信度阈值（默认2，要求至少出现2次才确认）
            data_type: 'point' 只扫 points；'event' 只扫 event.outParams；
                'service' 只扫 gateway/devs inParams+outParams；其它两者都扫 points+events

        Returns:
            tuple: (key_index dict, remaining_keys set)
                - key_index: {key: (val, ts)} 或包含置信度计数
                - remaining_keys: 未找到的keys集合
        """
        key_index = {}
        remaining_keys = keys.copy()
        dtype = str(data_type or "point").strip().lower()
        if dtype == "service":
            for msg in messages:
                if not remaining_keys:
                    break
                try:
                    message_data = msg.get("message", {})
                    MessageParser._parse_service_inparams_from_message(
                        message_data,
                        remaining_keys,
                        key_index,
                        confidence_threshold,
                    )
                except Exception as e:
                    debug_log(
                        f"[MessageParser] 服务入参解析异常: "
                        f"type={type(e).__name__}, error={str(e)[:200]}"
                    )
            return key_index, remaining_keys

        parse_points = dtype != "event"
        parse_events = dtype == "event" or dtype not in ("point", "event")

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

                    if parse_points:
                        MessageParser._parse_points_from_dev(
                            dev, remaining_keys, key_index, confidence_threshold
                        )

                    if parse_events:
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
    def _root_ts_ms(message_data) -> int:
        try:
            ts = int((message_data or {}).get("ts") or 0)
        except (TypeError, ValueError):
            return 0
        return ts if ts > 0 else 0

    @staticmethod
    def _parse_service_inparams_from_message(
        message_data, remaining_keys, key_index, confidence_threshold
    ):
        """data_type=service：扫描 gateway/devs 的 inParams+outParams，key 为 {service}:{param}。"""
        if not isinstance(message_data, dict):
            return
        data = message_data.get("data")
        if not isinstance(data, dict):
            return
        service_id = str(data.get("service", "") or "").strip()
        if not service_id:
            return
        root_ts = MessageParser._root_ts_ms(message_data)

        def _consume(params):
            if not isinstance(params, list):
                return
            for param in params:
                if not remaining_keys:
                    return
                if not isinstance(param, dict):
                    continue
                pk = str(param.get("key", "") or "").strip()
                if not pk:
                    continue
                composite = make_service_publish_key(service_id, pk)
                if not composite or composite not in remaining_keys:
                    continue
                val = param.get("val", "")
                current_ts = root_ts
                if composite not in key_index or current_ts > key_index[composite][1]:
                    key_index[composite] = (
                        "" if val is None else str(val),
                        current_ts,
                    )
                count_key = f"{composite}_conf_count"
                key_index[count_key] = key_index.get(count_key, 0) + 1
                if key_index[count_key] >= confidence_threshold:
                    remaining_keys.discard(composite)

        gateway = data.get("gateway")
        if isinstance(gateway, dict):
            _consume(gateway.get("inParams"))
            _consume(gateway.get("outParams"))

        devs = data.get("devs")
        if isinstance(devs, list):
            for dev in devs:
                if not remaining_keys:
                    break
                if isinstance(dev, dict):
                    _consume(dev.get("inParams"))
                    _consume(dev.get("outParams"))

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
    def extended_search(
        messages, original_messages, unfound_keys, key_index, *, data_type="point"
    ):
        """第二阶段扩展搜索（扩大范围补查未找到的keys）

        Args:
            messages: 扩展后的消息列表（更大limit）
            original_messages: 第一阶段使用的消息列表（用于去重）
            unfound_keys: 第一阶段未找到的keys列表
            key_index: 第一阶段已找到的结果字典
            data_type: 与 parse_messages_for_keys 一致

        Returns:
            int: 第二阶段新找到的数量
        """
        still_unfound = list(unfound_keys)
        scanned_in_phase2 = 0
        dtype = str(data_type or "point").strip().lower()
        if dtype == "service":
            remaining = set(still_unfound)
            for msg in messages:
                if not remaining:
                    break
                if scanned_in_phase2 < len(original_messages):
                    if msg == original_messages[scanned_in_phase2]:
                        scanned_in_phase2 += 1
                        continue
                try:
                    message_data = msg.get("message", {})
                    MessageParser._parse_service_inparams_from_message(
                        message_data, remaining, key_index, confidence_threshold=1
                    )
                except Exception as e:
                    debug_log(f"[MessageParser] 第二阶段服务解析异常: {e}")
            found_in_phase2 = len(unfound_keys) - len(remaining)
            if found_in_phase2 > 0:
                debug_log(
                    f"[MessageParser] 第二阶段完成: 补找到 {found_in_phase2} 个key, "
                    f"仍缺失 {len(remaining)} 个"
                )
            return found_in_phase2

        parse_points = dtype != "event"
        parse_events = dtype == "event" or dtype not in ("point", "event")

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
                    if parse_points:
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

                    if parse_events:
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
                                            current_ts = param.get(
                                                'ts', event.get('ts', 0)
                                            )
                                            key_index[key] = (
                                                param.get('val', ''),
                                                current_ts,
                                            )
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
