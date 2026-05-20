from PyQt6.QtWidgets import QStyledItemDelegate, QTreeWidget


class HttpMethodDelegate(QStyledItemDelegate):
    pass


class DraggableTreeWidget(QTreeWidget):
    """Frontend-only tree widget placeholder without persistence."""

    def __init__(self, parent=None, *args, **kwargs):
        super().__init__(parent)
        self.setHeaderHidden(True)

