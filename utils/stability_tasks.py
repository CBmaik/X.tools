"""稳定性相关异步任务：将阻塞 I/O 移出 GUI 主线程。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import pyqtSignal

from utils.async_task import AsyncTask, AsyncTaskFinishedSignal
from utils.logger import global_logger


class FileCardLoadSignal(AsyncTaskFinishedSignal):
    loaded = pyqtSignal(object)  # DictWrapper or dict payload


class FileCardLoadTask(AsyncTask):
    """后台加载设备 DB 文件并补全上报策略。"""

    def __init__(
        self,
        signal: FileCardLoadSignal,
        file_path: str,
        file_name: str,
        request_id: int,
    ):
        super().__init__(signal)
        self.file_path = file_path
        self.file_name = file_name
        self.request_id = request_id

    def _run(self) -> None:
        from utils.async_task import DictWrapper
        from utils.file_handler import global_file_handler
        from utils.sync_config_helper import ensure_sync_config
        from utils.tab_device_service import TabDeviceService

        payload: dict[str, Any] = {
            "request_id": self.request_id,
            "file_name": self.file_name,
            "file_path": self.file_path,
            "points_data": [],
            "changed_count": 0,
            "error": None,
        }
        try:
            ctx = TabDeviceService.resolve_context(self.file_path)
            if ctx:
                TabDeviceService.ensure_tab_ready(ctx[0])
            file_data = global_file_handler.read_file(self.file_path)
            points_data = file_data.get("points", []) if file_data else []
            points_data, has_changes, changed_count = ensure_sync_config(points_data)
            if has_changes:
                try:
                    global_file_handler.update_file(self.file_path, points_data)
                    payload["changed_count"] = changed_count
                except Exception as save_error:
                    global_logger.error(f"保存上报策略失败: {save_error}")
            payload["points_data"] = points_data
        except Exception as exc:
            payload["error"] = str(exc)
            global_logger.error(f"异步加载文件失败: {exc}", exc_info=True)
        self._safe_emit_loaded(DictWrapper(payload))

    def _safe_emit_loaded(self, data) -> None:
        if not hasattr(self.signal, "loaded"):
            return
        try:
            self.signal.loaded.emit(data)
        except Exception as exc:
            global_logger.error(f"发送文件加载信号失败: {exc}")


class FileViewLoadSignal(AsyncTaskFinishedSignal):
    """设备文件视图（points/events）异步加载完成信号。"""
    loaded = pyqtSignal(object)  # DictWrapper payload


class FileViewLoadTask(AsyncTask):
    """后台加载设备文件视图，统一 .db 与非 .db（JSON 事件/测点）两条路径。

    payload 字段：
      request_id, file_name, file_path, view_kind ('points'|'events'),
      data (points_data 或 events_data), changed_count, error
    .db 始终按 points 处理（与现有 FileCardLoadTask 一致，并补全上报策略）。
    非 .db 依据 opt 决定 points 或 events。
    """

    def __init__(
        self,
        signal: FileViewLoadSignal,
        file_path: str,
        file_name: str,
        request_id: int,
    ):
        super().__init__(signal)
        self.file_path = file_path
        self.file_name = file_name
        self.request_id = request_id

    def _run(self) -> None:
        import os as _os
        from utils.async_task import DictWrapper
        from utils.file_handler import global_file_handler

        payload: dict[str, Any] = {
            "request_id": self.request_id,
            "file_name": self.file_name,
            "file_path": self.file_path,
            "view_kind": "points",
            "data": [],
            "changed_count": 0,
            "error": None,
        }
        try:
            ext = _os.path.splitext(self.file_name)[1].lower()
            if ext == ".db":
                from utils.sync_config_helper import ensure_sync_config
                from utils.tab_device_service import TabDeviceService

                ctx = TabDeviceService.resolve_context(self.file_path)
                if ctx:
                    TabDeviceService.ensure_tab_ready(ctx[0])
                file_data = global_file_handler.read_file(self.file_path)
                points_data = file_data.get("points", []) if file_data else []
                points_data, has_changes, changed_count = ensure_sync_config(points_data)
                if has_changes:
                    try:
                        global_file_handler.update_file(self.file_path, points_data)
                        payload["changed_count"] = changed_count
                    except Exception as save_error:
                        global_logger.error(f"保存上报策略失败: {save_error}")
                payload["view_kind"] = "points"
                payload["data"] = points_data
            else:
                # 非 .db：依据 opt 区分测点 / 事件文件
                _points, _events, _services, _dev_key, _dev_sn, opt = (
                    global_file_handler.get_file_info(self.file_path)
                )
                if opt == 1:
                    payload["view_kind"] = "points"
                    payload["data"] = global_file_handler.get_points_data(self.file_path)
                else:
                    payload["view_kind"] = "events"
                    payload["data"] = global_file_handler.get_events_data(self.file_path)
        except Exception as exc:
            payload["error"] = str(exc)
            global_logger.error(f"异步加载文件视图失败: {exc}", exc_info=True)
        self._safe_emit_loaded(DictWrapper(payload))

    def _safe_emit_loaded(self, data) -> None:
        if not hasattr(self.signal, "loaded"):
            return
        try:
            self.signal.loaded.emit(data)
        except Exception as exc:
            global_logger.error(f"发送文件视图加载信号失败: {exc}")


class FileCopySignal(AsyncTaskFinishedSignal):
    copy_completed = pyqtSignal(bool, str, str)  # success, new_path, message


class FileCopyTask(AsyncTask):
    """后台复制 DB 文件。"""

    def __init__(self, signal: FileCopySignal, source_file_path: str):
        super().__init__(signal)
        self.source_file_path = source_file_path

    def _run(self) -> None:
        from utils.generic_file_handler import GenericFileHandler

        new_path = ""
        try:
            success, new_path = GenericFileHandler.copy_file_impl(self.source_file_path)
            self.signal.copy_completed.emit(success, new_path or "", "")
        except Exception as exc:
            global_logger.error(f"异步复制文件失败: {exc}", exc_info=True)
            self.signal.copy_completed.emit(False, "", str(exc))
