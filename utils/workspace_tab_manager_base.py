"""工作区顶栏页签管理器（MQTT / HTTP）共享逻辑。"""

from __future__ import annotations

import importlib
from typing import Iterable, Optional

from PyQt6.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLayout, QSizePolicy, QVBoxLayout, QWidget

from utils.logger import global_logger


class WorkspaceTabManagerBase(QWidget):
    tab_changed = pyqtSignal(str)

    page_type: str = "mqtt"

    def _init_workspace_state(self, parent, tooltip, main_window) -> None:
        self.parent = parent
        self.tooltip = tooltip
        self.main_window = main_window
        self.tabs: list = []
        self.active_tab_index = 0
        self.tab_pages: list = []
        self.close_buttons: list = []
        self.tab_labels: list = []
        self.tab_separators: list = []
        self.status_indicators: list = []
        self.hovered_tab_index = -1
        self._resize_debounce_timer: Optional[QTimer] = None

    def _init_workspace_managers(self) -> None:
        TabUIManager = importlib.import_module("utils.tab_ui_manager").TabUIManager
        TabStateManager = importlib.import_module("utils.tab_state_manager").TabStateManager
        TabPageCreator = importlib.import_module("utils.tab_page_creator").TabPageCreator
        TabPageSwitcher = importlib.import_module("utils.tab_page_switcher").TabPageSwitcher
        TabCloseHandler = importlib.import_module("utils.tab_close_handler").TabCloseHandler

        self.tab_ui_manager = TabUIManager(parent=self, tooltip=self.tooltip)
        self.tab_state_manager = TabStateManager(parent=self, page_type=self.page_type)
        self.tab_page_creator = TabPageCreator(parent=self, tooltip=self.tooltip)
        self.tab_page_switcher = TabPageSwitcher(
            parent=self,
            tab_page_creator=self.tab_page_creator,
        )
        self.tab_close_handler = TabCloseHandler(parent=self, tooltip=self.tooltip)

    def _finish_workspace_setup(self) -> None:
        self.init_layout()
        self.init_top_container()
        self.tab_page_creator.init_page_container(self)

        PageManager = importlib.import_module("page_manager").PageManager
        self.page_manager = PageManager(
            self.page_container, tooltip=self.tooltip, tab_manager=self
        )

        self.tab_container.installEventFilter(self)
        self.parent.installEventFilter(self)
        # splash 期间延后页签恢复，避免异步回调在启动重活中嵌套卡死 GUI
        mw = getattr(self, "main_window", None)
        if mw is not None and getattr(mw, "_splash", None) is not None:
            self._tab_state_load_deferred = True
        else:
            self._tab_state_load_deferred = False
            self.load_tab_state()
        self.update_tab_widths()
        self._attach_tab_slide_chrome()

    def begin_deferred_tab_state_load(self) -> None:
        """splash 关闭后启动延后的页签状态恢复。"""
        if not getattr(self, "_tab_state_load_deferred", False):
            return
        self._tab_state_load_deferred = False
        self.load_tab_state()

    def init_layout(self) -> None:
        self.layout = QVBoxLayout(self)
        self.layout.setSpacing(0)
        self.layout.setContentsMargins(0, 0, 0, 0)

    def init_top_container(self) -> None:
        from utils.left_container.layout_constants import LEFT_TOP_BAR_MARGIN_TOP

        global_style_manager = importlib.import_module("utils.style_manager").global_style_manager
        self.top_container = QWidget(self)
        self.top_container.setStyleSheet(global_style_manager.get_style("tab", "top_container"))
        top_layout = QHBoxLayout(self.top_container)
        top_layout.setSpacing(0)
        # 上下左右 4：活动页签胶囊上间距；左侧容器顶栏共用 LEFT_TOP_BAR_MARGIN_TOP
        m = int(LEFT_TOP_BAR_MARGIN_TOP)
        top_layout.setContentsMargins(m, m, m, m)

        self.init_tab_container()
        self.tab_container.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        top_layout.addWidget(self.tab_container, 1)

        self.window_controls = self.init_window_controls()
        top_layout.addWidget(self.window_controls, 0, Qt.AlignmentFlag.AlignRight)
        self.layout.addWidget(self.top_container)

    def _create_tab_bar_container(self) -> None:
        global_style_manager = importlib.import_module("utils.style_manager").global_style_manager
        self.tab_container = QWidget(self.top_container)
        self.tab_container.setStyleSheet(global_style_manager.get_style("tab", "bar_container"))
        self.tab_layout = QHBoxLayout(self.tab_container)
        self.tab_layout.setSpacing(0)
        self.tab_layout.setContentsMargins(0, 0, 0, 0)
        self.tab_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.tab_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

    def init_window_controls(self):
        WindowControls = importlib.import_module("components.window_controls").WindowControls
        target_window = self.main_window if self.main_window else self.parent.parent()
        return WindowControls(self, main_window=target_window)

    def _tab_index_for_click_target(self, obj, event):
        if not self.tabs:
            return None
        if getattr(self, "close_buttons", None):
            for btn in self.close_buttons:
                if obj is btn:
                    return None
        if obj == self.tab_container:
            for idx, tab in enumerate(self.tabs):
                if tab.geometry().contains(event.pos()):
                    return idx
            return None
        for idx, tab in enumerate(self.tabs):
            if obj is tab or tab.isAncestorOf(obj):
                return idx
        return None

    def eventFilter(self, obj, event):
        if obj == self.parent and event.type() == QEvent.Type.Resize:
            self._handle_resize_event()
            return super().eventFilter(obj, event)

        if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            tab_index = self._tab_index_for_click_target(obj, event)
            if tab_index is not None:
                self.on_tab_clicked(tab_index)
                return True

        try:
            if self.tabs:
                tab_index = self.tabs.index(obj)
                if event.type() == QEvent.Type.Enter:
                    self.hovered_tab_index = tab_index
                    self.tab_ui_manager.on_tab_enter(
                        tab_index,
                        self.close_buttons,
                        self.active_tab_index,
                        self.hovered_tab_index,
                    )
                    return True
                if event.type() == QEvent.Type.Leave:
                    if self.hovered_tab_index == tab_index:
                        self.hovered_tab_index = -1
                    self.tab_ui_manager.on_tab_leave(
                        tab_index,
                        self.close_buttons,
                        self.active_tab_index,
                        self.hovered_tab_index,
                    )
                    return True
        except ValueError:
            pass

        return super().eventFilter(obj, event)

    def _handle_resize_event(self) -> None:
        if not self.parent or not self.tabs:
            return
        current_width = self.parent.width()
        cached = getattr(self.tab_ui_manager, "_cached_window_width", 0)
        if abs(current_width - cached) > 5:
            self._debounced_update_tab_widths()

    def _debounced_update_tab_widths(self) -> None:
        if self._resize_debounce_timer is None:
            self._resize_debounce_timer = QTimer(self)
            self._resize_debounce_timer.setSingleShot(True)
            self._resize_debounce_timer.timeout.connect(
                lambda: (
                    self.tab_ui_manager.invalidate_tab_width_cache(),
                    self.update_tab_widths(),
                )
            )
        self._resize_debounce_timer.stop()
        self._resize_debounce_timer.start(30)

    def add_new_tab(self, title, *, is_mqtt: Optional[bool] = None):
        if is_mqtt is None:
            is_mqtt = self.page_type == "mqtt"
        return self.tab_ui_manager.add_new_tab(title, self, is_mqtt=is_mqtt)

    def update_tab_widths(self) -> None:
        if not self.tabs or not self.parent:
            return
        self.tab_ui_manager.update_tab_widths(
            self.tabs,
            self.parent.width(),
            self.active_tab_index,
            tab_labels=self.tab_labels,
            is_mqtt=self.page_type == "mqtt",
        )
        self.sync_tab_slide_chrome(animated=False)

    def update_add_tab_button_visibility(self) -> None:
        self.tab_ui_manager.update_add_tab_button_visibility(self.tabs, self.add_tab_btn)

    def update_tab_style(self, previous_index=None) -> None:
        if not self.tabs or not self.tab_labels:
            return
        self.tab_ui_manager.update_tab_style(
            self.tabs,
            self.tab_labels,
            self.active_tab_index,
            previous_index,
            self.close_buttons,
            self.hovered_tab_index,
            self.tab_separators,
        )

    def _attach_tab_slide_chrome(self) -> None:
        from components.workspace_tab_slide_chrome import WorkspaceTabSlideChrome

        chrome = getattr(self, "_tab_slide_chrome", None)
        if chrome is None:
            chrome = WorkspaceTabSlideChrome()
            self._tab_slide_chrome = chrome
        chrome.attach(self)

    def sync_tab_slide_chrome(self, *, animated: bool = False) -> None:
        """对齐/滑动顶栏选中胶囊指示器。"""
        chrome = getattr(self, "_tab_slide_chrome", None)
        if chrome is None:
            return
        if animated:
            chrome.move_to_index(self.active_tab_index, animated=True)
        else:
            chrome.sync_now()

    def on_tab_clicked(self, tab_index) -> None:
        self.tab_page_switcher.on_tab_clicked(tab_index, self)

    def update_tab_title(self, tab_index, new_title) -> bool:
        return self.tab_ui_manager.update_tab_title(tab_index, new_title, self)

    def save_tab_state(self):
        return self.tab_state_manager.save_tab_state(
            self.tab_labels, self.active_tab_index, self.tab_pages
        )

    def load_tab_state(self):
        return self.tab_state_manager.load_tab_state()

    def on_close_tab_clicked(self, tab_index) -> None:
        self.tab_close_handler.on_close_tab_clicked(tab_index, self)

    def _cleanup_manager(self, attr: str, label: str) -> None:
        manager = getattr(self, attr, None)
        if not manager:
            return
        try:
            manager.cleanup()
        except Exception as exc:
            global_logger.error(f"清理{label}失败: {exc}")
        finally:
            setattr(self, attr, None)

    def cleanup_workspace_tab_manager(
        self,
        *,
        manager_label: str,
        page_widget_keys: Iterable[str],
        extra_list_attrs: Iterable[str] = (),
    ) -> None:
        try:
            global_logger.debug(f"开始清理{manager_label}资源")

            chrome = getattr(self, "_tab_slide_chrome", None)
            if chrome is not None:
                try:
                    chrome.cleanup()
                except Exception:
                    pass
                self._tab_slide_chrome = None

            if getattr(self, "tab_container", None):
                try:
                    self.tab_container.removeEventFilter(self)
                except Exception:
                    pass

            if getattr(self, "parent", None):
                try:
                    self.parent.removeEventFilter(self)
                except Exception:
                    pass

            if self._resize_debounce_timer is not None:
                try:
                    self._resize_debounce_timer.stop()
                    try:
                        self._resize_debounce_timer.timeout.disconnect()
                    except TypeError:
                        pass
                    try:
                        self._resize_debounce_timer.deleteLater()
                    except RuntimeError:
                        pass
                except Exception:
                    pass
                self._resize_debounce_timer = None

            for attr, label in (
                ("tab_ui_manager", "TabUIManager"),
                ("tab_state_manager", "TabStateManager"),
                ("tab_page_creator", "TabPageCreator"),
                ("tab_page_switcher", "TabPageSwitcher"),
                ("tab_close_handler", "TabCloseHandler"),
                ("page_manager", "PageManager"),
            ):
                self._cleanup_manager(attr, label)

            self._cleanup_tabs_and_pages(page_widget_keys)

            for attr in (
                "close_buttons",
                "tab_labels",
                "tab_separators",
                "status_indicators",
                *extra_list_attrs,
            ):
                items = getattr(self, attr, None)
                if items is not None:
                    items.clear()
                    setattr(self, attr, None)

            self.parent = None
            self.tooltip = None
            for attr in (
                "page_container",
                "tab_container",
                "page_layout",
                "add_tab_btn",
                "top_container",
                "window_controls",
            ):
                if hasattr(self, attr):
                    setattr(self, attr, None)

            global_logger.debug(f"{manager_label}资源清理完成")
        except Exception as exc:
            global_logger.error(f"清理{manager_label}资源失败: {exc}")

    def _cleanup_tabs_and_pages(self, page_widget_keys: Iterable[str]) -> None:
        if getattr(self, "tabs", None):
            for tab in self.tabs:
                try:
                    tab.removeEventFilter(self)
                    tab.deleteLater()
                except Exception:
                    pass
            self.tabs.clear()
            self.tabs = None

        if getattr(self, "tab_pages", None):
            keys = tuple(page_widget_keys) + ("other_page", "tab_container")
            for page_data in self.tab_pages:
                try:
                    for key in keys:
                        widget = page_data.get(key)
                        if widget is None:
                            continue
                        try:
                            widget.deleteLater()
                        except Exception:
                            pass
                        page_data[key] = None
                    for key in list(page_data.keys()):
                        page_data[key] = None
                except Exception:
                    pass
            self.tab_pages.clear()
            self.tab_pages = None
