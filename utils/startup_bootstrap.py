"""启动编排器：App Shell 模式下 Phase 2 的分块异步初始化。

将原本阻塞在 window.show() 之前的同步初始化步骤拆分为事件循环友好的分块任务：
- 轻量/必须主线程的步骤由 QTimer.singleShot(0, step) 串联，每步让出主线程，
  保证启动遮罩的动画持续刷新、窗口可拖动。
- 阻塞 I/O（设备库迁移等）放入 BootstrapWorker(QThread)，通过信号回主线程续跑。

绝不触碰 widget：worker 仅做数据/I/O，所有 widget 构造在 content_ready 之后
由主线程的 MainWindow.build_content() 完成。
"""

from __future__ import annotations

from typing import Callable, List, Optional, Tuple

from PyQt6.QtCore import QObject, QTimer, QThread, pyqtSignal


class BootstrapWorker(QThread):
    """在后台线程执行阻塞型启动任务（DB 迁移、文件扫描等）。"""

    progress = pyqtSignal(str)
    finished_ok = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self, tasks: List[Tuple[str, Callable[[], None]]], parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._tasks = tasks
        self._cancelled = False

    def run(self) -> None:  # noqa: D401 - QThread entry point
        for name, task in self._tasks:
            if self._cancelled:
                return
            try:
                self.progress.emit(name)
                task()
            except Exception as exc:  # noqa: BLE001 - 启动期需尽量继续
                # 单个阻塞任务失败不致命，记录后继续；由调用方决定是否上报
                self.failed.emit(f"{name}: {exc}")
        if not self._cancelled:
            self.finished_ok.emit()

    def cancel(self) -> None:
        self._cancelled = True


class StartupSequencer(QObject):
    """串联 Phase 2 的分块初始化步骤，完成后发 content_ready。"""

    content_ready = pyqtSignal()
    step_failed = pyqtSignal(str)
    bootstrap_progress = pyqtSignal(str)

    def __init__(
        self,
        app,
        window,
        logger,
        *,
        blocking_tasks: Optional[List[Tuple[str, Callable[[], None]]]] = None,
        main_thread_tasks: Optional[List[Tuple[str, Callable[[], None]]]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._app = app
        self._window = window
        self._logger = logger
        self._blocking_tasks = blocking_tasks or []
        self._main_thread_tasks = main_thread_tasks or []
        self._worker: Optional[BootstrapWorker] = None
        self._started = False

    def set_tasks(
        self,
        *,
        main_thread_tasks: Optional[List[Tuple[str, Callable[[], None]]]] = None,
        blocking_tasks: Optional[List[Tuple[str, Callable[[], None]]]] = None,
    ) -> None:
        """在 start() 之前注入任务列表（构造时尚未准备好任务时使用）。"""
        if self._started:
            raise RuntimeError("StartupSequencer 已启动，无法再设置任务")
        if main_thread_tasks is not None:
            self._main_thread_tasks = main_thread_tasks
        if blocking_tasks is not None:
            self._blocking_tasks = blocking_tasks

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        # 先跑主线程轻量步骤，再跑阻塞 I/O，最后 content_ready
        self._schedule_next_main_thread_step(0)

    def _schedule_next_main_thread_step(self, index: int) -> None:
        if not self._is_window_alive():
            return
        if index >= len(self._main_thread_tasks):
            self._start_blocking_phase()
            return
        name, task = self._main_thread_tasks[index]

        def _step() -> None:
            if not self._is_window_alive():
                return
            try:
                task()
            except Exception as exc:  # noqa: BLE001
                self._logger.warning(f"启动步骤 [{name}] 失败（已跳过）: {exc}", exc_info=True)
                self.step_failed.emit(f"{name}: {exc}")
            self._schedule_next_main_thread_step(index + 1)

        QTimer.singleShot(0, _step)

    def _start_blocking_phase(self) -> None:
        if not self._is_window_alive():
            return
        if not self._blocking_tasks:
            self._finalize()
            return

        self._worker = BootstrapWorker(self._blocking_tasks, parent=self)
        self._worker.progress.connect(self._on_bootstrap_progress)
        self._worker.failed.connect(self._on_bootstrap_failed)
        self._worker.finished_ok.connect(self._on_bootstrap_finished)
        self._worker.start()

    def _on_bootstrap_progress(self, name: str) -> None:
        self._logger.debug(f"后台启动任务进行中: {name}")
        self.bootstrap_progress.emit(name)

    def _on_bootstrap_failed(self, message: str) -> None:
        self._logger.warning(f"后台启动任务失败（已跳过）: {message}")
        self.step_failed.emit(message)

    def _on_bootstrap_finished(self) -> None:
        self._worker = None
        if not self._is_window_alive():
            return
        self._finalize()

    def _finalize(self) -> None:
        if not self._is_window_alive():
            return
        self._logger.info("Phase 2 启动步骤全部完成，准备构造主内容")
        self.content_ready.emit()

    def _is_window_alive(self) -> bool:
        window = self._window
        if window is None:
            return False
        return bool(getattr(window, "_is_alive", False))

    def shutdown(self) -> None:
        """应用退出时调用：取消并等待后台 worker。"""
        worker = self._worker
        if worker is None:
            return
        try:
            worker.cancel()
            worker.quit()
            worker.wait(2000)
        except Exception:
            pass
        finally:
            self._worker = None
