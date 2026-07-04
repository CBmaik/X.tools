"""日志文本选择控制器单元测试"""
import unittest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtWidgets import QApplication, QListView
from PyQt6.QtGui import QStandardItemModel, QStandardItem


class TestLogTextSelectionDestruction(unittest.TestCase):
    """测试 LogTextSelectionController 在视图销毁后的行为"""

    def setUp(self):
        """测试前准备"""
        if not QApplication.instance():
            self.app = QApplication(sys.argv)
        else:
            self.app = QApplication.instance()

    def tearDown(self):
        """测试后清理"""
        pass

    def test_event_filter_after_view_destroyed(self):
        """测试视图销毁后 eventFilter 不会抛出 RuntimeError"""
        from components.log.log_list_view import LogListView
        from components.log.log_text_selection import LogTextSelectionController
        from PyQt6.QtGui import QMouseEvent

        view = LogListView()
        model = QStandardItemModel()
        model.appendRow([QStandardItem("Test log message")])
        view.setModel(model)
        
        controller = LogTextSelectionController(view)
        viewport = view.viewport()
        
        viewport.installEventFilter(controller)
        
        del view
        
        from PyQt6.QtCore import QPointF
        event = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(0, 0), 
                           Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, 
                           Qt.KeyboardModifier.NoModifier)
        try:
            result = controller.eventFilter(viewport, event)
        except RuntimeError as e:
            if "wrapped C/C++ object" in str(e):
                self.fail(f"eventFilter 抛出 RuntimeError: {e}")
            raise

    def test_clear_selection_after_view_destroyed(self):
        """测试视图销毁后 clear_selection 不会抛出 RuntimeError"""
        from components.log.log_list_view import LogListView
        from components.log.log_text_selection import LogTextSelectionController

        view = LogListView()
        model = QStandardItemModel()
        model.appendRow([QStandardItem("Test log message")])
        view.setModel(model)
        
        controller = LogTextSelectionController(view)
        controller._anchor = controller._cursor = None
        
        del view
        
        try:
            controller.clear_selection()
        except RuntimeError as e:
            if "wrapped C/C++ object" in str(e):
                self.fail(f"clear_selection 抛出 RuntimeError: {e}")
            raise

    def test_select_all_after_view_destroyed(self):
        """测试视图销毁后 select_all 不会抛出 RuntimeError"""
        from components.log.log_list_view import LogListView
        from components.log.log_text_selection import LogTextSelectionController

        view = LogListView()
        model = QStandardItemModel()
        model.appendRow([QStandardItem("Test log message")])
        view.setModel(model)
        
        controller = LogTextSelectionController(view)
        
        del view
        
        try:
            controller.select_all()
        except RuntimeError as e:
            if "wrapped C/C++ object" in str(e):
                self.fail(f"select_all 抛出 RuntimeError: {e}")
            raise

    def test_display_text_at_after_view_destroyed(self):
        """测试视图销毁后 _display_text_at 不会抛出 RuntimeError"""
        from components.log.log_list_view import LogListView
        from components.log.log_text_selection import LogTextSelectionController

        view = LogListView()
        model = QStandardItemModel()
        model.appendRow([QStandardItem("Test log message")])
        view.setModel(model)
        
        controller = LogTextSelectionController(view)
        
        del view
        
        try:
            result = controller._display_text_at(0)
        except RuntimeError as e:
            if "wrapped C/C++ object" in str(e):
                self.fail(f"_display_text_at 抛出 RuntimeError: {e}")
            raise

    def test_hit_test_viewport_after_view_destroyed(self):
        """测试视图销毁后 hit_test_viewport 不会抛出 RuntimeError"""
        from components.log.log_list_view import LogListView
        from components.log.log_text_selection import LogTextSelectionController

        view = LogListView()
        model = QStandardItemModel()
        model.appendRow([QStandardItem("Test log message")])
        view.setModel(model)
        
        controller = LogTextSelectionController(view)
        
        del view
        
        try:
            result = controller.hit_test_viewport(QPoint(10, 10))
        except RuntimeError as e:
            if "wrapped C/C++ object" in str(e):
                self.fail(f"hit_test_viewport 抛出 RuntimeError: {e}")
            raise


class TestLogTextSelectionBasic(unittest.TestCase):
    """测试 LogTextSelectionController 基本功能"""

    def setUp(self):
        """测试前准备"""
        if not QApplication.instance():
            self.app = QApplication(sys.argv)
        else:
            self.app = QApplication.instance()

    def tearDown(self):
        """测试后清理"""
        pass

    def test_has_selection(self):
        """测试 has_selection 方法"""
        from components.log.log_list_view import LogListView
        from components.log.log_text_selection import LogTextSelectionController, TextPos

        view = LogListView()
        controller = LogTextSelectionController(view)
        
        self.assertFalse(controller.has_selection())
        
        controller._anchor = TextPos(0, 0)
        controller._cursor = TextPos(0, 5)
        self.assertTrue(controller.has_selection())
        
        controller._anchor = TextPos(0, 0)
        controller._cursor = TextPos(0, 0)
        self.assertFalse(controller.has_selection())

    def test_clear_selection(self):
        """测试 clear_selection 方法"""
        from components.log.log_list_view import LogListView
        from components.log.log_text_selection import LogTextSelectionController, TextPos

        view = LogListView()
        controller = LogTextSelectionController(view)
        
        controller._anchor = TextPos(0, 0)
        controller._cursor = TextPos(0, 5)
        controller._dragging = True
        
        controller.clear_selection()
        
        self.assertIsNone(controller._anchor)
        self.assertIsNone(controller._cursor)
        self.assertFalse(controller._dragging)

    def test_normalized_range(self):
        """测试 normalized_range 方法"""
        from components.log.log_list_view import LogListView
        from components.log.log_text_selection import LogTextSelectionController, TextPos

        view = LogListView()
        controller = LogTextSelectionController(view)
        
        controller._anchor = TextPos(2, 10)
        controller._cursor = TextPos(1, 5)
        
        result = controller.normalized_range()
        self.assertIsNotNone(result)
        start, end = result
        self.assertEqual(start.row, 1)
        self.assertEqual(start.offset, 5)
        self.assertEqual(end.row, 2)
        self.assertEqual(end.offset, 10)


if __name__ == '__main__':
    unittest.main()