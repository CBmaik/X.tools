import os
import uuid
from collections import OrderedDict
from utils.config_manager import global_config_manager
from utils.logger import global_logger
from utils.sync_config_helper import get_first_loop_period_ms
from utils.mqtt_engine.performance_config import file_reader_cache_max

class FileReader:
    """
    文件读取器，负责从文件中读取MQTT消息数据
    - DB 文件处理
    - 文件存在性检查
    - 禁用文件检查
    - 文件数据缓存（避免重复I/O）
    """
    
    # 类级别 LRU 缓存，所有实例共享；键为 file_path 或 (tab_title, file_name)
    _cache: OrderedDict = OrderedDict()

    @classmethod
    def _cache_key(cls, file_path, tab_title=None):
        if tab_title:
            from utils.tab_device_paths import resolve_file_name_from_path
            file_name = resolve_file_name_from_path(file_path)
            if file_name:
                return (str(tab_title), str(file_name))
        return file_path

    @classmethod
    def get_cached_data(cls, file_path, tab_title=None):
        """
        获取缓存的文件数据
        
        Args:
            file_path: 文件完整路径
            
        Returns:
            tuple: (data, is_from_cache) 或 (None, False)
        """
        cache_key = cls._cache_key(file_path, tab_title)
        try:
            from utils.tab_device_paths import resolve_file_name_from_path
            from utils.tab_device_service import TabDeviceService

            if tab_title:
                file_name = resolve_file_name_from_path(file_path)
                if file_name:
                    logical_mtime = TabDeviceService.get_device_mtime(tab_title, file_name)
                    if logical_mtime is not None:
                        current_mtime_ns = int(logical_mtime * 1e9)
                        cached = cls._cache.get(cache_key)
                        if cached is not None:
                            if len(cached) == 3:
                                cached_mtime_ns, cached_size, cached_data = cached
                            else:
                                cached_mtime, cached_data = cached[0], cached[1]
                                cached_mtime_ns = int(cached_mtime * 1e9)
                            if cached_mtime_ns == current_mtime_ns:
                                cls._cache.move_to_end(cache_key)
                                return cached_data, True
                        return None, False
                    if TabDeviceService.device_exists(tab_title, file_name):
                        return None, False
        except Exception:
            pass

        try:
            st = os.stat(file_path)
            current_mtime_ns = getattr(st, 'st_mtime_ns', int(st.st_mtime * 1e9))
            current_size = st.st_size
        except OSError:
            return None, False
        
        cached = cls._cache.get(cache_key)
        if cached is not None:
            if len(cached) == 3:
                cached_mtime_ns, cached_size, cached_data = cached
            else:
                cached_mtime, cached_data = cached[0], cached[1]
                cached_mtime_ns = int(cached_mtime * 1e9)
                cached_size = -1
            if cached_mtime_ns == current_mtime_ns and cached_size == current_size:
                cls._cache.move_to_end(cache_key)
                return cached_data, True
        
        return None, False
    
    def __init__(self, config=None):
        self.config = config if config else {}

    @classmethod
    def set_cache(cls, file_path, data, tab_title=None):
        """设置文件数据到缓存"""
        cache_key = cls._cache_key(file_path, tab_title)
        try:
            from utils.tab_device_paths import resolve_file_name_from_path
            from utils.tab_device_service import TabDeviceService

            if tab_title:
                file_name = resolve_file_name_from_path(file_path)
                if file_name:
                    logical_mtime = TabDeviceService.get_device_mtime(tab_title, file_name)
                    if logical_mtime is not None:
                        mtime_ns = int(logical_mtime * 1e9)
                        cls._cache[cache_key] = (mtime_ns, 0, data)
                        cls._cache.move_to_end(cache_key)
                        cls.enforce_cache_limit()
                        return
                    if TabDeviceService.device_exists(tab_title, file_name):
                        cls._cache[cache_key] = (0, 0, data)
                        cls._cache.move_to_end(cache_key)
                        cls.enforce_cache_limit()
                        return
            st = os.stat(file_path)
            mtime_ns = getattr(st, 'st_mtime_ns', int(st.st_mtime * 1e9))
            cls._cache[cache_key] = (mtime_ns, st.st_size, data)
            cls._cache.move_to_end(cache_key)
            cls.enforce_cache_limit()
        except OSError:
            pass

    @classmethod
    def enforce_cache_limit(cls) -> int:
        """裁剪 LRU 缓存至配置上限，返回移除条目数。"""
        limit = file_reader_cache_max()
        removed = 0
        while len(cls._cache) > limit:
            cls._cache.popitem(last=False)
            removed += 1
        return removed
    
    @classmethod
    def invalidate_cache(cls, file_path=None, tab_title=None):
        """
        使缓存失效

        Args:
            file_path: 指定文件路径，为None则清空全部
            tab_title: 页签标题（per_tab 模式下用于复合键）
        """
        if file_path:
            cache_key = cls._cache_key(file_path, tab_title)
            cls._cache.pop(cache_key, None)
            if cache_key != file_path:
                cls._cache.pop(file_path, None)
        else:
            cls._cache.clear()

    @staticmethod
    def _heal_device_info(file_path: str, dev_key: str, tab_title: str | None = None) -> None:
        """将推断的 devKey 写回设备记录（单 DB 模式）。"""
        try:
            from utils.tab_device_paths import resolve_file_name_from_path
            from utils.tab_device_service import TabDeviceService

            file_name = resolve_file_name_from_path(file_path)
            if not file_name:
                return
            tab = tab_title
            if not tab:
                from utils.mqtt.device_source_sync import resolve_tab_title_from_device_path
                tab = resolve_tab_title_from_device_path(file_path)
            if not tab:
                return
            TabDeviceService.update_device_info(tab, file_name, file_name, dev_key, "")
        except Exception as exc:
            global_logger.warning(f"dev_key 自愈写入失败（不影响报文发送）: {exc}")
    
    @staticmethod
    def _append_at_prefixed_readonly_points(
        points_data, dev_points, target_point_keys, period_group_ms=None
    ):
        """周期子集发布（target_point_keys 非空）时并入 @ 前缀只读系统测点，与主循环去重。

        仅当系统测点的首个 loop 周期与当前周期组 period_group_ms 一致时才并入，避免短周期组
        发布时把 @online_status 等长周期测点绑在每条报文上导致「发布时间」异常高频刷新。
        """
        if target_point_keys is None or not points_data:
            return
        included = {p.get('key', '') for p in dev_points}
        for point_data in points_data:
            read_write = point_data.get('readWrite', '').strip().lower()
            if read_write == 'w':
                continue
            point_key = point_data.get('key', '')
            if not point_key.startswith('@'):
                continue
            if point_key in included:
                continue
            # 子集发布必须带周期组，否则无法判断 @ 测点是否属于本 tick；一律不并入以免误绑短周期
            if period_group_ms is None:
                continue
            point_loop_ms = get_first_loop_period_ms(point_data)
            if point_loop_ms != period_group_ms:
                continue
            dev_points.append({
                'key': point_key,
                'val': point_data.get('val', ''),
                'ts': 0
            })
            included.add(point_key)

    def get_message_from_file(self, file_path, tab_title, target_point_keys=None, period_group_ms=None):
        """
        从文件中读取消息数据
        
        Args:
            file_path: 文件路径
            tab_title: 页签标题
            target_point_keys: 可选，只组装指定key的测点子集
            period_group_ms: 可选，当前自动模式周期组毫秒数；子集发布时用于过滤 @ 系统测点并入条件
            
        Returns:
            dict: 消息数据结构，或None如果文件不存在或处理失败
        """
        # 检查文件路径是否为空
        if not file_path:
            global_logger.warning("文件路径为空，跳过处理")
            return None
        
        try:
            from utils.tab_device_listing import device_path_exists

            if not device_path_exists(file_path):
                global_logger.warning(f"设备不存在，跳过处理: {file_path}")
                return None

            filename = os.path.basename(file_path)

            from utils.disabled_files_store import is_file_disabled

            if is_file_disabled(tab_title, filename):
                return None

            ext = os.path.splitext(file_path)[1].lower()

            if ext == '.db':
                file_data, from_cache = self.get_cached_data(file_path, tab_title=tab_title)

                if not from_cache and file_data is None:
                    from utils.file_handler import global_file_handler
                    file_data = global_file_handler.read_file(file_path)

                    if file_data:
                        self.set_cache(file_path, file_data, tab_title=tab_title)

                if not file_data:
                    global_logger.warning(f"读取DB文件失败: {file_path}")
                    return None

                message_copy = {
                    "msgId": str(uuid.uuid4()),
                    "ts": 0,
                    "opt": 1,
                    "ver": "1.0",
                    "data": {
                        "devs": []
                    }
                }

                dev_key = file_data.get('devKey', '')
                _devkey_from_fallback = False

                if not dev_key:
                    name_without_ext = os.path.splitext(filename)[0]
                    if name_without_ext and name_without_ext != 'messagebody':
                        dev_key = name_without_ext
                        _devkey_from_fallback = True
                        global_logger.info(
                            f"devKey 为空，从文件名推断: '{dev_key}' <- {filename}"
                        )

                points_data = file_data.get('points', [])

                if dev_key:
                    dev = {
                        "devKey": dev_key,
                        "points": []
                    }

                    for point_data in points_data:
                        read_write = point_data.get('readWrite', '').strip().lower()
                        if read_write == 'w':
                            continue
                        if target_point_keys is not None:
                            point_key = point_data.get('key', '')
                            if point_key not in target_point_keys:
                                continue
                        point = {
                            "key": point_data.get('key', ''),
                            "val": point_data.get('val', ''),
                            "ts": 0
                        }
                        dev['points'].append(point)

                    self._append_at_prefixed_readonly_points(
                        points_data, dev['points'], target_point_keys, period_group_ms
                    )

                    message_copy['data']['devs'].append(dev)

                    if _devkey_from_fallback and dev['points']:
                        self._heal_device_info(file_path, dev_key, tab_title)

                elif points_data:
                    fallback_dev = {"devKey": "_unknown", "points": []}
                    for point_data in points_data:
                        read_write = point_data.get('readWrite', '').strip().lower()
                        if read_write == 'w':
                            continue
                        if target_point_keys is not None:
                            point_key = point_data.get('key', '')
                            if point_key not in target_point_keys:
                                continue
                        fallback_dev['points'].append({
                            "key": point_data.get('key', ''),
                            "val": point_data.get('val', ''),
                            "ts": 0,
                        })
                    if fallback_dev['points']:
                        message_copy['data']['devs'].append(fallback_dev)
                        global_logger.warning(
                            f"使用匿名设备(_unknown)发送报文，文件: {filename}，"
                            f"请检查设备 dev_key"
                        )

                return message_copy
            else:
                global_logger.warning(f"不支持的文件类型: {file_path}")
                return None
        except PermissionError as e:
            global_logger.error(f"无权限读取文件: {file_path}, 错误: {e}")
        except Exception as e:
            global_logger.error(f"从文件读取消息失败: {file_path}, 错误: {e}")
        
        return None
