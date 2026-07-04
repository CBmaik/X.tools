"""Per-tab card_order persistence in config/{tab_title}.yaml."""

from __future__ import annotations

import os
from typing import List, Optional

from utils.config_manager import global_config_manager

_LEGACY_CONFIG_KEY = "card_order"
_CARD_ORDER_FIELD = "card_order"


def _legacy_config_path() -> str:
    return global_config_manager.get_config_path(_LEGACY_CONFIG_KEY)


def _tab_config_path(tab_title: str) -> str:
    return global_config_manager.get_config_path(tab_title)


def _tab_config_exists(tab_title: str) -> bool:
    return os.path.exists(_tab_config_path(tab_title))


def _normalize_order(order) -> Optional[List[str]]:
    if not isinstance(order, list):
        return None
    result = [str(x) for x in order if x is not None and str(x).strip()]
    return result if result else None


def _load_legacy_all() -> dict:
    path = _legacy_config_path()
    if not os.path.exists(path):
        return {}
    legacy = global_config_manager.load_config(_LEGACY_CONFIG_KEY, default_config={})
    if not isinstance(legacy, dict):
        return {}
    return legacy


def _write_card_order_to_tab(tab_title: str, order: List[str]) -> bool:
    if not tab_title or not order:
        return False
    from utils.tab_config_store import patch_tab_config

    return patch_tab_config(tab_title, {_CARD_ORDER_FIELD: list(order)})


def _remove_legacy_keys(keys) -> None:
    if not keys:
        return
    legacy = _load_legacy_all()
    if not legacy:
        return
    changed = False
    for key in keys:
        if key in legacy:
            del legacy[key]
            changed = True
    if not changed:
        return
    if legacy:
        global_config_manager.save_config(_LEGACY_CONFIG_KEY, legacy)
    else:
        try:
            path = _legacy_config_path()
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass


def load_card_order(tab_title: str) -> Optional[List[str]]:
    """Load card order from tab yaml, with lazy migration from legacy card_order.yaml."""
    if not tab_title:
        return None

    from utils.tab_config_store import load_tab_config

    tab_config = load_tab_config(tab_title)
    if tab_config:
        order = _normalize_order(tab_config.get(_CARD_ORDER_FIELD))
        if order is not None:
            return order

    legacy = _load_legacy_all()
    legacy_order = _normalize_order(legacy.get(tab_title)) if legacy else None
    if legacy_order is not None:
        if _tab_config_exists(tab_title):
            _write_card_order_to_tab(tab_title, legacy_order)
        _remove_legacy_keys([tab_title])
        return legacy_order

    return None


def save_card_order(tab_title: str, card_order: List[str]) -> None:
    """Persist card order into config/{tab_title}.yaml without overwriting other fields."""
    if not tab_title:
        return
    normalized = _normalize_order(card_order)
    if normalized is None:
        from utils.tab_config_store import load_tab_config

        tab_config = load_tab_config(tab_title)
        if _CARD_ORDER_FIELD in tab_config:
            del tab_config[_CARD_ORDER_FIELD]
            global_config_manager.invalidate_cache(tab_title)
            global_config_manager.save_config(tab_title, tab_config)
        return
    _write_card_order_to_tab(tab_title, normalized)
    _remove_legacy_keys([tab_title])
