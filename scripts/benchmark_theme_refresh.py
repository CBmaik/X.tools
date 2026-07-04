"""主题刷新路径基准：对比 model 全表 refresh vs 视口 refresh。"""

from __future__ import annotations

import sys
import time

sys.path.insert(0, ".")

from PyQt6.QtWidgets import QApplication

from components.table.points_table_model import PointsTableModel


class _StubTable:
    def __init__(self, rows: int = 5000):
        self.points_data = [{"key": f"k{i}"} for i in range(rows)]
        self.is_event_data = False
        self.is_service_data = False
        self._display_rows = rows

    def viewport_row_range(self, buffer=8):
        return 0, min(30 + buffer, self._display_rows - 1)

    def extract_publish_key_from_point(self, point):
        return point.get("key", "")

    def format_timestamp(self, ts):
        return str(ts)

    def _snapshot_nonempty_publish(self, snap):
        return False

    def _normalize_publish_ts_for_compare(self, ts):
        return float(ts or 0)

    def get_point_for_display_row(self, row):
        if 0 <= row < len(self.points_data):
            return self.points_data[row]
        return None


def main() -> None:
    app = QApplication(sys.argv)
    table = _StubTable(5000)
    model = PointsTableModel(table, column_count=8)
    model.set_display_row_count(5000)

    t0 = time.perf_counter()
    model.refresh_all()
    full_ms = (time.perf_counter() - t0) * 1000

    t0 = time.perf_counter()
    model.apply_theme()
    viewport_ms = (time.perf_counter() - t0) * 1000

    print(f"=== theme model refresh (5000 rows) ===")
    print(f"refresh_all: {full_ms:.2f} ms")
    print(f"apply_theme (viewport): {viewport_ms:.2f} ms")
    if viewport_ms > 0:
        print(f"speedup: {full_ms / viewport_ms:.1f}x")
    print("OK")
    app.quit()


if __name__ == "__main__":
    main()
