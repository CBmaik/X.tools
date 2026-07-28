"""ALM 成员卡复用 MQTT FileCard 表面样式。"""

from __future__ import annotations

from PyQt6.QtWidgets import QApplication

from components.alm.ui.alm_member_card import AlmMemberCard
from utils.file_card_styles import FILE_CARD_HEIGHT_PX


_APP = None


def _qapp():
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


def test_alm_member_card_reuses_file_card_surface_and_height():
    _qapp()
    card = AlmMemberCard()
    assert card.height() == FILE_CARD_HEIGHT_PX
    surface = card.findChild(type(card.background_widget), "FileCardSurface")
    assert surface is not None
    assert surface.objectName() == "FileCardSurface"

    card.set_member(
        "陈超",
        {"task_count": 16, "defect_count": 146, "test_case_count": 195},
        focused=True,
    )
    assert card._name_label.text() == "陈超"
    assert card._focused is True
    # 有指标时「暂无数据」隐藏
    assert card._empty_metric.isHidden()
    visible_metrics = [m for _f, m, _c in card._metric_rows if not m.isHidden()]
    assert len(visible_metrics) == 3


def test_alm_member_card_outer_margins_match_mqtt():
    from utils.left_container.layout_constants import LEFT_MARGIN_H

    _qapp()
    card = AlmMemberCard()
    margins = card.layout().contentsMargins()
    assert margins.left() == LEFT_MARGIN_H
    assert margins.right() == LEFT_MARGIN_H


def test_alm_member_card_empty_metrics():
    _qapp()
    card = AlmMemberCard()
    card.set_member("空", {})
    assert not card._empty_metric.isHidden()
