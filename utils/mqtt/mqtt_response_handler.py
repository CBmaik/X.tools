import time
from utils.logger import global_logger


class MqttResponseHandler:
    """
    MQTT 响应辅助：自组网 addDevAuto 等设备文件相关响应构建
    """

    def _get_device_info_from_files(self, tab_title):
        """
        从 Tab 设备库提取 addDevAuto 所需设备信息（单 DB 模式）。

        Args:
            tab_title: 页签标题（与 MessageBody 子目录名一致）

        Returns:
            list: 设备信息列表，元素含 devSn、param
        """
        try:
            from utils.tab_device_listing import list_tab_device_add_dev_auto_info

            tab_title = str(tab_title or "").strip()
            if not tab_title:
                global_logger.error("tab_title 为空，无法提取 addDevAuto 设备信息")
                return []

            device_info_list = list_tab_device_add_dev_auto_info(tab_title)
            if not device_info_list:
                global_logger.warning(
                    f"未找到可用于 addDevAuto 的设备信息，tab={tab_title}"
                )
            return device_info_list
        except Exception as e:
            global_logger.error(
                f"从设备库提取信息失败: {e}，tab={tab_title}", exc_info=True
            )
            return []

    def _build_add_dev_auto_response(self, received_message, device_info_list):
        """
        构建 addDevAuto 响应报文

        Args:
            received_message: 接收到的MQTT消息字典
            device_info_list: 设备信息列表

        Returns:
            dict: 构建好的响应报文
        """
        try:
            msgId = received_message.get('msgId', '')
            opt = 9
            ver = "1.0"
            ts = int(time.time() * 1000)

            devs = []
            for device_info in device_info_list:
                sn = device_info.get('devSn', '')
                dev = {
                    "devSn": sn,
                    "pid": sn[:8] if len(sn) >= 8 else sn,
                    "param": device_info.get('param', {})
                }
                devs.append(dev)

            return {
                "msgId": msgId,
                "ts": ts,
                "opt": opt,
                "ver": ver,
                "data": {
                    "oper": "addDevAuto",
                    "starter": "aiot",
                    "rCode": "0",
                    "devs": devs
                }
            }
        except Exception as e:
            global_logger.error(f"构建addDevAuto响应报文失败: {e}")
            return None

    def _build_opt8_edgesync_ack(self, received_message, dev_keys_ordered):
        """
        构建 opt=8 且含 EdgeSync 文件时的订阅应答报文（与协议示例一致）。

        Args:
            received_message: 接收到的 MQTT 消息字典
            dev_keys_ordered: 含 EdgeSync 的 dev 的 devKey 列表（已去重、顺序为 devs 首次出现顺序）

        Returns:
            dict | None: 应答报文；dev_keys 为空时返回 None
        """
        try:
            if not dev_keys_ordered:
                return None
            msg_id = received_message.get('msgId', '')
            ts = int(time.time() * 1000)
            ver = received_message.get('ver', '1.0') or '1.0'
            devs = []
            for dk in dev_keys_ordered:
                devs.append({
                    'devKey': str(dk),
                    'result': '',
                    'resultCode': 0,
                })
            return {
                'msgId': msg_id,
                'ts': ts,
                'opt': 8,
                'ver': ver,
                'data': {
                    'devs': devs,
                },
            }
        except Exception as e:
            global_logger.error(f"构建 opt=8 EdgeSync 应答报文失败: {e}")
            return None
