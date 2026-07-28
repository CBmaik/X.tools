"""Quiet metric row: accent dot + label + value."""
from __future__ import annotations

import sys

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication, QWidget

_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def test_metric_row_set_metric_and_height():
    _qapp()
    from components.card_metric_row import CardMetricRow
    from utils.file_card_styles import points_metric_colors

    host = QWidget()
    host.resize(200, 80)
    row = CardMetricRow(host)
    palette = points_metric_colors()
    row.set_palette(
        accent=palette.accent, label_fg=palette.label_fg, value_fg=palette.value_fg
    )
    row.set_metric("测点", 89)
    row.adjustSize()
    host.show()

    assert row._label.text() == "测点"
    assert row._value.text() == "89"
    assert row._value.isVisible()
    assert row.height() <= 20
    assert row.sizeHint().height() <= 20
    # 中文双字标签不得被压窄：宽度应能完整容纳「测点」
    assert row.width() == row.sizeHint().width()
    assert row._label.width() >= row._label.fontMetrics().horizontalAdvance("测点")
    assert palette.accent.isValid()

    row.set_metric("禁用", None)
    assert row._label.text() == "禁用"
    assert row._value.isHidden()

    host.close()
    host.deleteLater()


def test_metric_row_chinese_labels_not_clipped():
    _qapp()
    from components.card_metric_row import CardMetricRow

    host = QWidget()
    for text, n in (("测点", 12), ("事件", 16), ("服务", 4)):
        row = CardMetricRow(host)
        row.set_metric(text, n)
        assert row.sizeHint().width() >= row._content_width()
        assert row._label.width() >= row._label.fontMetrics().boundingRect(text).width()
        # 数字列预留至少三位数宽度，短数字也不挤标签
        assert row._value.width() >= row._value.fontMetrics().horizontalAdvance("999")

    host.close()
    host.deleteLater()


def test_metric_color_palettes_distinct_accents():
    from utils.file_card_styles import (
        disabled_metric_colors,
        event_metric_colors,
        points_metric_colors,
        services_metric_colors,
    )

    accents = [
        points_metric_colors().accent.name(),
        event_metric_colors().accent.name(),
        services_metric_colors().accent.name(),
        disabled_metric_colors().accent.name(),
    ]
    assert len(set(accents)) == 4
