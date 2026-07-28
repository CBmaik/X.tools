from PyQt6.QtCore import pyqtSignal, QCoreApplication, QThread, Qt
from .mqtt_enums import MqttConnectionStatus
from .mqtt_publish_manager import MqttPublishManager
from .mqtt_subscription_manager import MqttSubscriptionManager
from .mqtt_message_handler import MqttMessageHandler
from .mqtt_connection_manager import MqttConnectionManager
from .mqtt_heartbeat_manager import MqttHeartbeatManager
from .mqtt_core_abstract import MqttCoreAbstract
from .change_sync_detector import ChangeSyncDetector
from utils.mqtt_engine.inbound_pipeline import MqttInboundPipeline
from utils.mqtt_engine.event_bridge import MqttEventBridge
from utils.mqtt_engine.performance_config import inbound_max_queue

# 使用全局日志管理器
from utils.logger import global_logger as logger

class MqttClient(MqttCoreAbstract):
    """
    单个MQTT客户端实例，用于管理一个页签的MQTT连接
    - 作为主协调器，整合各个模块的功能
    - 提供统一的API接口
    - 管理模块间的协作
    """
    opt3_device_card_highlight = pyqtSignal(str, str)  # tab_title, dev_key

    # Edge 同步等在 ThreadPoolExecutor 线程中调用 notify；经此信号排队到 GUI 线程再动 QTimer
    _device_source_notify_requested = pyqtSignal(object, bool)
    
    def __init__(self, client_id, config, tab_title, tooltip=None):
        super().__init__(client_id, config, tab_title)
        self.tooltip = tooltip
        
        # 初始化连接管理器
        self.connection_manager = MqttConnectionManager(client_id, config, parent=self)
        # 连接状态变化信号
        self.connection_manager.status_changed.connect(self.status_changed)
        # 连接成功信号
        self.connection_manager.connected.connect(self._on_connected)
        self.connection_manager.broker_disconnect_requested.connect(
            self._on_broker_disconnect,
            Qt.ConnectionType.QueuedConnection,
        )
        
        # 初始化发布管理器
        self.publish_manager = MqttPublishManager(client_id, tab_title)
        # 连接发布配置变化信号
        self.publish_manager.publish_config_changed.connect(self._on_publish_config_changed)
        self._device_source_notify_requested.connect(
            self._apply_device_source_changed_on_main_thread,
            Qt.ConnectionType.QueuedConnection,
        )
        
        # 初始化订阅管理器
        self.subscription_manager = MqttSubscriptionManager(client_id, config)
        
        # 初始化消息处理器，传递tooltip实例和tab_title
        self.message_handler = MqttMessageHandler(config, tooltip, True, tab_title)
        
        # 连接文件列表更新信号
        self.message_handler.receive_handler.file_list_updated.connect(self.file_list_updated)
        self.message_handler.receive_handler.devices_created.connect(self.devices_created)
        self.message_handler.receive_handler.opt3_device_card_highlight.connect(
            self.opt3_device_card_highlight
        )
        
        # 初始化心跳管理器
        self.heartbeat_manager = MqttHeartbeatManager(client_id, tab_title)
        
        # 初始化变位同步检测器
        self.change_sync_detector = ChangeSyncDetector()
        # 从配置中获取发布主题
        publish_topic = config.get('topic', f'test/{client_id.lower()}') if config else f'test/{client_id.lower()}'
        self.change_sync_detector.set_mqtt_client(self, client_id, publish_topic)

        # 初始化事件报文上报管理器：使用全局单例，按 tab_title 解析对应 mqtt_client，
        # 从而支持多页签多设备（db_store_mixin 与本处共用同一缓存）。
        from .event_report_manager import global_event_report_manager
        self.event_report_manager = global_event_report_manager
        self.event_report_manager.set_mqtt_client(self, client_id, publish_topic)
        
        # 连接数据变更通知信号到变位检测器
        try:
            from utils.data_change_notifier import global_data_change_notifier
            global_data_change_notifier.data_changed.connect(
                self.change_sync_detector.on_value_changed
            )
            logger.debug(f"变位同步检测器已连接到数据变更通知: client_id={client_id}")
        except Exception as e:
            logger.warning(f"连接变位同步检测器失败: {e}")
        
        # 跟踪所有创建的定时器，避免句柄泄漏
        self.pending_timers = []

        # Phase 2：入站 Pipeline（Paho 线程 → 全局 Worker 池 → 同步路由）
        self.event_bridge = MqttEventBridge(tab_title, parent=self)
        self.inbound_pipeline = MqttInboundPipeline(
            client_id,
            self._process_inbound_message,
            max_queue=inbound_max_queue(),
        )

    def _publish_mgr(self):
        """返回仍有效的发布管理器；cleanup 后属性存在但值为 None。"""
        return getattr(self, "publish_manager", None)

    def _counter_tab_key(self) -> str:
        return getattr(self, "tab_title", None) or getattr(self, "client_id", None) or ""
    
    def connect(self):
        """
        尝试连接MQTT服务器
        """
        self.connection_manager.set_message_callback(self._on_message)
        self.connection_manager.connect()
    
    def disconnect(self):
        """
        断开MQTT连接
        """
        # 停止发布
        self.stop_publishing()
        
        # 停止心跳
        self.heartbeat_manager.stop_heartbeat()
        
        # 取消所有订阅
        self.subscription_manager.unsubscribe_topics()
        
        # 清理变位同步检测器
        if self.change_sync_detector:
            try:
                self.change_sync_detector.cleanup()
            except Exception as e:
                logger.warning(f"清理变位同步检测器失败: {e}")

        # 事件报文上报管理器为全局单例，多页签共享缓存；
        # 此处仅解除本页签的回退绑定，不清空全局缓存（避免误清其他页签）。
        if getattr(self, "event_report_manager", None) is not None:
            try:
                self.event_report_manager.set_mqtt_client(None, None, None)
            except Exception:
                pass
        
        # 调用连接管理器的disconnect方法
        self.connection_manager.disconnect()
    
    @property
    def status(self):
        """
        获取当前连接状态
        """
        return self.connection_manager.get_status()
    
    def is_connected(self):
        """
        检查客户端是否已连接
        
        Returns:
            bool: 是否已连接
        """
        try:
            from .mqtt_enums import MqttConnectionStatus
            return self.connection_manager.get_status() == MqttConnectionStatus.CONNECTED
        except Exception as e:
            logger.error(f"检查连接状态失败: {e}")
            return False
    
    def _on_connected(self, client_id):
        """
        处理连接成功后的初始化工作
        """
        try:
            logger.info(f"MQTT客户端连接成功: {client_id}")
            
            # 获取客户端实例
            client = self.connection_manager.get_client()
            if not client:
                logger.error(f"连接成功但获取客户端实例失败: {client_id}")
                return
            
            # 设置消息回调（连接池模式下由 SharedMqttSession 统一路由）
            if not getattr(client, "_x_pool_session", None):
                client.on_message = self._on_message
            
            # 设置发布管理器的客户端和配置
            if self._publish_mgr():
                self._publish_mgr().set_client(client)
                self._publish_mgr().set_config(self.config)
            publish_queue = getattr(self.connection_manager, "publish_queue", None)
            if publish_queue and client:
                try:
                    publish_queue.set_client(client)
                except Exception as e:
                    logger.warning(
                        f"连接成功后恢复 publish 队列绑定失败: {e}，"
                        f"客户端ID: {client_id}"
                    )
            
            # 延迟初始化：连接成功后稍等片刻再进行订阅和发布，避免连接不稳定导致的断开
            def deferred_initialization():
                try:
                    # 连接状态守卫
                    if not self.is_connected():
                        logger.debug(f"延迟初始化跳过：客户端已断连，客户端ID: {client_id}")
                        return
                    
                    # 设置订阅管理器的客户端和配置
                    self.subscription_manager.set_client(client)
                    self.subscription_manager.set_config(self.config)
                    # 清空已订阅主题列表，确保重连后重新订阅
                    self.subscription_manager.subscribed_topics.clear()
                    # 订阅主题
                    try:
                        self.subscription_manager.subscribe_topics()
                    except Exception as e:
                        logger.error(f"订阅主题失败: {e}，客户端ID: {client_id}", exc_info=True)

                    # 设置消息处理器的客户端引用
                    self.message_handler.set_client(client)
                    
                    # 自动模式下，连接成功后自动开始发布
                    if self._publish_mgr():
                        # 从配置文件加载发布控制配置，获取最新的发布模式
                        from utils.config_manager import global_config_manager
                        full_config = global_config_manager.load_config(self.tab_title, {})
                        publish_control = full_config.get('publish_control', {})
                        
                        # 优先使用已同步到发布管理器的模式（UI 切换后可能尚未落盘到 YAML）
                        publish_mode = publish_control.get('publish_mode', '自动')
                        mgr_mode = getattr(self._publish_mgr(), 'publish_mode', None)
                        if mgr_mode in ('手动', '自动'):
                            publish_mode = mgr_mode
                        # 更新发布管理器的发布模式
                        self._publish_mgr().set_publish_mode(publish_mode)
                        
                        from PyQt6.QtCore import QTimer

                        def handle_publish_on_connect():
                            try:
                                mgr = self._publish_mgr()
                                if not mgr:
                                    return
                                if not self.is_connected():
                                    logger.debug(
                                        f"连接后发布处理跳过：客户端已断连，"
                                        f"客户端ID: {client_id}"
                                    )
                                    return
                                if mgr.is_publishing:
                                    if mgr.resume_after_reconnect():
                                        logger.info(
                                            f"连接成功，恢复发布，客户端ID: {client_id}"
                                        )
                                elif publish_mode == "自动":
                                    publish_interval = int(
                                        publish_control.get('interval', '60')
                                    ) * 1000
                                    on_minute = publish_control.get('whole_minute', True)
                                    self.start_publishing(
                                        publish_mode="自动",
                                        publish_interval=publish_interval,
                                        current_file=None,
                                        on_minute=on_minute,
                                        publish_config=publish_control,
                                    )
                                    logger.info(
                                        f"自动模式下连接成功，开始发布，"
                                        f"客户端ID: {client_id}"
                                    )
                            except Exception as e:
                                logger.error(
                                    f"连接后发布处理失败: {e}，客户端ID: {client_id}",
                                    exc_info=True,
                                )

                        # 连接稳定后再启动/恢复发布，避免 Broker 速率限制导致 rc=7
                        QTimer.singleShot(5000, handle_publish_on_connect)
                    
                    # 启动心跳
                    def start_heartbeat():
                        try:
                            # 设置心跳管理器的客户端和配置
                            self.heartbeat_manager.set_client(client)
                            self.heartbeat_manager.set_config(self.config)
                            # 启动心跳
                            self.heartbeat_manager.start_heartbeat()
                        except Exception as e:
                            logger.error(f"启动心跳失败: {e}，客户端ID: {client_id}", exc_info=True)
                    
                    start_heartbeat()
                    
                except Exception as e:
                    logger.error(f"MQTT客户端延迟初始化失败: {e}，客户端ID: {client_id}", exc_info=True)
            
            # 使用QTimer.singleShot延迟执行初始化，给连接一些稳定时间
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(200, deferred_initialization)
            
        except Exception as e:
            logger.error(f"MQTT客户端初始化失败: {e}，客户端ID: {client_id}", exc_info=True)

    def _on_broker_disconnect(self):
        """Broker 异常断线：取消在途发布任务，保持 is_publishing 以便重连后恢复。"""
        try:
            mgr = self._publish_mgr()
            if mgr and hasattr(mgr, "on_broker_disconnect"):
                mgr.on_broker_disconnect()
        except Exception as e:
            logger.error(
                f"处理 Broker 断线发布协作失败: {e}，客户端ID: {self.client_id}",
                exc_info=True,
            )
    
    def _process_inbound_message(self, msg):
        """Worker 池线程中同步处理单条入站消息。"""
        self.message_handler.receive_handler.process_message_sync(msg, self.client_id)

    def _on_message(self, client, _, msg):
        """
        MQTT消息接收回调（Paho 网络线程）；入队至 InboundPipeline，不经 GUI QTimer。
        """
        try:
            logger.debug(
                f"接收到MQTT消息，主题: {msg.topic}，大小: {len(msg.payload)} bytes，"
                f"客户端ID: {self.client_id}"
            )
            if self.inbound_pipeline.enqueue(msg):
                self.connection_manager.increment_received_count()
            else:
                logger.warning(
                    f"消息队列已满或已关闭，丢弃消息，主题: {msg.topic}，客户端ID: {self.client_id}"
                )
                self.event_bridge.notify_queue_overflow(msg.topic)
        except Exception as e:
            logger.error(f"入队 MQTT 消息失败: {e}，客户端ID: {self.client_id}", exc_info=True)
    
    def update_config(self, config, tooltip=None):
        """
        更新MQTT配置
        """
        try:
            # 保存旧配置，用于比较订阅相关配置是否变化
            old_config = self.config.copy()
            
            logger.info(f"更新MQTT客户端配置，客户端ID: {self.client_id}")
            
            # 更新配置
            self.config = config
            
            # 调用连接管理器的update_config方法
            try:
                self.connection_manager.update_config(config)
            except Exception as e:
                logger.error(f"更新连接管理器配置失败: {e}，客户端ID: {self.client_id}", exc_info=True)

            # 更新其他管理器的配置
            if self._publish_mgr():
                try:
                    self._publish_mgr().set_config(config)
                except Exception as e:
                    logger.error(f"更新发布管理器配置失败: {e}，客户端ID: {self.client_id}", exc_info=True)
            
            try:
                self.subscription_manager.set_config(config)
            except Exception as e:
                logger.error(f"更新订阅管理器配置失败: {e}，客户端ID: {self.client_id}", exc_info=True)

            try:
                self.heartbeat_manager.set_config(config)
            except Exception as e:
                logger.error(f"更新心跳管理器配置失败: {e}，客户端ID: {self.client_id}", exc_info=True)

            # 更新消息处理器配置
            try:
                self.message_handler.config = config
                self.message_handler.tooltip_enabled = config.get('subscribe_tip_enabled', False)
                self.message_handler.tooltip_type = config.get('subscribe_tip_type', 'tooltip')
                self.message_handler.subscribe_topic_config = config.get('subscribe_topic_config', [])

                # 更新tooltip实例
                self.message_handler.tooltip = tooltip
                rh = self.message_handler.receive_handler
                if rh:
                    rh.tooltip = tooltip
                    nm = rh.notification_manager
                    if nm:
                        nm.tooltip = tooltip

                    rh.config = config
                    rh.subscribe_topic_config = config.get('subscribe_topic_config', [])

                    if nm:
                        nm.config = config
                        nm.tooltip_enabled = config.get('subscribe_tip_enabled', False)
                        nm.tooltip_type = config.get('subscribe_tip_type', 'tooltip')
            except Exception as e:
                logger.error(f"更新消息处理器配置失败: {e}，客户端ID: {self.client_id}", exc_info=True)
            
            # 定义订阅相关的配置键
            subscribe_related_keys = [
                'sub_topics',
                'subscribe_tip_enabled',
                'subscribe_tip_type',
                'subscribe_topic_config',
            ]
            
            # 检查订阅相关配置是否发生变化
            subscribe_config_changed = False
            changed_keys = []
            for key in subscribe_related_keys:
                if old_config.get(key) != config.get(key):
                    subscribe_config_changed = True
                    changed_keys.append(key)
            
            if subscribe_config_changed:
                logger.info(f"订阅相关配置发生变化: {changed_keys}，客户端ID: {self.client_id}")
                
                # 如果客户端已连接，立即重新订阅主题
                try:
                    if self.connection_manager.get_status() == MqttConnectionStatus.CONNECTED:
                        logger.info(f"重新订阅主题，客户端ID: {self.client_id}")
                        self.subscription_manager.update_topics()
                    else:
                        # 客户端未连接，保存配置变更，在连接时应用
                        logger.info(f"客户端未连接，配置变更将在连接时应用，客户端ID: {self.client_id}")
                except Exception as e:
                    logger.error(f"重新订阅主题失败: {e}，客户端ID: {self.client_id}", exc_info=True)
            
            logger.info(f"MQTT客户端配置更新完成，客户端ID: {self.client_id}")
        except Exception as e:
            logger.error(f"更新MQTT客户端配置失败: {e}，客户端ID: {self.client_id}", exc_info=True)
    
    def update_topics(self):
        """
        更新订阅主题
        """
        self.subscription_manager.update_topics()
    
    def notify_device_source_changed(self, file_path=None, topology_changed=False):
        """
        设备文件内容或拓扑变化时：失效 MQTT 读取缓存；拓扑变化时清理变位检测缓存；
        拓扑变化或任意设备文件路径变更时防抖重建自动发布周期分组（含单行保存改上报策略）。
        若在 MQTT 消息线程池等非 GUI 线程调用，将排队到客户端所在线程再执行（避免 QTimer 无效）。
        """
        try:
            app = QCoreApplication.instance()
            if app is not None and QThread.currentThread() != app.thread():
                self._device_source_notify_requested.emit(file_path, topology_changed)
                return
            self._apply_device_source_changed_on_main_thread(file_path, topology_changed)
        except Exception as e:
            logger.debug(f"notify_device_source_changed 失败: {e}")
    
    def _apply_device_source_changed_on_main_thread(self, file_path, topology_changed):
        try:
            from utils.mqtt_processing.file_reader import FileReader
            from utils.mqtt_engine.device_file_index import DeviceFileIndex
            tab_key = self.tab_title or self.client_id
            if file_path:
                from utils.mqtt.device_source_sync import resolve_tab_title_from_device_path
                tab_for_cache = resolve_tab_title_from_device_path(file_path) or tab_key
                FileReader.invalidate_cache(file_path, tab_title=tab_for_cache)
                DeviceFileIndex.invalidate_tab(tab_key, file_path)
                if self.change_sync_detector:
                    self.change_sync_detector.invalidate_file_index(file_path)
                if self.event_report_manager:
                    self.event_report_manager.invalidate(file_path)
            else:
                FileReader.invalidate_cache()
                DeviceFileIndex.invalidate_tab(tab_key)
            if topology_changed:
                if self.change_sync_detector:
                    self.change_sync_detector.clear_cache(file_path)
            if topology_changed or file_path:
                if self._publish_mgr():
                    self._publish_mgr().schedule_auto_topology_refresh()
            if file_path:
                self._refresh_device_detail_panel(file_path)
        except Exception as e:
            logger.debug(f"_apply_device_source_changed_on_main_thread 失败: {e}")

    def _refresh_device_detail_panel(self, file_path) -> None:
        """设备文件变更后刷新右侧测点/事件/服务详情子 Tab 缓存。"""
        if not file_path:
            return
        try:
            from PyQt6.QtWidgets import QApplication
            from utils.pages.points_page_creator import PointsPageCreator
            from utils.tab_device_paths import resolve_file_name_from_path
            from utils.tab_helper import get_active_tab_page, is_active_tab_title

            file_name = resolve_file_name_from_path(file_path)
            if not file_name:
                return
            app = QApplication.instance()
            if app is None:
                return
            for widget in app.topLevelWidgets():
                tab_manager = getattr(widget, "mqtt_tab_manager", None)
                if tab_manager is None:
                    continue
                if not is_active_tab_title(tab_manager, self.tab_title):
                    continue
                page_data = get_active_tab_page(tab_manager)
                if not page_data:
                    continue
                other_page = page_data.get("other_page")
                if other_page is not None:
                    PointsPageCreator.on_device_file_data_changed(other_page, file_name)
                break
        except Exception as e:
            logger.debug(f"刷新设备详情面板失败: {e}")
    
    # 发布相关方法，委托给发布管理器
    
    def start_publishing(self, publish_mode="自动", publish_interval=1000, current_file=None, on_minute=False, publish_config=None):
        """
        开始发布报文
        """
        try:
            # 获取客户端实例并传递给发布管理器
            publish_mgr = self._publish_mgr()
            if getattr(self, 'connection_manager', None) and publish_mgr:
                client = self.connection_manager.get_client()
                if client:
                    publish_mgr.set_client(client)
                
                result = publish_mgr.start_publishing(publish_mode, publish_interval, current_file, on_minute, publish_config)
                if result:
                    self.publishing_status_changed.emit(self.client_id, True)
                    from PyQt6.QtCore import QTimer
                    QTimer.singleShot(200, self.heartbeat_manager.publish_heartbeat_once)
                return result
            else:
                logger.error(f"缺少必要的管理器实例，客户端ID: {self.client_id}")
                return False
        except Exception as e:
            logger.error(f"开始发布失败: {e}，客户端ID: {self.client_id}", exc_info=True)
            return False
    
    def stop_publishing(self):
        """
        停止发布报文
        """
        try:
            publish_mgr = self._publish_mgr()
            if publish_mgr:
                result = publish_mgr.stop_publishing()
                self.publishing_status_changed.emit(self.client_id, False)
                if hasattr(self, "heartbeat_manager") and self.heartbeat_manager is not None:
                    self.heartbeat_manager.reset_initial_heartbeat_flag()
                return result
            else:
                logger.error(f"缺少发布管理器实例，客户端ID: {self.client_id}")
                return False
        except Exception as e:
            logger.error(f"停止发布失败: {e}，客户端ID: {self.client_id}", exc_info=True)
            # 即使发生异常，也要发送停止信号
            try:
                self.publishing_status_changed.emit(self.client_id, False)
            except Exception:
                pass
            return False
    
    def set_publish_mode(self, publish_mode):
        """
        设置发布模式
        """
        try:
            publish_mgr = self._publish_mgr()
            if publish_mgr:
                publish_mgr.set_publish_mode(publish_mode)
        except Exception as e:
            logger.error(f"设置发布模式失败: {e}，客户端ID: {self.client_id}", exc_info=True)
    
    def set_publish_interval(self, publish_interval):
        """
        设置发布间隔
        """
        try:
            publish_mgr = self._publish_mgr()
            if publish_mgr:
                publish_mgr.set_publish_interval(publish_interval)
        except Exception as e:
            logger.error(f"设置发布间隔失败: {e}，客户端ID: {self.client_id}", exc_info=True)
    
    def set_current_file(self, current_file):
        """
        设置当前发布的文件
        """
        try:
            publish_mgr = self._publish_mgr()
            if publish_mgr:
                publish_mgr.set_current_file(current_file)
        except Exception as e:
            logger.error(f"设置当前发布文件失败: {e}，客户端ID: {self.client_id}", exc_info=True)
    
    def set_publish_count(self, publish_count):
        """
        设置最大发布次数
        """
        try:
            publish_mgr = self._publish_mgr()
            if publish_mgr:
                publish_mgr.set_publish_count(publish_count)
        except Exception as e:
            logger.error(f"设置最大发布次数失败: {e}，客户端ID: {self.client_id}", exc_info=True)
    
    def get_connection_duration(self):
        """
        获取当前连接时长（秒）
        """
        try:
            return self.connection_manager.get_connection_duration()
        except Exception as e:
            logger.error(f"获取连接时长失败: {e}，客户端ID: {self.client_id}", exc_info=True)
            return 0
    
    def get_received_count(self):
        """
        获取已接收消息计数
        """
        try:
            conn_mgr = getattr(self, 'connection_manager', None)
            if conn_mgr is not None:
                return conn_mgr.get_received_count()
            return 0
        except Exception as e:
            logger.error(f"获取已接收消息计数失败: {e}，客户端ID: {self.client_id}", exc_info=True)
            return 0
    
    def get_published_count(self):
        """
        获取已发布消息计数
        """
        try:
            publish_mgr = self._publish_mgr()
            if publish_mgr is not None:
                return publish_mgr.get_published_count()
            tab_key = self._counter_tab_key()
            if tab_key:
                from .mqtt_counter_manager import global_counter_manager
                return global_counter_manager.get_publish_count(tab_key)
            return 0
        except Exception as e:
            logger.error(f"获取已发布消息计数失败: {e}，客户端ID: {self.client_id}", exc_info=True)
            return 0
    
    



    def _on_publish_config_changed(self, tab_title, config):
        """
        处理发布配置变化信号
        """
        try:
            # 发出信号到外部
            self.publish_config_changed.emit(tab_title, config)
            
            # 转发信号到全局MQTT管理器
            try:
                from .mqtt_manager import global_mqtt_manager
                # 检查global_mqtt_manager是否存在且有效
                if global_mqtt_manager:
                    global_mqtt_manager.publish_config_changed.emit(tab_title, config)
            except (ImportError, AttributeError, RuntimeError, ReferenceError) as e:
                # 捕获导入错误、属性错误、运行时错误和引用错误（如对象已删除）
                logger.warning(f"MQTT管理器不可用，跳过转发发布配置变化信号: {e}，客户端ID: {self.client_id}")
        except Exception as e:
            logger.error(f"处理发布配置变化信号失败: {e}，客户端ID: {self.client_id}", exc_info=True)
    
    def reset_counts(self):
        """
        重置消息计数
        """
        try:
            conn_mgr = getattr(self, 'connection_manager', None)
            if conn_mgr is not None:
                conn_mgr.reset_counts()
            publish_mgr = self._publish_mgr()
            if publish_mgr is not None:
                publish_mgr.reset_published_count()
            else:
                tab_key = self._counter_tab_key()
                if tab_key:
                    from .mqtt_counter_manager import global_counter_manager
                    global_counter_manager.reset_publish_count(tab_key)
        except Exception as e:
            logger.error(f"重置消息计数失败: {e}，客户端ID: {self.client_id}", exc_info=True)

    def _cleanup_subsystem(self, attr: str, label: str, before=None) -> None:
        obj = getattr(self, attr, None)
        if obj is None:
            return
        try:
            if before:
                before(obj)
            obj.cleanup()
        except Exception as e:
            logger.error(f"清理{label}资源失败: {e}")
        finally:
            setattr(self, attr, None)

    def _stop_pending_timers(self) -> None:
        timers = getattr(self, "pending_timers", None)
        if not timers:
            return
        try:
            for timer in timers:
                if not timer:
                    continue
                try:
                    timer.stop()
                    try:
                        timer.timeout.disconnect()
                    except TypeError:
                        pass
                    try:
                        timer.deleteLater()
                    except RuntimeError:
                        pass
                except Exception as pending_e:
                    logger.error(f"清理待处理定时器失败: {pending_e}")
            timers.clear()
        except Exception as pending_all_e:
            logger.error(f"清理所有待处理定时器失败: {pending_all_e}")
        finally:
            self.pending_timers = None

    def cleanup(self):
        """
        清理所有资源
        """
        try:
            logger.info(f"开始清理MQTT客户端资源，客户端ID: {self.client_id}")

            publish_mgr = self._publish_mgr()
            if publish_mgr is not None:
                try:
                    publish_mgr.stop_publishing()
                    publish_mgr.cleanup()
                except Exception as publish_e:
                    logger.error(f"清理发布管理器资源失败: {publish_e}")
                finally:
                    self.publish_manager = None

            self._cleanup_subsystem(
                "heartbeat_manager",
                "心跳管理器",
                lambda m: m.stop_heartbeat(),
            )
            self._cleanup_subsystem(
                "subscription_manager",
                "订阅管理器",
                lambda m: m.unsubscribe_topics(),
            )

            if self.inbound_pipeline:
                try:
                    self.inbound_pipeline.close()
                except Exception as pipeline_e:
                    logger.error(f"关闭入站 Pipeline 失败: {pipeline_e}")
                finally:
                    self.inbound_pipeline = None

            self._stop_pending_timers()

            msg_handler = self.message_handler
            if msg_handler is not None:
                rh = msg_handler.receive_handler
                if rh is not None:
                    try:
                        rh.opt3_device_card_highlight.disconnect(
                            self.opt3_device_card_highlight
                        )
                    except TypeError:
                        pass
                    except Exception as rh_disc_e:
                        logger.debug(
                            f"断开 opt3_device_card_highlight 转发失败: {rh_disc_e}"
                        )
                self._cleanup_subsystem("message_handler", "消息处理器")

            self._cleanup_subsystem("connection_manager", "连接管理器")

            for signal_name in (
                "status_changed",
                "publishing_status_changed",
                "file_list_updated",
                "devices_created",
                "opt3_device_card_highlight",
                "publish_config_changed",
            ):
                try:
                    getattr(self, signal_name).disconnect()
                except TypeError:
                    pass
                except Exception as signal_e:
                    logger.error(f"清理信号 {signal_name} 连接失败: {signal_e}")

            tab_key = self.tab_title or self.client_id
            self.config = None
            self.tab_title = None
            self.client_id = None
            self.tooltip = None

            try:
                from utils.mqtt_engine.device_file_index import DeviceFileIndex
                if tab_key:
                    DeviceFileIndex.drop_tab(tab_key)
            except Exception:
                pass

            logger.info(f"MQTT客户端资源清理完成")
        except Exception as e:
            logger.error(f"清理MQTT客户端资源失败: {e}", exc_info=True)
