from PyQt6.QtCore import QObject, QRunnable, pyqtSignal


class AsyncTaskFinishedSignal(QObject):
    finished = pyqtSignal(object)
    error = pyqtSignal(object)


class AsyncTask(QRunnable):
    def __init__(self, *args, **kwargs):
        super().__init__()
        self.signals = AsyncTaskFinishedSignal()

    def run(self):
        self.signals.finished.emit(None)


class _TaskManager:
    def start(self, task):
        try:
            task.run()
        except Exception as exc:
            if hasattr(task, "signals"):
                task.signals.error.emit(exc)


global_task_manager = _TaskManager()

