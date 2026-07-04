"""发布列批量刷新基准：对比全表 refresh vs 视口 refresh 耗时。"""

from __future__ import annotations

import sys
import time

sys.path.insert(0, ".")

from PyQt6.QtWidgets import QApplication

from components.table.publish_snapshot_store import PublishSnapshotStore
from components.table.points_table_model import PointsTableModel


class _StubTable:
    def __init__(self, row_count: int = 500):
        self.points_data = [
            {"key": f"k{i}", "publish_val": "", "ts": 0} for i in range(row_count)
        ]
        self.is_event_data = False
        self.is_service_data = False
        self.publish_snapshot_store = PublishSnapshotStore()

    def extract_publish_key_from_point(self, point):
        return point.get("key", "")

    def format_timestamp(self, ts):
        return str(ts)

    def _snapshot_nonempty_publish(self, snap):
        return bool(str(snap.get("publish_val", "")).strip())

    def _normalize_publish_ts_for_compare(self, ts):
        return float(ts or 0)

    def get_point_for_display_row(self, row):
        if 0 <= row < len(self.points_data):
            return self.points_data[row]
        return None


def _make_batch(n: int) -> dict:
    return {
        f"k{i}": {"publish_val": str(i * 1.5), "ts": 1_700_000_000_000 + i}
        for i in range(n)
    }


def bench_store_apply(n: int) -> float:
    store = PublishSnapshotStore()
    batch = _make_batch(n)
    t0 = time.perf_counter()
    store.apply_batch(batch)
    return (time.perf_counter() - t0) * 1000


def bench_viewport_refresh(app, n: int, viewport: int) -> tuple[float, float]:
    table = _StubTable(n)
    model = PointsTableModel(table, column_count=8)
    model.set_display_row_count(n)
    table.publish_snapshot_store.apply_batch(_make_batch(n))

    t0 = time.perf_counter()
    model.refresh_publish_columns()
    full_ms = (time.perf_counter() - t0) * 1000

    t0 = time.perf_counter()
    row_map = {i: f"k{i}" for i in range(viewport)}
    model.apply_publish_batch(row_map)
    viewport_ms = (time.perf_counter() - t0) * 1000
    return full_ms, viewport_ms


def bench_tab_publish_read(tab: str, file_name: str, keys: int) -> float:
    from utils.publish_scope import PublishScope
    from utils import publish_read_service as publish_read

    scope = PublishScope.from_parts(tab, file_name)
    key_list = [f"k{i}" for i in range(keys)]
    t0 = time.perf_counter()
    publish_read.get_point_latest_batch(scope, key_list)
    return (time.perf_counter() - t0) * 1000


def main() -> None:
    app = QApplication(sys.argv)
    row_count = 500
    viewport = 30

    store_ms = bench_store_apply(row_count)
    full_ms, viewport_ms = bench_viewport_refresh(app, row_count, viewport)

    print(f"=== publish display benchmark (rows={row_count}, viewport={viewport}) ===")
    print(f"store.apply_batch({row_count} keys): {store_ms:.2f} ms")
    print(f"refresh_publish_columns (full {row_count} rows): {full_ms:.2f} ms")
    print(f"apply_publish_batch ({viewport} viewport rows): {viewport_ms:.2f} ms")
    if viewport_ms > 0:
        print(f"viewport speedup vs full refresh: {full_ms / viewport_ms:.1f}x")
    try:
        tab_ms = bench_tab_publish_read("_bench", "device.db", 89)
        print(f"tab publish.db batch read (89 keys, empty db): {tab_ms:.2f} ms")
    except Exception as exc:
        print(f"tab publish read skipped: {exc}")
    print("OK")
    app.quit()


if __name__ == "__main__":
    main()
