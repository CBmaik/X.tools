"""发布时间新鲜度颜色编码测试。

测试 PointsTableModel 发布时间列(pub_cols[1])在不同新鲜度等级下的
DisplayRole/ForegroundRole/FRESHNESS_DOT_ROLE 返回值，以及委托双色绘制。
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

from components.table.points_table_model import PointsTableModel
from components.table.publish_snapshot_store import PublishSnapshotStore


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


# 固定测试时间（秒），避免依赖真实时间
NOW_S = 1_700_000_000  # 2023-11-14 22:13:20 UTC


def _make_model(qapp, points, is_event=False, is_service=False, editing_rows=None):
    """构造带 mock table 的 PointsTableModel。"""
    table = MagicMock()
    table.is_event_data = is_event
    table.is_service_data = is_service
    table.editing_rows = editing_rows or set()
    table.checkbox_states = {}
    table.points_data = points
    table.get_point_for_display_row = lambda r: (
        points[r] if 0 <= r < len(points) else None
    )
    table.publish_snapshot_store = PublishSnapshotStore()
    table.extract_publish_key_from_point = lambda p: str(p.get("key", "") or "")
    table.format_timestamp = lambda ts: "2024-01-01 12:00:00"
    table.data_formatter = None
    table.device_points_supplier = None

    cols = 13 if is_service else (11 if is_event else 9)
    model = PointsTableModel(table, column_count=cols)
    model.set_display_row_count(len(points))
    return model, table


def _set_snapshot(table, key, ts_ms, publish_val="1.0"):
    """设置指定 key 的发布快照，ts 为毫秒时间戳。"""
    table.publish_snapshot_store.apply_batch(
        {key: {"publish_val": publish_val, "ts": ts_ms}}
    )


# ---------- 测点数据（pub_cols[1] = 6） ----------

def test_freshness_normal_point(qapp):
    """普通测点 Δt < T+5 → DisplayRole="● 正常"，ForegroundRole=normal色，DOT_ROLE=None。"""
    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{"_name": "P1", "key": "k1", "val": "0", "readWrite": "r",
                   "sync": [{"strategy": "loop", "param": 60000}]}]
        model, table = _make_model(qapp, points)
        _set_snapshot(table, "k1", (NOW_S - 30) * 1000)  # 30s前，T=60s，<65s

        idx = model.index(0, 6)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "● 正常"
        fg = model.data(idx, Qt.ItemDataRole.ForegroundRole)
        assert fg is not None
        assert fg == model._freshness_normal_color
        assert model.data(idx, PointsTableModel.FRESHNESS_DOT_ROLE) is None


def test_freshness_normal_at_t_plus_grace_boundary(qapp):
    """Δt=64s < T+5=65s → NORMAL；Δt=66s → DELAYED。"""
    from utils.publish_freshness import (
        FRESHNESS_DELAYED,
        FRESHNESS_NORMAL,
        freshness_level_from_ts,
    )

    assert (
        freshness_level_from_ts(
            (NOW_S - 64) * 1000, period_ms=60_000, now=NOW_S
        )
        == FRESHNESS_NORMAL
    )
    assert (
        freshness_level_from_ts(
            (NOW_S - 66) * 1000, period_ms=60_000, now=NOW_S
        )
        == FRESHNESS_DELAYED
    )


def test_freshness_normal_online_status(qapp):
    """@online_status 测点 Δt < T+5 → 显示时间格式 + 绿色圆点（DOT_ROLE 非空）。"""
    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{"_name": "在线状态", "key": "@online_status", "val": "1",
                   "readWrite": "r", "sync": [{"strategy": "loop", "param": 60000}]}]
        model, table = _make_model(qapp, points)
        _set_snapshot(table, "@online_status", (NOW_S - 30) * 1000)

        idx = model.index(0, 6)
        # DisplayRole 显示时间格式，不是"● 正常"
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "2024-01-01 12:00:00"
        # ForegroundRole 为默认色
        assert model.data(idx, Qt.ItemDataRole.ForegroundRole) == model._publish_time_color
        # FRESHNESS_DOT_ROLE 返回绿色圆点信息
        dot = model.data(idx, PointsTableModel.FRESHNESS_DOT_ROLE)
        assert dot is not None
        assert dot["symbol"] == "●"
        assert dot["color"] == model._freshness_normal_color


def test_freshness_delayed_point(qapp):
    """T+5 ≤ Δt < 3T → DELAYED：DisplayRole="● 延迟"，灰色，DOT_ROLE=None。"""
    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{"_name": "P2", "key": "k2", "val": "0", "readWrite": "r",
                   "sync": [{"strategy": "loop", "param": 60000}]}]
        model, table = _make_model(qapp, points)
        _set_snapshot(table, "k2", (NOW_S - 120) * 1000)  # 120s，65≤120<180

        idx = model.index(0, 6)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "● 延迟"
        assert model.data(idx, Qt.ItemDataRole.ForegroundRole) == model._freshness_delayed_color
        assert model.data(idx, PointsTableModel.FRESHNESS_DOT_ROLE) is None


def test_freshness_abnormal_point(qapp):
    """Δt ≥ 3T → ABNORMAL：时间格式 + 默认色 + 红色圆点。"""
    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{"_name": "P3", "key": "k3", "val": "0", "readWrite": "r",
                   "sync": [{"strategy": "loop", "param": 60000}]}]
        model, table = _make_model(qapp, points)
        _set_snapshot(table, "k3", (NOW_S - 300) * 1000)  # 300s ≥ 180

        idx = model.index(0, 6)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "2024-01-01 12:00:00"
        assert model.data(idx, Qt.ItemDataRole.ForegroundRole) == model._publish_time_color
        dot = model.data(idx, PointsTableModel.FRESHNESS_DOT_ROLE)
        assert dot is not None
        assert dot["color"] == model._freshness_abnormal_color


def test_freshness_nodata_ts_zero(qapp):
    """ts=0 → NODATA：显示"—" + 灰色，DOT_ROLE=None。"""
    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{"_name": "P4", "key": "k4", "val": "0", "readWrite": "r",
                   "sync": [{"strategy": "loop", "param": 60000}]}]
        model, table = _make_model(qapp, points)
        _set_snapshot(table, "k4", 0)  # ts=0

        idx = model.index(0, 6)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "—"
        assert model.data(idx, Qt.ItemDataRole.ForegroundRole) == model._freshness_nodata_color
        assert model.data(idx, PointsTableModel.FRESHNESS_DOT_ROLE) is None


def test_freshness_nodata_no_snapshot(qapp):
    """无快照 → NODATA：显示"—" + 灰色。"""
    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{"_name": "P5", "key": "k5", "val": "0", "readWrite": "r",
                   "sync": [{"strategy": "loop", "param": 60000}]}]
        model, table = _make_model(qapp, points)
        # 不设置快照

        idx = model.index(0, 6)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "—"
        assert model.data(idx, Qt.ItemDataRole.ForegroundRole) == model._freshness_nodata_color


def test_freshness_write_only_off(qapp):
    """readWrite='w' → OFF：显示时间格式 + 默认色，不应用新鲜度。"""
    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{"_name": "P6", "key": "k6", "val": "0", "readWrite": "w",
                   "sync": [{"strategy": "loop", "param": 60000}]}]
        model, table = _make_model(qapp, points)
        _set_snapshot(table, "k6", (NOW_S - 300) * 1000)  # 即使异常也不应用新鲜度

        idx = model.index(0, 6)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "2024-01-01 12:00:00"
        assert model.data(idx, Qt.ItemDataRole.ForegroundRole) == model._publish_time_color
        assert model.data(idx, PointsTableModel.FRESHNESS_DOT_ROLE) is None


# ---------- 事件数据（pub_cols[1] = 8）：与测点相同 T+5 / 3T ----------

def test_freshness_event_normal(qapp):
    """事件 Δt < T+5（默认 T=60s）→ NORMAL：显示"● 正常"。"""
    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{"type": "event", "code": "c1", "key": "ek1",
                   "outParams": [{"key": "Ala_X"}], "expression": ""}]
        model, table = _make_model(qapp, points, is_event=True)
        table.extract_publish_key_from_point = lambda p: str(
            (p.get("outParams") or [{}])[0].get("key", "") or p.get("key", "")
        )
        _set_snapshot(table, "Ala_X", (NOW_S - 30) * 1000)  # 30s < 65s

        idx = model.index(0, 8)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "● 正常"
        assert model.data(idx, Qt.ItemDataRole.ForegroundRole) == model._freshness_normal_color
        assert model.data(idx, PointsTableModel.FRESHNESS_DOT_ROLE) is None


def test_freshness_event_uses_output_point_loop_period(qapp):
    """事件 T 取输出测点 loop：T=10s 时 Δt=20s → DELAYED（≥10+5 且 <30）。"""
    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{"type": "event", "code": "c1", "key": "ek1",
                   "outParams": [{"key": "OutKey"}], "expression": ""}]
        model, table = _make_model(qapp, points, is_event=True)
        table.extract_publish_key_from_point = lambda p: "OutKey"
        table.device_points_supplier = lambda: [
            {"key": "OutKey", "sync": [{"strategy": "loop", "param": 10000}]}
        ]
        _set_snapshot(table, "OutKey", (NOW_S - 20) * 1000)

        idx = model.index(0, 8)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "● 延迟"


def test_freshness_event_delayed(qapp):
    """事件 T+5 ≤ Δt < 3T（默认 T=60）→ DELAYED：DisplayRole="● 延迟"。"""
    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{"type": "event", "code": "c2", "key": "ek2",
                   "outParams": [{"key": "ek2"}], "expression": ""}]
        model, table = _make_model(qapp, points, is_event=True)
        table.extract_publish_key_from_point = lambda p: "ek2"
        _set_snapshot(table, "ek2", (NOW_S - 120) * 1000)  # 120s，65≤120<180

        idx = model.index(0, 8)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "● 延迟"
        assert model.data(idx, Qt.ItemDataRole.ForegroundRole) == model._freshness_delayed_color
        assert model.data(idx, PointsTableModel.FRESHNESS_DOT_ROLE) is None


def test_freshness_event_abnormal(qapp):
    """事件 Δt ≥ 3T（默认 T=60）→ ABNORMAL：时间格式 + 红色圆点。"""
    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{"type": "event", "code": "c3", "key": "ek3",
                   "outParams": [{"key": "ek3"}], "expression": ""}]
        model, table = _make_model(qapp, points, is_event=True)
        table.extract_publish_key_from_point = lambda p: "ek3"
        _set_snapshot(table, "ek3", (NOW_S - 300) * 1000)  # 300s ≥ 180

        idx = model.index(0, 8)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "2024-01-01 12:00:00"
        assert model.data(idx, Qt.ItemDataRole.ForegroundRole) == model._publish_time_color
        dot = model.data(idx, PointsTableModel.FRESHNESS_DOT_ROLE)
        assert dot is not None
        assert dot["color"] == model._freshness_abnormal_color


# ---------- 边界场景 ----------

def test_freshness_change_only_default_period(qapp):
    """仅变位上报(无 loop 策略) → 使用默认 60000ms 周期。"""
    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        # 无 sync 字段 → get_first_loop_period_ms 返回 None → 默认 60000ms
        points = [{"_name": "P7", "key": "k7", "val": "0", "readWrite": "r"}]
        model, table = _make_model(qapp, points)
        _set_snapshot(table, "k7", (NOW_S - 30) * 1000)  # 30s < 60+5 → NORMAL

        idx = model.index(0, 6)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "● 正常"


def test_refresh_visible_publish_freshness_emits_only_on_level_change(qapp):
    """视口新鲜度刷新：level 未变不 emit；变了才 dataChanged。"""
    points = [{"_name": "P10", "key": "k10", "val": "0", "readWrite": "r",
               "sync": [{"strategy": "loop", "param": 60000}]}]
    model, table = _make_model(qapp, points)
    table.viewport_row_range = lambda buffer=0: (0, 0)
    _set_snapshot(table, "k10", (NOW_S - 30) * 1000)

    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        changed = model.refresh_visible_publish_freshness()
        assert changed == 1
        assert model._freshness_level_by_row.get((0, 6)) == 0  # NORMAL

        # 同 level 再刷：不 emit
        with patch.object(model, "dataChanged") as signal:
            assert model.refresh_visible_publish_freshness() == 0
            signal.emit.assert_not_called()

    # 越过 T+5 变为 DELAYED
    with patch("utils.publish_freshness.time.time", return_value=NOW_S + 70):
        with patch.object(model, "dataChanged") as signal:
            assert model.refresh_visible_publish_freshness() == 1
            signal.emit.assert_called()
        assert model._freshness_level_by_row.get((0, 6)) == 1  # DELAYED


def test_freshness_publish_value_unchanged(qapp):
    """发布值列(pub_cols[0])不受新鲜度影响：ForegroundRole 仍为超链接色。"""
    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{"_name": "P8", "key": "k8", "val": "0", "readWrite": "r",
                   "sync": [{"strategy": "loop", "param": 60000}]}]
        model, table = _make_model(qapp, points)
        _set_snapshot(table, "k8", (NOW_S - 300) * 1000, publish_val="99.9")

        idx = model.index(0, 5)  # pub_cols[0] = 5
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "99.9"
        assert model.data(idx, Qt.ItemDataRole.UserRole) == "hyperlink"
        assert model.data(idx, Qt.ItemDataRole.ForegroundRole) == model._hyperlink_color
        # FRESHNESS_DOT_ROLE 不影响发布值列
        assert model.data(idx, PointsTableModel.FRESHNESS_DOT_ROLE) is None


def test_freshness_editing_mode_no_color(qapp):
    """编辑态不应用新鲜度：显示时间格式 + 默认色，DOT_ROLE=None。"""
    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{"_name": "P9", "key": "k9", "val": "0", "readWrite": "r",
                   "sync": [{"strategy": "loop", "param": 60000}]}]
        model, table = _make_model(qapp, points, editing_rows={0})
        _set_snapshot(table, "k9", (NOW_S - 300) * 1000)  # 即使异常
        # 编辑态设置 publish_overrides
        model._publish_overrides[0] = {"publish_time": "2024-01-01 12:00:00"}

        idx = model.index(0, 6)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "2024-01-01 12:00:00"
        assert model.data(idx, Qt.ItemDataRole.ForegroundRole) == model._publish_time_color
        assert model.data(idx, PointsTableModel.FRESHNESS_DOT_ROLE) is None


# ---------- 委托测试 ----------

def test_delegate_freshness_dot_painting(qapp):
    """委托测试：_paint_freshness_dot 调用 drawText 两次（圆点+时间），使用不同颜色。"""
    from components.table.theme_aware_table_delegate import ThemeAwareTableDelegate
    from PyQt6.QtWidgets import QStyleOptionViewItem, QWidget

    widget = QWidget()
    delegate = ThemeAwareTableDelegate()

    # 构造 mock index
    index = MagicMock()
    index.data.side_effect = lambda role: {
        Qt.ItemDataRole.DisplayRole: "2024-01-01 12:00:00",
        Qt.ItemDataRole.ForegroundRole: QColor(100, 100, 100),  # 默认色
        PointsTableModel.FRESHNESS_DOT_ROLE: {"symbol": "●", "color": QColor(220, 38, 38)},  # 红色
    }.get(role)

    # 构造 mock painter
    painter = MagicMock()
    fm = MagicMock()
    fm.horizontalAdvance.return_value = 12
    painter.fontMetrics.return_value = fm

    option = QStyleOptionViewItem()
    option.widget = widget
    option.font = widget.font()

    delegate._paint_freshness_dot(painter, option, index, {"symbol": "●", "color": QColor(220, 38, 38)})

    # 验证 drawText 被调用两次（圆点 + 时间）
    assert painter.drawText.call_count == 2

    # 验证两次 setPen 使用不同颜色（圆点红、时间灰）
    pen_colors = [call.args[0] for call in painter.setPen.call_args_list]
    assert any(c.red() == 220 for c in pen_colors)  # 圆点红色
    assert any(c.red() == 100 for c in pen_colors)  # 时间灰色


def test_delegate_normal_no_dot_painting(qapp):
    """委托测试：正常态(DOT_ROLE=None)走原有 super().paint()，不进入双色绘制。"""
    from components.table.theme_aware_table_delegate import ThemeAwareTableDelegate
    from PyQt6.QtGui import QPainter, QPixmap
    from PyQt6.QtWidgets import QStyleOptionViewItem, QWidget

    widget = QWidget()
    delegate = ThemeAwareTableDelegate()

    # 正常态：FRESHNESS_DOT_ROLE 返回 None
    index = MagicMock()
    index.data.side_effect = lambda role: {
        Qt.ItemDataRole.DisplayRole: "● 正常",
        Qt.ItemDataRole.ForegroundRole: QColor(13, 148, 136),  # primary teal
        Qt.ItemDataRole.UserRole: None,
        PointsTableModel.FRESHNESS_DOT_ROLE: None,
    }.get(role)
    index.isValid.return_value = True

    # 使用真实 QPainter（super().paint() 需要真实 painter）
    pixmap = QPixmap(100, 30)
    painter = QPainter(pixmap)
    option = QStyleOptionViewItem()
    option.rect = pixmap.rect()
    option.widget = widget
    option.font = widget.font()

    # 正常态不应调用 _paint_freshness_dot
    with patch.object(ThemeAwareTableDelegate, "_paint_freshness_dot") as mock_dot:
        try:
            delegate.paint(painter, option, index)
        except Exception:
            # super().paint() 可能因 MagicMock index 抛错，但关键是验证 _paint_freshness_dot 未调用
            pass
        mock_dot.assert_not_called()

    painter.end()


# ---------- 服务数据：入参时间(6) / 出参时间(9) ----------

def test_freshness_service_input_time_normal(qapp):
    """服务入参时间：关联测点 Δt < T+5 → ● 正常。"""
    from utils.service_publish_keys import make_service_publish_key

    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{
            "ServiceName": "Svc",
            "identifier": "SetLog",
            "key": "Log",
            "val": "@online_status",
        }]
        model, table = _make_model(qapp, points, is_service=True)
        table.device_points_supplier = lambda: [
            {"key": "Log", "readWrite": "r", "sync": [{"strategy": "loop", "param": 60000}]},
            {"key": "@online_status", "readWrite": "r", "sync": [{"strategy": "loop", "param": 60000}]},
        ]
        _set_snapshot(table, make_service_publish_key("SetLog", "Log"), (NOW_S - 30) * 1000)

        idx = model.index(0, 6)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "● 正常"
        assert model.data(idx, Qt.ItemDataRole.ForegroundRole) == model._freshness_normal_color
        assert model.data(idx, PointsTableModel.FRESHNESS_DOT_ROLE) is None


def test_freshness_service_output_time_online_status(qapp):
    """服务出参 @online_status：正常态保留时间 + 绿色圆点。"""
    from utils.service_publish_keys import make_service_publish_key

    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{
            "ServiceName": "Svc",
            "identifier": "HeartBeat",
            "key": "x",
            "val": "@online_status",
        }]
        model, table = _make_model(qapp, points, is_service=True)
        table.device_points_supplier = lambda: [
            {"key": "@online_status", "readWrite": "r", "sync": [{"strategy": "loop", "param": 60000}]},
        ]
        _set_snapshot(
            table,
            make_service_publish_key("HeartBeat", "@online_status"),
            (NOW_S - 30) * 1000,
            publish_val="1",
        )

        idx = model.index(0, 9)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "2024-01-01 12:00:00"
        assert model.data(idx, Qt.ItemDataRole.ForegroundRole) == model._publish_time_color
        dot = model.data(idx, PointsTableModel.FRESHNESS_DOT_ROLE)
        assert dot is not None
        assert dot["color"] == model._freshness_normal_color


def test_freshness_service_io_uses_param_point_loop(qapp):
    """服务 T 取关联测点 loop：T=10s 时 Δt=20s → DELAYED。"""
    from utils.service_publish_keys import make_service_publish_key

    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{
            "ServiceName": "Svc",
            "identifier": "S1",
            "key": "Fast",
            "val": "Out",
        }]
        model, table = _make_model(qapp, points, is_service=True)
        table.device_points_supplier = lambda: [
            {"key": "Fast", "readWrite": "r", "sync": [{"strategy": "loop", "param": 10000}]},
            {"key": "Out", "readWrite": "r", "sync": [{"strategy": "loop", "param": 10000}]},
        ]
        _set_snapshot(table, make_service_publish_key("S1", "Fast"), (NOW_S - 20) * 1000)
        _set_snapshot(table, make_service_publish_key("S1", "Out"), (NOW_S - 20) * 1000)

        assert model.data(model.index(0, 6), Qt.ItemDataRole.DisplayRole) == "● 延迟"
        assert model.data(model.index(0, 9), Qt.ItemDataRole.DisplayRole) == "● 延迟"


def test_freshness_service_output_abnormal(qapp):
    """服务出参 Δt ≥ 3T → 时间 + 红色圆点。"""
    from utils.service_publish_keys import make_service_publish_key

    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        points = [{
            "ServiceName": "Svc",
            "identifier": "S2",
            "key": "a",
            "val": "b",
        }]
        model, table = _make_model(qapp, points, is_service=True)
        table.device_points_supplier = lambda: [
            {"key": "b", "readWrite": "r", "sync": [{"strategy": "loop", "param": 60000}]},
        ]
        _set_snapshot(table, make_service_publish_key("S2", "b"), (NOW_S - 300) * 1000)

        idx = model.index(0, 9)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "2024-01-01 12:00:00"
        dot = model.data(idx, PointsTableModel.FRESHNESS_DOT_ROLE)
        assert dot is not None
        assert dot["color"] == model._freshness_abnormal_color


def test_refresh_visible_service_io_freshness(qapp):
    """服务视口刷新应针对入参/出参时间列缓存 level。"""
    from utils.service_publish_keys import make_service_publish_key

    points = [{
        "ServiceName": "Svc",
        "identifier": "S3",
        "key": "In",
        "val": "Out",
    }]
    model, table = _make_model(qapp, points, is_service=True)
    table.viewport_row_range = lambda buffer=0: (0, 0)
    table.device_points_supplier = lambda: [
        {"key": "In", "readWrite": "r", "sync": [{"strategy": "loop", "param": 60000}]},
        {"key": "Out", "readWrite": "r", "sync": [{"strategy": "loop", "param": 60000}]},
    ]
    _set_snapshot(table, make_service_publish_key("S3", "In"), (NOW_S - 30) * 1000)
    _set_snapshot(table, make_service_publish_key("S3", "Out"), (NOW_S - 30) * 1000)

    with patch("utils.publish_freshness.time.time", return_value=NOW_S):
        assert model.refresh_visible_publish_freshness() == 1
        assert model._freshness_level_by_row.get((0, 6)) == 0
        assert model._freshness_level_by_row.get((0, 9)) == 0
        with patch.object(model, "dataChanged") as signal:
            assert model.refresh_visible_publish_freshness() == 0
            signal.emit.assert_not_called()
