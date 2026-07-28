"""BI 统一配置文件：合并 filter / metrics。"""

from __future__ import annotations

from typing import Any, Callable

from utils.path_manager import global_path_manager
from utils.sectioned_json_store import SectionedJsonStore

BI_CONFIG_FILE = "bi_config.json"

SECTION_FILTER = "filter"
SECTION_METRICS = "metrics"

_LEGACY_FILES: dict[str, str] = {
    SECTION_FILTER: "bi_filter.json",
    SECTION_METRICS: "bi_metrics.json",
}

_store = SectionedJsonStore(
    config_dir=global_path_manager.get_config_path,
    filename=BI_CONFIG_FILE,
    legacy_files=_LEGACY_FILES,
)


def get_bi_config_path() -> str:
    return _store.path()


def ensure_bi_config_migrated() -> None:
    """将 bi_filter.json / bi_metrics.json 合并进 bi_config.json（幂等）。"""
    _store.ensure_migrated()


def load_bi_config_section(section: str) -> dict[str, Any]:
    return _store.load_section(section)


def save_bi_config_section(section: str, payload: dict[str, Any]) -> None:
    _store.save_section(section, payload)


def update_bi_config_section(
    section: str,
    mutator: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    return _store.update_section(section, mutator)


def clear_bi_config_section(section: str) -> None:
    _store.clear_section(section)


def bi_config_mtime() -> float:
    return _store.mtime()
