"""MQTT 消息库异步清理 Worker（S1：写入路径与 cleanup/VACUUM 解耦）。"""
import threading
import time
from queue import Empty, Queue

from utils.logger import global_logger


class DBCleanupWorker:
    """后台清理线程：合并重复的 cleanup 请求，在独立线程执行重型 DELETE / checkpoint。"""

    def __init__(self, db_manager):
        self._db = db_manager
        self._signal_queue = Queue()
        self._stop = threading.Event()
        self._tabs_lock = threading.Lock()
        self._pending_tabs = set()
        self._thread = threading.Thread(
            target=self._run,
            daemon=True,
            name='DBCleanupWorker',
        )
        self._thread.start()

    def schedule(self, tab_title=None):
        """非阻塞：登记待清理页签并唤醒 worker。"""
        with self._tabs_lock:
            self._pending_tabs.add(tab_title)
        try:
            self._signal_queue.put_nowait(True)
        except Exception:
            pass

    def stop(self, timeout=2.0):
        self._stop.set()
        try:
            self._signal_queue.put_nowait(True)
        except Exception:
            pass
        if self._thread.is_alive():
            self._thread.join(timeout=timeout)

    def _drain_pending_tabs(self):
        with self._tabs_lock:
            tabs = list(self._pending_tabs)
            self._pending_tabs.clear()
        return tabs

    def _run(self):
        while not self._stop.is_set():
            try:
                self._signal_queue.get(timeout=1.0)
            except Empty:
                continue

            if self._stop.is_set():
                break

            tabs = self._drain_pending_tabs()
            if not tabs:
                continue

            seen = set()
            ordered = []
            for tab in tabs:
                key = tab or ''
                if key in seen:
                    continue
                seen.add(key)
                ordered.append(tab)

            for tab_title in ordered:
                if self._stop.is_set():
                    break
                try:
                    self._db._run_cleanup_job(tab_title=tab_title)
                except Exception as e:
                    global_logger.error(f"异步清理任务失败 tab={tab_title!r}: {e}", exc_info=True)

            # 合并窗口内可能又入队的请求
            time.sleep(0.05)
