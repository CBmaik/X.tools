"""SearchableFilterCombo 展示文案省略与 tooltip。"""

from __future__ import annotations

from PyQt6.QtWidgets import QApplication

from components.common.searchable_filter_combo import (
    SearchableFilterCombo,
    SearchableMultiFilterCombo,
    _apply_elided_line_edit,
)


_APP = None


def _qapp():
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


def test_apply_elided_line_edit_sets_tooltip_and_ellipsis():
    from PyQt6.QtWidgets import QLineEdit

    _qapp()
    edit = QLineEdit()
    edit.resize(80, 28)
    long_name = "UR24001—集团统一综合能源管理控制平台项目名称很长"
    _apply_elided_line_edit(edit, long_name)
    assert edit.toolTip() == long_name
    assert edit.text() != long_name
    assert "…" in edit.text() or "..." in edit.text() or edit.text().endswith("…")


def test_single_combo_elides_selection_and_keeps_full_tooltip():
    _qapp()
    combo = SearchableFilterCombo(
        None,
        uuid_key="project_uuid",
        name_key="project_name",
        placeholder="请选择项目",
        clearable=True,
    )
    combo.resize(200, 28)
    combo.show()
    QApplication.processEvents()
    long_name = "UR24001—集团统一综合能源管理控制平台"
    combo.set_options(
        [{"project_uuid": "p1", "project_name": long_name}],
        preferred_uuid="p1",
    )
    QApplication.processEvents()
    combo._refresh_display_elide()
    assert combo._display.toolTip() == long_name
    assert combo._display_full_text == long_name


def test_multi_combo_elides_single_name():
    _qapp()
    combo = SearchableMultiFilterCombo(
        None,
        uuid_key="owner_uuid",
        name_key="owner_name",
        placeholder="请选择",
        clearable=True,
    )
    combo.resize(160, 28)
    combo.show()
    QApplication.processEvents()
    long_name = "超长创建人姓名用于验证省略显示效果"
    combo.set_options(
        [{"owner_uuid": "u1", "owner_name": long_name}],
        preferred_uuids=["u1"],
    )
    QApplication.processEvents()
    combo._refresh_display_elide()
    assert combo._display.toolTip() == long_name
