from PyQt6.QtCore import QObject, pyqtSignal

from utils.logger import global_logger
from utils.mqtt.edge_sync_gateway_ops import ensure_opt8_gateway_db
from utils.mqtt.edge_sync_list_ops import download_edge_sync_list_file, opt8_tab_lock


class MqttEdgeSyncHandler(QObject):
    """MQTT EdgeSync 编排：opt=8 网关确保 + 设备列表下载。"""

    file_list_updated = pyqtSignal(str, bool, bool)
    # tab_title, card_tuples, job_id
    devices_created = pyqtSignal(str, list, object)

    def __init__(self):
        super().__init__()

    def handle_edge_sync_files(self, message, client_id):
        """
        处理 EdgeSync 文件下载。

        Returns:
            list or None: 含 type=EdgeSync 的 dev 的 devKey 列表；非 opt=8 或无有效 devKey 时为 None。
        """
        # per-tab 串行：覆盖 gateway ensure + 下载 + 设备循环，
        # 防止并发 opt=8 任务在同页签 devices.db 上重复创建设备。
        with opt8_tab_lock(client_id):
            try:
                if message.get('opt', 0) != 8:
                    return None

                devs = message.get('data', {}).get('devs', [])
                if not devs:
                    global_logger.debug(f"消息中无devs字段，跳过EdgeSync文件处理，客户端ID: {client_id}")
                    return None

                ensure_opt8_gateway_db(self, client_id, devs)

                ack_dev_keys = []
                seen_dev_keys = set()

                for dev in devs:
                    if not isinstance(dev, dict):
                        continue
                    files = dev.get('files', [])
                    if not files:
                        continue

                    for file_info in files:
                        if file_info.get('type', '') != 'EdgeSync':
                            continue
                        dk = dev.get('devKey')
                        if dk is not None and dk != '':
                            dk = str(dk).strip()
                            if dk and dk not in seen_dev_keys:
                                seen_dev_keys.add(dk)
                                ack_dev_keys.append(dk)
                        file_path = file_info.get('path', '')
                        if file_path:
                            global_logger.info(
                                f"发现EdgeSync文件，开始下载: {file_path}，客户端ID: {client_id}"
                            )
                            download_edge_sync_list_file(self, file_path, file_info, client_id)
                        else:
                            global_logger.warning(
                                f"EdgeSync文件路径为空，跳过下载，文件信息: {file_info}，客户端ID: {client_id}"
                            )

                return ack_dev_keys if ack_dev_keys else None
            except Exception as e:
                global_logger.error(f"处理EdgeSync文件失败: {e}，客户端ID: {client_id}", exc_info=True)
                return None
