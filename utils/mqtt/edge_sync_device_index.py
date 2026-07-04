"""EdgeSync device DB file lookup by devKey/devSn."""

from utils.logger import global_logger
from utils.tab_device_paths import get_logical_device_path
from utils.tab_device_service import TabDeviceService


def find_file_by_attribute(attribute_value, client_id, attribute_name='devKey'):
    try:
        attribute_value = str(attribute_value or "").strip()
        if not attribute_value:
            return None

        TabDeviceService.ensure_tab_ready(client_id)
        if attribute_name == 'devKey':
            file_name = TabDeviceService.find_by_dev_key(client_id, attribute_value)
        else:
            file_name = TabDeviceService.find_file_name_by_dev_sn(client_id, attribute_value)
        if file_name:
            file_path = get_logical_device_path(client_id, file_name)
            global_logger.info(
                f"找到设备 {attribute_value} 对应的文件: {file_path}，客户端ID: {client_id}"
            )
            return file_path

        global_logger.warning(f"未找到设备 {attribute_value} 对应的文件，客户端ID: {client_id}")
        return None

    except Exception as e:
        global_logger.error(
            f"查找文件时发生异常: {e}，设备: {attribute_value}，客户端ID: {client_id}",
            exc_info=True,
        )
        return None


def find_file_by_dev_key(device_key, client_id):
    return find_file_by_attribute(device_key, client_id, 'devKey')


def find_file_by_dev_sn(dev_sn, client_id):
    return find_file_by_attribute(dev_sn, client_id, 'devSn')
