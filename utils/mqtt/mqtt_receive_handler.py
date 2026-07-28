import json
import time
import uuid
import os
from types import SimpleNamespace
from PyQt6.QtCore import QObject, pyqtSignal
from utils.mqtt_engine.serde import loads, dumps
from utils.mqtt_engine.publish_queue import mqtt_client_publish
from utils.mqtt_engine.qos_policy import resolve_publish_qos
from utils.mqtt_engine.io_worker_pool import global_io_worker_pool
from utils.mqtt_engine.device_file_index import DeviceFileIndex
from utils.mqtt_engine.log_throttle import ThrottledLogger
from utils.mqtt_engine.performance_config import opt3_file_log_interval_sec
from .mqtt_message_matcher import MqttMessageMatcher
from .mqtt_notification_manager import MqttNotificationManager
from .mqtt_edge_sync_handler import MqttEdgeSyncHandler
from .mqtt_response_handler import MqttResponseHandler
from .subscribe_write_map_utils import normalize_subscribe_write_map_rows
from utils.logger import global_logger

class MqttReceiveHandler(QObject):
    """
    MQTT接收处理器，负责接收消息处理
    - 接收消息解析
    - 接收消息处理逻辑
    """
    
    # 文件列表更新信号
    file_list_updated = pyqtSignal(str, bool, bool)  # client_id, force_reload, incremental
    devices_created = pyqtSignal(str, list, object)  # client_id, card_tuples, job_id
    # opt=3：按 devKey 在左栏高亮设备卡片（排队到 GUI 线程）
    opt3_device_card_highlight = pyqtSignal(str, str)  # tab_title, dev_key

    def __init__(self, config=None, tooltip=None, tab_title=None):
        super().__init__()
        self.config = config if config else {}
        self.tab_title = tab_title
        self.subscribe_topic_config = self.config.get('subscribe_topic_config', [])
        # 初始化消息匹配器
        self.message_matcher = MqttMessageMatcher()
        # 初始化通知管理器
        self.notification_manager = MqttNotificationManager(config, tooltip)
        # 初始化EdgeSync处理器
        self.edge_sync_handler = MqttEdgeSyncHandler()
        # 初始化响应处理器
        self.response_handler = MqttResponseHandler()
        # 连接EdgeSync处理器的信号
        self.edge_sync_handler.file_list_updated.connect(self.file_list_updated)
        self.edge_sync_handler.devices_created.connect(self.devices_created)
        # MQTT客户端引用
        self.client = None
        # 日志节流机制
        from utils.runtime_tuning import mqtt_receive_log_throttle_sec

        self._log_throttle = {}
        self._log_throttle_window = mqtt_receive_log_throttle_sec()
        self._opt3_file_log = ThrottledLogger(opt3_file_log_interval_sec())
    
    def set_client(self, client):
        """
        设置MQTT客户端引用
        """
        self.client = client
    
    def handle_received_message(self, msg, client_id):
        """
        处理接收到的MQTT消息（兼容旧调用路径，同步执行）。
        """
        return self.process_message_sync(msg, client_id)

    def process_message_sync(self, msg, client_id):
        """
        同步处理 MQTT 消息（L1 Worker 池：快速路径 + 投递 L2 I/O 池）。
        """
        try:
            self.process_message_fast(msg, client_id)
            return True
        except Exception as e:
            global_logger.error(f"消息处理失败: {e}, 客户端ID: {client_id}")
            return False

    def process_message_fast(self, msg, client_id):
        """L1 快速路径：解析、日志、UI 通知；I/O 密集逻辑投递 L2。"""
        self._process_message_fast(msg, client_id)

    def _submit_slow_job(self, kind, message, client_id, topic):
        global_io_worker_pool.submit(
            self._process_message_slow, kind, message, client_id, topic
        )

    def _process_message_slow(self, kind, message, client_id, topic):
        """L2 慢路径（I/O Worker 池）：文件读写、EdgeSync、服务查询应答。"""
        try:
            if kind == "opt3_slow":
                try:
                    self._handle_opt3_inparams(message, client_id)
                except Exception as inparams_e:
                    global_logger.error(
                        f"处理opt=3 inParams失败: {inparams_e}", exc_info=True
                    )
                try:
                    self._store_opt3_service_inparams(message, client_id)
                except Exception as store_e:
                    global_logger.error(
                        f"存储opt=3服务入参失败: {store_e}", exc_info=True
                    )
                try:
                    self._store_opt3_service_outparams(message, client_id)
                except Exception as out_e:
                    global_logger.error(
                        f"存储opt=3服务出参失败: {out_e}", exc_info=True
                    )
                try:
                    self._handle_opt3_service_query(message, client_id, topic)
                except Exception as opt3_e:
                    global_logger.error(
                        f"处理opt=3服务查询失败: {opt3_e}", exc_info=True
                    )
            elif kind == "opt8_edgesync":
                self._handle_opt8_edgesync_slow(message, client_id)
            elif kind == "opt9_add_dev_auto":
                self._handle_opt9_add_dev_auto_slow(message, client_id)
        except Exception as e:
            global_logger.error(
                f"慢路径消息处理失败({kind}): {e}, 客户端ID: {client_id}",
                exc_info=True,
            )

    def _process_message_fast(self, msg, client_id):
        try:
            # 快速检查消息大小，避免处理过大的消息
            if len(msg.payload) > 1024 * 1024:  # 超过1MB的消息跳过
                global_logger.warning(f"跳过过大的MQTT消息，大小: {len(msg.payload)} bytes，主题: {msg.topic}，客户端ID: {client_id}")
                return
            
            # 日志节流检查
            current_time = time.time()
            should_log = True
            if msg.topic in self._log_throttle:
                if current_time - self._log_throttle[msg.topic] < self._log_throttle_window:
                    should_log = False
                else:
                    self._log_throttle[msg.topic] = current_time
            else:
                self._log_throttle[msg.topic] = current_time
            
            # 解析消息内容
            message_content = msg.payload.decode('utf-8')
            
            # 解析JSON消息
            message = loads(message_content)
            
            # 检查是否是回复消息，如果是则跳过处理，避免循环回复
            data = message.get('data', {})
            if data and data.get('is_reply'):
                return
            
            if should_log:
                self._add_subscribe_log(message_content, message, msg.topic, client_id)
            
            opt = message.get('opt', 0)
            oper = data.get('oper', '') if isinstance(data, dict) else ''

            if opt == 3:
                self.notification_manager.show_notification(message, msg.topic, {})
                try:
                    self._emit_opt3_device_card_highlights(message, client_id)
                except Exception as hl_e:
                    global_logger.error(
                        f"触发opt=3设备卡片高亮失败: {hl_e}", exc_info=True
                    )
                self._submit_slow_job("opt3_slow", message, client_id, msg.topic)
            elif self.subscribe_topic_config:
                match_result, matched_pairs = self.message_matcher.match_message(
                    message, self.subscribe_topic_config
                )
                if match_result:
                    for matched_pair in matched_pairs:
                        self.notification_manager.show_notification(
                            message, msg.topic, matched_pair
                        )

            if opt == 8:
                self._submit_slow_job("opt8_edgesync", message, client_id, msg.topic)
            elif opt == 9 and oper == 'addDevAuto':
                self._submit_slow_job("opt9_add_dev_auto", message, client_id, msg.topic)
        except json.JSONDecodeError as e:
            global_logger.error(f"解析MQTT消息失败: {e}, 客户端ID: {client_id}")
        except Exception as e:
            global_logger.error(f"处理接收到的消息失败: {e}, 客户端ID: {client_id}")
    
    

    
    def _handle_opt8_edgesync_slow(self, message, client_id):
        opt8_edgesync_dev_keys = self.edge_sync_handler.handle_edge_sync_files(
            message, client_id
        )
        if not opt8_edgesync_dev_keys:
            return
        try:
            response = self.response_handler._build_opt8_edgesync_ack(
                message, opt8_edgesync_dev_keys
            )
            if response and self.client:
                response_json = dumps(response, ensure_ascii=False)
                publish_topic = self.config.get(
                    'topic', f'test/{self.client._client_id.lower()}'
                )
                result = self._publish_response_dict(response, publish_topic)
                if result.rc == 0:
                    from .mqtt_message_handler import global_tab_logs_manager
                    tab_title_to_use = self.tab_title if self.tab_title else client_id
                    global_tab_logs_manager.add_log(
                        tab_title=tab_title_to_use,
                        log_type='publish',
                        log_message=response_json,
                    )
                else:
                    global_logger.error(
                        f"opt=8 EdgeSync 应答发送失败，错误代码: {result.rc}"
                    )
            elif not self.client:
                global_logger.error(
                    f"MQTT客户端未初始化，无法发送 opt=8 EdgeSync 应答，客户端ID: {client_id}"
                )
        except Exception as opt8_ack_e:
            global_logger.error(
                f"发送 opt=8 EdgeSync 应答失败: {opt8_ack_e}", exc_info=True
            )

    def _handle_opt9_add_dev_auto_slow(self, message, client_id):
        tab_key = self.tab_title if self.tab_title else client_id
        device_info_list = self.response_handler._get_device_info_from_files(tab_key)
        response = self.response_handler._build_add_dev_auto_response(
            message, device_info_list
        )
        if not response or not self.client:
            if not self.client:
                global_logger.error(
                    f"MQTT客户端未初始化，无法发送addDevAuto响应，客户端ID: {client_id}"
                )
            return
        response_json = dumps(response)
        publish_topic = self.config.get(
            'topic', f'test/{self.client._client_id.lower()}'
        )
        result = self._publish_response_dict(response, publish_topic)
        if result.rc == 0:
            from .mqtt_message_handler import global_tab_logs_manager
            tab_title_to_use = self.tab_title if self.tab_title else client_id
            global_tab_logs_manager.add_log(
                tab_title=tab_title_to_use,
                log_type='publish',
                log_message=response_json,
            )
        else:
            global_logger.error(f"addDevAuto响应发送失败，错误代码: {result.rc}")

    def _publish_response_dict(self, response, publish_topic):
        if not self.client or not publish_topic:
            return SimpleNamespace(rc=1)
        qos = resolve_publish_qos(response, publish_topic, config=self.config)
        payload = dumps(response, ensure_ascii=False)
        return mqtt_client_publish(self.client, publish_topic, payload, qos=qos)

    def _add_subscribe_log(self, message_content, message, topic, client_id):
        """入站日志写入（Worker 线程内同步；TabLogsManager 线程安全）。"""
        try:
            from .mqtt_message_handler import global_tab_logs_manager
            tab_title_to_use = self.tab_title if self.tab_title else client_id
            if not global_tab_logs_manager.is_logging_enabled(tab_title_to_use):
                return
            if len(message_content) > 5000:
                log_message = (
                    f"主题: {topic}, 消息类型: {message.get('opt', '未知')}, "
                    f"大小: {len(message_content)} bytes"
                )
            else:
                from utils.log.log_message_format import format_log_message_body
                log_message = format_log_message_body(message)
            global_tab_logs_manager.add_log(
                tab_title=tab_title_to_use,
                log_type='subscribe',
                log_message=log_message,
            )
        except Exception as log_e:
            global_logger.error(
                f"添加日志失败: {log_e}, 页签: {self.tab_title}, 客户端ID: {client_id}"
            )

    def _emit_opt3_device_card_highlights(self, message, client_id):
        """从 opt=3 的 data.devs / data.gateway 提取 devKey，发出左栏卡片高亮信号（每 devKey 一次）。"""
        data = message.get('data') or {}
        if not isinstance(data, dict):
            return
        devs = data.get('devs')
        if devs is None:
            devs = []
        if not isinstance(devs, list):
            devs = []
        gateway = data.get('gateway')
        if gateway is not None and not isinstance(gateway, dict):
            gateway = None

        tab_title = self.tab_title if self.tab_title else client_id
        seen = set()
        for dev in devs:
            if not isinstance(dev, dict):
                continue
            dk = dev.get('devKey')
            if dk is None or dk == '':
                continue
            dk = str(dk).strip()
            if not dk or dk in seen:
                continue
            seen.add(dk)
            self.opt3_device_card_highlight.emit(tab_title, dk)

        if gateway:
            dk = gateway.get('devKey')
            if dk is not None and dk != '':
                dk = str(dk).strip()
                if dk and dk not in seen:
                    seen.add(dk)
                    self.opt3_device_card_highlight.emit(tab_title, dk)

    def update_subscribe_config(self, new_config):
        """
        更新订阅相关配置（透传给通知管理器）

        Args:
            new_config: 新的配置字典
        """
        try:
            if self.notification_manager:
                self.notification_manager.update_config(new_config)

            # 更新本地配置引用
            if new_config:
                self.subscribe_topic_config = new_config.get('subscribe_topic_config', [])
                if 'subscribe_write_map_rows' in new_config:
                    if not isinstance(self.config, dict):
                        self.config = {}
                    self.config['subscribe_write_map_rows'] = new_config.get(
                        'subscribe_write_map_rows', []
                    )

            global_logger.info("接收处理器订阅配置已更新")
        except Exception as e:
            global_logger.error(f"更新接收处理器配置失败: {e}", exc_info=True)

    def _handle_opt3_service_query(self, message, client_id, mqtt_topic=None):
        """
        处理opt=3服务查询请求

        Args:
            message: 接收到的MQTT消息字典
            client_id: 客户端ID
            mqtt_topic: 订阅主题，用于悬浮提示节流键（与「服务通知」提示区分开）
        """
        try:
            # 1. 提取关键字段：与云端一致，service 可在 data 根上，也可仅在 gateway / 各 dev 上
            data = message.get('data', {})
            if not isinstance(data, dict):
                data = {}

            gateway = data.get('gateway')
            if gateway is not None and not isinstance(gateway, dict):
                gateway = None

            base_service = str(data.get('service', '') or '').strip()
            if not base_service and gateway:
                base_service = str(gateway.get('service', '') or '').strip()

            devs = data.get('devs')
            if devs is None:
                devs = []
            if not isinstance(devs, list):
                devs = []

            targets = []
            seen_keys = set()
            for dev in devs:
                if not isinstance(dev, dict):
                    continue
                dev_key = str(dev.get('devKey', '') or '').strip()
                if not dev_key or dev_key in seen_keys:
                    continue
                svc = str(dev.get('service', '') or '').strip() or base_service
                if not svc:
                    continue
                seen_keys.add(dev_key)
                targets.append((dev_key, svc))

            if gateway:
                gk = str(gateway.get('devKey', '') or '').strip()
                if gk and gk not in seen_keys:
                    svc = str(gateway.get('service', '') or '').strip() or base_service
                    if svc:
                        seen_keys.add(gk)
                        targets.append((gk, svc))

            if not targets:
                global_logger.warning(
                    f"opt=3消息缺少可处理目标: base_service={base_service!r}, "
                    f"devs_len={len(devs)}, gateway_present={bool(gateway)}"
                )
                return

            # 2. 遍历 (devKey, service)（含网关，与 devs 条目逻辑一致）
            response_devs = []
            for dev_key, service in targets:

                # 3. 根据devKey定位设备文件
                device_file_path = self._find_device_file_by_devkey(dev_key, client_id)
                if not device_file_path:
                    global_logger.warning(f"未找到devKey对应的设备文件: {dev_key}")
                    continue

                # 4. 读取services sheet数据
                services_data = self._read_services_data(device_file_path)

                # 5. 查找匹配identifier的服务记录
                matching_service = None
                for svc in services_data:
                    if svc.get('identifier') == service:
                        matching_service = svc
                        break

                if not matching_service:
                    global_logger.warning(f"未找到service={service}的服务定义")
                    continue

                # 6. 提取outputParams.pointKey（支持多个）
                output_params_str = matching_service.get('val', '')  # val字段存储outputParams.pointKey
                point_keys = [pk.strip() for pk in output_params_str.split('\n') if pk.strip()]

                if not point_keys:
                    tip_text = f"服务{service}没有配置outputParams"
                    global_logger.warning(tip_text)
                    if self.notification_manager:
                        throttle_key = (
                            f"{mqtt_topic}\x1eopt3-no-outputparams\x1e{service}"
                            if mqtt_topic
                            else f"opt3-no-outputparams\x1e{service}"
                        )
                        self.notification_manager.show_plain_tooltip(
                            tip_text, throttle_key=throttle_key, status="warning"
                        )
                    response_devs.append({
                        'devKey': dev_key,
                        'resultCode': 0,
                        'inParams': []
                    })
                    continue

                # 7. 批量获取pointKey对应的最新测点值
                latest_values = self._batch_get_point_values(device_file_path, point_keys, client_id)

                # 8. 构建outParams数组
                out_params = []
                for pk in point_keys:
                    val_data = latest_values.get(pk, {'val': '', 'ts': 0})
                    out_params.append({
                        'key': pk,
                        'val': val_data['val'],
                        'ts': val_data['ts']
                    })

                # 9. 添加到响应设备列表
                response_devs.append({
                    'devKey': dev_key,
                    'resultCode': 0,
                    'outParams': out_params
                })

            # 10. 构建完整响应报文（data.service 优先；否则 base_service / 首个目标上的 service）
            if response_devs:
                response_service = str(data.get('service', '') or '').strip() or base_service
                if not response_service and targets:
                    response_service = targets[0][1]
                response = self._build_opt3_response(message, response_service, response_devs)

                # 11. 本机应答中的 outParams 写入 service 分区（入站报文通常无 outParams）
                try:
                    self._store_opt3_service_outparams(response, client_id)
                except Exception as out_store_e:
                    global_logger.error(
                        f"存储opt=3应答出参失败: {out_store_e}", exc_info=True
                    )

                # 12. 发布响应
                if self.client and response:
                    self._publish_opt3_response(response)

        except Exception as e:
            global_logger.error(f"处理opt=3服务查询失败: {e}", exc_info=True)

    def _find_device_file_by_devkey(self, dev_key, client_id):
        """
        根据devKey查找设备文件路径（Tab 级 LRU 索引）。
        """
        try:
            tab_key = self.tab_title if self.tab_title else client_id
            return DeviceFileIndex.for_tab(tab_key).find(dev_key)
        except Exception as e:
            global_logger.error(f"查找设备文件失败: {dev_key}, 错误: {e}")
            return None

    def _read_services_data(self, device_file_path):
        """
        从设备文件中读取services sheet数据

        Args:
            device_file_path: 设备文件路径

        Returns:
            list: services数据列表
        """
        try:
            from utils.file_handler import global_file_handler
            file_data = global_file_handler.read_file(device_file_path)  # 使用统一方法
            return file_data.get('services', []) if file_data else []
        except Exception as e:
            global_logger.error(f"读取services数据失败: {device_file_path}, 错误: {e}")
            return []

    def _batch_get_point_values(self, device_file_path, point_keys, client_id):
        """
        批量获取pointKey对应的最新测点值

        Args:
            device_file_path: 设备文件路径
            point_keys: pointKey列表
            client_id: 客户端ID

        Returns:
            dict: {point_key: {val, ts}}
        """
        result = {}

        try:
            points_data = self._read_points_data(device_file_path)

            for point in points_data:
                key = point.get('key', '')
                if key in point_keys:
                    val = point.get('val', '')
                    # 移除 ${fixed}: 前缀
                    if val.startswith('${fixed}:'):
                        val = val[len('${fixed}:'):]
                    result[key] = {
                        'val': val,
                        'ts': point.get('ts', 0)
                    }

            for key in point_keys:
                if key not in result:
                    result[key] = {'val': '', 'ts': 0}

        except Exception as e:
            global_logger.error(f"批量获取测点值失败: {e}")
            for key in point_keys:
                if key not in result:
                    result[key] = {'val': '', 'ts': 0}

        return result

    def _build_opt3_response(self, original_message, service, response_devs):
        """
        构建opt=3响应报文

        Args:
            original_message: 原始接收消息
            service: 服务名称
            response_devs: 响应设备列表

        Returns:
            dict: 响应报文字典
        """
        return {
            'msgId': original_message.get('msgId', str(uuid.uuid4())),
            'ts': int(time.time() * 1000),
            'opt': 3,
            'ver': original_message.get('ver', 'V1.0'),
            'data': {
                'devs': response_devs,
                'service': service
            }
        }

    def _publish_opt3_response(self, response):
        """
        发布opt=3响应报文

        Args:
            response: 响应报文字典
        """
        try:
            response_json = dumps(response, ensure_ascii=False)
            publish_topic = self.config.get('topic', '')

            if not publish_topic:
                global_logger.error("未配置发布主题，无法发送opt=3响应")
                return

            result = self._publish_response_dict(response, publish_topic)

            if result.rc == 0:
                global_logger.info(f"opt=3响应发送成功")

                # 记录到日志系统
                try:
                    from .mqtt_message_handler import global_tab_logs_manager
                    tab_title_to_use = self.tab_title if self.tab_title else 'default'
                    global_tab_logs_manager.add_log(
                        tab_title=tab_title_to_use,
                        log_type='publish',
                        log_message=response_json
                    )
                except Exception as log_e:
                    global_logger.error(f"记录opt=3响应日志失败: {log_e}")
            else:
                global_logger.error(f"opt=3响应发送失败，错误代码: {result.rc}")

        except Exception as e:
            global_logger.error(f"发布opt=3响应失败: {e}")

    def _apply_opt3_inparams_single_device(
        self,
        dev_key,
        in_params,
        client_id,
        use_write_map,
        valid_rows,
        log_prefix='[opt=3-inParams]',
    ):
        """
        将 opt=3 的 inParams 写入指定 devKey 对应设备文件的测点（与 devs 条目逻辑一致）。
        """
        if not dev_key or not in_params:
            return

        device_file_path = self._find_device_file_by_devkey(dev_key, client_id)
        if not device_file_path:
            global_logger.warning(f"{log_prefix} 未找到设备文件: {dev_key}")
            return

        current_points = self._read_points_data(device_file_path)
        if not current_points:
            global_logger.warning(f"{log_prefix} 设备文件无points数据: {device_file_path}")
            return

        modified_count = 0

        if use_write_map:
            dst_keys_written = set()

            def _inparams_has_pair(src_tag, src_val):
                for param in in_params:
                    if not isinstance(param, dict):
                        continue
                    pk = str(param.get('key', '')).strip()
                    pv = str(param.get('val', '')).strip()
                    if pk == src_tag and pv == src_val:
                        return True
                return False

            for row in valid_rows:
                if not _inparams_has_pair(row['src_tag'], row['src_val']):
                    continue
                dst_tag = row['dst_tag']
                dst_val = row['dst_val']
                new_val_str = '${fixed}:' + str(dst_val)
                matched_point = False
                for point in current_points:
                    if point.get('key', '') != dst_tag:
                        continue
                    old_val = point.get('val', '')
                    point['val'] = new_val_str
                    modified_count += 1
                    matched_point = True
                    dst_keys_written.add(dst_tag)
                    global_logger.debug(
                        f"{log_prefix}[write-map] device={dev_key}, "
                        f"dst={dst_tag}, val: {old_val} -> {new_val_str} "
                        f"(src={row['src_tag']}/{row['src_val']})"
                    )
                    break
                if not matched_point:
                    global_logger.warning(
                        f"{log_prefix}[write-map] 未找到测点 key={dst_tag}, device={dev_key}"
                    )

            # 映射未覆盖的 inParams：仍按测点 key 同名写回（避免仅配置部分映射时其余 key 丢失）
            for param in in_params:
                if not isinstance(param, dict) or 'key' not in param or 'val' not in param:
                    continue
                pk = str(param.get('key', '')).strip()
                if not pk or pk in dst_keys_written:
                    continue
                new_val_str = '${fixed}:' + str(param['val'])
                for point in current_points:
                    if str(point.get('key', '')).strip() != pk:
                        continue
                    old_val = point.get('val', '')
                    if old_val == new_val_str:
                        break
                    point['val'] = new_val_str
                    modified_count += 1
                    global_logger.debug(
                        f"{log_prefix}[write-map+direct] device={dev_key}, "
                        f"key={pk}, val: {old_val} -> {new_val_str}"
                    )
                    break
        else:
            in_params_map = {}
            for param in in_params:
                if isinstance(param, dict) and 'key' in param and 'val' in param:
                    in_params_map[param['key']] = param['val']

            for point in current_points:
                point_key = point.get('key', '')
                if point_key in in_params_map:
                    new_val = in_params_map[point_key]
                    old_val = point.get('val', '')

                    point['val'] = '${fixed}:' + str(new_val)
                    modified_count += 1

                    global_logger.debug(
                        f"{log_prefix} 修改测点: device={dev_key}, "
                        f"key={point_key}, val: {old_val} -> ${{fixed}}:{new_val}"
                    )

        if modified_count > 0:
            success = self._save_points_data(device_file_path, current_points, client_id)
            if success:
                self._opt3_file_log.log_if_allowed(
                    f"opt3-save:{dev_key}",
                    lambda: global_logger.info(
                        f"{log_prefix} 成功保存修改: device={dev_key}, "
                        f"修改了 {modified_count} 个测点"
                    ),
                )
            else:
                global_logger.error(f"{log_prefix} 保存失败: {device_file_path}")

    def _handle_opt3_inparams(self, message, client_id):
        """
        处理opt=3消息中的inParams，修改设备文件中的points数据

        支持 data.devs[] 与 data.gateway（devKey + inParams），逻辑一致。

        若订阅配置中存在有效「写入映射」行（src_tag、src_val、dst_tag 均非空），则：
        对 inParams 匹配 (key, val) 与映射行一致时，将 dst_val 写入 key 为 dst_tag 的测点 val；
        随后对 inParams 中 key 未被本次映射写入的测点，仍按「同名 key」写入对应 val（与无映射时一致）。
        若无有效映射行，则仅沿用旧逻辑：inParams 的 key 与测点 key 同名则写入对应 val。

        Args:
            message: 接收到的MQTT消息字典
            client_id: 客户端ID
        """
        try:
            data = message.get('data', {})
            devs = data.get('devs')
            if devs is None:
                devs = []
            if not isinstance(devs, list):
                devs = []

            gateway = data.get('gateway')
            if gateway is not None and not isinstance(gateway, dict):
                gateway = None

            def _has_opt3_inparam_targets():
                for dev in devs:
                    if not isinstance(dev, dict):
                        continue
                    if dev.get('devKey') and dev.get('inParams'):
                        return True
                if gateway and gateway.get('devKey') and gateway.get('inParams'):
                    return True
                return False

            if not _has_opt3_inparam_targets():
                return

            cfg = self.config if isinstance(self.config, dict) else {}
            all_rows = normalize_subscribe_write_map_rows(cfg)
            valid_rows = [
                r for r in all_rows
                if r.get('src_tag') and r.get('src_val') and r.get('dst_tag')
            ]
            use_write_map = bool(valid_rows)

            for dev in devs:
                if not isinstance(dev, dict):
                    continue
                self._apply_opt3_inparams_single_device(
                    dev.get('devKey', ''),
                    dev.get('inParams', []),
                    client_id,
                    use_write_map,
                    valid_rows,
                    log_prefix='[opt=3-inParams]',
                )

            if gateway:
                self._apply_opt3_inparams_single_device(
                    gateway.get('devKey', ''),
                    gateway.get('inParams', []),
                    client_id,
                    use_write_map,
                    valid_rows,
                    log_prefix='[opt=3-inParams][gateway]',
                )

        except Exception as e:
            global_logger.error(f"处理opt=3 inParams失败: {e}", exc_info=True)

    def _resolve_opt3_service_id(self, message, target_obj=None) -> str:
        """解析 opt=3 服务 identifier：data.service 优先，其次目标上的 service。"""
        data = message.get("data", {}) if isinstance(message, dict) else {}
        if not isinstance(data, dict):
            return ""
        base = str(data.get("service", "") or "").strip()
        if base:
            return base
        if isinstance(target_obj, dict):
            return str(target_obj.get("service", "") or "").strip()
        return ""

    def _device_has_service(self, device_file_path, service_id: str) -> bool:
        sid = str(service_id or "").strip()
        if not sid or not device_file_path:
            return False
        for svc in self._read_services_data(device_file_path) or []:
            if not isinstance(svc, dict):
                continue
            if str(svc.get("identifier", "") or "").strip() == sid:
                return True
        return False

    def _store_opt3_service_inparams_for_target(
        self, message, client_id, dev_key, in_params, service_id, *, is_gateway=False
    ):
        """将单个设备的 inParams 写入 publish.db（data_type=service）。"""
        dk = str(dev_key or "").strip()
        sid = str(service_id or "").strip()
        if not dk or not sid or not isinstance(in_params, list) or not in_params:
            return

        device_file_path = self._find_device_file_by_devkey(dk, client_id)
        if not device_file_path:
            global_logger.debug(
                f"[opt=3-service-store] 未找到设备文件: {dk}"
            )
            return

        if not self._device_has_service(device_file_path, sid):
            global_logger.debug(
                f"[opt=3-service-store] 设备无服务 identifier={sid}: {dk}"
            )
            return

        tab_title = str(self.tab_title or "").strip()
        if not tab_title:
            tab_title = os.path.basename(os.path.dirname(device_file_path))
        file_name = os.path.basename(device_file_path)
        if not tab_title or not file_name:
            return

        filtered = {
            "msgId": message.get("msgId") if isinstance(message, dict) else None,
            "ts": message.get("ts") if isinstance(message, dict) else None,
            "opt": 3,
            "ver": message.get("ver") if isinstance(message, dict) else None,
            "data": {
                "service": sid,
                "devs": None,
                "gateway": None,
            },
        }
        target = {"devKey": dk, "inParams": in_params}
        if is_gateway:
            filtered["data"]["gateway"] = target
        else:
            filtered["data"]["devs"] = [target]

        try:
            from utils.db_manager import global_db_manager

            global_db_manager.store_mqtt_message(tab_title, file_name, filtered)
            global_logger.debug(
                f"[opt=3-service-store] 已写入 service={sid} device={dk} "
                f"inParams={len(in_params)} -> {tab_title}/{file_name}"
            )
        except Exception as e:
            global_logger.error(
                f"[opt=3-service-store] 写入失败 device={dk}: {e}",
                exc_info=True,
            )

    def _store_opt3_service_inparams(self, message, client_id):
        """订阅 opt=3：按设备匹配服务后，将 inParams 写入 data_type=service 分区。"""
        try:
            data = message.get("data", {}) if isinstance(message, dict) else {}
            if not isinstance(data, dict):
                return

            base_service = self._resolve_opt3_service_id(message)
            devs = data.get("devs")
            if devs is None:
                devs = []
            if not isinstance(devs, list):
                devs = []

            gateway = data.get("gateway")
            if gateway is not None and not isinstance(gateway, dict):
                gateway = None

            for dev in devs:
                if not isinstance(dev, dict):
                    continue
                in_params = dev.get("inParams")
                if not isinstance(in_params, list) or not in_params:
                    continue
                sid = self._resolve_opt3_service_id(message, dev) or base_service
                self._store_opt3_service_inparams_for_target(
                    message,
                    client_id,
                    dev.get("devKey", ""),
                    in_params,
                    sid,
                    is_gateway=False,
                )

            if gateway:
                in_params = gateway.get("inParams")
                if isinstance(in_params, list) and in_params:
                    sid = self._resolve_opt3_service_id(message, gateway) or base_service
                    self._store_opt3_service_inparams_for_target(
                        message,
                        client_id,
                        gateway.get("devKey", ""),
                        in_params,
                        sid,
                        is_gateway=True,
                    )
        except Exception as e:
            global_logger.error(f"存储opt=3服务入参失败: {e}", exc_info=True)

    @staticmethod
    def _opt3_result_code_ok(target_obj) -> bool:
        """resultCode 缺失视为成功；存在且非 0 则失败。"""
        if not isinstance(target_obj, dict):
            return False
        if "resultCode" not in target_obj:
            return True
        try:
            return int(target_obj.get("resultCode")) == 0
        except (TypeError, ValueError):
            return False

    def _store_opt3_service_outparams_for_target(
        self, message, client_id, dev_key, out_params, service_id, *, is_gateway=False
    ):
        """将单个设备的 outParams 写入 publish.db（data_type=service）。"""
        dk = str(dev_key or "").strip()
        sid = str(service_id or "").strip()
        if not dk or not sid or not isinstance(out_params, list) or not out_params:
            return

        device_file_path = self._find_device_file_by_devkey(dk, client_id)
        if not device_file_path:
            global_logger.debug(
                f"[opt=3-service-out-store] 未找到设备文件: {dk}"
            )
            return

        if not self._device_has_service(device_file_path, sid):
            global_logger.debug(
                f"[opt=3-service-out-store] 设备无服务 identifier={sid}: {dk}"
            )
            return

        tab_title = str(self.tab_title or "").strip()
        if not tab_title:
            tab_title = os.path.basename(os.path.dirname(device_file_path))
        file_name = os.path.basename(device_file_path)
        if not tab_title or not file_name:
            return

        filtered = {
            "msgId": message.get("msgId") if isinstance(message, dict) else None,
            "ts": message.get("ts") if isinstance(message, dict) else None,
            "opt": 3,
            "ver": message.get("ver") if isinstance(message, dict) else None,
            "data": {
                "service": sid,
                "devs": None,
                "gateway": None,
            },
        }
        target = {"devKey": dk, "outParams": out_params, "resultCode": 0}
        if is_gateway:
            filtered["data"]["gateway"] = target
        else:
            filtered["data"]["devs"] = [target]

        try:
            from utils.db_manager import global_db_manager

            global_db_manager.store_mqtt_message(tab_title, file_name, filtered)
            global_logger.debug(
                f"[opt=3-service-out-store] 已写入 service={sid} device={dk} "
                f"outParams={len(out_params)} -> {tab_title}/{file_name}"
            )
        except Exception as e:
            global_logger.error(
                f"[opt=3-service-out-store] 写入失败 device={dk}: {e}",
                exc_info=True,
            )

    def _store_opt3_service_outparams(self, message, client_id):
        """订阅 opt=3：按设备匹配服务后，将 outParams 写入 data_type=service 分区。"""
        try:
            data = message.get("data", {}) if isinstance(message, dict) else {}
            if not isinstance(data, dict):
                return

            base_service = self._resolve_opt3_service_id(message)
            devs = data.get("devs")
            if devs is None:
                devs = []
            if not isinstance(devs, list):
                devs = []

            gateway = data.get("gateway")
            if gateway is not None and not isinstance(gateway, dict):
                gateway = None

            for dev in devs:
                if not isinstance(dev, dict):
                    continue
                if not self._opt3_result_code_ok(dev):
                    continue
                out_params = dev.get("outParams")
                if not isinstance(out_params, list) or not out_params:
                    continue
                sid = self._resolve_opt3_service_id(message, dev) or base_service
                self._store_opt3_service_outparams_for_target(
                    message,
                    client_id,
                    dev.get("devKey", ""),
                    out_params,
                    sid,
                    is_gateway=False,
                )

            if gateway:
                if not self._opt3_result_code_ok(gateway):
                    return
                out_params = gateway.get("outParams")
                if isinstance(out_params, list) and out_params:
                    sid = self._resolve_opt3_service_id(message, gateway) or base_service
                    self._store_opt3_service_outparams_for_target(
                        message,
                        client_id,
                        gateway.get("devKey", ""),
                        out_params,
                        sid,
                        is_gateway=True,
                    )
        except Exception as e:
            global_logger.error(f"存储opt=3服务出参失败: {e}", exc_info=True)

    def _read_points_data(self, device_file_path):
        """
        从设备文件中读取points sheet数据

        Args:
            device_file_path: 设备文件路径

        Returns:
            list: points数据列表，每个元素为字典
        """
        try:
            from utils.file_handler import global_file_handler
            file_data = global_file_handler.read_file(device_file_path)  # 使用统一方法
            return file_data.get('points', []) if file_data else []
        except Exception as e:
            global_logger.error(f"读取points数据失败: {device_file_path}, 错误: {e}")
            return []

    def _save_points_data(self, device_file_path, points_data, client_id):
        """
        将修改后的points数据保存到设备文件

        Args:
            device_file_path: 设备文件路径
            points_data: 修改后的points数据列表
            client_id: 客户端ID（用于日志）

        Returns:
            bool: 是否保存成功
        """
        try:
            from utils.file_handler import global_file_handler

            success = global_file_handler.update_points_data(device_file_path, points_data)

            if success:
                global_logger.info(f"成功更新points数据: {os.path.basename(device_file_path)}")

            return success
        except Exception as e:
            global_logger.error(f"保存points数据失败: {device_file_path}, 错误: {e}")
            return False

    def cleanup(self):
        """
        清理所有资源
        """
        try:
            global_logger.debug("开始清理接收处理器资源")

            if self.notification_manager:
                try:
                    self.notification_manager.cleanup()
                except Exception as notify_e:
                    global_logger.error(f"清理通知管理器资源失败: {notify_e}")
                finally:
                    self.notification_manager = None

            try:
                self.file_list_updated.disconnect()
            except TypeError:
                pass
            
            # 清理其他引用
            self.client = None
            self.config = None
            self.subscribe_topic_config = None
            self.message_matcher = None
            
            global_logger.debug("接收处理器资源清理完成")
        except Exception as e:
            global_logger.error(f"清理接收处理器资源失败: {e}")