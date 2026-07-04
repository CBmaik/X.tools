"""全局 L2 缓存刷新服务：单后台线程轮询所有活跃文件的 CacheManager。"""
from __future__ import annotations

import threading
import time
import weakref
from typing import Dict, Tuple

from utils.db_manager import global_db_manager
from utils.logger import debug_log, global_logger
from utils.timestamp_cache import global_timestamp_cache


FileKey = Tuple[str, str]


def refresh_l2_cache_for_manager(cache_manager) -> int:
    """将 point_latest / mqtt 最新值写入指定 CacheManager 的 L2。返回写入 key 数。"""
    if cache_manager is None:
        return 0
    try:
        if not cache_manager.l2.is_enabled() or not cache_manager.l2._conn:
            return 0
    except Exception:
        return 0

    table = getattr(cache_manager, 'table', None)
    if table is None:
        return 0

    tab_title = getattr(table, 'tab_title', None)
    file_name = getattr(table, 'file_name', None)
    if not tab_title or not file_name:
        return 0

    from utils.publish_scope import PublishScope
    from utils import publish_read_service as publish_read

    scope = PublishScope.from_table(table)
    now = global_timestamp_cache.get_now()
    latest_values = {}

    try:
        latest_rows = publish_read.get_point_latest_for_file(scope, limit=5000) if scope else []
        if latest_rows:
            for row in latest_rows:
                key = row.get('point_key', '')
                if key:
                    latest_values[key] = {
                        'val': row.get('publish_val', ''),
                        'ts': row.get('ts', 0),
                    }
        else:
            from utils.runtime_tuning import publish_tab_db_only_enabled

            if not publish_tab_db_only_enabled():
                messages = global_db_manager.get_messages(tab_title, file_name, limit=100)
                for msg in reversed(messages or []):
                    try:
                        message_data = msg.get('message', {})
                        if 'data' not in message_data or 'devs' not in message_data['data']:
                            continue
                        for dev in message_data['data']['devs']:
                            for point in dev.get('points', []):
                                key = point.get('key', '')
                                if key and key not in latest_values:
                                    latest_values[key] = {
                                        'val': point.get('val', ''),
                                        'ts': point.get('ts', 0),
                                    }
                    except Exception:
                        continue

        if not latest_values:
            return 0

        batch_data = [
            (cache_manager.get_cache_key(key), data['val'], data['ts'])
            for key, data in latest_values.items()
        ]
        cache_manager.l2.batch_set(batch_data, now)
        return len(latest_values)
    except Exception as e:
        global_logger.error(f'[GlobalL2Refresh] 刷新失败 {tab_title}/{file_name}: {e}')
        return 0


class GlobalL2RefreshService:
    """按 (tab_title, file_name) 订阅，单线程定期刷新 L2。"""

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                inst = super().__new__(cls)
                inst._subscribers: Dict[FileKey, list] = {}
                inst._stop = threading.Event()
                inst._interval = 10
                inst._thread = None
                cls._instance = inst
            return cls._instance

    def register(self, tab_title: str, file_name: str, cache_manager) -> None:
        if not tab_title or not file_name or cache_manager is None:
            return
        key = (str(tab_title), str(file_name))
        ref = weakref.ref(cache_manager)
        with self._lock:
            refs = self._subscribers.setdefault(key, [])
            if ref not in refs:
                refs.append(ref)
            self._ensure_thread_locked()

    def unregister(self, tab_title: str, file_name: str, cache_manager) -> None:
        if not tab_title or not file_name:
            return
        key = (str(tab_title), str(file_name))
        with self._lock:
            refs = self._subscribers.get(key)
            if not refs:
                return
            if cache_manager is not None:
                refs[:] = [
                    r for r in refs
                    if r is not None and r() is not None and r() is not cache_manager
                ]
            else:
                refs.clear()
            if not refs:
                self._subscribers.pop(key, None)

    def refresh_now(self, tab_title: str, file_name: str) -> None:
        key = (str(tab_title), str(file_name))
        with self._lock:
            refs = list(self._subscribers.get(key, []))
        for ref in refs:
            cm = ref() if ref is not None else None
            if cm is not None:
                refresh_l2_cache_for_manager(cm)

    def shutdown(self):
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)
        self._thread = None

    def _ensure_thread_locked(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run,
            daemon=True,
            name='GlobalL2Refresh',
        )
        self._thread.start()
        debug_log('[GlobalL2Refresh] 全局 L2 刷新线程已启动')

    def _run(self):
        time.sleep(5)
        while not self._stop.is_set():
            try:
                with self._lock:
                    snapshot = {
                        k: list(v) for k, v in self._subscribers.items()
                    }
                total_keys = 0
                for key, refs in snapshot.items():
                    alive = []
                    for ref in refs:
                        cm = ref() if ref is not None else None
                        if cm is None:
                            continue
                        alive.append(ref)
                        n = refresh_l2_cache_for_manager(cm)
                        if n:
                            total_keys += n
                    with self._lock:
                        if key in self._subscribers:
                            if alive:
                                self._subscribers[key] = alive
                            else:
                                self._subscribers.pop(key, None)
                if total_keys:
                    debug_log(
                        f'[GlobalL2Refresh] 周期刷新完成: '
                        f'{len(snapshot)} 个文件, {total_keys} keys'
                    )
            except Exception as e:
                global_logger.error(f'[GlobalL2Refresh] 周期刷新异常: {e}')
            self._stop.wait(self._interval)


global_l2_refresh_service = GlobalL2RefreshService()
