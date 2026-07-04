"""BI 指标计算公式说明面板。"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from components.bi.bi_formula_catalog import bi_formula_lines_for_catalog
from components.bi.bi_metric_catalog import load_bi_metric_catalog
from components.bi.bi_metric_styles import bi_formula_panel_stylesheet
from components.bi.bi_metric_types import BiMetricCatalog


class BiFormulaPanel(QFrame):
    """指标卡片下方的「计算公式」说明区。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BiFormulaPanel")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._catalog = load_bi_metric_catalog()

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        self._title_label = QLabel("计算公式", self)
        self._title_label.setObjectName("BiFormulaPanelTitle")
        root.addWidget(self._title_label)

        self._items_host = QWidget(self)
        self._items_host.setObjectName("BiFormulaPanelItemsHost")
        self._items_layout = QVBoxLayout(self._items_host)
        self._items_layout.setContentsMargins(0, 0, 0, 0)
        self._items_layout.setSpacing(8)
        root.addWidget(self._items_host)

        self.reload_catalog()
        self.apply_theme()

    def apply_theme(self) -> None:
        self.setStyleSheet(bi_formula_panel_stylesheet())

    def reload_catalog(self, catalog: BiMetricCatalog | None = None) -> None:
        if catalog is not None:
            self._catalog = catalog
        self._rebuild_lines(bi_formula_lines_for_catalog(self._catalog))

    def _rebuild_lines(self, lines: list[str]) -> None:
        while self._items_layout.count():
            item = self._items_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        if not lines:
            self.hide()
            return

        self.show()
        for line in lines:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)

            bullet = QLabel("●", self._items_host)
            bullet.setObjectName("BiFormulaPanelBullet")
            bullet.setAlignment(Qt.AlignmentFlag.AlignTop)
            bullet.setFixedWidth(14)
            row.addWidget(bullet, 0, Qt.AlignmentFlag.AlignTop)

            text = QLabel(line, self._items_host)
            text.setObjectName("BiFormulaPanelLine")
            text.setWordWrap(True)
            text.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            row.addWidget(text, 1)

            row_host = QWidget(self._items_host)
            row_host.setLayout(row)
            self._items_layout.addWidget(row_host)
