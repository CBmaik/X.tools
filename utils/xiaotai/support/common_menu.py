from PyQt6.QtWidgets import QMenu, QWidget, QStyleFactory

from utils.xiaotai.support.styles import global_style_manager


class CommonMenu(QMenu):
    """公共 QMenu：统一 Fusion 样式与主题刷新。"""

    _active_instances: list["CommonMenu"] = []

    def __init__(self, parent=None):
        super().__init__(parent)
        CommonMenu._active_instances.append(self)
        self.destroyed.connect(self._on_destroyed)

        self.menu_items = []

        fusion = QStyleFactory.create("Fusion")
        if fusion is not None:
            self.setStyle(fusion)
        self.apply_theme()
        self.setTearOffEnabled(False)

    @classmethod
    def active_instances(cls) -> list["CommonMenu"]:
        return [item for item in cls._active_instances if item is not None]

    def _on_destroyed(self, *_args) -> None:
        try:
            CommonMenu._active_instances.remove(self)
        except ValueError:
            pass

    def apply_theme(self) -> None:
        self.setStyleSheet(global_style_manager.get_style("menu"))

    def add_option(self, text, callback=None, icon: str = ""):
        label = f"{icon} {text}".strip() if icon else str(text)
        action = self.addAction(label)
        if callback is not None:
            action.triggered.connect(callback)
        self.menu_items.append((text, action))
        return action

    def add_separator(self):
        self.addSeparator()

    def show_menu(self, pos):
        self.apply_theme()
        self.exec(pos)
