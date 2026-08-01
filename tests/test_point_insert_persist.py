"""新增测点：连接池复用时 INSERT 回退须看 rowcount，而非 total_changes。"""

from __future__ import annotations

from unittest.mock import patch

from utils.tab_device_paths import get_logical_device_path
from utils.tab_device_service import TabDeviceService


def test_update_single_row_inserts_new_point_after_prior_writes(tmp_path):
    """同一连接上已有写入后，新增测点仍应 INSERT 持久化。"""
    tab = "persist_new_point_after_writes"
    file_name = "device_points.db"
    messagebody = tmp_path / "MessageBody"
    (messagebody / tab).mkdir(parents=True)

    with patch(
        "utils.path_manager.global_path_manager.get_messagebody_path",
        return_value=str(messagebody),
    ), patch(
        "utils.tab_device_service.TabDeviceService.ensure_tab_ready",
        return_value=None,
    ), patch(
        "utils.tab_device_migrator.maybe_migrate_tab",
        return_value=None,
    ):
        from utils.tab_device_store import TabDeviceStore

        TabDeviceStore.drop_tab(tab)
        assert TabDeviceService.create_device(
            tab, file_name, "devkey123456789", "SN12345678901234567"
        )
        logical_path = get_logical_device_path(tab, file_name)

        # 先写入一条，使连接池 connection.total_changes > 0
        assert TabDeviceService.update_single_row(
            tab,
            file_name,
            logical_path,
            {
                "_name": "已有测点",
                "key": "existing_key",
                "val": "1",
                "ts": 100,
                "unit": "",
                "readWrite": "r",
            },
            table_name="points",
        )

        # 再新增另一条（UPDATE 命中 0 行，必须走 INSERT）
        assert TabDeviceService.update_single_row(
            tab,
            file_name,
            logical_path,
            {
                "_name": "新增测点",
                "key": "new_point_key",
                "val": "2",
                "ts": 200,
                "unit": "",
                "readWrite": "r",
            },
            table_name="points",
        )

        points = TabDeviceService.get_points_data(logical_path)
        keys = {str(item.get("key", "")).strip() for item in points}
        assert "existing_key" in keys
        assert "new_point_key" in keys

        info = TabDeviceService.get_file_info(tab, file_name)
        assert info[0] >= 2  # points_count

        TabDeviceStore.drop_tab(tab)
