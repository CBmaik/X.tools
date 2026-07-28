"""TabStateManager 页签状态保存与损坏标题恢复单元测试。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
import yaml
from PyQt6.QtWidgets import QApplication, QWidget

from utils.tab_helper import get_tab_title_for_save, resolve_truncated_tab_title
from utils.tab_state_manager import TabStateManager


class _FakeLabel:
    def __init__(self, text: str, full_text: str | None = None):
        self._text = text
        self._full_text = full_text

    def text(self):
        return self._text

    def property(self, name: str):
        if name == "fullText":
            return self._full_text
        return None


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestGetTabTitleForSave:
    def test_prefers_page_data_title(self):
        label = _FakeLabel("调度中...", full_text="ignored")
        page = {"title": "调度中心"}
        assert get_tab_title_for_save(page, label) == "调度中心"

    def test_falls_back_to_full_text(self):
        label = _FakeLabel("调度中...", full_text="调度中心")
        assert get_tab_title_for_save({}, label) == "调度中心"

    def test_falls_back_to_display_text(self):
        label = _FakeLabel("短名")
        assert get_tab_title_for_save({}, label) == "短名"


class TestResolveTruncatedTabTitle:
    def test_non_truncated_title_unchanged(self, tmp_path):
        assert resolve_truncated_tab_title("天玑", str(tmp_path)) == "天玑"

    def test_resolves_unique_yaml_match(self, tmp_path):
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        yaml_path = config_dir / "组件改造.yaml"
        yaml_path.write_text(
            yaml.dump({"name": "组件改造测试", "server": "127.0.0.1"}),
            encoding="utf-8",
        )
        resolved = resolve_truncated_tab_title("组件改...", str(config_dir))
        assert resolved == "组件改造测试"

    def test_resolves_to_filename_when_yaml_has_no_name(self, tmp_path):
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        yaml_path = config_dir / "组件改造.yaml"
        yaml_path.write_text(yaml.dump({"server": "127.0.0.1"}), encoding="utf-8")
        resolved = resolve_truncated_tab_title("组件改...", str(config_dir))
        assert resolved == "组件改造"

    def test_ambiguous_prefix_keeps_truncated_title(self, tmp_path):
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "组件改造A.yaml").write_text("name: A\n", encoding="utf-8")
        (config_dir / "组件改造B.yaml").write_text("name: B\n", encoding="utf-8")
        assert resolve_truncated_tab_title("组件改...", str(config_dir)) == "组件改..."


class TestSaveTabState:
    def test_save_uses_canonical_title_not_elided_label(self, qapp):
        parent = QWidget()
        manager = TabStateManager(parent=parent)
        captured: dict = {}

        def capture_save(file_path, data):
            captured["file_path"] = file_path
            captured["data"] = data
            return MagicMock()

        manager.async_task_manager.create_save_task = capture_save
        manager.async_task_manager.submit_task = MagicMock()

        label = _FakeLabel("调度中...", full_text="调度中心")
        page = {
            "title": "调度中心",
            "is_mqtt_config_showing": True,
            "current_file": "",
            "focused_card": "",
        }

        assert manager.save_tab_state([label], 0, [page]) is True
        assert captured["data"]["tabs"] == ["调度中心"]
        assert captured["data"]["active_tab_index"] == 0
