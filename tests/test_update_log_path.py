"""更新日志路径解析测试（含 PyInstaller 打包场景模拟）。"""

from __future__ import annotations

import os
import sys
from unittest.mock import patch

from utils.path_manager import PathManager


def test_resolve_data_file_finds_project_update_log():
    pm = PathManager()
    path = pm.resolve_data_file("update_log.txt")
    assert os.path.isfile(path), path
    with open(path, encoding="utf-8") as f:
        head = f.read(20)
    assert head.startswith("## v")


def test_resolve_data_file_frozen_meipass():
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    meipass = project_root

    with patch.object(sys, "frozen", True, create=True):
        with patch.object(sys, "_MEIPASS", meipass, create=True):
            with patch.object(sys, "executable", os.path.join(project_root, "pack", "dist", "X.tools.exe")):
                pm = PathManager()
                path = pm.resolve_data_file("update_log.txt")
                assert os.path.isfile(path)
