import os
import uuid
from utils.db_manager import global_db_manager
from utils.config_manager import global_config_manager
from .mqtt_counter_manager import global_counter_manager
from utils.logger import global_logger
from utils.mqtt_engine.serde import dumps
from utils.mqtt_engine.publish_queue import mqtt_client_publish
from utils.mqtt_engine.qos_policy import resolve_publish_qos
from utils.mqtt_engine.message_merge import merge_publish_messages
from utils.mqtt_engine.publish_backpressure import (
    batch_wire_async_enabled,
    defer_post_wire_on_async,
    publish_merge_allowed,
)
from utils.mqtt_engine.performance_config import (
    outbound_max_payload_kb,
    publish_max_devs_per_message,
)

class MqttPublishHandler:
    """
    MQTT发布处理器，负责消息发布和存储
    - 消息发布
    - 消息分批处理（超过50个测点时自动分批）
    - 消息大小限制
    - 消息存储到数据库
    """
    
    # 分批发布的测点数量阈值
    BATCH_SIZE = 50
    # 最大设备数量限制（默认 2；可通过 MQTT_PUBLISH_MAX_DEVS_PER_MESSAGE 分级调高；fault 回退 1）
    MAX_DEVS_PER_MESSAGE = 2
    
    def _max_payload_bytes(self) -> int:
        """出站 payload 上限（KiB 配置，上限 256KB）。"""
        kb = outbound_max_payload_kb()
        if kb <= 0:
            return 256 * 1024
        return min(kb * 1024, 256 * 1024)
    
    def __init__(self):
        pass
    
    def _is_data_storage_enabled(self, tab_title):
        """
        检查指定页签的数据储存功能是否启用
        
        Args:
            tab_title: 页签标题
            
        Returns:
            bool: 数据储存是否启用
        """
        try:
            # 从配置管理器加载配置
            config = global_config_manager.load_config(tab_title, {
                'data_storage_enabled': False
            })
            return config.get('data_storage_enabled', False)
        except Exception as e:
            global_logger.error(f"检查数据储存开关状态失败: {e}")
            return False
    
    def _get_point_batch_size(self, tab_title):
        """
        获取页签配置的组包测点数量
        
        Args:
            tab_title: 页签标题
            
        Returns:
            int: 组包测点数量，默认为50，范围1-1000
        """
        DEFAULT_BATCH_SIZE = 50
        MIN_BATCH_SIZE = 1
        MAX_BATCH_SIZE = 1000
        
        if not tab_title:
            return DEFAULT_BATCH_SIZE
        
        try:
            config = global_config_manager.load_config(tab_title, {})
            point_batch_size_str = config.get('point_batch_size', '')
            
            if not point_batch_size_str:
                try:
                    from utils.mqtt_engine.publish_backpressure import effective_point_batch_size

                    return effective_point_batch_size(DEFAULT_BATCH_SIZE)
                except Exception:
                    return DEFAULT_BATCH_SIZE
            
            batch_size = int(point_batch_size_str)
            batch_size = max(MIN_BATCH_SIZE, min(batch_size, MAX_BATCH_SIZE))
            try:
                from utils.mqtt_engine.publish_backpressure import effective_point_batch_size

                batch_size = effective_point_batch_size(batch_size)
            except Exception:
                pass
            return batch_size
        except (ValueError, Exception) as e:
            global_logger.warning(f"读取组包测点配置失败，使用默认值: {e}")
            default_size = DEFAULT_BATCH_SIZE
            try:
                from utils.mqtt_engine.publish_backpressure import effective_point_batch_size

                default_size = effective_point_batch_size(default_size)
            except Exception:
                pass
            return default_size
    
    def _split_message_by_points(self, message, batch_size=None, tab_title=None):
        """
        将包含大量测点的消息拆分为多个小消息
        
        当某个设备的测点数量超过batch_size时，自动将该设备的测点列表
        拆分为多个批次，每个批次生成独立的消息。
        
        Args:
            message: 原始消息字典，结构为 {data: {devs: [{devKey, points: []}]}}
            batch_size: 每批最大测点数量，默认从配置读取或使用默认值50
            tab_title: 页签标题，用于从配置读取point_batch_size
            
        Returns:
            list: 拆分后的消息列表，如果不需要分批则返回包含原消息的列表
        """
        if batch_size is None:
            batch_size = self._get_point_batch_size(tab_title)
            
        # 检查消息结构是否有效
        if not message or 'data' not in message or 'devs' not in message['data']:
            return [message]
        
        devs = message['data']['devs']
        if not devs:
            return [message]
        
        # 检查是否需要分批
        need_split = False
        for dev in devs:
            if 'points' in dev and len(dev['points']) > batch_size:
                need_split = True
                break
        
        if not need_split:
            # 不需要分批，直接返回原消息
            return [message]
        
        # 执行分批操作
        split_messages = []
        
        for dev in devs:
            points = dev.get('points', [])
            
            if len(points) <= batch_size:
                # 该设备不需要分批，创建单独的消息
                single_msg = self._create_batch_message(message, dev, points)
                split_messages.append(single_msg)
            else:
                # 该设备需要分批
                for i in range(0, len(points), batch_size):
                    batch_points = points[i:i + batch_size]
                    batch_msg = self._create_batch_message(message, dev, batch_points)
                    split_messages.append(batch_msg)
        
        return split_messages
    
    def _check_message_size(self, message):
        """
        检查消息大小是否超过限制
        
        Args:
            message: 消息字典
            
        Returns:
            (bool, int): (是否超过限制, 消息大小)
        """
        from utils.mqtt_engine.serde import dumps
        
        payload = dumps(message)
        payload_size = len(payload.encode('utf-8'))
        
        return payload_size > self._max_payload_bytes(), payload_size

    def _validate_message_before_publish(self, message):
        """
        在发布前验证消息结构，确保不会因为格式错误导致Broker断开。
        
        Args:
            message: 消息字典
            
        Returns:
            (bool, str): (是否有效, 错误消息)
        """
        try:
            # 检查基本结构
            if not isinstance(message, dict):
                return False, "消息必须是字典"
            
            required_fields = ["msgId", "ts", "opt", "ver", "data"]
            for field in required_fields:
                if field not in message:
                    return False, f"缺少必需字段: {field}"
            
            data = message.get("data")
            if not isinstance(data, dict):
                return False, "data 必须是字典"
            
            if "devs" not in data:
                return False, "data 缺少 devs"
            
            devs = data.get("devs")
            if not isinstance(devs, list) or len(devs) == 0:
                return False, "devs 必须是非空列表"
            
            # 检查每个设备
            for i, dev in enumerate(devs):
                if not isinstance(dev, dict):
                    return False, f"设备 {i} 必须是字典"
                if "devKey" not in dev:
                    return False, f"设备 {i} 缺少 devKey"
                has_points = "points" in dev
                has_event = "event" in dev
                if not has_points and not has_event:
                    return False, f"设备 {i} 缺少 points 和 event"
                if has_points and not isinstance(dev.get("points"), list):
                    return False, f"设备 {i} 的 points 必须是列表"
                if has_event and not isinstance(dev.get("event"), list):
                    return False, f"设备 {i} 的 event 必须是列表"
            
            # 检查消息大小
            too_large, size = self._check_message_size(message)
            if too_large:
                return False, f"消息过大: {size} bytes"
            
            return True, ""
        except Exception as e:
            return False, f"验证异常: {str(e)}"
    
    def _split_message_by_devices(self, message, max_devs=None):
        """
        将包含大量设备的消息按设备数量拆分为多个小消息
        
        Args:
            message: 原始消息字典
            max_devs: 每批最大设备数量
            
        Returns:
            list: 拆分后的消息列表
        """
        if max_devs is None:
            max_devs = publish_max_devs_per_message(self.MAX_DEVS_PER_MESSAGE)
        
        if not message or 'data' not in message or 'devs' not in message['data']:
            return [message]
        
        devs = message['data']['devs']
        if len(devs) <= max_devs:
            return [message]
        
        # 按设备数量拆分
        split_messages = []
        for i in range(0, len(devs), max_devs):
            batch_devs = devs[i:i + max_devs]
            batch_msg = self._create_batch_message_with_devs(message, batch_devs)
            split_messages.append(batch_msg)
        
        return split_messages
    
    def _create_batch_message_with_devs(self, original_message, devs):
        """
        创建包含指定设备列表的消息副本
        
        Args:
            original_message: 原始消息
            devs: 设备列表
            
        Returns:
            dict: 新的消息字典
        """
        import copy
        
        new_message = copy.deepcopy(original_message)
        new_message['msgId'] = str(uuid.uuid4())
        new_message['data']['devs'] = devs
        
        return new_message
    
    def _create_batch_message(self, original_message, dev, points):
        """
        创建单个批次的消息副本
        
        Args:
            original_message: 原始消息（用于复制公共字段）
            dev: 设备信息字典
            points: 本批次的测点列表
            
        Returns:
            dict: 新的消息字典
        """
        import copy
        
        # 深拷贝原始消息以避免修改原数据
        new_message = copy.deepcopy(original_message)
        
        # 生成新的消息ID
        new_message['msgId'] = str(uuid.uuid4())
        
        # 替换设备信息（只保留当前批次的测点）
        new_dev = {
            'devKey': dev.get('devKey', ''),
            'points': points
        }
        new_message['data']['devs'] = [new_dev]
        
        return new_message
    
    def store_message_to_db(self, tab_title, filename, message):
        """
        将消息存储到数据库

        Args:
            tab_title: 页签标题
            filename: 文件名
            message: 消息内容
        """
        try:
            # 检查数据储存功能是否启用
            storage_enabled = self._is_data_storage_enabled(tab_title)

            if not storage_enabled:
                # 数据储存未启用，跳过存储
                global_logger.warning(
                    f"⚠️ [发布存储] 数据存储功能未启用！"
                    f"消息将不会保存到数据库，前端也不会收到实时更新通知。"
                    f"tab={tab_title}, file={filename}"
                )
                return

            if 'data' in message and 'devs' in message['data']:
                actual_filename = os.path.basename(filename)
                global_db_manager.store_mqtt_message(tab_title, actual_filename, message)
        except Exception as e:
            global_logger.error(f"❌ [发布存储] 存储消息到数据库失败: {e}")
    
    def publish_message(self, client, topic, message, tab_title, filename):
        """
        发布消息（支持自动分批和大小限制）
        
        当测点数量超过阈值时，自动将消息拆分为多个批次发布。
        每个批次独立进行发布、计数、存储和日志记录。
        
        Args:
            client: MQTT客户端实例
            topic: 发布主题
            message: 消息内容
            tab_title: 页签标题
            filename: 文件名
        
        Returns:
            bool: 所有批次是否都发布成功
        """
        try:
            # 先按设备数量拆分
            messages = self._split_message_by_devices(message)

            # 再对每个消息按测点数量拆分
            all_messages = []
            for msg in messages:
                all_messages.extend(self._split_message_by_points(msg, tab_title=tab_title))
            
            # 如果只有一条消息（未触发分批），直接发布以保持原有行为
            if len(all_messages) == 1:
                return self._publish_single_message(
                    client, topic, all_messages[0], tab_title, filename, batch_info=None
                )

            # 多条 wire 分批：流式异步入队，完整消息单次写库+单次通知
            all_success = True
            total_batches = len(all_messages)
            aborted_logged = False
            processed_batches = 0

            for idx, msg in enumerate(all_messages):
                if not self._client_ready_for_wire(client):
                    if not aborted_logged:
                        global_logger.warning(
                            f"MQTT已断线，中止剩余批次 "
                            f"(已处理 {processed_batches}/{total_batches}): "
                            f"主题: {topic}, 文件: {os.path.basename(filename)}"
                        )
                        aborted_logged = True
                    all_success = False
                    break

                too_large, size = self._check_message_size(msg)
                if too_large:
                    global_logger.error(
                        f"消息过大({size} bytes > {self._max_payload_bytes()} bytes)，跳过发布: "
                        f"主题: {topic}, 文件: {os.path.basename(filename)}"
                    )
                    all_success = False
                    continue

                batch_info = f"[批次{idx+1}/{total_batches}]"
                points_count = self._count_points_in_message(msg)
                item = self._prepare_wire_item(
                    client, topic, msg, tab_title, filename,
                    batch_info=batch_info,
                    points_count=points_count,
                    skip_db_storage=True,
                )
                if item is None:
                    if not self._client_ready_for_wire(client):
                        if not aborted_logged:
                            global_logger.warning(
                                f"MQTT已断线，中止剩余批次 "
                                f"(已处理 {processed_batches}/{total_batches}): "
                                f"主题: {topic}, 文件: {os.path.basename(filename)}"
                            )
                            aborted_logged = True
                        all_success = False
                        break
                    all_success = False
                    continue
                enqueued, rejected = self._enqueue_wire_items(client, [item])
                processed_batches += 1
                if rejected:
                    all_success = False

            if all_success and not message.get('opt') == 1010:
                try:
                    self.store_message_to_db(tab_title, filename, message)
                except Exception as store_err:
                    global_logger.error(f"分批发布后单次写库失败: {store_err}")

            return all_success
            
        except Exception as e:
            global_logger.error(f"分批发布消息失败: {e}")
            return False
    
    def publish_batch(self, client, topic, messages, file_paths, tab_title):
        """
        批量发布：可选合并为单条 MQTT 消息，再按测点阈值分批。
        """
        pairs = [
            (fp, msg)
            for fp, msg in zip(file_paths, messages)
            if msg
        ]
        if not pairs:
            return 0

        raw_messages = [msg for _, msg in pairs]
        paths = [fp for fp, _ in pairs]

        # 多文件批量：受控 merge（payload 上限 + Broker 故障自动关闭）
        if publish_merge_allowed() and len(raw_messages) > 1:
            to_publish = merge_publish_messages(
                raw_messages,
                max_payload_bytes=self._max_payload_bytes(),
            )
        else:
            to_publish = raw_messages

        published_wire = 0
        rejected_total = 0
        aborted_logged = False
        for merged in to_publish:
            if not self._client_ready_for_wire(client):
                if not aborted_logged:
                    global_logger.warning(
                        f"MQTT已断线，中止批量发布: tab={tab_title}, "
                        f"files={len(paths)}"
                    )
                    aborted_logged = True
                break
            device_chunks = self._split_message_by_devices(merged)
            for dev_chunk in device_chunks:
                if not self._client_ready_for_wire(client):
                    if not aborted_logged:
                        global_logger.warning(
                            f"MQTT已断线，中止批量发布: tab={tab_title}, "
                            f"files={len(paths)}"
                        )
                        aborted_logged = True
                    break
                for part in self._split_message_by_points(dev_chunk, tab_title=tab_title):
                    if not self._client_ready_for_wire(client):
                        if not aborted_logged:
                            global_logger.warning(
                                f"MQTT已断线，中止批量发布: tab={tab_title}, "
                                f"files={len(paths)}"
                            )
                            aborted_logged = True
                        break
                    label = paths[0] if len(paths) == 1 else f"batch({len(paths)}files)"
                    too_large, size = self._check_message_size(part)
                    if too_large:
                        global_logger.error(
                            f"合并发布消息过大({size} bytes > {self._max_payload_bytes()} bytes)，"
                            f"跳过: {label}"
                        )
                        continue
                    item = self._prepare_wire_item(
                        client, topic, part, tab_title, label, skip_db_storage=True
                    )
                    if item is None:
                        rejected_total += 1
                        continue
                    enqueued, rejected = self._enqueue_wire_items(client, [item])
                    published_wire += enqueued
                    rejected_total += rejected
                if aborted_logged:
                    break
            if aborted_logged:
                break

        for fp, msg in pairs:
            try:
                self.store_message_to_db(tab_title, fp, msg)
            except Exception:
                pass

        return published_wire if published_wire else (1 if to_publish else 0)

    def _count_points_in_message(self, message):
        """
        统计消息中的总测点数量
        
        Args:
            message: 消息字典
            
        Returns:
            int: 测点总数
        """
        try:
            total = 0
            if 'data' in message and 'devs' in message['data']:
                for dev in message['data']['devs']:
                    if 'points' in dev:
                        total += len(dev['points'])
            return total
        except Exception:
            return 0
    
    def _resolve_batch_wire_wait(self, *, skip_db_storage: bool):
        """分批 wire：默认异步入队；单条或非分批仍走线程策略。"""
        if not skip_db_storage:
            return None
        if batch_wire_async_enabled():
            return False
        return True

    def _client_ready_for_wire(self, client) -> bool:
        if not client:
            return False
        is_connected = getattr(client, "is_connected", None)
        if callable(is_connected):
            return bool(is_connected())
        return False

    def _prepare_wire_item(
        self,
        client,
        topic,
        message,
        tab_title,
        filename,
        *,
        batch_info=None,
        points_count=None,
        skip_db_storage=False,
    ):
        """校验并序列化单条 wire 条目，供批量入队。"""
        valid, error_msg = self._validate_message_before_publish(message)
        if not valid:
            batch_str = f" {batch_info}" if batch_info else ""
            global_logger.error(
                f"消息验证失败{batch_str}: {error_msg}, "
                f"主题: {topic}, 文件: {os.path.basename(filename)}"
            )
            return None

        if not self._client_ready_for_wire(client):
            return None

        tab_config = global_config_manager.load_config(tab_title, {})
        qos = resolve_publish_qos(message, topic, config=tab_config)
        payload = dumps(message)
        wire_wait = self._resolve_batch_wire_wait(skip_db_storage=skip_db_storage)
        wire_item = {
            "topic": topic,
            "payload": payload,
            "qos": qos,
            "tab_title": tab_title,
            "filename": filename,
            "batch_info": batch_info,
            "points_count": points_count,
            "skip_db_storage": skip_db_storage,
            "wire_wait": wire_wait,
            "msg_id": message.get("msgId"),
            "opt": message.get("opt"),
            "message": message,
        }
        return wire_item

    def _enqueue_wire_items(self, client, wire_items: list) -> tuple[int, int]:
        """逐条入队；hook 在 put 前注册，失败立即 cancel。"""
        if not wire_items:
            return 0, 0

        enqueued = 0
        rejected = 0
        for item in wire_items:
            ok, fail = self._enqueue_single_wire_item(client, item)
            enqueued += ok
            rejected += fail

        if rejected:
            publish_queue = getattr(client, "_x_publish_queue", None)
            stats = publish_queue.get_stats() if publish_queue else {}
            global_logger.warning(
                f"MQTT publish 异步入队部分失败: enqueued={enqueued}, "
                f"rejected={rejected}, queue_depth={stats.get('queue_depth')}, "
                f"wire_hooks={stats.get('wire_hooks_pending')}"
            )
        return enqueued, rejected

    def _enqueue_single_wire_item(self, client, item: dict) -> tuple[int, int]:
        publish_queue = getattr(client, "_x_publish_queue", None)
        async_batch = (
            publish_queue is not None
            and not getattr(publish_queue, "_closed", False)
            and item.get("wire_wait") is False
        )

        if async_batch:
            defer_hooks = defer_post_wire_on_async()
            hook_id = None
            if defer_hooks:
                captured = item
                hook_id = publish_queue.register_wire_hook(
                    lambda ok, wi=captured: self._after_wire_success(wi) if ok else None
                )
            ok = publish_queue.publish_one_async(
                item["topic"],
                item["payload"],
                qos=item["qos"],
                retain=False,
                force_wait=False,
                wire_gap_ms=None,
                hook_id=hook_id,
            )
            if not ok:
                return 0, 1
            if not defer_hooks:
                self._after_wire_success(item)
            return 1, 0

        if self._dispatch_wire_item(client, item):
            return 1, 0
        return 0, 1

    def _dispatch_wire_item(self, client, item: dict) -> bool:
        result = mqtt_client_publish(
            client,
            item["topic"],
            item["payload"],
            qos=item["qos"],
            retain=False,
            wait=item.get("wire_wait"),
            wire_gap_ms=None,
        )
        if getattr(result, "rc", 1) != 0:
            batch_str = f" {item.get('batch_info')}" if item.get("batch_info") else ""
            global_logger.warning(
                f"MQTT publish 失败 rc={getattr(result, 'rc', 1)}{batch_str}: "
                f"主题: {item['topic']}, 文件: {os.path.basename(item['filename'])}"
            )
            return False
        self._after_wire_success(item)
        return True

    def _after_wire_success(self, item: dict) -> None:
        """wire 成功后的计数与日志（异步入队时由 hook 触发）。"""
        tab_title = item["tab_title"]
        filename = item["filename"]
        message = item.get("message")
        topic = item["topic"]
        batch_info = item.get("batch_info")
        points_count = item.get("points_count")

        if not hasattr(self, '_last_publish_log_time'):
            self._last_publish_log_time = {}
        _MAX_PUBLISH_LOG_KEYS = 256

        import time
        current_time = time.time()
        try:
            from utils.mqtt import global_mqtt_manager

            mqtt_client = global_mqtt_manager.get_client(tab_title)
            publish_mgr = getattr(mqtt_client, "publish_manager", None)
            if publish_mgr is not None and hasattr(
                publish_mgr, "record_wire_publish_success"
            ):
                publish_mgr.record_wire_publish_success()
        except Exception:
            pass

        log_key = f"{tab_title}_{filename}"
        last_log_time = self._last_publish_log_time.get(log_key, 0)
        if current_time - last_log_time > 30:
            log_parts = [f"✓ 发布成功: {os.path.basename(filename)} → {topic}"]
            if batch_info:
                log_parts.append(batch_info)
            if points_count is not None:
                log_parts.append(f"({points_count}测点)")
            global_logger.info(" ".join(log_parts))
            self._last_publish_log_time[log_key] = current_time
            if len(self._last_publish_log_time) > _MAX_PUBLISH_LOG_KEYS:
                oldest = sorted(
                    self._last_publish_log_time.items(), key=lambda entry: entry[1]
                )
                for stale_key, _ in oldest[: len(oldest) // 2]:
                    self._last_publish_log_time.pop(stale_key, None)

        global_counter_manager.increment_publish_count(tab_title)

        if message is not None and not item.get("skip_db_storage") and message.get('opt') != 1010:
            self.store_message_to_db(tab_title, filename, message)

        try:
            from .mqtt_message_handler import global_tab_logs_manager
            if global_tab_logs_manager.is_logging_enabled(tab_title):
                log_message = dumps(message)
                global_tab_logs_manager.add_log(tab_title, 'publish', log_message)
        except ImportError:
            pass

    def _publish_single_message(self, client, topic, message, tab_title, filename, 
                                 batch_info=None, points_count=None, skip_db_storage=False):
        """
        发布单条消息（内部方法）
        
        执行实际的消息发布操作，包括：
        - MQTT客户端连接检查
        - 调用client.publish()发布
        - 更新发布计数器
        - 存储到数据库
        - 记录日志
        
        Args:
            client: MQTT客户端实例
            topic: 发布主题
            message: 消息内容（单个批次的消息）
            tab_title: 页签标题
            filename: 文件名
            batch_info: 可选，批次信息字符串，如 "[批次1/3]"
            points_count: 可选，本批次的测点数量
        
        Returns:
            bool: 发布是否成功
        """
        try:
            # 关键修复：发布前验证消息结构
            valid, error_msg = self._validate_message_before_publish(message)
            if not valid:
                batch_str = f" {batch_info}" if batch_info else ""
                global_logger.error(
                    f"消息验证失败{batch_str}: {error_msg}, "
                    f"主题: {topic}, 文件: {os.path.basename(filename)}"
                )
                return False
            
            # 防御性检查：确保客户端实例有效且处于连接状态（防止竞态窗口内发布）
            if not client or not hasattr(client, 'is_connected') or not client.is_connected():
                batch_str = f" {batch_info}" if batch_info else ""
                global_logger.warning(
                    f"MQTT客户端未连接或无效，跳过发布{batch_str}: "
                    f"主题: {topic}, 文件: {os.path.basename(filename)}"
                )
                return False
            
            # 发布处理后的报文（经 Tab 级 publish 队列串行化）
            tab_config = global_config_manager.load_config(tab_title, {})
            qos = resolve_publish_qos(message, topic, config=tab_config)
            payload = dumps(message)
            wire_wait = self._resolve_batch_wire_wait(skip_db_storage=skip_db_storage)
            result = mqtt_client_publish(
                client, topic, payload, qos=qos, retain=False,
                wait=wire_wait,
                wire_gap_ms=None,
            )
            if getattr(result, "rc", 1) != 0:
                batch_str = f" {batch_info}" if batch_info else ""
                global_logger.warning(
                    f"MQTT publish 失败 rc={result.rc}{batch_str}: "
                    f"主题: {topic}, 文件: {os.path.basename(filename)}"
                )
                return False
            
            # 控制日志打印频率，每30秒只打印一次
            if not hasattr(self, '_last_publish_log_time'):
                self._last_publish_log_time = {}
            _MAX_PUBLISH_LOG_KEYS = 256

            import time
            current_time = time.time()
            log_key = f"{tab_title}_{filename}"
            last_log_time = self._last_publish_log_time.get(log_key, 0)
            if current_time - last_log_time > 30:
                # 构建增强的日志信息
                log_parts = [f"✓ 发布成功: {os.path.basename(filename)} → {topic}"]

                if batch_info:
                    log_parts.append(batch_info)

                if points_count is not None:
                    log_parts.append(f"({points_count}测点)")

                global_logger.info(" ".join(log_parts))
                self._last_publish_log_time[log_key] = current_time
                if len(self._last_publish_log_time) > _MAX_PUBLISH_LOG_KEYS:
                    oldest = sorted(
                        self._last_publish_log_time.items(), key=lambda item: item[1]
                    )
                    for stale_key, _ in oldest[: len(oldest) // 2]:
                        self._last_publish_log_time.pop(stale_key, None)
            
            # 更新发布计数
            global_counter_manager.increment_publish_count(tab_title)
            
            # 检查是否为心跳报文（opt=1010），心跳报文不需要存储到数据库
            is_heartbeat = message.get('opt') == 1010
            if not is_heartbeat and not skip_db_storage:
                # 存储消息到数据库
                self.store_message_to_db(tab_title, filename, message)
            
            # 将发布的消息添加到对应页签的MQTT日志队列（仅日志面板开启时）
            try:
                from .mqtt_message_handler import global_tab_logs_manager
                if global_tab_logs_manager.is_logging_enabled(tab_title):
                    log_message = dumps(message)
                    global_tab_logs_manager.add_log(tab_title, 'publish', log_message)
            except ImportError:
                pass
            
            return True
        except Exception as e:
            global_logger.error(f"发布报文失败: {e}")
            # 将发布失败的消息添加到对应页签的MQTT日志队列
            try:
                from .mqtt_message_handler import global_tab_logs_manager
                if global_tab_logs_manager.is_logging_enabled(tab_title):
                    log_message = f"发布失败: {str(e)}, 主题: {topic}"
                    global_tab_logs_manager.add_log(tab_title, 'publish', log_message)
            except ImportError:
                pass
            return False
    
    def cleanup(self):
        """
        清理所有资源
        """
        try:
            if hasattr(self, "_last_publish_log_time"):
                self._last_publish_log_time.clear()
        except Exception as e:
            global_logger.error(f"清理MQTT发布处理器资源失败: {e}", exc_info=True)
