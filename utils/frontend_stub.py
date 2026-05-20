from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from PyQt6.QtCore import QObject, pyqtSignal


class NoOpLogger:
    def debug(self, *args: Any, **kwargs: Any) -> None:
        pass

    def info(self, *args: Any, **kwargs: Any) -> None:
        pass

    def warning(self, *args: Any, **kwargs: Any) -> None:
        pass

    def error(self, *args: Any, **kwargs: Any) -> None:
        pass

    def critical(self, *args: Any, **kwargs: Any) -> None:
        pass


class SignalHub(QObject):
    connection_status_changed = pyqtSignal(object)
    data_changed = pyqtSignal()


class NoOpManager:
    def __init__(self) -> None:
        self.signals = SignalHub()
        self.connection_status_changed = self.signals.connection_status_changed
        self.data_changed = self.signals.data_changed

    def __getattr__(self, name: str) -> Callable[..., Any]:
        def _noop(*args: Any, **kwargs: Any) -> Any:
            if name.startswith("is_"):
                return False
            if name.startswith("get_"):
                return None
            return None

        return _noop


@dataclass(frozen=True)
class PreviewRecord:
    name: str
    kind: str
    status: str


global_logger = NoOpLogger()
global_config_manager = NoOpManager()
global_file_handler = NoOpManager()
global_file_save_manager = NoOpManager()
global_file_info_cache = NoOpManager()
global_folder_manager = NoOpManager()
global_db_manager = NoOpManager()
global_mqtt_manager = NoOpManager()
global_http_manager = NoOpManager()

PREVIEW_RECORDS = [
    PreviewRecord("Gateway preview", "ALM", "UI only"),
    PreviewRecord("HTTP request", "HTTP", "UI only"),
    PreviewRecord("Point table", "Table", "Static"),
]
