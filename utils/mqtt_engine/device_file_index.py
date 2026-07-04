"""Tab 级 devKey → 设备文件路径索引（LRU）。"""

from __future__ import annotations

import os
import threading
from collections import OrderedDict

from utils.logger import global_logger as logger
from utils.tab_device_listing import device_path_exists
from utils.tab_device_paths import get_logical_device_path
from utils.tab_device_service import TabDeviceService

_MAX_ENTRIES = 512


class DeviceFileIndex:
    _tabs: dict[str, "DeviceFileIndex"] = {}
    _tabs_lock = threading.Lock()

    def __init__(self, tab_key: str):
        self.tab_key = tab_key
        self._index: OrderedDict[str, str] = OrderedDict()
        self._negative: OrderedDict[str, float] = OrderedDict()
        self._lock = threading.Lock()

    @classmethod
    def for_tab(cls, tab_key: str) -> "DeviceFileIndex":
        key = str(tab_key or "").strip()
        if not key:
            key = "_default"
        with cls._tabs_lock:
            if key not in cls._tabs:
                cls._tabs[key] = DeviceFileIndex(key)
            return cls._tabs[key]

    @classmethod
    def invalidate_tab(cls, tab_key: str, file_path: str | None = None) -> None:
        index = cls.for_tab(tab_key)
        index.invalidate(file_path)

    @classmethod
    def drop_tab(cls, tab_key: str) -> None:
        with cls._tabs_lock:
            cls._tabs.pop(str(tab_key or "").strip(), None)

    def find(self, dev_key: str) -> str | None:
        dev_key = str(dev_key or "").strip()
        if not dev_key:
            return None

        with self._lock:
            cached = self._index.get(dev_key)
            if cached and device_path_exists(cached):
                self._index.move_to_end(dev_key)
                return cached
            if dev_key in self._index:
                del self._index[dev_key]

        TabDeviceService.ensure_tab_ready(self.tab_key)
        file_name = TabDeviceService.find_by_dev_key(self.tab_key, dev_key)
        if file_name:
            fast_path = get_logical_device_path(self.tab_key, file_name)
            self._remember(dev_key, fast_path)
            return fast_path

        with self._lock:
            self._negative[dev_key] = True
            self._negative.move_to_end(dev_key)
            while len(self._negative) > _MAX_ENTRIES:
                self._negative.popitem(last=False)
        return None

    def invalidate(self, file_path: str | None = None) -> None:
        with self._lock:
            if file_path:
                normalized = os.path.normpath(file_path)
                for dk, path in list(self._index.items()):
                    if os.path.normpath(path) == normalized:
                        del self._index[dk]
                basename = os.path.basename(normalized)
                for dk in list(self._negative.keys()):
                    if dk and basename.startswith("edge-sync-"):
                        del self._negative[dk]
            else:
                self._index.clear()
                self._negative.clear()

    def _remember(self, dev_key: str, file_path: str) -> None:
        with self._lock:
            self._index[dev_key] = file_path
            self._index.move_to_end(dev_key)
            self._negative.pop(dev_key, None)
            while len(self._index) > _MAX_ENTRIES:
                self._index.popitem(last=False)
