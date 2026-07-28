"""模型导入表单全局缓存（无 by_tab）。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.usefixtures("cache_dir")

from utils.model_import_cache import (
    CONFIG_KEY,
    environment_address_history,
    load,
    save,
)


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    monkeypatch.setattr(
        "utils.path_manager.global_path_manager.get_config_path",
        lambda: str(config_dir),
    )
    from utils.config_manager import global_config_manager

    # ConfigManager 在构造时固定了 config_dir，测试需直接改写
    monkeypatch.setattr(global_config_manager, "config_dir", str(config_dir))
    global_config_manager.invalidate_cache(CONFIG_KEY)
    yield config_dir
    global_config_manager.invalidate_cache(CONFIG_KEY)


def test_save_load_five_fields():
    ok = save(
        {
            "environment_address": "https://api.example.com",
            "model_uid": "uid-1",
            "spaceuid": "space-1",
            "spacetype": "org",
            "authorization": "Bearer tok",
        }
    )
    assert ok is True
    data = load()
    assert data["environment_address"] == "https://api.example.com"
    assert data["model_uid"] == "uid-1"
    assert data["spaceuid"] == "space-1"
    assert data["spacetype"] == "org"
    assert data["authorization"] == "Bearer tok"
    assert "by_tab" not in data


def test_empty_values_not_written():
    save(
        {
            "environment_address": "https://a.com",
            "model_uid": "m",
            "spaceuid": "",
            "spacetype": None,
            "authorization": "Bearer x",
        }
    )
    data = load()
    assert data["environment_address"] == "https://a.com"
    assert data["authorization"] == "Bearer x"
    assert "spaceuid" not in data or data.get("spaceuid") in (None, "")
    assert "spacetype" not in data or data.get("spacetype") in (None, "")


def test_global_shared_no_tab_split():
    """任意上下文 save 后，再次 load 得到同一份全局缓存。"""
    save(
        {
            "environment_address": "https://shared.example",
            "model_uid": "shared-uid",
            "spaceuid": "s",
            "spacetype": "t",
            "authorization": "Bearer shared",
        }
    )
    again = load()
    assert again["model_uid"] == "shared-uid"
    assert again["authorization"] == "Bearer shared"
    assert "by_tab" not in again


def test_environment_history_dedupe_and_cap():
    for i in range(10):
        save(
            {
                "environment_address": f"https://h{i}.example.com",
                "model_uid": "m",
                "spaceuid": "s",
                "spacetype": "t",
                "authorization": "Bearer x",
            }
        )
    # 再写一次已有地址，应置顶且不重复
    save(
        {
            "environment_address": "https://h9.example.com",
            "model_uid": "m",
            "spaceuid": "s",
            "spacetype": "t",
            "authorization": "Bearer x",
        }
    )
    hist = environment_address_history()
    assert hist[0] == "https://h9.example.com"
    assert len(hist) <= 8
    assert len(hist) == len(set(hist))


def test_dialog_loads_and_shares_cache_across_kinds(monkeypatch, cache_dir):
    """测点/事件/服务弹窗共用同一全局缓存，打开即回填。"""
    import sys

    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)

    save(
        {
            "environment_address": "https://shared-import.example",
            "model_uid": "uid-shared",
            "spaceuid": "space-shared",
            "spacetype": "2",
            "authorization": "Bearer shared-token",
        }
    )

    from components.dialogs.model_import_dialog import ModelImportDialog

    # 避免居中/遮罩依赖主窗口几何
    monkeypatch.setattr(ModelImportDialog, "center_in_parent", lambda self: None)

    dialogs = []
    try:
        for kind in ("points", "events", "services"):
            dlg = ModelImportDialog(None, import_kind=kind)
            dialogs.append(dlg)
            values = dlg.get_form_values()
            assert values.get("environment_address") == "https://shared-import.example"
            assert values.get("model_uid") == "uid-shared"
            assert values.get("spaceuid") == "space-shared"
            assert str(values.get("spacetype")) == "2"
            assert values.get("authorization") == "Bearer shared-token"

        # 在服务弹窗改值并保存后，测点弹窗应读到同一份缓存
        services = dialogs[-1]
        services.form_widget.set_value("model_uid", "uid-from-services")
        services._save_form_cache()
        points_again = ModelImportDialog(None, import_kind="points")
        dialogs.append(points_again)
        assert points_again.get_form_values().get("model_uid") == "uid-from-services"
    finally:
        for dlg in dialogs:
            try:
                dlg.close()
                dlg.deleteLater()
            except RuntimeError:
                pass
        app.processEvents()
