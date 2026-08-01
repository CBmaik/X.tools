"""测试管理打包开关：源码默认开；开关关闭或模块缺失时关闭。"""

from __future__ import annotations

import sys
import types

from components.common.feature_code_store import (
    is_tab_unlocked,
    is_test_mgmt_enabled,
)


def test_test_mgmt_enabled_by_default(monkeypatch):
    monkeypatch.setattr(
        "components.common.packaged_features.INCLUDE_TEST_MGMT",
        True,
        raising=False,
    )
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    assert is_test_mgmt_enabled() is True
    assert is_tab_unlocked("test_mgmt") is True


def test_test_mgmt_disabled_by_packaged_flag(monkeypatch):
    mod = types.ModuleType("components.common.packaged_features")
    mod.INCLUDE_TEST_MGMT = False
    monkeypatch.setitem(sys.modules, "components.common.packaged_features", mod)
    assert is_test_mgmt_enabled() is False
    assert is_tab_unlocked("test_mgmt") is False
    assert is_tab_unlocked("mqtt") is True


def test_test_mgmt_disabled_when_module_missing(monkeypatch):
    mod = types.ModuleType("components.common.packaged_features")
    mod.INCLUDE_TEST_MGMT = True
    monkeypatch.setitem(sys.modules, "components.common.packaged_features", mod)

    import importlib.util as iu

    monkeypatch.setattr(iu, "find_spec", lambda _name: None)
    assert is_test_mgmt_enabled() is False
