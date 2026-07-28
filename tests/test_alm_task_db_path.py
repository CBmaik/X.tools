"""ALM SQLite 必须落在可写 data/，冻结后不得落在 _MEIPASS。"""

from __future__ import annotations

import os
import sys
import unittest
from unittest.mock import patch

from components.alm.http.alm_task_db_schema import ALM_TASK_DB_FILE, get_alm_task_db_path
from utils.path_manager import PathManager


class AlmTaskDbPathTests(unittest.TestCase):
    def test_path_is_under_data_dir(self) -> None:
        path = get_alm_task_db_path()
        self.assertTrue(path.replace("\\", "/").endswith(f"data/{ALM_TASK_DB_FILE}"))
        self.assertEqual(os.path.basename(path), ALM_TASK_DB_FILE)

    def test_frozen_path_uses_exe_dir_not_meipass(self) -> None:
        exe_dir = os.path.abspath(os.path.join("C:", os.sep, "Apps", "X.tools"))
        meipass = os.path.abspath(os.path.join("C:", os.sep, "_MEI123"))

        with (
            patch.object(sys, "frozen", True, create=True),
            patch.object(sys, "_MEIPASS", meipass, create=True),
            patch.object(sys, "executable", os.path.join(exe_dir, "X.tools.exe")),
        ):
            pm = PathManager()
            with patch(
                "components.alm.http.alm_task_db_schema.global_path_manager",
                pm,
            ):
                path = get_alm_task_db_path()

        self.assertTrue(path.startswith(os.path.join(exe_dir, "data")))
        self.assertNotIn("_MEI", path)
        self.assertEqual(os.path.basename(path), ALM_TASK_DB_FILE)


if __name__ == "__main__":
    unittest.main()
