"""TableLoadingOverlay: message helpers, single-overlay reuse, hide after ready."""

from PyQt6.QtWidgets import QApplication, QWidget

# Keep a process-wide QApplication reference; discarding QApplication([]) triggers native crashes.
_APP = None


def _qapp():
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


def test_message_for_tab_index_distinct():
    from components.table_loading_overlay import TableLoadingOverlay

    m0 = TableLoadingOverlay.message_for_tab_index(0)
    m1 = TableLoadingOverlay.message_for_tab_index(1)
    m2 = TableLoadingOverlay.message_for_tab_index(2)
    assert m0 and m1 and m2
    assert len({m0, m1, m2}) == 3


def test_set_message_updates_label():
    _qapp()
    from components.table_loading_overlay import TableLoadingOverlay

    parent = QWidget()
    overlay = TableLoadingOverlay(parent)
    msg = TableLoadingOverlay.message_for_tab_index(1)
    overlay.set_message(msg)
    assert overlay.label.text() == msg


def test_ensure_loading_overlay_reuses_and_hides_orphans():
    _qapp()
    from components.table_loading_overlay import TableLoadingOverlay
    from utils.pages.points_page_creator import PointsPageCreator

    parent = QWidget()
    parent.resize(400, 300)
    keep = TableLoadingOverlay(parent)
    orphan_a = TableLoadingOverlay(parent)
    orphan_b = TableLoadingOverlay(parent)
    assert len(parent.findChildren(TableLoadingOverlay)) == 3

    result = PointsPageCreator._ensure_loading_overlay(parent, keep)
    assert result is keep
    assert orphan_a.isHidden()
    assert orphan_b.isHidden()

    again = PointsPageCreator._ensure_loading_overlay(parent, result)
    assert again is keep
    again.hide()
    assert again.isHidden()

    _qapp().processEvents()
    assert all(c is keep or c.isHidden() for c in parent.findChildren(TableLoadingOverlay))


def test_ensure_loading_overlay_creates_when_none():
    _qapp()
    from components.table_loading_overlay import TableLoadingOverlay
    from utils.pages.points_page_creator import PointsPageCreator

    parent = QWidget()
    overlay = PointsPageCreator._ensure_loading_overlay(parent, None)
    assert isinstance(overlay, TableLoadingOverlay)
    assert overlay.parent() is parent
    overlay.hide()
    assert overlay.isHidden()
    assert PointsPageCreator._ensure_loading_overlay(parent, overlay) is overlay
