"""MqttTabLogic 页签改名同步 config 与 MessageBody 单元测试。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from utils.folder_manager import FolderManager
from utils.mqtt.mqtt_tab_logic import MqttTabLogic


@pytest.fixture
def rename_env(tmp_path, monkeypatch):
    config_dir = tmp_path / "config"
    msg_dir = tmp_path / "MessageBody"
    config_dir.mkdir()
    msg_dir.mkdir()

    folder_manager = FolderManager(
        messagebody_dir=str(msg_dir),
        config_dir=str(config_dir),
    )
    monkeypatch.setattr(
        "utils.mqtt.mqtt_tab_logic.global_folder_manager",
        folder_manager,
    )

    config_manager = MagicMock()
    config_manager.get_config_path.side_effect = (
        lambda title: str(config_dir / f"{title}.yaml")
    )
    monkeypatch.setattr(
        "utils.mqtt.mqtt_tab_logic.global_config_manager",
        config_manager,
    )

    mqtt_manager = MagicMock()
    monkeypatch.setattr(
        "utils.mqtt.mqtt_tab_logic.global_mqtt_manager",
        mqtt_manager,
    )

    db_manager = MagicMock()
    monkeypatch.setattr("utils.db_manager.global_db_manager", db_manager)

    return {
        "config_dir": config_dir,
        "msg_dir": msg_dir,
        "mqtt_manager": mqtt_manager,
        "db_manager": db_manager,
    }


class TestMqttTabLogicRename:
    def test_rename_moves_config_and_messagebody(self, rename_env):
        old_title = "天玑"
        new_title = "天玑测试活动时间和环境的手机号"
        (rename_env["config_dir"] / f"{old_title}.yaml").write_text(
            "name: 天玑\nserver: localhost\n",
            encoding="utf-8",
        )
        old_msg = rename_env["msg_dir"] / old_title
        old_msg.mkdir()
        (old_msg / "devices.db").write_bytes(b"sqlite")

        logic = MqttTabLogic()
        ok, error = logic.update_tab_title(old_title, new_title)

        assert ok is True
        assert error == ""
        assert not (rename_env["config_dir"] / f"{old_title}.yaml").exists()
        assert (rename_env["config_dir"] / f"{new_title}.yaml").exists()
        assert not (rename_env["msg_dir"] / old_title).exists()
        assert (rename_env["msg_dir"] / new_title).is_dir()
        assert (rename_env["msg_dir"] / new_title / "devices.db").exists()
        rename_env["mqtt_manager"].update_tab_title.assert_called_once_with(
            old_title, new_title
        )
        rename_env["db_manager"].reload_storage_config.assert_called_once_with(new_title)

    def test_rename_fails_when_messagebody_target_exists(self, rename_env):
        old_title = "天玑"
        new_title = "玉衡"
        (rename_env["config_dir"] / f"{old_title}.yaml").write_text("name: 天玑\n", encoding="utf-8")
        (rename_env["msg_dir"] / old_title).mkdir()
        (rename_env["msg_dir"] / new_title).mkdir()

        logic = MqttTabLogic()
        ok, error = logic.update_tab_title(old_title, new_title)

        assert ok is False
        assert "MessageBody" in error
        assert (rename_env["msg_dir"] / old_title).exists()
        assert (rename_env["config_dir"] / f"{old_title}.yaml").exists()
        rename_env["mqtt_manager"].update_tab_title.assert_not_called()

    def test_rename_fails_when_config_target_exists(self, rename_env):
        old_title = "天玑"
        new_title = "玉衡"
        (rename_env["config_dir"] / f"{old_title}.yaml").write_text("name: 天玑\n", encoding="utf-8")
        (rename_env["config_dir"] / f"{new_title}.yaml").write_text("name: 玉衡\n", encoding="utf-8")
        (rename_env["msg_dir"] / old_title).mkdir()

        logic = MqttTabLogic()
        ok, error = logic.update_tab_title(old_title, new_title)

        assert ok is False
        assert "配置文件已存在" in error
        assert (rename_env["config_dir"] / f"{old_title}.yaml").exists()
        rename_env["mqtt_manager"].update_tab_title.assert_not_called()

    def test_same_title_is_noop(self, rename_env):
        logic = MqttTabLogic()
        ok, error = logic.update_tab_title("天玑", "天玑")
        assert ok is True
        assert error == ""
        rename_env["mqtt_manager"].update_tab_title.assert_not_called()

