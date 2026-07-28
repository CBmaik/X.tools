"""X.tools 品牌芯片点击切换更新日志。"""

from unittest.mock import MagicMock

from PyQt6.QtCore import Qt, QPointF, QEvent
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication, QLabel


_APP = None


def _qapp():
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


def _make_manager():
    from utils.left_container.container_manager import LeftContainerManager

    mgr = LeftContainerManager.__new__(LeftContainerManager)
    ulm = MagicMock()
    ulm.is_update_log_showing = False

    def _show():
        ulm.is_update_log_showing = True

    def _hide():
        ulm.is_update_log_showing = False

    ulm.show_update_log.side_effect = _show
    ulm.hide_update_log.side_effect = _hide
    mgr.update_log_manager = ulm
    mgr.xtools_label = QLabel("X.mqtt")
    mgr.xtools_label.mousePressEvent = mgr._on_xtools_label_mouse_press
    return mgr


def _left_click_event():
    return QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(1, 1),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )


def test_brand_click_shows_then_hides_update_log():
    _qapp()
    mgr = _make_manager()

    mgr.xtools_label.mousePressEvent(_left_click_event())
    mgr.update_log_manager.show_update_log.assert_called_once()
    mgr.update_log_manager.hide_update_log.assert_not_called()
    assert mgr.update_log_manager.is_update_log_showing is True

    mgr.xtools_label.mousePressEvent(_left_click_event())
    mgr.update_log_manager.hide_update_log.assert_called_once()
    assert mgr.update_log_manager.is_update_log_showing is False


def test_on_update_log_clicked_noop_without_manager():
    from utils.left_container.container_manager import LeftContainerManager

    mgr = LeftContainerManager.__new__(LeftContainerManager)
    mgr.update_log_manager = None
    mgr.on_update_log_clicked()  # should not raise
