"""小泰 AI 统一配置：floating / credentials / autonomous_state / greeting_history / bubble_hints。"""

from __future__ import annotations

from typing import Any, Callable

from utils.path_manager import global_path_manager
from utils.sectioned_json_store import SectionedJsonStore

XIAOTAI_CONFIG_FILE = "xiaotai_config.json"

SECTION_FLOATING = "floating"
SECTION_CREDENTIALS = "credentials"
SECTION_AUTONOMOUS_STATE = "autonomous_state"
SECTION_GREETING_HISTORY = "greeting_history"
SECTION_BUBBLE_HINTS = "bubble_hints"

_LEGACY_FILES: dict[str, str] = {
    SECTION_FLOATING: "xiaotai_floating.json",
    SECTION_CREDENTIALS: "deepseek_credentials.json",
    SECTION_AUTONOMOUS_STATE: "xiaotai_autonomous_state.json",
    SECTION_GREETING_HISTORY: "xiaotai_greeting_history.json",
    SECTION_BUBBLE_HINTS: "xiaotai_bubble_hints.json",
}


def _section_nonempty(value: Any) -> bool:
    if isinstance(value, dict):
        return bool(value)
    if isinstance(value, list):
        return bool(value)
    return False


def _normalize_legacy_section(section: str, raw: Any) -> dict[str, Any] | None:
    if section == SECTION_GREETING_HISTORY:
        if isinstance(raw, list):
            return {"entries": [str(item).strip() for item in raw if str(item).strip()]}
        if isinstance(raw, dict):
            entries = raw.get("entries", raw.get("history", []))
            if isinstance(entries, list):
                return {"entries": [str(item).strip() for item in entries if str(item).strip()]}
            if _section_nonempty(raw):
                return dict(raw)
        return None
    if isinstance(raw, dict) and raw:
        return dict(raw)
    return None


_store = SectionedJsonStore(
    config_dir=global_path_manager.get_config_path,
    filename=XIAOTAI_CONFIG_FILE,
    legacy_files=_LEGACY_FILES,
    normalize_legacy=_normalize_legacy_section,
    section_nonempty=_section_nonempty,
)


def get_xiaotai_config_path() -> str:
    return _store.path()


def ensure_xiaotai_config_migrated() -> None:
    """将分散的小泰/DeepSeek JSON 合并进 xiaotai_config.json（幂等）。"""
    _store.ensure_migrated()


def load_xiaotai_config_section(section: str) -> dict[str, Any]:
    return _store.load_section(section)


def save_xiaotai_config_section(section: str, payload: dict[str, Any]) -> None:
    _store.save_section(section, payload)


def update_xiaotai_config_section(
    section: str,
    mutator: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    return _store.update_section(section, mutator)


def clear_xiaotai_config_section(section: str) -> None:
    _store.clear_section(section)


def xiaotai_config_mtime() -> float:
    return _store.mtime()
