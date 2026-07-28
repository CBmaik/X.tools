"""事件页切换设备：file_ctx 跟新设备 + hydrator data_type 缓存隔离。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from components.table.publish_hydrator import PublishHydrator, _make_file_key
from utils.pages.points_page_creator import PointsPageCreator


class TestFileCtxDeviceResolve:
    def test_current_file_name_follows_ctx(self):
        file_ctx = {"file_name": "device_a.db", "points_data": []}
        assert PointsPageCreator._current_file_name(file_ctx) == "device_a.db"
        file_ctx["file_name"] = "device_b.db"
        assert PointsPageCreator._current_file_name(file_ctx) == "device_b.db"

    def test_current_file_path_rebuilds_after_switch(self):
        file_ctx = {"file_name": "device_a.db"}
        with patch(
            "utils.pages.points_page_creator.global_path_manager.get_messagebody_path",
            return_value=r"C:\mb",
        ):
            path_a = PointsPageCreator._current_file_path("tab1", file_ctx)
            file_ctx["file_name"] = "device_b.db"
            path_b = PointsPageCreator._current_file_path("tab1", file_ctx)
        assert path_a.endswith("device_a.db")
        assert path_b.endswith("device_b.db")
        assert path_a != path_b

    def test_empty_ctx_returns_empty_path(self):
        assert PointsPageCreator._current_file_name(None) == ""
        assert PointsPageCreator._current_file_path("tab", None) == ""
        assert PointsPageCreator._current_file_path("", {"file_name": "x.db"}) == ""


class TestHydratorDataTypeIsolation:
    def setup_method(self):
        # 使用独立实例，避免污染全局单例
        self.hydrator = PublishHydrator.__new__(PublishHydrator)
        self.hydrator._hydrator_initialized = False
        self.hydrator._entries = {}
        self.hydrator._entries_lock = __import__("threading").Lock()
        self.hydrator._table_generations = {}
        self.hydrator._gen_lock = __import__("threading").Lock()
        self.hydrator._table_refs = {}
        # 跳过 QObject init（无 Qt 事件循环也能测缓存字典）
        self.hydrator._hydrator_initialized = True

    def test_make_file_key_includes_data_type(self):
        assert _make_file_key("t", "f.db", "event") == ("t", "f.db", "event")
        assert _make_file_key("t", "f.db", "point") != _make_file_key(
            "t", "f.db", "event"
        )

    def test_point_and_event_caches_do_not_overlap(self):
        point_key = _make_file_key("tab", "dev.db", "point")
        event_key = _make_file_key("tab", "dev.db", "event")
        from components.table.publish_hydrator import _HydrateEntry

        point_entry = _HydrateEntry(
            hydrated=True,
            rows=[{"point_key": "k1", "publish_val": "p", "ts": 1}],
        )
        event_entry = _HydrateEntry(
            hydrated=True,
            rows=[{"point_key": "k1", "publish_val": "e", "ts": 2}],
        )
        self.hydrator._entries[point_key] = point_entry
        self.hydrator._entries[event_key] = event_entry

        point_batch = self.hydrator.get_batch_from_cache(
            "tab", "dev.db", ["k1"], data_type="point"
        )
        event_batch = self.hydrator.get_batch_from_cache(
            "tab", "dev.db", ["k1"], data_type="event"
        )
        assert point_batch["k1"]["publish_val"] == "p"
        assert event_batch["k1"]["publish_val"] == "e"

    def test_invalidate_only_clears_matching_data_type(self):
        from components.table.publish_hydrator import _HydrateEntry

        self.hydrator._entries[_make_file_key("tab", "dev.db", "point")] = (
            _HydrateEntry(hydrated=True, rows=[{"point_key": "k", "publish_val": "p"}])
        )
        self.hydrator._entries[_make_file_key("tab", "dev.db", "event")] = (
            _HydrateEntry(hydrated=True, rows=[{"point_key": "k", "publish_val": "e"}])
        )
        self.hydrator.invalidate("tab", "dev.db", data_type="point")
        assert (
            self.hydrator.get_cached_rows("tab", "dev.db", data_type="point") is None
        )
        assert self.hydrator.get_cached_rows("tab", "dev.db", data_type="event") == [
            {"point_key": "k", "publish_val": "e"}
        ]

    def test_scope_from_event_table_uses_event_type(self):
        from utils.publish_scope import PublishScope

        table = SimpleNamespace(
            tab_title="t",
            file_name="d.db",
            file_path=None,
            is_event_data=True,
            is_service_data=False,
        )
        with patch(
            "utils.path_manager.global_path_manager.get_messagebody_path",
            return_value=r"C:\mb",
        ):
            scope = PublishScope.from_table(table)
        assert scope is not None
        assert scope.data_type == "event"
        assert _make_file_key(scope.tab_title, scope.file_name, scope.data_type)[
            2
        ] == "event"
