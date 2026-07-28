import os
import sys

logger = None


def get_logger():
    global logger
    if logger is None:
        from utils.logger import global_logger
        logger = global_logger
    return logger


class PathManager:
    """Resolve resource and writable application paths."""

    def __init__(self):
        self.resource_base_path = self._get_resource_base_path()
        self.runtime_base_path = self._get_runtime_base_path()
        self.base_path = self.runtime_base_path
        self.resource_path_cache = {}
        try:
            get_logger().info(
                "PathManager initialized with "
                f"resource path: {self.resource_base_path}, "
                f"runtime path: {self.runtime_base_path}"
            )
        except Exception:
            pass

    def _is_frozen(self) -> bool:
        return bool(getattr(sys, "frozen", False))

    def _get_source_base_path(self) -> str:
        return os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

    def _get_resource_base_path(self) -> str:
        if self._is_frozen() and hasattr(sys, "_MEIPASS"):
            return os.path.abspath(getattr(sys, "_MEIPASS"))
        return self._get_source_base_path()

    def _get_runtime_base_path(self) -> str:
        if self._is_frozen():
            return os.path.dirname(os.path.abspath(sys.executable))
        return self._get_source_base_path()

    def get_base_path(self) -> str:
        return self.runtime_base_path

    def get_resource_path(self, relative_path: str) -> str:
        relative_path = relative_path.replace("/", os.sep).replace("\\", os.sep)
        if relative_path in self.resource_path_cache:
            return self.resource_path_cache[relative_path]
        resource_path = os.path.abspath(os.path.join(self.resource_base_path, relative_path))
        self.resource_path_cache[relative_path] = resource_path
        return resource_path

    def resolve_data_file(self, relative_path: str) -> str:
        """定位打包/开发环境下可读的数据文件（优先 _MEIPASS，其次 exe 同目录）。"""
        relative_path = relative_path.replace("/", os.sep).replace("\\", os.sep)
        cache_key = f"data_file:{relative_path}"
        if cache_key in self.resource_path_cache:
            return self.resource_path_cache[cache_key]

        candidates = [
            os.path.join(self.resource_base_path, relative_path),
        ]
        runtime_candidate = os.path.join(self.runtime_base_path, relative_path)
        if os.path.abspath(runtime_candidate) != os.path.abspath(candidates[0]):
            candidates.append(runtime_candidate)

        for path in candidates:
            abs_path = os.path.abspath(path)
            if os.path.isfile(abs_path):
                self.resource_path_cache[cache_key] = abs_path
                return abs_path

        fallback = os.path.abspath(candidates[0])
        self.resource_path_cache[cache_key] = fallback
        return fallback

    def get_config_path(self) -> str:
        config_path = os.path.abspath(os.path.join(self.runtime_base_path, "config"))
        os.makedirs(config_path, exist_ok=True)
        return config_path

    def get_log_path(self) -> str:
        log_path = os.path.abspath(os.path.join(self.runtime_base_path, "logs"))
        os.makedirs(log_path, exist_ok=True)
        return log_path

    def get_data_path(self) -> str:
        """根目录 data/：运行期可写数据根。"""
        data_path = os.path.abspath(os.path.join(self.runtime_base_path, "data"))
        os.makedirs(data_path, exist_ok=True)
        return data_path

    def get_page_performance_data_path(self) -> str:
        """页面性能专用数据目录：data/pagePerformance/。"""
        path = os.path.abspath(os.path.join(self.get_data_path(), "pagePerformance"))
        os.makedirs(path, exist_ok=True)
        return path

    def get_messagebody_path(self) -> str:
        msg_path = os.path.abspath(os.path.join(self.runtime_base_path, "MessageBody"))
        os.makedirs(msg_path, exist_ok=True)
        return msg_path

    def get_creatives_path(self) -> str:
        creatives_path = self.get_resource_path("creatives")
        os.makedirs(creatives_path, exist_ok=True)
        return creatives_path

    def get_icon_path(self, icon_name: str) -> str:
        icon_name = icon_name.strip()
        if icon_name.startswith("creatives/"):
            icon_name = icon_name[len("creatives/"):]
        elif icon_name.startswith("creatives\\"):
            icon_name = icon_name[len("creatives\\"):]
        icon_name = icon_name.replace("/", os.sep).replace("\\", os.sep)

        cache_key = f"icon_{icon_name}"
        if cache_key in self.resource_path_cache:
            return self.resource_path_cache[cache_key]

        icon_path = os.path.join(self.get_creatives_path(), icon_name)
        self.resource_path_cache[cache_key] = icon_path
        return icon_path

    def ensure_directory(self, directory: str) -> None:
        os.makedirs(directory, exist_ok=True)


try:
    global_path_manager = PathManager()
except Exception as e:
    print(f"[ERROR] Failed to initialize PathManager: {e}")

    class FallbackPathManager:
        def get_base_path(self):
            return os.getcwd()

        def get_resource_path(self, relative_path):
            return os.path.join(self.get_base_path(), relative_path)

        def get_config_path(self):
            return os.path.join(self.get_base_path(), "config")

        def get_log_path(self):
            return os.path.join(self.get_base_path(), "logs")

        def get_data_path(self):
            path = os.path.join(self.get_base_path(), "data")
            os.makedirs(path, exist_ok=True)
            return path

        def get_page_performance_data_path(self):
            path = os.path.join(self.get_data_path(), "pagePerformance")
            os.makedirs(path, exist_ok=True)
            return path

        def get_messagebody_path(self):
            return os.path.join(self.get_base_path(), "MessageBody")

    global_path_manager = FallbackPathManager()
