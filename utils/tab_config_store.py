"""Unified load/patch for per-tab config/{tab_title}.yaml (merge-save only)."""

from __future__ import annotations

from typing import Any, Dict

from utils.config_manager import global_config_manager


def load_tab_config(tab_title: str) -> Dict[str, Any]:
    """Load tab yaml from disk without default merge."""
    if not tab_title:
        return {}
    raw = global_config_manager.load_config_raw(tab_title)
    return raw if isinstance(raw, dict) else {}


def patch_tab_config(tab_title: str, updates: Dict[str, Any]) -> bool:
    """Merge updates into existing tab yaml; never drops keys not in updates."""
    if not tab_title or not updates:
        return True
    return global_config_manager.patch_config(tab_title, updates, merge=True)


def invalidate_tab_config_cache(tab_title: str) -> None:
    """Invalidate cached tab config after external/async writes."""
    if tab_title:
        global_config_manager.invalidate_cache(tab_title)
