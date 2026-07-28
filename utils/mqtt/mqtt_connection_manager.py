import paho.mqtt.client as mqtt
import time
import random
import threading
from PyQt6.QtCore import pyqtSignal, pyqtSlot, QTimer, QThread, Qt
from .mqtt_enums import MqttConnectionStatus
from utils.base_classes import BaseConnectionManager
from utils.mqtt_engine.performance_config import (
    mqtt_keepalive_sec,
    publish_inflight,
    publish_max_queued,
)
from utils.mqtt_engine.publish_queue import MqttPublishQueue
from utils.mqtt_engine.qos_policy import connection_pool_enabled, mqtt_clean_session
from utils.mqtt_engine.connection_pool import global_connection_pool

# 使用全局日志管理器
from utils.logger import global_logger as logger

class MqttConnectionManager(BaseConnectionManager):
    """
    MQTT连接管理器，负责MQTT连接的管理
    - 连接管理（连接、断开、重连）
    - 状态管理
    - 退避重连（单一定时器，无额外线程；用户意图 user_wants_session 与 is_manual_disconnect 同步）
    - 连接超时处理
    """
    
    # 停止定时器信号（用于在主线程中停止定时器）
    stop_timers_signal = pyqtSignal()
    connect_success_requested = pyqtSignal()
    broker_disconnect_requested = pyqtSignal()
    deferred_connect_failure_requested = pyqtSignal()
    disconnect_and_reconnect_requested = pyqtSignal()
    attempt_connect_requested = pyqtSignal()
    schedule_backoff_reconnect_requested = pyqtSignal()
    
    def __init__(self, client_id, config, parent=None):
        super().__init__(client_id, config)
        if parent is not None:
            self.setParent(parent)
        # 保存客户端ID
        self.client_id = client_id
        # 使用父类的set_status方法设置初始状态
        self.set_status(MqttConnectionStatus.DISCONNECTED)
        self.client = None
        self._paho_release_started = False
        self.publish_queue = MqttPublishQueue(client_id)
        self._pool_session = None
        self._message_callback = None
        
        # 连接时长相关
        self.connection_start_time = None  # 连接成功时间
        
        # 消息计数相关
        self.received_count = 0  # 已接收消息计数
        self._received_count_lock = threading.Lock()
        
        # 初始连接重试相关
        self.connect_attempts = 0
        self.max_connect_attempts = 3  # 最大重试次数（1次初始尝试+2次重试）
        self.connect_timeout = 3  # 初始连接超时时间（秒）
        
        # 退避重连（秒），在每次「爆发」用尽后按指数增长，连接成功后重置为 1
        self.reconnect_interval = 1
        self.max_reconnect_interval = 60  # 最大重连间隔（秒）
        
        # 用户是否希望保持会话在线（与 disconnect() / connect() 成对；自动重连仅在其为 True 时无限退避）
        self.user_wants_session = False
        # 最近一次连接发起方：user | auto（仅用于日志）
        self._connect_initiator = "user"
        # 防重入标志：确保每轮退避周期内 _slot_schedule_backoff_reconnect 只执行一次
        self._reconnect_scheduled = False
        
        # 原子停止标志：用于立即阻止所有重连尝试（解决竞态条件问题）
        self._stop_flag = False
        self._stop_flag_lock = threading.Lock()
        
        # 定时器初始化 - 延迟到需要时在主线程中创建
        self.connect_timer = None
        self.reconnect_timer = None  # 单一定时器：退避结束后再发起新一轮爆发
        self.burst_retry_timer = None  # 单轮爆发内延迟重试，可 stop
        self._paho_loop_running = False
        # 60s 内异常断线次数；Broker 故障后禁止重连直到该时间戳（秒）
        self._fault_disconnect_times = []
        self._broker_fault_until = 0.0
        self._connect_wire_pending = False

        self.stop_timers_signal.connect(self._stop_timers_slot)
        _queued = Qt.ConnectionType.QueuedConnection
        self.connect_success_requested.connect(self._slot_on_connect_success, _queued)
        self.broker_disconnect_requested.connect(self._slot_on_broker_disconnect, _queued)
        self.deferred_connect_failure_requested.connect(
            self._slot_deferred_handle_connect_failure, _queued
        )
        self.disconnect_and_reconnect_requested.connect(
            self._slot_disconnect_and_maybe_reconnect, _queued
        )
        self.attempt_connect_requested.connect(self._attempt_connect, _queued)
        self.schedule_backoff_reconnect_requested.connect(
            self._slot_schedule_backoff_reconnect, _queued
        )

    def _safe_emit(self, signal):
        """向 GUI 线程排队；对象已销毁时跳过。"""
        try:
            import sip
            if sip.isdeleted(self):
                logger.warning(f"连接管理器已销毁，跳过信号调度，客户端ID: {self.client_id}")
                return False
        except ImportError:
            pass
        signal.emit()
        return True

    def _request_on_gui(self, signal, slot_fn):
        """Paho/其他线程回调：同线程直调，否则经 pyqtSignal 排队到 GUI。"""
        if QThread.currentThread() == self.thread():
            slot_fn()
        else:
            self._safe_emit(signal)
    
    def _set_stop_flag(self):
        """原子设置停止标志"""
        with self._stop_flag_lock:
            self._stop_flag = True
    
    def _is_stopped(self):
        """原子检查停止标志"""
        with self._stop_flag_lock:
            return self._stop_flag

    def _session_intent_active(self):
        """用户仍希望保持 MQTT 会话（非主动断开、未停止）。"""
        return (
            self.user_wants_session
            and not self.is_manual_disconnect
            and not self._is_stopped()
        )

    def _disconnect_session_summary_fields(self) -> dict:
        """断线前会话与 publish 队列观测快照（供 rc=7 等根因分析）。"""
        now = time.time()
        session_sec = None
        if self.connection_start_time is not None:
            session_sec = round(now - self.connection_start_time, 1)

        stats: dict = {}
        if getattr(self, "publish_queue", None):
            try:
                stats = self.publish_queue.get_stats()
            except Exception:
                stats = {}

        health: dict = {}
        try:
            from utils.mqtt_engine.publish_backpressure import publish_wire_health_snapshot

            health = publish_wire_health_snapshot(queue_stats=stats or None)
        except Exception:
            pass

        last_wire_sec_ago = None
        last_publish = stats.get("last_publish") or {}
        last_ts = last_publish.get("ts")
        if last_ts:
            last_wire_sec_ago = round(now - float(last_ts), 1)
        else:
            parent = self.parent()
            publish_mgr = getattr(parent, "publish_manager", None) if parent else None
            last_publish_time = getattr(publish_mgr, "last_publish_time", 0) if publish_mgr else 0
            if last_publish_time and last_publish_time > 0:
                last_wire_sec_ago = round(now - float(last_publish_time), 1)

        is_publishing = None
        parent = self.parent()
        if parent is not None:
            publish_mgr = getattr(parent, "publish_manager", None)
            if publish_mgr is not None:
                is_publishing = getattr(publish_mgr, "is_publishing", None)

        return {
            "session_sec": session_sec,
            "wire_success_count": stats.get("wire_success_count"),
            "queue_depth": stats.get("queue_depth"),
            "pending": stats.get("pending"),
            "backlog_ratio": stats.get("backlog_ratio"),
            "publish_tier": health.get("publish_tier"),
            "wire_mps": stats.get("wire_msgs_per_sec"),
            "last_wire_sec_ago": last_wire_sec_ago,
            "is_publishing": is_publishing,
        }

    def _log_disconnect_session_summary(self, rc: int) -> None:
        """INFO 级断线会话摘要：区分 rate limit / keepalive / 调度空窗。"""
        try:
            fields = self._disconnect_session_summary_fields()
            logger.info(
                f"MQTT断线会话摘要 rc={rc} client_id={self.client_id} "
                f"session_sec={fields.get('session_sec')} "
                f"wire_success={fields.get('wire_success_count')} "
                f"queue_depth={fields.get('queue_depth')} "
                f"pending={fields.get('pending')} "
                f"backlog_ratio={fields.get('backlog_ratio')} "
                f"tier={fields.get('publish_tier')} "
                f"wire_mps={fields.get('wire_mps')} "
                f"last_wire_sec_ago={fields.get('last_wire_sec_ago')} "
                f"is_publishing={fields.get('is_publishing')}"
            )
        except Exception as e:
            logger.debug(
                f"断线会话摘要失败: {e}，客户端ID: {self.client_id}"
            )

    def _record_fault_disconnect(self) -> int:
        """记录异常断线并返回 60s 窗口内次数。"""
        now = time.time()
        self._fault_disconnect_times = [
            t for t in self._fault_disconnect_times if now - t < 60
        ]
        self._fault_disconnect_times.append(now)
        return len(self._fault_disconnect_times)

    def _handle_broker_fault_disconnect(self, client, rc):
        """Broker 异常断线：清理会话/队列，冷却后由应用层退避重连恢复。"""
        self._suppress_paho_auto_reconnect(client)
        count = self._record_fault_disconnect()
        self._connect_wire_pending = False
        now = time.time()
        session_age = (
            (now - self.connection_start_time)
            if self.connection_start_time is not None
            else None
        )
        # 快速断连（连接后 5s 内被踢）或 rc=7：拉长冷却，避免 Broker 会话冲突导致 ~1s 重连风暴
        cooldown = 15.0
        if rc >= 7 or (session_age is not None and session_age < 5.0):
            cooldown = max(cooldown, min(60.0, 10.0 * count))
        self._broker_fault_until = max(self._broker_fault_until, now + cooldown)
        self.reconnect_interval = max(self.reconnect_interval, int(cooldown))
        self._stop_reconnect()
        if hasattr(self, "publish_queue") and self.publish_queue:
            try:
                cleared = self.publish_queue.clear_pending()
                if cleared:
                    logger.info(
                        f"Broker 异常断线后已清空 publish 队列 {cleared} 条，"
                        f"客户端ID: {self.client_id}"
                    )
            except Exception as e:
                logger.debug(f"清空 publish 队列失败: {e}，客户端ID: {self.client_id}")
            try:
                self.publish_queue.set_client(None)
                logger.info(
                    f"Broker 异常断线，publish 队列已 detach，客户端ID: {self.client_id}"
                )
            except Exception as e:
                logger.debug(f"Broker 异常断线后 detach publish 队列失败: {e}，客户端ID: {self.client_id}")
        try:
            if client is not None:
                client.disconnect()
        except Exception as e:
            logger.debug(f"异常断线后 disconnect 失败: {e}，客户端ID: {self.client_id}")
        try:
            if client is not None:
                client.loop_stop()
            self._paho_loop_running = False
        except Exception as e:
            logger.debug(f"异常断线后 loop_stop 失败: {e}，客户端ID: {self.client_id}")
        logger.warning(
            f"Broker 异常断线 rc={rc}，{cooldown:.0f}s 冷却后重连，"
            f"客户端ID: {self.client_id}"
        )
        try:
            from utils.mqtt_engine.publish_backpressure import on_broker_fault

            on_broker_fault(cooldown_sec=max(3600.0, cooldown * 4))
        except Exception:
            pass

    def _suppress_paho_auto_reconnect(self, client):
        """禁止 Paho 内置自动重连（由应用层退避重连统一调度，避免 ~1s 重连风暴）。"""
        if client is None:
            return
        try:
            if hasattr(client, "reconnect_on_failure"):
                client.reconnect_on_failure = False
        except Exception as e:
            logger.debug(f"禁用 Paho 自动重连失败: {e}，客户端ID: {self.client_id}")

    def _reject_unwanted_paho_session(self, client):
        """拒绝非用户意图的 on_connect，并停止 Paho loop。"""
        self._suppress_paho_auto_reconnect(client)
        if client is None:
            return
        try:
            client.loop_stop()
            self._paho_loop_running = False
        except Exception as e:
            logger.debug(f"停止 Paho loop 失败: {e}，客户端ID: {self.client_id}")
        try:
            client.disconnect()
        except Exception as e:
            logger.debug(f"断开 Paho 客户端失败: {e}，客户端ID: {self.client_id}")

    def _session_wants_reconnect(self) -> bool:
        """用户仍希望保持会话（非主动断开、未停止）。"""
        if self._is_stopped():
            return False
        return self.user_wants_session and not self.is_manual_disconnect

    def _cooldown_remaining_sec(self) -> float:
        """Broker 故障冷却剩余秒数。"""
        return max(0.0, self._broker_fault_until - time.time())

    def _should_reconnect(self) -> bool:
        """是否应立即发起 connect（冷却已结束且用户意图为真）。"""
        if self._cooldown_remaining_sec() > 0:
            return False
        return self._session_wants_reconnect()

    def _cancel_pending_retries(self):
        """停止退避与爆发重试定时器（主线程调用）。"""
        try:
            if self.reconnect_timer is not None:
                self.reconnect_timer.stop()
        except (RuntimeError, AttributeError):
            pass
        try:
            if self.burst_retry_timer is not None:
                self.burst_retry_timer.stop()
        except (RuntimeError, AttributeError):
            pass

    def _cancel_all_timers(self):
        """停止全部定时器：connect_timer + reconnect_timer + burst_retry_timer。"""
        self._cancel_pending_retries()
        try:
            if hasattr(self, 'connect_timer') and self.connect_timer is not None:
                self.connect_timer.stop()
        except (RuntimeError, AttributeError):
            pass

    def _ensure_burst_retry_timer(self):
        if self.burst_retry_timer is None:
            self.burst_retry_timer = QTimer(self)
            self.burst_retry_timer.setSingleShot(True)
            self.burst_retry_timer.timeout.connect(self._slot_burst_retry_attempt_connect)
    
    def _ensure_reconnect_timer(self):
        if self.reconnect_timer is None:
            self.reconnect_timer = QTimer(self)
            self.reconnect_timer.setSingleShot(True)
            self.reconnect_timer.timeout.connect(self._slot_backoff_attempt_connect)

    def _ensure_connect_timer(self):
        """懒创建连接超时定时器（与 _ensure_burst_retry_timer/_ensure_reconnect_timer 风格一致）。"""
        if self.connect_timer is None:
            self.connect_timer = QTimer(self)
            self.connect_timer.setSingleShot(True)
            self.connect_timer.timeout.connect(self._on_connect_timeout)

    def set_message_callback(self, callback):
        """Paho on_message 回调（连接池路由时必需）。"""
        self._message_callback = callback

    def connect(self):
        """
        尝试连接MQTT服务器
        """
        # 检查连接冷却时间
        if not self._check_connect_cooldown():
            return
        
        # 详细的状态检查：已连接则跳过；CONNECTING 时允许用户强制重试（避免永久卡住）
        current_status = self.get_status()
        if current_status == MqttConnectionStatus.CONNECTED:
            logger.info(f"MQTT当前状态: {current_status}，跳过连接尝试，客户端ID: {self.client_id}")
            return
        if current_status == MqttConnectionStatus.CONNECTING:
            logger.info(f"MQTT 重试连接（当前 CONNECTING），客户端ID: {self.client_id}")
            self._connect_wire_pending = False
            try:
                if self.connect_timer is not None:
                    self.connect_timer.stop()
            except (RuntimeError, AttributeError):
                pass
        
        self._cancel_pending_retries()
        
        # 重置连接尝试计数与退避（用户主动发起连接）
        self.connect_attempts = 0
        self.reconnect_interval = 1
        self.is_manual_disconnect = False
        self.user_wants_session = True
        self._fault_disconnect_times = []
        self._broker_fault_until = 0.0
        self._connect_initiator = "user"
        
        # 更新状态为正在连接
        logger.info(f"MQTT发起连接，当前状态: {self.get_status()} -> CONNECTING，客户端ID: {self.object_id}")
        self._update_status(MqttConnectionStatus.CONNECTING)
        
        # 启动连接尝试
        logger.info(f"启动MQTT连接尝试，客户端ID: {self.client_id}，服务器: {self.config.get('server')}:{self.config.get('port')}")
        self._attempt_connect()
    
    @pyqtSlot()
    def _attempt_connect(self):
        """
        执行一次连接尝试（须在连接管理器所在线程创建/启动 QTimer；可从 Paho 线程经 invokeMethod 排队到此）
        """
        # 检查停止标志：如果已停止，跳过连接尝试（解决清理时的竞态条件）
        if self._is_stopped():
            logger.debug(f"已停止，跳过连接尝试，客户端ID: {self.client_id}")
            return

        if QThread.currentThread() != self.thread():
            self._request_on_gui(self.attempt_connect_requested, self._attempt_connect)
            return

        current_status = self.get_status()
        if current_status == MqttConnectionStatus.CONNECTED:
            logger.debug(
                f"已 CONNECTED，跳过 connect_async，客户端ID: {self.client_id}"
            )
            return
        if self._connect_wire_pending:
            logger.debug(
                f"connect_async 已在飞行中，跳过重复，客户端ID: {self.client_id}"
            )
            return

        try:
            # 检查配置是否存在
            if not hasattr(self, 'config') or not self.config:
                logger.error(f"MQTT配置不存在，客户端ID: {self.client_id}")
                self._handle_connect_failure()
                return
            
            # 检查必要的配置项
            if 'server' not in self.config or 'port' not in self.config:
                logger.error(f"MQTT配置缺少必要项，客户端ID: {self.client_id}")
                self._handle_connect_failure()
                return
            
            # 验证端口配置
            port = self.config['port']
            if not port:
                logger.error(f"MQTT端口配置为空，客户端ID: {self.client_id}")
                self._handle_connect_failure()
                return
            
            try:
                port = int(port)
            except ValueError:
                logger.error(f"MQTT端口配置无效: {port}，客户端ID: {self.client_id}")
                self._handle_connect_failure()
                return
            
            # 连接池：同 Broker 多 Tab 共享 TCP
            if connection_pool_enabled() and self._message_callback:
                try:
                    client, session, pooled = global_connection_pool.acquire(
                        self.client_id,
                        self.config,
                        on_connect=self._on_connect,
                        on_disconnect=self._on_disconnect,
                        on_message=self._message_callback,
                    )
                    if pooled and client and session:
                        self.client = client
                        self._pool_session = session
                        session.update_wants_session(self.client_id, True)
                        self.publish_queue.set_client(client)
                        if session.is_connected:
                            self._on_connect(client, None, 0, 0)
                        else:
                            self._ensure_connect_timer()
                            self.connect_timer.start(self.connect_timeout * 1000)
                        return
                except Exception as pool_e:
                    logger.warning(
                        f"MQTT 连接池 acquire 失败，回退独立连接: {pool_e}，"
                        f"客户端ID: {self.client_id}"
                    )

            # 如果客户端不存在，创建新客户端
            if not self.client:
                try:
                    client_id_value = self.config.get('client_id', self.client_id)
                    clean = mqtt_clean_session(self.config)
                    try:
                        self.client = mqtt.Client(
                            client_id=client_id_value,
                            callback_api_version=mqtt.CallbackAPIVersion.VERSION1,
                            clean_session=clean,
                        )
                    except (AttributeError, TypeError):
                        self.client = mqtt.Client(
                            client_id=client_id_value,
                            clean_session=clean,
                        )

                    self._apply_paho_performance_tuning(self.client)
                    self.publish_queue.set_client(self.client)
                    
                    # 设置用户名和密码
                    username = self.config.get('username')
                    password = self.config.get('password')
                    if username and password:
                        self.client.username_pw_set(username, password)
                    
                    # 设置回调函数
                    self.client.on_connect = self._on_connect
                    self.client.on_disconnect = self._on_disconnect
                    self.client.on_log = self._on_log
                except Exception as e:
                    logger.error(f"创建MQTT客户端失败: {e}，客户端ID: {self.client_id}", exc_info=True)
                    self._handle_connect_failure()
                    return
            
            try:
                if not getattr(self, "_paho_loop_running", False):
                    self.client.loop_start()
                    self._paho_loop_running = True

                self._connect_wire_pending = True
                # 异步连接
                keepalive = mqtt_keepalive_sec()
                self.client.connect_async(
                    self.config['server'],
                    port,
                    keepalive,
                )
                logger.debug(
                    f"connect_async keepalive={keepalive}s，客户端ID: {self.client_id}"
                )
                
                # 启动连接超时计时器
                try:
                    self._ensure_connect_timer()
                    self.connect_timer.start(self.connect_timeout * 1000)
                except RuntimeError as e:
                    # 处理Qt事件循环问题
                    logger.warning(f"无法启动连接超时计时器，客户端ID: {self.client_id}，错误: {e}")
            except Exception as e:
                logger.error(f"MQTT连接尝试失败: {e}，客户端ID: {self.client_id}", exc_info=True)
                self._connect_wire_pending = False
                # 清理客户端资源
                if self.client:
                    try:
                        self.client.loop_stop()
                        self._paho_loop_running = False
                        self.client.disconnect()
                    except Exception:
                        pass
                    self.client = None
                # 处理连接失败
                self._handle_connect_failure()
        except Exception as e:
            logger.error(f"MQTT连接尝试失败: {e}，客户端ID: {self.client_id}", exc_info=True)
            # 处理连接失败
            self._handle_connect_failure()
    
    def _apply_paho_performance_tuning(self, client):
        """Paho 连接层性能/背压参数（P0）。"""
        if client is None:
            return
        inflight = publish_inflight()
        max_queued = publish_max_queued()
        try:
            if hasattr(client, "max_inflight_messages_set"):
                client.max_inflight_messages_set(inflight)
            elif hasattr(client, "max_inflight_messages"):
                client.max_inflight_messages = inflight
        except Exception as e:
            logger.debug(f"设置 max_inflight_messages 失败: {e}，客户端ID: {self.client_id}")
        try:
            if max_queued > 0:
                if hasattr(client, "max_queued_messages_set"):
                    client.max_queued_messages_set(max_queued)
                elif hasattr(client, "max_queued_messages"):
                    client.max_queued_messages = max_queued
        except Exception as e:
            logger.debug(f"设置 max_queued_messages 失败: {e}，客户端ID: {self.client_id}")
        try:
            if hasattr(client, "reconnect_on_failure"):
                client.reconnect_on_failure = False
        except Exception as e:
            logger.debug(f"禁用 Paho 自动重连失败: {e}，客户端ID: {self.client_id}")
        # 不在 reconnect_on_failure=False 时设置 reconnect_delay，避免部分 Paho 版本仍按 1s 间隔重连

    def get_publish_queue(self):
        return self.publish_queue

    def _handle_connect_failure(self):
        """
        处理连接失败
        """
        self._connect_wire_pending = False
        try:
            self.connect_attempts += 1
            
            if self.connect_attempts < self.max_connect_attempts:
                # 还有重试机会，延迟后重试（不阻塞 GUI 线程）
                logger.info(
                    f"MQTT连接重试 {self.connect_attempts}/{self.max_connect_attempts-1}，1秒后重试... "
                    f"(initiator={self._connect_initiator})"
                )
                self._ensure_burst_retry_timer()
                self.burst_retry_timer.stop()
                self.burst_retry_timer.start(1000)
            else:
                # 重试次数用完，标记为断开
                logger.error(
                    f"MQTT连接失败，本轮已尝试 {self.connect_attempts} 次（上限 {self.max_connect_attempts}），"
                    f"initiator={self._connect_initiator}"
                )
                # 直接更新状态为DISCONNECTED，触发重连逻辑
                try:
                    if self.connect_timer:
                        self.connect_timer.stop()
                except (RuntimeError, AttributeError):
                    pass
                self._update_status(MqttConnectionStatus.DISCONNECTED)
                # 退避重连（_schedule_backoff_reconnect 内部含完整守卫）
                self._schedule_backoff_reconnect()
        except Exception as e:
            logger.error(f"处理连接失败时发生错误: {e}，客户端ID: {self.client_id}", exc_info=True)
            # 确保状态正确
            try:
                self._update_status(MqttConnectionStatus.DISCONNECTED)
                self._schedule_backoff_reconnect()
            except Exception:
                pass
    
    def _on_connect_timeout(self):
        """
        连接超时处理
        """
        self._connect_wire_pending = False
        try:
            logger.error(f"MQTT连接超时，客户端ID: {self.client_id}")
            self._request_on_gui(
                self.deferred_connect_failure_requested,
                self._slot_deferred_handle_connect_failure,
            )
        except Exception as e:
            logger.error(f"连接超时处理失败: {e}，客户端ID: {self.client_id}", exc_info=True)
    
    @pyqtSlot()
    def _slot_deferred_handle_connect_failure(self):
        try:
            self._handle_connect_failure()
        except Exception as e:
            logger.error(f"处理连接超时失败: {e}，客户端ID: {self.client_id}", exc_info=True)

    @pyqtSlot()
    def _slot_burst_retry_attempt_connect(self):
        """爆发内延迟重试：仅在意图仍在线且处于连接/重连态时继续。"""
        try:
            if not self._session_intent_active():
                return
            if self.get_status() in [MqttConnectionStatus.CONNECTING, MqttConnectionStatus.RECONNECTING]:
                self._attempt_connect()
        except Exception as e:
            logger.error(f"重试连接失败: {e}，客户端ID: {self.client_id}", exc_info=True)
            try:
                self._update_status(MqttConnectionStatus.DISCONNECTED)
                self._schedule_backoff_reconnect()
            except Exception:
                pass
    
    def _schedule_backoff_reconnect(self):
        """在退避间隔后发起新一轮连接爆发（仅 user_wants_session 为真时；无总次数上限）。"""
        # 检查停止标志（解决竞态条件）
        if self._is_stopped():
            logger.debug(f"已停止，跳过退避重连调度，客户端ID: {self.client_id}")
            return
        
        if QThread.currentThread() != self.thread():
            self._request_on_gui(
                self.schedule_backoff_reconnect_requested,
                self._slot_schedule_backoff_reconnect,
            )
            return
        self._slot_schedule_backoff_reconnect()
    
    @pyqtSlot()
    def _slot_schedule_backoff_reconnect(self):
        """在退避间隔后发起新一轮连接爆发（仅 user_wants_session 为真时；无总次数上限）。"""
        # 检查停止标志（解决竞态条件）
        if self._is_stopped():
            logger.debug(f"已停止，跳过退避重连调度，客户端ID: {self.client_id}")
            return

        if not self._session_wants_reconnect():
            return
        if self.get_status() == MqttConnectionStatus.CONNECTED:
            return
        # 防重入保护：如果已经在本退避周期内调度过，直接跳过
        # （避免多 tab 共享连接池/Paho 快速断连重连 等场景下反复重启退避定时器导致振荡）
        if self._reconnect_scheduled:
            logger.debug(f"退避重连已在调度中，跳过重复请求，客户端ID: {self.client_id}")
            return

        self._reconnect_scheduled = True
        self._connect_initiator = "auto"
        try:
            if self.burst_retry_timer is not None:
                self.burst_retry_timer.stop()
        except (RuntimeError, AttributeError):
            pass
        
        delay_ms = int(self.reconnect_interval * 1000) + random.randint(0, 1000)
        cooldown_ms = int(max(0.0, self._broker_fault_until - time.time()) * 1000)
        delay_ms = max(delay_ms, cooldown_ms)
        self.reconnect_interval = min(self.reconnect_interval * 2, self.max_reconnect_interval)
        
        self._ensure_reconnect_timer()
        self.reconnect_timer.stop()
        self.reconnect_timer.start(delay_ms)
        
        if self.get_status() != MqttConnectionStatus.RECONNECTING:
            self.set_status(MqttConnectionStatus.RECONNECTING)
        logger.info(
            f"MQTT已安排退避重连，约 {delay_ms} ms 后发起新一轮尝试，"
            f"下一退避基数 {self.reconnect_interval}s，客户端ID: {self.client_id}"
        )
    
    @pyqtSlot()
    def _slot_backoff_attempt_connect(self):
        """退避结束：重置爆发计数并进入 CONNECTING 再尝试连接。"""
        self._reconnect_scheduled = False  # 清除防重入标志，允许下一轮调度
        if not self._session_wants_reconnect():
            return
        if self.get_status() == MqttConnectionStatus.CONNECTED:
            return
        if self._cooldown_remaining_sec() > 0:
            self._schedule_backoff_reconnect()
            return
        self.connect_attempts = 0
        self._update_status(MqttConnectionStatus.CONNECTING)
        self._attempt_connect()
    
    @pyqtSlot()
    def _slot_disconnect_and_maybe_reconnect(self):
        """由 Paho 线程经 invokeMethod 排队：置断开并按意图安排退避重连（单一入口）。"""
        try:
            self._update_status(MqttConnectionStatus.DISCONNECTED)
            if self._session_wants_reconnect():
                self._schedule_backoff_reconnect()
        except Exception as e:
            logger.error(f"处理连接失败/错误恢复失败: {e}，客户端ID: {self.client_id}", exc_info=True)
    
    @pyqtSlot()
    def _slot_on_broker_disconnect(self):
        """Broker/网络断开回调排队到 GUI：更新状态并按意图退避重连。"""
        try:
            # 检查停止标志：如果已停止，直接返回（解决竞态条件）
            if self._is_stopped():
                logger.debug(f"已停止，跳过断开回调处理，客户端ID: {self.client_id}")
                return

            self.stop_timers_signal.emit()
            self.connection_start_time = None

            # 统一状态去重（合并原两处相同判断）
            if self.get_status() != MqttConnectionStatus.DISCONNECTED:
                self._update_status(MqttConnectionStatus.DISCONNECTED)

            if not self._session_wants_reconnect():
                return

            self._schedule_backoff_reconnect()
        except Exception as e:
            logger.error(f"处理 broker 断开失败: {e}，客户端ID: {self.client_id}", exc_info=True)
    
    def _stop_timers_slot(self):
        """
        在主线程中停止 connect_timer（爆发退避由 disconnect/cleanup 显式取消）
        """
        try:
            if hasattr(self, 'connect_timer') and self.connect_timer is not None:
                try:
                    self.connect_timer.stop()
                except RuntimeError:
                    pass
        except RuntimeError:
            pass
    
    def _stop_reconnect(self):
        """清除防重入标志并停止退避/爆发重试定时器。"""
        self._reconnect_scheduled = False
        self._cancel_pending_retries()
        logger.debug(f"MQTT已停止退避/爆发重试定时器，客户端ID: {self.client_id}")

    def _begin_shutdown(self):
        """关闭前置序列：设置停止标志、清除意图、停止所有定时器（disconnect/cleanup 共用）。"""
        self._set_stop_flag()
        self._reconnect_scheduled = False
        self.user_wants_session = False
        self.is_manual_disconnect = True
        self._paho_loop_running = False
        self._cancel_all_timers()
        self._stop_reconnect()

    def _detach_and_release_paho(self, *, synchronous: bool = False) -> None:
        """Detach Paho client and tear it down off the GUI thread when possible."""
        if self._paho_release_started:
            return
        client = getattr(self, "client", None)
        if client is None:
            return
        self._paho_release_started = True

        if hasattr(self, "publish_queue") and self.publish_queue:
            try:
                self.publish_queue.set_client(None)
            except Exception:
                pass

        self.client = None

        from utils.mqtt.paho_teardown import (
            release_paho_client_async,
            release_paho_client_blocking,
        )
        from utils.qt_main_thread import is_main_thread

        if synchronous or not is_main_thread():
            release_paho_client_blocking(client)
        else:
            release_paho_client_async(client)
    
    def disconnect(self):
        """
        断开MQTT连接
        """
        # 关闭前置序列：设置停止标志、清除意图、停止所有定时器
        self._begin_shutdown()

        # 断开客户端连接
        if self._pool_session:
            try:
                if self.publish_queue:
                    self.publish_queue.set_client(None)
                self._pool_session.update_wants_session(self.client_id, False)
                global_connection_pool.release(self.client_id, self.config)
            except Exception as e:
                logger.error(f"释放 MQTT 连接池 lease 失败: {e}，客户端ID: {self.client_id}")
            finally:
                self._pool_session = None
                self.client = None
        elif self.client:
            try:
                self._detach_and_release_paho()
            except Exception as e:
                logger.error(f"断开MQTT客户端失败: {e}，客户端ID: {self.client_id}")
        
        # 更新状态为断开
        self._update_status(MqttConnectionStatus.DISCONNECTED)
    
    def _on_connect(self, client, _, flags, rc):
        """
        MQTT连接回调
        """
        try:
            # 检查停止标志：如果已停止，跳过连接处理（解决清理时的竞态条件）
            if self._is_stopped():
                logger.debug(f"已停止，跳过连接回调处理，客户端ID: {self.client_id}")
                return

            self._connect_wire_pending = False
            # 停止连接超时计时器（通过信号在主线程中执行）
            self.stop_timers_signal.emit()
            
            if rc == 0:
                if not self._session_intent_active():
                    logger.warning(
                        f"忽略非预期 on_connect(rc=0)，主动断开，"
                        f"user_wants={self.user_wants_session}，"
                        f"manual={self.is_manual_disconnect}，客户端ID: {self.client_id}"
                    )
                    self._reject_unwanted_paho_session(client)
                    return
                logger.info(f"MQTT连接成功: {self.client_id}")
                self._request_on_gui(
                    self.connect_success_requested,
                    self._slot_on_connect_success,
                )
            else:
                logger.error(f"MQTT连接失败，错误代码: {rc}，客户端ID: {self.client_id}")
                self._request_on_gui(
                    self.deferred_connect_failure_requested,
                    self._slot_deferred_handle_connect_failure,
                )
        except Exception as e:
            logger.error(f"MQTT连接回调处理失败: {e}，客户端ID: {self.client_id}", exc_info=True)
            # 仅在连接实际失败时（rc != 0）才触发断连重连，
            # 避免连接成功但回调处理异常时错误地进入重连振荡
            if rc != 0:
                self._request_on_gui(
                    self.disconnect_and_reconnect_requested,
                    self._slot_disconnect_and_maybe_reconnect,
                )

    @pyqtSlot()
    def _slot_on_connect_success(self):
        """在 GUI 线程完成连接成功后的状态与定时器清理（Paho on_connect 可能在网络线程）。"""
        try:
            # 检查停止标志：如果已停止，跳过连接成功处理（解决清理时的竞态条件）
            if self._is_stopped():
                logger.debug(f"已停止，跳过连接成功处理，客户端ID: {self.client_id}")
                return

            if not self._session_intent_active():
                logger.warning(
                    f"连接成功回调时会话意图已失效，跳过初始化，客户端ID: {self.client_id}"
                )
                self._reject_unwanted_paho_session(getattr(self, "client", None))
                return
            
            self.connection_start_time = time.time()
            self.reconnect_interval = 1
            self._broker_fault_until = 0.0
            self._stop_reconnect()
            self.reset_counts()
            self._update_status(MqttConnectionStatus.CONNECTED)
            if self.client and self.publish_queue:
                try:
                    self.publish_queue.set_client(self.client)
                    logger.info(
                        f"重连后已恢复 publish 队列绑定，客户端ID: {self.client_id}"
                    )
                except Exception as e:
                    logger.warning(
                        f"重连后恢复 publish 队列绑定失败: {e}，"
                        f"客户端ID: {self.client_id}"
                    )
            self.connected.emit(self.client_id)
        except Exception as e:
            logger.error(f"连接成功后续处理失败: {e}，客户端ID: {self.client_id}", exc_info=True)
    
    def _on_disconnect(self, client, _, rc):
        """
        MQTT断开连接回调（可能在 Paho 网络线程；排队到 GUI 再改状态/调度）
        """
        try:
            # 检查停止标志：如果已停止，跳过断开回调处理（解决清理时的竞态条件）
            if self._is_stopped():
                logger.debug(f"已停止，跳过断开回调处理，客户端ID: {self.client_id}")
                return
            
            disconnect_reason = ""
            if rc == 0:
                disconnect_reason = "正常断开"
            elif rc == 1:
                disconnect_reason = "协议错误"
            elif rc == 2:
                disconnect_reason = "无效的客户端ID"
            elif rc == 3:
                disconnect_reason = "服务器不可用"
            elif rc == 4:
                disconnect_reason = "错误的用户名或密码"
            elif rc == 5:
                disconnect_reason = "未授权"
            else:
                disconnect_reason = f"其他错误 ({rc})"
            
            logger.info(f"MQTT断开连接，客户端ID: {self.client_id}，错误代码: {rc}，原因: {disconnect_reason}")

            if rc != 0:
                self._log_disconnect_session_summary(rc)

            if rc != 0 and self.user_wants_session and not self.is_manual_disconnect:
                self._handle_broker_fault_disconnect(client, rc)

            # 对 Unexpected Disconnect (rc > 5) 记录额外诊断信息
            if rc > 5:
                logger.warning(
                    f"MQTT Unexpected Disconnect (rc={rc})，连接意外丢失。"
                    f"常见原因: 报文过大/速率限制/协议错误/keepalive超时。"
                    f"已禁止 Paho 内置自动重连。客户端ID: {self.client_id}"
                )
            
            self._request_on_gui(
                self.broker_disconnect_requested,
                self._slot_on_broker_disconnect,
            )
        except Exception as e:
            logger.error(f"MQTT断开连接回调处理失败: {e}，客户端ID: {self.client_id}", exc_info=True)
            self._request_on_gui(
                self.broker_disconnect_requested,
                self._slot_on_broker_disconnect,
            )
    
    def _on_log(self, client, _, __, _buf):
        """
        MQTT日志回调
        """
        pass
    
    def _update_status(self, status):
        """
        更新连接状态并发送信号
        """
        try:
            if self.get_status() == status:
                return
                
            self.get_status()
            # 使用父类的set_status方法更新状态
            self.set_status(status)
            
            # 根据状态变化执行相应操作
            if status == MqttConnectionStatus.CONNECTED:
                # 连接成功，停止重连定时器（reconnect_interval 由 _slot_on_connect_success 重置）
                self._stop_reconnect()
            elif status == MqttConnectionStatus.DISCONNECTED:
                # 自动重连改由 _handle_connect_failure / _slot_disconnect_and_maybe_reconnect /
                # _slot_on_broker_disconnect 显式调用 _schedule_backoff_reconnect，避免重复启动
                pass
        except Exception as e:
            logger.error(f"MQTT状态更新失败: {e}，客户端ID: {self.client_id}", exc_info=True)
            # 确保状态至少被设置为DISCONNECTED，避免程序处于不一致状态
            self.set_status(MqttConnectionStatus.DISCONNECTED)
            if self._should_reconnect():
                self._schedule_backoff_reconnect()
    
    def update_config(self, config):
        """
        更新MQTT配置
        """
        logger.info(f"更新MQTT连接管理器配置，客户端ID: {self.object_id}")

        # 更新配置
        self.config = config

        # 如果正在连接或重连，延迟应用配置变更而非立即断连重连（避免重连振荡）
        if self.get_status() in [MqttConnectionStatus.CONNECTING, MqttConnectionStatus.RECONNECTING]:
            logger.info(
                f"配置变化延迟应用（当前状态: {self.get_status()}），"
                f"客户端ID: {self.object_id}"
            )
            # 延迟执行：等当前连接周期自然完成后再判断是否需要重连
            def _deferred_config_apply():
                try:
                    # 仅在仍未连接成功时才尝试重新连接
                    if self.get_status() not in [MqttConnectionStatus.CONNECTED]:
                        logger.info(f"延迟配置应用：发起重连，客户端ID: {self.object_id}")
                        self.connect()
                except Exception as e:
                    logger.error(f"延迟配置应用失败: {e}，客户端ID: {self.object_id}", exc_info=True)
            QTimer.singleShot(2000, _deferred_config_apply)
            return

        logger.info(f"MQTT连接管理器配置更新完成，客户端ID: {self.object_id}")
    
    def get_client(self):
        """
        获取MQTT客户端实例
        """
        return self.client
    
    def get_status(self):
        return self._status
    
    def get_connection_duration(self):
        """
        获取当前连接时长（秒）
        """
        if self.connection_start_time and self.get_status() == MqttConnectionStatus.CONNECTED:
            return int(time.time() - self.connection_start_time)
        return super().get_connection_duration()
    
    def increment_received_count(self):
        """线程安全地增加接收计数（Phase 2 入站 Worker 池调用）。"""
        with self._received_count_lock:
            self.received_count += 1

    def get_received_count(self):
        """
        获取已接收消息计数
        """
        with self._received_count_lock:
            return self.received_count
    
    def reset_counts(self):
        """
        重置消息计数
        """
        with self._received_count_lock:
            self.received_count = 0
    
    def cleanup(self):
        """
        清理所有资源
        """
        try:
            logger.info(f"开始清理MQTT连接管理器资源，客户端ID: {self.client_id}")

            # 关闭前置序列：设置停止标志、清除意图、停止所有定时器
            self._begin_shutdown()

            # 断开所有信号连接
            try:
                if hasattr(self, 'stop_timers_signal'):
                    self.stop_timers_signal.disconnect()
            except TypeError:
                pass
            
            # 断开客户端连接
            if hasattr(self, 'publish_queue') and self.publish_queue:
                try:
                    self.publish_queue.close()
                except Exception as pq_e:
                    logger.error(f"关闭 MQTT publish 队列失败: {pq_e}")
                finally:
                    self.publish_queue = None

            if self._pool_session:
                try:
                    global_connection_pool.release(self.client_id, self.config)
                except Exception:
                    pass
                self._pool_session = None

            if hasattr(self, 'client') and self.client:
                try:
                    self._detach_and_release_paho()
                except Exception as client_e:
                    logger.error(f"断开MQTT客户端失败: {client_e}")
            
            # 重置连接时间
            self.connection_start_time = None
            
            # 重置状态
            self.set_status(MqttConnectionStatus.DISCONNECTED)
            
            # 调用父类的cleanup方法
            super().cleanup()
            
            logger.info(f"MQTT连接管理器资源清理完成")
        except Exception as e:
            logger.error(f"清理MQTT连接管理器资源失败: {e}", exc_info=True)
