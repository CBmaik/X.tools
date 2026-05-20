from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget


class MqttCustomMessagePanel(QWidget):
    """Static preview panel; no network publish is performed in ST."""

    def __init__(self, parent=None, *args, **kwargs):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        label = QLabel("Custom message preview")
        label.setStyleSheet("color: white;")
        layout.addWidget(label)

