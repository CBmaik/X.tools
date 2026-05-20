from __future__ import annotations

import os
import sys


class PathManager:
    def __init__(self) -> None:
        self.base_path = self.get_base_path()

    def get_base_path(self) -> str:
        if hasattr(sys, "_MEIPASS"):
            return os.path.abspath(sys._MEIPASS)
        return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    def get_resource_path(self, relative_path: str) -> str:
        return os.path.abspath(os.path.join(self.base_path, relative_path))

    def get_icon_path(self, icon_name: str) -> str:
        icon_name = icon_name.replace("/", os.sep).replace("\\", os.sep)
        if icon_name.startswith("creatives" + os.sep):
            return self.get_resource_path(icon_name)
        return self.get_resource_path(os.path.join("creatives", icon_name))

    def get_log_path(self) -> str:
        return self.get_resource_path("logs")

    def get_config_path(self) -> str:
        return self.get_resource_path("config")

global_path_manager = PathManager()
