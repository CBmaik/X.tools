"""ALM 统一配置文件：合并 credentials / session / filter / table_layout / member_cards_cache。"""

from __future__ import annotations

from typing import Any, Callable

from utils.path_manager import global_path_manager
from utils.sectioned_json_store import SectionedJsonStore

ALM_CONFIG_FILE = "alm_config.json"

SECTION_CREDENTIALS = "credentials"
SECTION_SESSION = "session"
SECTION_FILTER = "filter"
SECTION_TABLE_LAYOUT = "table_layout"
SECTION_MEMBER_CARDS_CACHE = "member_cards_cache"

_LEGACY_FILES: dict[str, str] = {
    SECTION_CREDENTIALS: "alm_credentials.json",
    SECTION_SESSION: "alm_session.json",
    SECTION_FILTER: "alm_filter.json",
    SECTION_TABLE_LAYOUT: "alm_table_layout.json",
    SECTION_MEMBER_CARDS_CACHE: "alm_member_cards_cache.json",
}

_store = SectionedJsonStore(
    config_dir=global_path_manager.get_config_path,
    filename=ALM_CONFIG_FILE,
    legacy_files=_LEGACY_FILES,
)


def get_alm_config_path() -> str:
    return _store.path()


def ensure_alm_config_migrated() -> None:
    """将分散的 alm_*.json 合并进 alm_config.json（幂等）。"""
    _store.ensure_migrated()


def load_alm_config_section(section: str) -> dict[str, Any]:
    return _store.load_section(section)


def save_alm_config_section(section: str, payload: dict[str, Any]) -> None:
    _store.save_section(section, payload)


def update_alm_config_section(
    section: str,
    mutator: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """读-改-写某一节，返回写入后的 section 内容。"""
    return _store.update_section(section, mutator)


def clear_alm_config_section(section: str) -> None:
    _store.clear_section(section)


def alm_config_mtime() -> float:
    return _store.mtime()
