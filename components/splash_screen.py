import math

from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QLabel,
    QProgressBar,
    QGraphicsOpacityEffect,
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QIcon, QFont

# 启动等待时轮换显示的小贴士（中文）
SPLASH_TIPS = [
    "提示：遇到问题可先查看日志目录中的当日日志文件。",
    "提示：首次启动若较慢，多为加载依赖与初始化缓存。",
    "提示：保持磁盘有足够空间，可避免保存与缓存异常。",
    "提示：长时间运行后重启应用，有助于释放内存。",
    "提示：重要操作前建议备份相关数据与配置。",
]


class SplashScreen(QWidget):
    """
    启动加载界面，显示应用启动进度、阶段、耗时与小贴士。
    """

    splash_finished = pyqtSignal()
    progress_reached_full = pyqtSignal(int)

    def __init__(self):
        super().__init__()

        self.setObjectName("SplashRoot")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(400, 460)

        self.setStyleSheet(
            """
            QWidget#SplashRoot {
                background-color: #ffffff;
                border: 1px solid #e0e0e0;
                border-radius: 12px;
            }
            """
        )

        self.progress = 0
        self.max_progress = 100
        self._tip_index = 0
        self._logo_widget = None
        self._logo_pulse_timer = None
        self._logo_pulse_started = False

        self.init_ui()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_progress)

        self._tips_timer = QTimer(self)
        self._tips_timer.setInterval(5000)
        self._tips_timer.timeout.connect(self._rotate_tip)
        self._tips_timer.start()

    def center(self):
        from PyQt6.QtWidgets import QApplication

        screen = QApplication.primaryScreen()
        screen_geometry = screen.geometry()
        window_geometry = self.geometry()

        x = (screen_geometry.width() - window_geometry.width()) // 2
        y = (screen_geometry.height() - window_geometry.height()) // 2

        self.move(x, y)

    def _start_logo_pulse(self):
        if self._logo_pulse_started:
            return
        self._logo_pulse_started = True

        target = self._logo_widget
        if target is None:
            return
        effect = QGraphicsOpacityEffect(target)
        effect.setOpacity(1.0)
        target.setGraphicsEffect(effect)
        self._logo_opacity_effect = effect

        self._logo_pulse_phase = 0.0

        def tick():
            self._logo_pulse_phase += 0.14
            t = self._logo_pulse_phase
            o = 0.88 + 0.12 * (0.5 + 0.5 * math.sin(t))
            effect.setOpacity(o)

        pulse_timer = QTimer(self)
        pulse_timer.timeout.connect(tick)
        pulse_timer.start(100)
        self._logo_pulse_timer = pulse_timer

    def _rotate_tip(self):
        if not hasattr(self, "tips_label"):
            return
        self._tip_index = (self._tip_index + 1) % len(SPLASH_TIPS)
        self.tips_label.setText(SPLASH_TIPS[self._tip_index])

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(8)
        main_layout.setContentsMargins(28, 24, 28, 20)
        main_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        logo_label = QLabel("ST")
        logo_label.setFont(QFont("Arial", 32, QFont.Weight.Bold))
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_label.setStyleSheet("color: #1a1a1a;")
        main_layout.addWidget(logo_label)
        self._logo_widget = logo_label

        app_name_label = QLabel("ST")
        app_name_label.setFont(QFont("Arial", 22, QFont.Weight.Bold))
        app_name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        app_name_label.setStyleSheet("color: #1a1a1a;")
        main_layout.addWidget(app_name_label)

        self.status_label = QLabel("准备初始化...")
        self.status_label.setFont(QFont("Arial", 13))
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setStyleSheet("color: #333333;")
        self.status_label.setWordWrap(True)
        main_layout.addWidget(self.status_label)

        self.percent_label = QLabel("0%")
        self.percent_label.setFont(QFont("Arial", 11, QFont.Weight.DemiBold))
        self.percent_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.percent_label.setStyleSheet("color: #2e7d32;")
        main_layout.addWidget(self.percent_label)

        self.meta_label = QLabel("阶段 0/9 · 已用时 0.0s")
        self.meta_label.setFont(QFont("Arial", 10))
        self.meta_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.meta_label.setStyleSheet("color: #757575;")
        main_layout.addWidget(self.meta_label)

        progress_bar = QProgressBar(self)
        progress_bar.setMinimum(0)
        progress_bar.setMaximum(self.max_progress)
        progress_bar.setValue(0)
        progress_bar.setFixedHeight(14)
        progress_bar.setTextVisible(False)
        progress_bar.setStyleSheet(
            """
            QProgressBar {
                border: 1px solid #d0d0d0;
                border-radius: 7px;
                background-color: #e8e8e8;
            }
            QProgressBar::chunk {
                border-radius: 6px;
                background-color: #4caf50;
            }
            """
        )
        self.progress_bar = progress_bar
        main_layout.addWidget(progress_bar)

        self.progress_animation = QPropertyAnimation(self.progress_bar, b"value")
        self.progress_animation.setDuration(220)
        self.progress_animation.setEasingCurve(QEasingCurve.Type.OutQuad)

        self.tips_label = QLabel(SPLASH_TIPS[0])
        self.tips_label.setFont(QFont("Arial", 9))
        self.tips_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tips_label.setStyleSheet("color: #9e9e9e;")
        self.tips_label.setWordWrap(True)
        main_layout.addWidget(self.tips_label)

        self._version_label = QLabel("版本 …")
        self._version_label.setFont(QFont("Arial", 9))
        self._version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._version_label.setStyleSheet("color: #616161;")
        main_layout.addWidget(self._version_label)

        self.center()

    def start(self):
        self.show()
        QTimer.singleShot(0, self._start_logo_pulse)

    def stop(self):
        self.hide()
        self.splash_finished.emit()

    def update_progress(self):
        pass

    def set_version_text(self, version: str) -> None:
        v = (version or "").strip() or "1.0.0"
        self._version_label.setText(f"版本 {v}")

    def set_app_icon(self, icon: QIcon) -> None:
        if icon is None or icon.isNull():
            return
        self.setWindowIcon(icon)
        pm = icon.pixmap(88, 88)
        if pm.isNull():
            return
        w = self._logo_widget
        if isinstance(w, QLabel):
            w.setPixmap(pm)
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            w.setStyleSheet("")

    def set_status(self, status):
        self.status_label.setText(status)

    def set_boot_meta(self, step: int, total_steps: int, elapsed_ms: int):
        sec = max(0.0, elapsed_ms / 1000.0)
        self.meta_label.setText(f"阶段 {step}/{total_steps} · 已用时 {sec:.1f}s")

    def set_progress(self, progress):
        if progress > self.max_progress:
            progress = self.max_progress
        elif progress < 0:
            progress = 0

        prev = self.progress
        self.percent_label.setText(f"{progress}%")

        if progress != prev:
            self.progress = progress

            if self.progress_animation.state() == QPropertyAnimation.State.Running:
                self.progress_animation.stop()

            self.progress_animation.setStartValue(self.progress_bar.value())
            self.progress_animation.setEndValue(progress)
            self.progress_animation.start()

        if progress >= self.max_progress and prev < self.max_progress:
            self.progress_reached_full.emit(progress)

    def set_max_progress(self, max_progress):
        self.max_progress = max_progress
        self.progress_bar.setMaximum(max_progress)

    def cleanup(self):
        try:
            self._tips_timer.stop()
        except Exception:
            pass
        try:
            if getattr(self, "_logo_pulse_timer", None) is not None:
                self._logo_pulse_timer.stop()
                self._logo_pulse_timer.deleteLater()
                self._logo_pulse_timer = None
        except Exception:
            pass
        try:
            self.timer.stop()
            try:
                self.timer.timeout.disconnect()
            except TypeError:
                pass
            self.timer.deleteLater()
        except Exception:
            pass
        try:
            if hasattr(self, "progress_animation"):
                self.progress_animation.stop()
                self.progress_animation.deleteLater()
        except Exception:
            pass
