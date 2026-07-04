import json
import os
from utils.logger import global_logger

import time

class FileInfoCache:
    """文件信息缓存管理器 - 优化版：支持定时清理和动态容量调整"""
    
    def __init__(self):
        self._cache = {}

        self._cache_limit = 800
        self._cache_limit_calculated = False

        self._cache_expiry = 1800

        self._last_cleanup_time = time.time()
        self._cleanup_interval = 300

        self._mtime_cache = {}
        self._mtime_cache_max_size = 500

        self._access_frequency = {}  # 访问频率统计
        self._last_bulk_mode_time = 0  # 批量模式时间戳
        self._is_bulk_mode = False  # 批量模式标志
        self._access_freq_max_size = 1000

        self._disk_entries = {}
        self._disk_cache_loaded = False
        self._disk_cache_dirty = False
        self._disk_cache_filename = "file_info_cache.json"

        try:
            from utils.memory_monitor import global_memory_monitor
            self._memory_monitor = global_memory_monitor
            self._memory_monitor.on_cleanup(self.clear_all_cache)
        except Exception:
            self._memory_monitor = None

    def enter_bulk_mode(self):
        """进入批量加载模式（延长缓存TTL，减少I/O）"""
        self._is_bulk_mode = True
        self._last_bulk_mode_time = time.time()
        self._ensure_disk_cache_loaded()

    def exit_bulk_mode(self):
        """退出批量加载模式"""
        self._is_bulk_mode = False
        self._last_bulk_mode_time = time.time()
        self._flush_disk_cache_if_dirty()

    @staticmethod
    def _disk_entry_key(tab_title, file_path):
        return f"{tab_title}|{os.path.basename(file_path)}"

    def _disk_cache_path(self):
        from utils.path_manager import global_path_manager
        return os.path.join(global_path_manager.get_config_path(), self._disk_cache_filename)

    def _ensure_disk_cache_loaded(self):
        if self._disk_cache_loaded:
            return
        self._disk_cache_loaded = True
        path = self._disk_cache_path()
        if not os.path.isfile(path):
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            if isinstance(payload, dict) and isinstance(payload.get("entries"), dict):
                self._disk_entries = payload["entries"]
                global_logger.debug(f"已加载磁盘文件元数据缓存: {len(self._disk_entries)} 条")
        except Exception as e:
            global_logger.warning(f"加载磁盘文件元数据缓存失败: {e}")

    def _flush_disk_cache_if_dirty(self):
        if not self._disk_cache_dirty:
            return
        path = self._disk_cache_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            payload = {"version": 1, "entries": self._disk_entries}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
            self._disk_cache_dirty = False
            global_logger.debug(f"已保存磁盘文件元数据缓存: {len(self._disk_entries)} 条")
        except Exception as e:
            global_logger.warning(f"保存磁盘文件元数据缓存失败: {e}")

    def _remove_disk_entry(self, tab_title, file_path):
        key = self._disk_entry_key(tab_title, file_path)
        if key in self._disk_entries:
            del self._disk_entries[key]
            self._disk_cache_dirty = True

    def _try_disk_cache(self, tab_title, file_path, known_mtime=None):
        self._ensure_disk_cache_loaded()
        key = self._disk_entry_key(tab_title, file_path)
        entry = self._disk_entries.get(key)
        if not entry or not isinstance(entry.get("info"), list):
            return None

        file_mtime = known_mtime
        if file_mtime is None:
            file_mtime = self._resolve_file_mtime(tab_title, file_path)
        if file_mtime is None or abs(float(entry.get("mtime", 0)) - float(file_mtime)) >= 0.1:
            return None

        info = entry["info"]
        if len(info) < 7:
            return None
        return tuple(info[:7])

    def _write_disk_entry(self, tab_title, file_path, last_modified, file_info_tuple):
        key = self._disk_entry_key(tab_title, file_path)
        self._disk_entries[key] = {
            "mtime": float(last_modified),
            "info": list(file_info_tuple[:7]),
        }
        self._disk_cache_dirty = True

    def _cleanup_access_frequency(self):
        """清理访问频率统计（保留高频+近期访问，删除低频+陈旧）"""
        if len(self._access_frequency) <= self._access_freq_max_size * 0.7:
            return

        current_time = time.time()
        
        scored_items = []
        for path, freq in self._access_frequency.items():
            mtime_info = self._mtime_cache.get(path)
            last_access = mtime_info[1] if mtime_info else current_time
            age = current_time - last_access
            decay = max(0.1, 1.0 - age / 7200)  # 2小时半衰期，最低保留10%
            score = freq * decay
            scored_items.append((score, path))

        scored_items.sort(key=lambda x: x[0], reverse=True)
        keep_count = int(self._access_freq_max_size * 0.7)
        to_keep = {item[1] for item in scored_items[:keep_count]}
        to_remove = [k for k in self._access_frequency if k not in to_keep]

        for key in to_remove:
            del self._access_frequency[key]

        if to_remove:
            global_logger.debug(f"清理访问频率统计: 删除{len(to_remove)}条记录（含时间衰减）")
    
    def _calculate_optimal_cache_limit(self):
        """根据系统可用内存动态计算最优缓存容量"""
        try:
            import psutil
            available_mem_gb = psutil.virtual_memory().available / (1024**3)
            
            if available_mem_gb >= 8:
                cache_limit = 1200  # 充足内存：支持1200个文件缓存
            elif available_mem_gb >= 4:
                cache_limit = 800   # 中等内存：支持800个文件缓存
            elif available_mem_gb >= 2:
                cache_limit = 500   # 较低内存：支持500个文件缓存
            else:
                cache_limit = 300   # 低内存：保守策略，300个文件
            
            global_logger.info(f"动态设置缓存容量: {cache_limit} (可用内存: {available_mem_gb:.1f}GB)")
            return cache_limit
        except Exception:
            return 800  # 默认值
    
    def _cleanup_if_needed(self):
        """按需执行过期缓存清理（定时触发）"""
        if self._is_bulk_mode:
            return
        current_time = time.time()
        if current_time - self._last_cleanup_time > self._cleanup_interval:
            self._cleanup_expired_cache()
            self._last_cleanup_time = current_time
    
    def get_file_info(self, tab_title, file_path, known_mtime=None):
        """
        获取文件信息，如果缓存中存在且文件未修改，则返回缓存的信息（优化版：动态TTL）

        Args:
            tab_title: 页签标题
            file_path: 文件路径
            known_mtime: 调用方已知的文件 mtime，批量扫描时可避免重复 stat

        Returns:
            tuple: (points_count, events_count, services_count, dev_key, dev_sn, is_disabled, opt) 或 None
        """
        try:
            self._cleanup_if_needed()

            if tab_title in self._cache and file_path in self._cache[tab_title]:
                cached_info = self._cache[tab_title][file_path]
                if len(cached_info) >= 10:
                    points_count, events_count, services_count, dev_key, dev_sn, is_disabled, opt, last_modified, access_time, use_count = cached_info
                else:
                    points_count, events_count, services_count, dev_key, dev_sn, is_disabled, opt, last_modified, access_time = cached_info
                    use_count = 0

                current_time = time.time()
                cached_mtime = self._mtime_cache.get(file_path)

                # 动态TTL策略（根据访问频率和批量模式调整）
                freq = self._access_frequency.get(file_path, 0)
                if freq > 10:
                    ttl = 30  # 高频访问文件：30秒
                elif self._is_bulk_mode or (current_time - self._last_bulk_mode_time) < 120:
                    ttl = 300  # 批量模式或刚结束批量加载：5分钟
                else:
                    ttl = 10  # 默认：10秒（从5秒提升）

                if known_mtime is not None:
                    current_modified = known_mtime
                elif cached_mtime and (current_time - cached_mtime[1]) < ttl:
                    current_modified = cached_mtime[0]
                else:
                    current_modified = self._resolve_file_mtime(tab_title, file_path)
                    if current_modified is None:
                        self.clear_file_cache(tab_title, file_path)
                        return None
                    self._mtime_cache[file_path] = (current_modified, current_time)

                if abs(current_modified - last_modified) < 0.1:
                    self._cache[tab_title][file_path] = (
                        points_count, events_count, services_count, dev_key, dev_sn, is_disabled, opt,
                        last_modified, time.time(), use_count + 1
                    )
                    self._access_frequency[file_path] = freq + 1

                    if len(self._access_frequency) > self._access_freq_max_size:
                        self._cleanup_access_frequency()

                    return points_count, events_count, services_count, dev_key, dev_sn, is_disabled, opt

                self.clear_file_cache(tab_title, file_path)

            disk_info = self._try_disk_cache(tab_title, file_path, known_mtime)
            if disk_info is not None:
                self._warm_memory_cache(tab_title, file_path, disk_info, known_mtime)
                return disk_info
            return None
        except Exception as e:
            global_logger.error(f"获取文件信息缓存失败: {e}")
            return None

    def _resolve_file_mtime(self, tab_title, file_path):
        try:
            from utils.tab_device_paths import resolve_file_name_from_path
            from utils.tab_device_service import TabDeviceService

            file_name = resolve_file_name_from_path(file_path)
            if file_name:
                logical = TabDeviceService.get_device_mtime(tab_title, file_name)
                if logical is not None:
                    return float(logical)
        except Exception:
            pass
        return None

    def _warm_memory_cache(self, tab_title, file_path, file_info_tuple, known_mtime=None):
        """将磁盘缓存命中写入内存，避免同批次重复读库。"""
        last_modified = known_mtime
        if last_modified is None:
            last_modified = self._resolve_file_mtime(tab_title, file_path)
        if last_modified is None:
            last_modified = 0
        if tab_title not in self._cache or not isinstance(self._cache.get(tab_title), dict):
            self._cache[tab_title] = {}
        self._cache[tab_title][file_path] = (
            *file_info_tuple[:7],
            last_modified,
            time.time(),
            1,
        )
        self._mtime_cache[file_path] = (last_modified, time.time())
    
    def set_file_info(self, tab_title, file_path, file_info):
        try:
            if not self._cache_limit_calculated:
                if self._is_bulk_mode:
                    self._cache_limit = 800
                else:
                    self._cache_limit = self._calculate_optimal_cache_limit()
                self._cache_limit_calculated = True

            self._cleanup_if_needed()
            
            if len(self._mtime_cache) > self._mtime_cache_max_size:
                time.time()
                sorted_items = sorted(self._mtime_cache.items(), key=lambda x: x[1][1])
                to_remove = len(self._mtime_cache) - int(self._mtime_cache_max_size * 0.7)
                for i in range(to_remove):
                    del self._mtime_cache[sorted_items[i][0]]
            
            self._check_cache_size_if_needed()
            
            # 确保tab_title的缓存存在且是字典
            if tab_title not in self._cache or not isinstance(self._cache[tab_title], dict):
                self._cache[tab_title] = {}
            
            # 获取文件的最后修改时间
            last_modified = self._resolve_file_mtime(tab_title, file_path) or 0
            
            # 存储缓存信息
            if isinstance(self._cache[tab_title], dict):
                # 确保file_info是元组
                if isinstance(file_info, (list, tuple)):
                    # 确保file_info长度正确
                    if len(file_info) >= 7:
                        # 只取前7个元素
                        file_info_tuple = tuple(file_info[:7])
                        self._cache[tab_title][file_path] = file_info_tuple + (last_modified, time.time(), 1)  # 初始使用计数为1
                    else:
                        # 如果长度不足，补充默认值
                        file_info_tuple = tuple(file_info) + (0,) * (7 - len(file_info))
                        self._cache[tab_title][file_path] = file_info_tuple + (last_modified, time.time(), 1)  # 初始使用计数为1
                else:
                    # 如果file_info不是元组或列表，使用默认值
                    default_info = (0, 0, 0, '', '', False, 0)
                    self._cache[tab_title][file_path] = default_info + (last_modified, time.time(), 1)  # 初始使用计数为1

            stored = self._cache[tab_title].get(file_path)
            if stored and len(stored) >= 7:
                self._write_disk_entry(tab_title, file_path, last_modified, tuple(stored[:7]))
        except Exception as e:
            global_logger.error(f"设置文件信息缓存失败: {e}, tab_title: {tab_title}, file_path: {file_path}, file_info: {file_info}")
    
    def _cleanup_expired_cache(self):
        """
        清理过期的缓存
        """
        try:
            current_time = time.time()
            expired_tabs = []
            
            # 创建副本避免遍历同时修改
            for tab_title, files in list(self._cache.items()):
                expired_files = []
                for file_path, info in list(files.items()):
                    # 处理不同长度的缓存信息，保证向后兼容
                    if len(info) >= 9:
                        access_time = info[8]
                        if current_time - access_time > self._cache_expiry:
                            expired_files.append(file_path)
                
                # 清理过期文件
                for file_path in expired_files:
                    if file_path in files:
                        del files[file_path]
                
                # 如果页签没有文件了，清理页签
                if not files:
                    expired_tabs.append(tab_title)
            
            # 清理空页签
            for tab_title in expired_tabs:
                if tab_title in self._cache:
                    del self._cache[tab_title]
        except Exception as e:
            global_logger.error(f"清理过期缓存失败: {e}")
    
    def _check_cache_size_if_needed(self):
        """
        检查并限制缓存大小（优化版：使用宽松阈值和简单LRU策略）
        """
        try:
            total_files = 0
            for files in self._cache.values():
                total_files += len(files)
            
            # 使用更宽松的阈值（90%才触发清理），减少频繁清理
            cleanup_threshold = self._cache_limit * 0.9
            if total_files <= cleanup_threshold:
                return  # 缓存大小在合理范围内，不清理
            
            # 简单LRU策略：只按访问时间排序，删除最久未访问的缓存
            all_files = []
            for tab_title, files in list(self._cache.items()):
                for file_path, info in list(files.items()):
                    if len(info) >= 9:
                        access_time = info[8]
                        all_files.append((access_time, tab_title, file_path))
            
            # 按访问时间升序排序（最久未访问的在前面）
            all_files.sort(key=lambda x: x[0])
            
            # 清理到70%（保留更多缓存，减少清理频率）
            target_size = int(self._cache_limit * 0.7)
            files_to_delete = total_files - target_size
            
            deleted_count = 0
            for i in range(min(files_to_delete, len(all_files))):
                _, tab_title, file_path = all_files[i]
                if tab_title in self._cache and file_path in self._cache[tab_title]:
                    del self._cache[tab_title][file_path]
                    # 如果页签没有文件了，清理页签
                    if tab_title in self._cache and not self._cache[tab_title]:
                        del self._cache[tab_title]
                    deleted_count += 1
            
            if deleted_count > 0:
                global_logger.debug(f"LRU缓存清理完成: 删除{deleted_count}个文件缓存 (总量: {total_files} -> {total_files - deleted_count})")
                
        except Exception as e:
            global_logger.error(f"检查缓存大小失败: {e}")
    
    def clear_tab_cache(self, tab_title):
        """
        清除指定页签的缓存
        
        Args:
            tab_title: 页签标题
        """
        try:
            if tab_title in self._cache:
                for file_path in list(self._cache[tab_title].keys()):
                    self._remove_disk_entry(tab_title, file_path)
                del self._cache[tab_title]
        except Exception as e:
            global_logger.error(f"清除页签缓存失败: {e}")
    
    def clear_file_cache(self, tab_title, file_path):
        """
        清除指定文件的缓存

        Args:
            tab_title: 页签标题
            file_path: 文件路径
        """
        try:
            if tab_title in self._cache and file_path in self._cache[tab_title]:
                del self._cache[tab_title][file_path]
            # 同时清除修改时间缓存
            if file_path in self._mtime_cache:
                del self._mtime_cache[file_path]
            self._remove_disk_entry(tab_title, file_path)
        except Exception as e:
            global_logger.error(f"清除文件缓存失败: {e}")
    
    def invalidate_cache(self, tab_title=None, file_path=None):
        """
        使缓存失效，支持单个文件或整个页签的缓存失效
        
        Args:
            tab_title: 可选，页签标题。如果为None且提供了file_path，则查找所有页签
            file_path: 可选，文件路径。如果为None，则使整个页签失效
        """
        try:
            if file_path:
                # 使指定文件的缓存失效
                if tab_title:
                    self.clear_file_cache(tab_title, file_path)
                else:
                    # 查找所有包含该文件路径的页签并清除
                    for title in list(self._cache.keys()):
                        if file_path in self._cache.get(title, {}):
                            self.clear_file_cache(title, file_path)
            elif tab_title:
                # 使整个页签的缓存失效
                self.clear_tab_cache(tab_title)
            else:
                # 使所有缓存失效
                self.clear_all_cache()
            
            global_logger.debug(f"缓存已失效: tab_title={tab_title}, file_path={file_path}")
        except Exception as e:
            global_logger.error(f"使缓存失败失败: {e}")
    
    def clear_all_cache(self):
        """
        清除所有缓存
        """
        try:
            self._cache.clear()
            self._access_frequency.clear()
            self._mtime_cache.clear()
            self._disk_entries.clear()
            self._disk_cache_dirty = True
            self._flush_disk_cache_if_dirty()
        except Exception as e:
            global_logger.error(f"清除所有缓存失败: {e}")
    
    def cleanup(self):
        """
        清理资源，避免循环引用
        """
        try:
            self._flush_disk_cache_if_dirty()
            # 清除所有缓存
            self.clear_all_cache()
            # 清理内存监控器引用，避免循环引用
            monitor = self._memory_monitor
            if monitor is not None:
                callbacks = getattr(monitor, "_cleanup_callbacks", None)
                if callbacks is not None and self.clear_all_cache in callbacks:
                    callbacks.remove(self.clear_all_cache)
                self._memory_monitor = None
        except Exception as e:
            global_logger.error(f"清理资源失败: {e}")

# 全局文件信息缓存实例
global_file_info_cache = FileInfoCache()
