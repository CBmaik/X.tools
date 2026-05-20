from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget


class LogContainerUI(QWidget):
    def __init__(self, parent=None, *args, **kwargs):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Log preview"))

