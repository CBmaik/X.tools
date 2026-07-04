from __future__ import annotations

import os
import sys


class PathManager:
    def __init__(self) -> None:
        self._base_path = self._resolve_base_path()
        self._bundle_path = self._resolve_bundle_path()

    @staticmethod
    def _is_frozen() -> bool:
        return getattr(sys, "frozen", False)

    def _resolve_base_path(self) -> str:
        if self._is_frozen():
            return os.path.abspath(os.path.dirname(sys.executable))
        return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    def _resolve_bundle_path(self) -> str:
        bundle = getattr(sys, "_MEIPASS", None)
        if bundle:
            return os.path.abspath(bundle)
        return self._base_path

    @staticmethod
    def _normalize_relative_path(relative_path: str) -> str:
        return relative_path.replace("/", os.sep).replace("\\", os.sep)

    def get_resource_path(self, relative_path: str) -> str:
        normalized = self._normalize_relative_path(relative_path)
        root = self._bundle_path if normalized.split(os.sep, 1)[0] == "creatives" else self._base_path
        return os.path.abspath(os.path.join(root, normalized))

    def get_icon_path(self, icon_name: str) -> str:
        icon_name = self._normalize_relative_path(icon_name)
        if icon_name.startswith("creatives" + os.sep):
            return self.get_resource_path(icon_name)
        return self.get_resource_path(os.path.join("creatives", icon_name))

    def get_log_path(self) -> str:
        path = os.path.join(self._base_path, "logs")
        os.makedirs(path, exist_ok=True)
        return path

    def get_config_path(self) -> str:
        path = os.path.join(self._base_path, "config")
        os.makedirs(path, exist_ok=True)
        return path


global_path_manager = PathManager()
