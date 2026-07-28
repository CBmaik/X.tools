"""分段 JSON 配置存储：统一文件 + legacy 迁移 + 按节读写。"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable, Mapping
from typing import Any


class SectionedJsonStore:
    """将多个 section 写入单一 JSON 文件；可选从 legacy 文件幂等迁移。"""

    def __init__(
        self,
        *,
        config_dir: str | Callable[[], str],
        filename: str,
        legacy_files: Mapping[str, str] | None = None,
        normalize_legacy: Callable[[str, Any], dict[str, Any] | None] | None = None,
        section_nonempty: Callable[[Any], bool] | None = None,
    ) -> None:
        self._config_dir = config_dir
        self._filename = filename
        self._legacy_files = dict(legacy_files or {})
        self._normalize_legacy = normalize_legacy
        self._section_nonempty = section_nonempty or self._default_section_nonempty
        self._lock = threading.RLock()
        self._migrated = False

    @staticmethod
    def _default_section_nonempty(value: Any) -> bool:
        return isinstance(value, dict) and bool(value)

    def _resolve_config_dir(self) -> str:
        if callable(self._config_dir):
            return self._config_dir()
        return self._config_dir

    def path(self) -> str:
        return os.path.join(self._resolve_config_dir(), self._filename)

    def read_json_value(self, path: str) -> Any:
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as file:
                return json.load(file)
        except (OSError, json.JSONDecodeError):
            return None

    def read_json(self, path: str) -> dict[str, Any]:
        data = self.read_json_value(path)
        return data if isinstance(data, dict) else {}

    def write_json(self, path: str, payload: dict[str, Any]) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temp_path = f"{path}.tmp"
        with open(temp_path, "w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)
            file.write("\n")
        os.replace(temp_path, path)

    def _remove_legacy_files(self) -> None:
        config_dir = self._resolve_config_dir()
        for legacy_name in self._legacy_files.values():
            path = os.path.join(config_dir, legacy_name)
            try:
                if os.path.isfile(path):
                    os.remove(path)
            except OSError:
                pass

    def ensure_migrated(self) -> None:
        """将 legacy 文件合并进统一配置（幂等）。"""
        if self._migrated:
            return
        with self._lock:
            if self._migrated:
                return
            path = self.path()
            data = self.read_json(path)
            changed = False
            config_dir = self._resolve_config_dir()
            for section, legacy_name in self._legacy_files.items():
                if self._section_nonempty(data.get(section)):
                    continue
                legacy_path = os.path.join(config_dir, legacy_name)
                if self._normalize_legacy is not None:
                    normalized = self._normalize_legacy(section, self.read_json_value(legacy_path))
                    if normalized is not None and self._section_nonempty(normalized):
                        data[section] = normalized
                        changed = True
                else:
                    legacy_data = self.read_json(legacy_path)
                    if self._section_nonempty(legacy_data):
                        data[section] = legacy_data
                        changed = True
            if changed or (not os.path.exists(path) and data):
                self.write_json(path, data)
            if any(
                os.path.isfile(os.path.join(config_dir, name))
                for name in self._legacy_files.values()
            ):
                if not os.path.exists(path):
                    self.write_json(path, data)
                self._remove_legacy_files()
            self._migrated = True

    def load_section(self, section: str) -> dict[str, Any]:
        self.ensure_migrated()
        with self._lock:
            data = self.read_json(self.path())
            value = data.get(section, {})
            return dict(value) if isinstance(value, dict) else {}

    def save_section(self, section: str, payload: dict[str, Any]) -> None:
        self.ensure_migrated()
        with self._lock:
            path = self.path()
            data = self.read_json(path)
            data[section] = dict(payload) if isinstance(payload, dict) else {}
            self.write_json(path, data)

    def update_section(
        self,
        section: str,
        mutator: Callable[[dict[str, Any]], dict[str, Any]],
    ) -> dict[str, Any]:
        """读-改-写某一节，返回写入后的 section 内容。"""
        self.ensure_migrated()
        with self._lock:
            path = self.path()
            data = self.read_json(path)
            current = data.get(section, {})
            if not isinstance(current, dict):
                current = {}
            updated = mutator(dict(current))
            if not isinstance(updated, dict):
                updated = {}
            data[section] = updated
            self.write_json(path, data)
            return dict(updated)

    def clear_section(self, section: str) -> None:
        self.ensure_migrated()
        with self._lock:
            path = self.path()
            data = self.read_json(path)
            if section in data:
                data.pop(section, None)
                self.write_json(path, data)

    def mtime(self) -> float:
        self.ensure_migrated()
        path = self.path()
        try:
            return os.path.getmtime(path) if os.path.exists(path) else 0.0
        except OSError:
            return 0.0
