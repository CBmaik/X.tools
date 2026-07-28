"""设备卡片头像 store / 校验测试。"""

from __future__ import annotations

import os

import pytest

from utils.card_avatar_store import (
    builtin_ids,
    builtin_path,
    builtin_picker_ids,
    get_card_avatar,
    load_card_avatars,
    remove_card_avatar,
    rename_card_avatar,
    resolve_avatar_image_path,
    save_custom_avatar,
    set_card_avatar,
    validate_upload_file,
)


@pytest.fixture
def tab_title(tmp_path, monkeypatch):
    title = "avatar_test_tab"
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    creatives = tmp_path / "creatives" / "device_avatars"
    creatives.mkdir(parents=True)
    minimal_png = b"\x89PNG\r\n\x1a\n"
    for aid in builtin_ids():
        (creatives / f"{aid}.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"/>',
            encoding="utf-8",
        )
    # default 与线上一致：优先 png
    (creatives / "default.png").write_bytes(minimal_png)
    (tmp_path / "creatives" / "X.tools.png").write_bytes(minimal_png)

    monkeypatch.setattr(
        "utils.path_manager.global_path_manager.get_config_path",
        lambda: str(config_dir),
    )
    monkeypatch.setattr(
        "utils.path_manager.global_path_manager.get_creatives_path",
        lambda: str(tmp_path / "creatives"),
    )
    monkeypatch.setattr(
        "utils.path_manager.global_path_manager.get_icon_path",
        lambda name: str(tmp_path / "creatives" / "X.tools.png"),
    )

    # Route config_manager paths into tmp
    from utils.config_manager import global_config_manager

    monkeypatch.setattr(global_config_manager, "config_dir", str(config_dir))

    def _get_config_path(filename, file_format=None):
        if "." in str(filename):
            return str(config_dir / filename)
        ext = file_format or getattr(global_config_manager, "default_format", "yaml")
        return str(config_dir / f"{filename}.{ext}")

    monkeypatch.setattr(global_config_manager, "get_config_path", _get_config_path)
    return title


def test_default_when_missing(tab_title):
    entry = get_card_avatar(tab_title, "device.db")
    assert entry["source"] == "default"
    path = resolve_avatar_image_path(tab_title, "device.db")
    assert path.endswith("default.png")
    assert os.path.isfile(path)


def test_set_builtin_and_load(tab_title):
    assert set_card_avatar(tab_title, "a.db", "builtin", "mcb")
    entry = get_card_avatar(tab_title, "a.db")
    assert entry == {"source": "builtin", "value": "mcb"}
    assert "a.db" in load_card_avatars(tab_title)
    path = resolve_avatar_image_path(tab_title, "a.db")
    assert path.endswith("mcb.svg") or path.endswith("mcb.png")


def test_set_default_clears(tab_title):
    set_card_avatar(tab_title, "a.db", "builtin", "meter")
    set_card_avatar(tab_title, "a.db", "default", "")
    assert get_card_avatar(tab_title, "a.db")["source"] == "default"
    assert "a.db" not in load_card_avatars(tab_title)


def test_validate_upload_rejects_bad_ext(tmp_path):
    bad = tmp_path / "x.gif"
    bad.write_bytes(b"GIF89a")
    ok, err = validate_upload_file(str(bad))
    assert ok is False
    assert "支持" in err


def test_validate_upload_rejects_oversized(tmp_path):
    big = tmp_path / "big.png"
    big.write_bytes(b"0" * (2 * 1024 * 1024 + 10))
    ok, err = validate_upload_file(str(big))
    assert ok is False
    assert "2MB" in err


def test_save_custom_avatar(tab_title, tmp_path):
    src = tmp_path / "upload.png"
    src.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    ok, rel = save_custom_avatar(tab_title, "dev.db", str(src))
    assert ok is True
    entry = get_card_avatar(tab_title, "dev.db")
    assert entry["source"] == "custom"
    assert entry["value"].endswith(".png")
    path = resolve_avatar_image_path(tab_title, "dev.db")
    assert os.path.isfile(path)


def test_rename_and_remove(tab_title):
    set_card_avatar(tab_title, "old.db", "builtin", "smoke")
    rename_card_avatar(tab_title, "old.db", "new.db")
    assert "old.db" not in load_card_avatars(tab_title)
    assert get_card_avatar(tab_title, "new.db")["value"] == "smoke"
    remove_card_avatar(tab_title, "new.db")
    assert "new.db" not in load_card_avatars(tab_title)


def test_builtin_path_fallback(tab_title):
    assert os.path.isfile(builtin_path("default"))
    assert os.path.isfile(builtin_path("not-exist-id"))


def test_builtin_picker_ids_excludes_default():
    ids = builtin_picker_ids()
    assert "default" not in ids
    assert "mcb" in ids
    assert "default" in builtin_ids()
