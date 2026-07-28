"""BI 筛选条宽/窄 reflow 与宽度策略。"""

from __future__ import annotations

from PyQt6.QtWidgets import QApplication, QSizePolicy

from components.bi.bi_scope_filter import BiScopeFilterBar, _BI_PROJECT_MAX_W


_APP = None


def _qapp():
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


def test_email_filter_bar_project_has_max_width_and_date_fixed():
    _qapp()
    bar = BiScopeFilterBar(None, include_created_date=True, include_creator_filter=True)
    assert bar.project_combo.maximumWidth() == _BI_PROJECT_MAX_W
    assert bar.created_date_range is not None
    assert (
        bar.created_date_range.sizePolicy().horizontalPolicy()
        == QSizePolicy.Policy.Fixed
    )


def test_preview_project_sprint_fits_single_row():
    """缺陷可视化：项目+迭代能一行放下时不应拆成两行。"""
    _qapp()
    bar = BiScopeFilterBar(
        None,
        include_created_date=False,
        sprint_multi_select=True,
        include_member_filter=False,
        include_sprint_filter=True,
    )
    bar.resize(900, 80)
    bar.show()
    QApplication.processEvents()
    bar._reflow_mode = None
    bar._reflow_filter_rows()
    assert bar._reflow_mode == "wide"
    assert not bar._row2_host.isVisible()
    assert bar._can_fit_single_row(900 - 24)


def test_filter_bar_reflow_narrow_only_when_too_tight():
    _qapp()
    bar = BiScopeFilterBar(None, include_created_date=True, include_creator_filter=True)
    needed = bar._estimate_slots_row_width(list(bar._reflow_slots))
    bar.resize(max(120, needed // 2), 80)
    bar.show()
    QApplication.processEvents()
    bar._reflow_mode = None
    bar._reflow_filter_rows()
    assert bar._reflow_mode == "narrow"
    assert bar._row2_host.isVisible()


def test_filter_bar_reflow_wide_when_space_enough():
    _qapp()
    bar = BiScopeFilterBar(None, include_created_date=True, include_creator_filter=True)
    needed = bar._estimate_slots_row_width(list(bar._reflow_slots))
    bar.resize(needed + 80, 80)
    bar.show()
    QApplication.processEvents()
    bar._reflow_mode = None
    bar._reflow_filter_rows()
    assert bar._reflow_mode == "wide"
    assert not bar._row2_host.isVisible()


def test_escape_filter_bar_packs_compact_widths():
    _qapp()
    bar = BiScopeFilterBar(
        None,
        include_sprint_filter=False,
        include_escape_defect_filters=True,
        include_escape_created_period=True,
        layout_profile="escape",
    )
    bar.resize(1200, 120)
    bar.show()
    QApplication.processEvents()
    assert bar.project_combo.maximumWidth() == 360
    assert bar.escape_created_period_filter is not None
    assert (
        bar.escape_created_period_filter.sizePolicy().horizontalPolicy()
        == QSizePolicy.Policy.Preferred
    )
    assert bar.defect_level_filter.maximumWidth() == 160
    assert bar._row2_host.isHidden()
