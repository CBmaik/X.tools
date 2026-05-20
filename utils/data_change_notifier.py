from PyQt6.QtCore import QObject, pyqtSignal


class DataChangeNotifier(QObject):
    data_changed = pyqtSignal()


global_data_change_notifier = DataChangeNotifier()

