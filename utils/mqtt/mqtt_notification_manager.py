import time
from PyQt6.QtCore import pyqtSignal, QObject
from utils.logger import global_logger

# 延迟导入，避免循环导入
MqttMessagePopup = None

def _get_mqtt_message_popup():
    global MqttMessagePopup
    if MqttMessagePopup is None:
        from components.mqtt import MqttMessagePopup
    return MqttMessagePopup

class MqttNotificationManager(QObject):
    """
    MQTT通知管理器，负责通知显示
    - 悬浮提示显示
    - 弹窗提示显示
    """
    
    # 悬浮提示信号
    show_tooltip_signal = pyqtSignal(dict, str, dict)  # 参数：message, topic, matched_pair
    # 纯文本悬浮提示（主线程），用于配置类告警等场景
    plain_tooltip_signal = pyqtSignal(str, str)  # text, status
    
    def __init__(self, config=None, tooltip=None):
        super().__init__()
        self.config = config if config else {}
        # 悬浮提示相关配置
        self.tooltip_enabled = self.config.get('subscribe_tip_enabled', False)
        self.tooltip_type = self.config.get('subscribe_tip_type', 'tooltip')
        # 使用外部传递的tooltip实例，确保所有提示位置一致
        self.tooltip = tooltip
        # 连接信号到槽函数
        self.show_tooltip_signal.connect(self._show_tooltip_slot)
        self.plain_tooltip_signal.connect(self._show_plain_tooltip_slot)
        
        # 通知节流机制
        self.notification_history = {}  # 记录每个主题的最后通知时间
        from utils.runtime_tuning import notification_throttle_sec

        configured = self.config.get('notification_throttle_time')
        if isinstance(configured, (int, float)) and configured > 0:
            self.notification_throttle_time = float(configured)
        else:
            self.notification_throttle_time = notification_throttle_sec()
        # 验证节流时间的有效性
        if not isinstance(self.notification_throttle_time, (int, float)) or self.notification_throttle_time <= 0:
            self.notification_throttle_time = 1.0
        global_logger.info(f"初始化通知管理器，节流时间设置为: {self.notification_throttle_time}秒")
        
        # 不根据 tooltip 暂缺改写 subscribe_tip_enabled，避免与配置文件/UI 不一致；连接路径应传入 Tooltip
        if self.tooltip_enabled and self.tooltip_type == 'tooltip' and not self.tooltip:
            global_logger.debug(
                "订阅悬浮提示已启用但 tooltip 未传入；连接时传入主窗口 Tooltip 后即可显示"
            )
        elif self.tooltip_enabled and self.tooltip_type == 'tooltip' and self.tooltip:
            global_logger.debug("tooltip实例初始化成功")
    
    def _show_tooltip_slot(self, message, topic, matched_pair):
        """
        显示悬浮提示或弹窗槽函数（在主线程中执行）

        Args:
            message: 匹配的MQTT消息
            topic: 消息主题
            matched_pair: 匹配到的key-val对，格式为{"key": "xxx", "val": "xxx"}
        """
        try:
            # 检查是否是 opt=3 消息
            opt = message.get('opt', 0)
            data = message.get('data', {})
            
            # 构建提示内容
            if opt == 3:
                # 使用 data.service；网关报文可能仅在 data.gateway.service
                service_value = data.get('service', '')
                if not service_value:
                    gw = data.get('gateway')
                    if isinstance(gw, dict):
                        service_value = gw.get('service', '')
                if service_value:
                    title = f"服务通知: {service_value}"
                    tooltip_text = f"服务通知: {service_value}"
                else:
                    title = "服务通知"
                    tooltip_text = "收到服务通知"
            else:
                # 原有的匹配逻辑
                if not matched_pair:
                    global_logger.warning(f"matched_pair参数为空，无法显示提示，主题: {topic}")
                    return

                matched_key = matched_pair.get('key', '')
                matched_val = matched_pair.get('val', '')

                if matched_key and matched_val:
                    # 同时匹配key和val
                    title = f"{matched_key} : {matched_val}"
                    tooltip_text = f"{matched_key} : {matched_val}，接收成功"
                elif matched_key:
                    # 只匹配key
                    title = matched_key
                    tooltip_text = f"{matched_key}，接收成功"
                else:
                    # 只匹配val
                    title = matched_val
                    tooltip_text = f"{matched_val}，接收成功"

            # 验证提示文本
            if not tooltip_text or not isinstance(tooltip_text, str):
                global_logger.warning(f"提示文本为空或无效，无法显示提示，主题: {topic}")
                return

            # 根据提示类型显示不同的提示（增强异常处理和回退机制）
            if self.tooltip_type == "popup":
                # 显示弹窗提示，标题为key+val，内容为完整JSON消息，传递主题信息
                try:
                    global_logger.debug(f"显示弹窗提示，主题: {topic}, 标题: {title}")
                    popup_class = _get_mqtt_message_popup()
                    if popup_class:
                        # 确保弹窗展示整个 JSON 内容
                        popup_class.show_popup(title=title, content=message, topic=topic)
                    else:
                        global_logger.error("MqttMessagePopup类加载失败，无法显示弹窗")
                        # 回退到悬浮提示
                        self._fallback_to_tooltip(tooltip_text, topic, status="warning")
                except Exception as popup_error:
                    global_logger.error(f"显示弹窗失败: {popup_error}", exc_info=True)
                    # 弹窗显示失败，回退到悬浮提示
                    self._fallback_to_tooltip(tooltip_text, topic, status="warning")

            elif self.tooltip_type == "tooltip":
                # 验证tooltip实例
                if not self.tooltip:
                    global_logger.error(f"tooltip实例未初始化，无法显示悬浮提示，主题: {topic}")
                    return

                # 验证tooltip实例的方法
                if not hasattr(self.tooltip, 'show_tooltip') or not callable(getattr(self.tooltip, 'show_tooltip')):
                    global_logger.error(f"tooltip实例缺少show_tooltip方法，无法显示提示，主题: {topic}")
                    return

                # 使用现有悬浮提示组件显示提示，使用info状态（浅蓝色背景）
                try:
                    self.tooltip.show_tooltip(tooltip_text, status="info")
                    global_logger.debug(f"显示悬浮提示成功: {topic}, 提示内容: {tooltip_text}")
                except Exception as tooltip_error:
                    global_logger.error(f"调用tooltip.show_tooltip方法失败: {tooltip_error}", exc_info=True)
            else:
                global_logger.warning(f"无法显示提示，提示类型无效: {self.tooltip_type}")

        except Exception as e:
            global_logger.error(f"显示提示异常: {e}", exc_info=True)

    def _fallback_to_tooltip(self, text, topic, status="warning"):
        """
        回退到悬浮提示（当弹窗显示失败时使用）

        Args:
            text: 提示文本
            topic: 消息主题（用于日志）
            status: 传给 Tooltip 的状态
        """
        try:
            if self.tooltip and hasattr(self.tooltip, 'show_tooltip'):
                self.tooltip.show_tooltip(text, status=status)
                global_logger.debug(f"已回退到悬浮提示: {topic}")
            else:
                global_logger.warning(f"无法回退到悬浮提示（tooltip实例不可用）: {topic}")
        except Exception as fallback_error:
            global_logger.error(f"回退到悬浮提示也失败: {fallback_error}")

    def _show_plain_tooltip_slot(self, text, status):
        """在主线程显示纯文本悬浮提示（与订阅匹配提示共用 tooltip 与类型配置）。"""
        try:
            if not text or not isinstance(text, str):
                global_logger.warning("plain_tooltip 文本为空或无效，跳过显示")
                return

            if self.tooltip_type == "popup":
                try:
                    popup_class = _get_mqtt_message_popup()
                    if popup_class:
                        popup_class.show_popup(title="提示", content=text, topic="mqtt-plain-tip")
                    else:
                        self._fallback_to_tooltip(text, "mqtt-plain-tip", status=status)
                except Exception as popup_error:
                    global_logger.error(f"显示纯文本弹窗失败: {popup_error}", exc_info=True)
                    self._fallback_to_tooltip(text, "mqtt-plain-tip", status=status)
            elif self.tooltip_type == "tooltip":
                if not self.tooltip:
                    global_logger.error("tooltip实例未初始化，无法显示纯文本悬浮提示")
                    return
                if not hasattr(self.tooltip, "show_tooltip") or not callable(
                    getattr(self.tooltip, "show_tooltip")
                ):
                    global_logger.error("tooltip实例缺少show_tooltip方法，无法显示纯文本提示")
                    return
                self.tooltip.show_tooltip(text, status=status)
                global_logger.info(f"显示悬浮提示成功: mqtt-plain-tip, 提示内容: {text}")
            else:
                global_logger.warning(f"无法显示纯文本提示，提示类型无效: {self.tooltip_type}")
        except Exception as e:
            global_logger.error(f"显示纯文本提示异常: {e}", exc_info=True)

    def show_plain_tooltip(self, text, throttle_key=None, status="warning"):
        """
        显示与 MQTT 订阅提示一致的纯文本悬浮提示（从工作线程安全调用）。

        Args:
            text: 提示正文
            throttle_key: 节流键；与 show_notification 的 topic 一样参与节流，默认按文本哈希
            status: Tooltip 状态，默认 warning
        """
        try:
            if not text:
                global_logger.warning("show_plain_tooltip: text 为空")
                return
            if not self.tooltip_enabled:
                global_logger.debug("通知已禁用，跳过纯文本悬浮提示")
                return

            key = throttle_key if throttle_key else f"plain::{hash(text)}"
            current_time = time.time()
            last_notification_time = self.notification_history.get(key, 0)
            if current_time - last_notification_time < self.notification_throttle_time:
                time_since_last = current_time - last_notification_time
                global_logger.debug(
                    f"跳过纯文本提示，键: {key}，距上次 {time_since_last:.2f}s，"
                    f"不足 {self.notification_throttle_time} 秒"
                )
                return

            self.plain_tooltip_signal.emit(text, status)
            self.notification_history[key] = current_time
            global_logger.debug(f"纯文本提示已发送到主线程，键: {key}")
        except Exception as e:
            global_logger.error(f"发送纯文本悬浮提示失败: {e}", exc_info=True)

    def show_notification(self, message, topic, matched_pair):
        """
        显示通知（悬浮提示或弹窗），添加节流机制
        
        Args:
            message: 匹配的MQTT消息
            topic: 消息主题
            matched_pair: 匹配到的key-val对，格式为{"key": "xxx", "val": "xxx"}
        """
        try:
            # 验证参数
            if not topic:
                global_logger.warning("topic参数为空，无法显示通知")
                return
            
            if self.tooltip_enabled:
                global_logger.debug(f"准备显示通知，主题: {topic}, 提示类型: {self.tooltip_type}")
                
                # 通知节流逻辑：相同主题的通知在短时间内只显示一次
                current_time = time.time()
                last_notification_time = self.notification_history.get(topic, 0)
                
                # 检查是否超过节流时间
                if current_time - last_notification_time >= self.notification_throttle_time:
                    # 发送信号，在主线程中显示提示
                    self.show_tooltip_signal.emit(message, topic, matched_pair)
                    # 更新最后通知时间
                    self.notification_history[topic] = current_time
                    global_logger.debug(f"通知已发送到主线程，主题: {topic}")
                else:
                    # 跳过通知，记录日志
                    time_since_last = current_time - last_notification_time
                    global_logger.debug(f"跳过通知，主题: {topic}，距离上次通知时间 {time_since_last:.2f}秒，不足 {self.notification_throttle_time} 秒")
            else:
                global_logger.debug(f"通知已禁用，跳过显示，主题: {topic}")
        except Exception as e:
            global_logger.error(f"显示通知失败: {e}", exc_info=True)
    
    def update_config(self, new_config):
        """
        动态更新通知管理器配置（支持热更新）

        Args:
            new_config: 新的配置字典
        """
        try:
            if not new_config or not isinstance(new_config, dict):
                global_logger.warning("无效的配置参数，跳过更新")
                return

            # 更新启用状态
            self.tooltip_enabled = new_config.get('subscribe_tip_enabled', False)

            # 更新提示类型（白名单验证）
            new_tip_type = new_config.get('subscribe_tip_type', 'tooltip')
            if new_tip_type in ['tooltip', 'popup']:
                self.tooltip_type = new_tip_type
            else:
                global_logger.warning(f"无效的提示类型: {new_tip_type}，保持原值: {self.tooltip_type}")

            # 更新节流时间
            new_throttle_time = new_config.get('notification_throttle_time', 1.0)
            if isinstance(new_throttle_time, (int, float)) and new_throttle_time > 0:
                self.notification_throttle_time = new_throttle_time

            # 更新配置引用
            self.config = new_config

            # 不因 tooltip 暂缺关闭启用状态；未注入时 _show_tooltip_slot 会记录并跳过悬浮展示
            if self.tooltip_enabled and self.tooltip_type == 'tooltip' and not self.tooltip:
                global_logger.debug(
                    "通知管理器已更新：悬浮提示已启用但 tooltip 未绑定，注入 Tooltip 后即可显示"
                )

            global_logger.info(f"通知管理器配置已更新 - 启用: {self.tooltip_enabled}, 类型: {self.tooltip_type}")

        except Exception as e:
            global_logger.error(f"更新通知管理器配置失败: {e}", exc_info=True)

    def cleanup(self):
        """
        清理所有资源
        """
        try:
            global_logger.debug("开始清理通知管理器资源")
        except RuntimeError:
            return
        
        try:
            if hasattr(self, 'show_tooltip_signal') and self.show_tooltip_signal:
                try:
                    self.show_tooltip_signal.disconnect()
                except (TypeError, RuntimeError):
                    pass
                self.show_tooltip_signal = None
            if hasattr(self, 'plain_tooltip_signal') and self.plain_tooltip_signal:
                try:
                    self.plain_tooltip_signal.disconnect()
                except (TypeError, RuntimeError):
                    pass
                self.plain_tooltip_signal = None
        except RuntimeError:
            pass
        
        try:
            if hasattr(self, 'notification_history') and self.notification_history:
                self.notification_history.clear()
                self.notification_history = None
        except RuntimeError:
            pass
        
        try:
            self.tooltip = None
            self.config = None
        except RuntimeError:
            pass
        
        try:
            global_logger.debug("通知管理器资源清理完成")
        except RuntimeError:
            pass
