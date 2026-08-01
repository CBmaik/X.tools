"""测试管理功能容器：左预览 / 右文件树（Cursor 风）。"""

from __future__ import annotations

import re
from pathlib import Path

from PyQt6.QtCore import QDir, QRect, QSize, Qt
from PyQt6.QtGui import (
    QColor,
    QFileSystemModel,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QSyntaxHighlighter,
    QTextCharFormat,
)
from PyQt6.QtWidgets import (
    QComboBox,
    QFileIconProvider,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from utils.theme_palette import is_app_dark, text_muted, text_primary

_MD_EXTS = {".md", ".markdown"}

_TEXT_EXTS = {
    ".py",
    ".pyi",
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".css",
    ".html",
    ".htm",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".xml",
    ".csv",
    ".log",
    ".qss",
    ".bat",
    ".ps1",
    ".sh",
    ".env",
    ".gitignore",
}
_SHEET_EXTS = {".xlsx", ".xlsm"}
_DOCX_EXTS = {".docx"}
_PDF_EXTS = {".pdf"}
_MAX_PREVIEW_BYTES = 512_000
_MAX_DOCX_PREVIEW_CHARS = 80_000
_MAX_SHEET_ROWS = 200
_MAX_SHEET_COLS = 40
_FOLDER_YELLOW = QColor("#E8B84A")
_FOLDER_YELLOW_EDGE = QColor("#D4A63C")
_TREE_WIDTH = 260


def _excel_col_label(index: int) -> str:
    """0-based index → Excel column label (A, B, …, AA)."""
    n = index
    label = ""
    while True:
        label = chr(ord("A") + (n % 26)) + label
        n = n // 26 - 1
        if n < 0:
            break
    return label


def _paint_folder_pixmap(size: int = 14) -> QPixmap:
    dpr = 2.0
    px = int(size * dpr)
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(dpr, dpr)
    p.setPen(QPen(_FOLDER_YELLOW_EDGE, 0.9))
    p.setBrush(_FOLDER_YELLOW)
    tab = QPainterPath()
    tab.moveTo(1.2, 4.2)
    tab.lineTo(1.2, 2.8)
    tab.quadTo(1.2, 2.0, 2.0, 2.0)
    tab.lineTo(5.6, 2.0)
    tab.lineTo(6.8, 4.2)
    tab.closeSubpath()
    p.drawPath(tab)
    p.drawRoundedRect(QRect(1, 4, size - 2, size - 5), 1.6, 1.6)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def _paint_xlsx_pixmap(size: int = 14) -> QPixmap:
    dpr = 2.0
    px = int(size * dpr)
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(dpr, dpr)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#217346"))
    p.drawRoundedRect(QRect(1, 1, size - 2, size - 2), 2.2, 2.2)
    pen = QPen(QColor("#FFFFFF"), 1.4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    m = size * 0.32
    p.drawLine(int(m), int(m), int(size - m), int(size - m))
    p.drawLine(int(size - m), int(m), int(m), int(size - m))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


class _YellowFolderIconProvider(QFileIconProvider):
    def __init__(self) -> None:
        super().__init__()
        from PyQt6.QtGui import QIcon

        self._folder = QIcon(_paint_folder_pixmap(14))
        self._xlsx = QIcon(_paint_xlsx_pixmap(14))

    def icon(self, type_or_info):  # noqa: N802 — Qt overload
        from PyQt6.QtCore import QFileInfo

        if isinstance(type_or_info, QFileIconProvider.IconType):
            if type_or_info == QFileIconProvider.IconType.Folder:
                return self._folder
            return super().icon(type_or_info)
        info = type_or_info
        if isinstance(info, QFileInfo) and info.isDir():
            return self._folder
        if isinstance(info, QFileInfo) and info.suffix().lower() in {"xlsx", "xlsm"}:
            return self._xlsx
        return super().icon(info)


class _CodeHighlighter(QSyntaxHighlighter):
    """轻量 json / py 着色。"""

    def __init__(self, document, *, kind: str = "", dark: bool = True) -> None:
        super().__init__(document)
        self._kind = kind
        self._rules: list[tuple[re.Pattern[str], QTextCharFormat]] = []
        self._rebuild(dark=dark, kind=kind)

    def set_profile(self, *, kind: str, dark: bool) -> None:
        self._rebuild(dark=dark, kind=kind)
        self.rehighlight()

    def _rebuild(self, *, dark: bool, kind: str) -> None:
        self._kind = kind
        self._rules.clear()
        if dark:
            c_str, c_num, c_key, c_kw = "#98C379", "#D19A66", "#E5C07B", "#C678DD"
        else:
            c_str, c_num, c_key, c_kw = "#0A7A3E", "#B35C00", "#8A6D00", "#7A3E9D"

        def fmt(color: str, bold: bool = False) -> QTextCharFormat:
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bold:
                f.setFontWeight(QFont.Weight.Bold)
            return f

        self._rules.append((re.compile(r'"([^"\\]|\\.)*"'), fmt(c_str)))
        self._rules.append((re.compile(r"'([^'\\]|\\.)*'"), fmt(c_str)))
        self._rules.append(
            (re.compile(r"\b\d+(\.\d+)?([eE][+-]?\d+)?\b"), fmt(c_num))
        )
        if kind == "json":
            self._rules.append(
                (re.compile(r'"([^"\\]|\\.)*"\s*(?=:)'), fmt(c_key, True))
            )
            self._rules.append(
                (re.compile(r"\b(true|false|null)\b"), fmt(c_kw, True))
            )
        elif kind == "py":
            kws = (
                r"\b(False|True|None|and|as|assert|async|await|break|class|continue|"
                r"def|del|elif|else|except|finally|for|from|global|if|import|in|is|"
                r"lambda|nonlocal|not|or|pass|raise|return|try|while|with|yield)\b"
            )
            self._rules.append((re.compile(kws), fmt(c_kw, True)))
            self._rules.append((re.compile(r"#.*?$"), fmt("#7A7A7A")))

    def highlightBlock(self, text: str) -> None:  # noqa: N802
        for pattern, form in self._rules:
            for m in pattern.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), form)


class _CodePreview(QPlainTextEdit):
    """带行号槽的只读预览。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TestMgmtFilePreview")
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._line_area = _LineNumberArea(self)
        self.blockCountChanged.connect(self._update_line_area_width)
        self.updateRequest.connect(self._on_update_request)
        self._update_line_area_width(0)
        self._highlighter = _CodeHighlighter(self.document(), kind="", dark=True)

    def line_area_width(self) -> int:
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 12 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_line_area_width(self, _count: int = 0) -> None:
        self.setViewportMargins(self.line_area_width(), 0, 0, 0)

    def _on_update_request(self, rect: QRect, dy: int) -> None:
        if dy:
            self._line_area.scroll(0, dy)
        else:
            self._line_area.update(
                0, rect.y(), self._line_area.width(), rect.height()
            )
        if rect.contains(self.viewport().rect()):
            self._update_line_area_width(0)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._line_area.setGeometry(
            QRect(cr.left(), cr.top(), self.line_area_width(), cr.height())
        )

    def paint_line_numbers(self, event) -> None:
        painter = QPainter(self._line_area)
        dark = is_app_dark()
        bg = QColor(30, 34, 40) if dark else QColor(245, 247, 247)
        painter.fillRect(event.rect(), bg)
        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = round(
            self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        )
        bottom = top + round(self.blockBoundingRect(block).height())
        fg = QColor(text_muted())
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.setPen(fg)
                painter.drawText(
                    0,
                    top,
                    self._line_area.width() - 6,
                    self.fontMetrics().height(),
                    int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                    str(block_number + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1
        painter.end()

    def set_preview_text(self, text: str, *, suffix: str = "") -> None:
        kind = ""
        s = suffix.lower()
        if s == ".json":
            kind = "json"
        elif s in {".py", ".pyi"}:
            kind = "py"
        self._highlighter.set_profile(kind=kind, dark=is_app_dark())
        self.setPlainText(text)


class _MarkdownPreview(QTextBrowser):
    """只读 Markdown 渲染预览（复用 xiaotai_markdown）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TestMgmtMdPreview")
        self.setReadOnly(True)
        self.setOpenExternalLinks(True)
        self.setOpenLinks(True)
        self.setFrameShape(QTextBrowser.Shape.NoFrame)
        self._source = ""
        self.apply_document_theme()

    def set_markdown_text(self, text: str) -> None:
        from components.ai.xiaotai_markdown import _markdown_block_to_html

        self._source = str(text or "")
        body = _markdown_block_to_html(self._source) if self._source.strip() else ""
        self.setHtml(f'<div class="xm-doc">{body}</div>')
        self.apply_document_theme()

    def apply_document_theme(self) -> None:
        from components.ai.xiaotai_markdown import xiaotai_markdown_document_style
        from utils.qt_font_utils import apply_document_stylesheet

        apply_document_stylesheet(
            self.document(),
            xiaotai_markdown_document_style(variant="document"),
        )


class _LineNumberArea(QWidget):
    def __init__(self, editor: _CodePreview) -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._editor.line_area_width(), 0)

    def paintEvent(self, event) -> None:  # noqa: N802
        self._editor.paint_line_numbers(event)


class TestMgmtFileBrowser(QWidget):
    """左预览 / 右文件树。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TestMgmtFileBrowser")
        self._root: str | None = None
        self._current_file: str | None = None
        self._tree_visible = True
        self._saved_split_sizes: list[int] = [480, _TREE_WIDTH]
        self._md_text: str | None = None
        self._md_view_mode = "preview"  # preview | source

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._empty = QLabel("请先选择项目文件夹", self)
        self._empty.setObjectName("TestMgmtFileBrowserEmpty")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setWordWrap(True)
        root.addWidget(self._empty)

        self._split = QSplitter(Qt.Orientation.Horizontal, self)
        self._split.setObjectName("TestMgmtFileSplit")
        self._split.setHandleWidth(1)
        self._split.setChildrenCollapsible(False)

        # —— 左侧预览 ——
        self._preview_pane = QWidget(self._split)
        self._preview_pane.setObjectName("TestMgmtFilePreviewPane")
        preview_layout = QVBoxLayout(self._preview_pane)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        preview_layout.setSpacing(0)

        header = QWidget(self._preview_pane)
        header.setObjectName("TestMgmtFilePreviewHeader")
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(0)

        self._crumb = QLabel("", header)
        self._crumb.setObjectName("TestMgmtFileBreadcrumb")
        self._crumb.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        header_row.addWidget(self._crumb, 1)

        self._md_mode_bar = QWidget(header)
        self._md_mode_bar.setObjectName("TestMgmtMdModeBar")
        mode_row = QHBoxLayout(self._md_mode_bar)
        mode_row.setContentsMargins(0, 0, 8, 0)
        mode_row.setSpacing(4)
        self._btn_md_preview = QPushButton("预览", self._md_mode_bar)
        self._btn_md_preview.setObjectName("TestMgmtMdModeBtn")
        self._btn_md_preview.setCheckable(True)
        self._btn_md_preview.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_md_preview.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_md_source = QPushButton("源码", self._md_mode_bar)
        self._btn_md_source.setObjectName("TestMgmtMdModeBtn")
        self._btn_md_source.setCheckable(True)
        self._btn_md_source.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_md_source.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_md_preview.clicked.connect(lambda: self._set_md_view_mode("preview"))
        self._btn_md_source.clicked.connect(lambda: self._set_md_view_mode("source"))
        mode_row.addWidget(self._btn_md_preview)
        mode_row.addWidget(self._btn_md_source)
        self._md_mode_bar.hide()
        header_row.addWidget(self._md_mode_bar, 0, Qt.AlignmentFlag.AlignVCenter)
        preview_layout.addWidget(header)

        self._preview_stack = QStackedWidget(self._preview_pane)
        self._preview_stack.setObjectName("TestMgmtFilePreviewStack")

        self._preview = _CodePreview(self._preview_stack)
        self._preview.setPlaceholderText("选择文本文件以预览")
        self._preview_stack.addWidget(self._preview)

        self._md = _MarkdownPreview(self._preview_stack)
        self._preview_stack.addWidget(self._md)

        self._sheet_page = QWidget(self._preview_stack)
        sheet_layout = QVBoxLayout(self._sheet_page)
        sheet_layout.setContentsMargins(0, 0, 0, 0)
        sheet_layout.setSpacing(0)
        self._sheet_combo = QComboBox(self._sheet_page)
        self._sheet_combo.setObjectName("TestMgmtSheetCombo")
        self._sheet_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._sheet_combo.currentIndexChanged.connect(self._on_sheet_changed)
        sheet_layout.addWidget(self._sheet_combo)
        self._sheet_table = QTableWidget(self._sheet_page)
        self._sheet_table.setObjectName("TestMgmtSheetTable")
        self._sheet_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._sheet_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectItems
        )
        self._sheet_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._sheet_table.verticalHeader().setDefaultSectionSize(22)
        self._sheet_table.horizontalHeader().setDefaultSectionSize(96)
        sheet_layout.addWidget(self._sheet_table, 1)
        self._preview_stack.addWidget(self._sheet_page)

        self._sheet_path: str | None = None
        self._sheet_names: list[str] = []
        preview_layout.addWidget(self._preview_stack, 1)

        # —— 右侧文件树 ——
        self._tree_pane = QWidget(self._split)
        self._tree_pane.setObjectName("TestMgmtFileTreePane")
        self._tree_pane.setMinimumWidth(180)
        self._tree_pane.setMaximumWidth(420)
        tree_layout = QVBoxLayout(self._tree_pane)
        tree_layout.setContentsMargins(0, 0, 0, 0)
        tree_layout.setSpacing(0)

        self._tree_title = QLabel("项目", self._tree_pane)
        self._tree_title.setObjectName("TestMgmtFileTreeTitle")
        tree_layout.addWidget(self._tree_title)

        self._filter_edit = QLineEdit(self._tree_pane)
        self._filter_edit.setObjectName("TestMgmtFileTreeFilter")
        self._filter_edit.setPlaceholderText("过滤文件…")
        self._filter_edit.setClearButtonEnabled(True)
        self._filter_edit.textChanged.connect(self._on_tree_filter_changed)
        tree_layout.addWidget(self._filter_edit)

        self._model = QFileSystemModel(self)
        self._icon_provider = _YellowFolderIconProvider()
        self._model.setIconProvider(self._icon_provider)
        self._model.setFilter(
            QDir.Filter.AllDirs
            | QDir.Filter.Files
            | QDir.Filter.NoDotAndDotDot
        )
        # 隐藏常见噪音目录（name filter 对目录名不完全等价，配合 proxy 过滤）
        self._model.setNameFilterDisables(False)
        self._tree = QTreeView(self._tree_pane)
        self._tree.setObjectName("TestMgmtFileTree")
        self._tree.setModel(self._model)
        self._tree.setHeaderHidden(True)
        self._tree.setAnimated(False)
        self._tree.setIndentation(14)
        self._tree.setUniformRowHeights(True)
        self._tree.setSortingEnabled(True)
        self._tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self._tree.setIconSize(QSize(14, 14))
        self._tree.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._tree.clicked.connect(self._on_clicked)
        for col in range(1, 4):
            self._tree.hideColumn(col)
        tree_layout.addWidget(self._tree, 1)

        self._split.addWidget(self._preview_pane)
        self._split.addWidget(self._tree_pane)
        self._split.setStretchFactor(0, 3)
        self._split.setStretchFactor(1, 1)
        self._split.setSizes([480, _TREE_WIDTH])
        self._split.hide()
        root.addWidget(self._split, 1)

        self.apply_theme()

    def set_root(self, path: str | None) -> None:
        folder = str(path or "").strip()
        if folder and Path(folder).is_dir():
            self._root = str(Path(folder).resolve())
            idx = self._model.setRootPath(self._root)
            self._tree.setRootIndex(idx)
            self._tree_title.setText(Path(self._root).name or "项目")
            self._empty.hide()
            self._split.show()
            self._current_file = None
            self._crumb.setText(Path(self._root).name)
            self._clear_preview()
            self.set_tree_visible(True)
        else:
            self._root = None
            self._current_file = None
            self._split.hide()
            self._empty.setText("请先选择项目文件夹")
            self._empty.show()
            self._clear_preview()
            self._crumb.clear()
            self._tree_title.setText("项目")
            self.set_tree_visible(True)

    def _on_tree_filter_changed(self, text: str) -> None:
        """按文件名过滤树；空则显示全部。"""
        query = str(text or "").strip()
        if not query:
            self._model.setNameFilters([])
            self._model.setNameFilterDisables(False)
            return
        # 匹配包含关键字的文件名；目录仍显示以便导航
        pattern = f"*{query}*"
        self._model.setNameFilters([pattern])
        self._model.setNameFilterDisables(False)

    def set_tree_visible(self, visible: bool) -> None:
        """附件预览时可隐藏右树，仅保留全宽预览。"""
        want = bool(visible)
        if want:
            self._tree_visible = True
            self._tree_pane.show()
            sizes = self._saved_split_sizes
            if len(sizes) >= 2 and sum(sizes) > 0:
                self._split.setSizes(sizes)
            else:
                self._split.setSizes([480, _TREE_WIDTH])
        else:
            if self._tree_pane.isVisible():
                cur = self._split.sizes()
                if len(cur) >= 2 and cur[1] > 0:
                    self._saved_split_sizes = list(cur)
            self._tree_visible = False
            self._tree_pane.hide()
            total = max(1, self._split.width())
            self._split.setSizes([total, 0])

    def open_path(self, path: str, *, hide_tree: bool = False) -> None:
        """公开打开路径预览；hide_tree=True 时进入附件全宽预览模式。"""
        self.set_tree_visible(not hide_tree)
        # 无项目根时仍允许预览附件：展示 split + 隐藏 empty
        p = Path(str(path or ""))
        if not self._root:
            self._empty.hide()
            self._split.show()
        self._open_file(str(p) if str(path or "").strip() else "")

    def _clear_preview(self) -> None:
        self._md_text = None
        self._md_view_mode = "preview"
        self._md_mode_bar.hide()
        self._md.set_markdown_text("")
        self._preview.clear()
        self._sheet_path = None
        self._sheet_names = []
        self._sheet_combo.blockSignals(True)
        self._sheet_combo.clear()
        self._sheet_combo.blockSignals(False)
        self._sheet_table.clear()
        self._sheet_table.setRowCount(0)
        self._sheet_table.setColumnCount(0)
        self._preview_stack.setCurrentWidget(self._preview)

    def _set_md_view_mode(self, mode: str) -> None:
        want = "source" if mode == "source" else "preview"
        self._md_view_mode = want
        self._btn_md_preview.setChecked(want == "preview")
        self._btn_md_source.setChecked(want == "source")
        if self._md_text is None:
            return
        if want == "source":
            self._preview_stack.setCurrentWidget(self._preview)
        else:
            self._preview_stack.setCurrentWidget(self._md)

    def _show_markdown(self, text: str, *, suffix: str) -> None:
        self._md_text = text
        self._preview.set_preview_text(text, suffix=suffix)
        self._md.set_markdown_text(text)
        self._md_mode_bar.show()
        self._set_md_view_mode("preview")

    def _relative_parts(self, file_path: str) -> list[str]:
        if not self._root:
            return [Path(file_path).name]
        try:
            rel = Path(file_path).resolve().relative_to(Path(self._root))
            return list(rel.parts)
        except ValueError:
            return [Path(file_path).name]

    def _on_clicked(self, index) -> None:
        path = self._model.filePath(index)
        if not path or self._model.isDir(index):
            return
        self.set_tree_visible(True)
        self._open_file(path)

    def _open_file(self, path: str) -> None:
        raw = str(path or "").strip()
        p = Path(raw) if raw else Path()
        if not raw or not p.exists() or not p.is_file():
            self._current_file = raw or None
            self._crumb.setText(p.name if raw else "")
            self._md_text = None
            self._md_mode_bar.hide()
            self._preview_stack.setCurrentWidget(self._preview)
            msg = "文件不存在或无法访问" if raw else "未指定文件"
            if raw:
                msg = f"{msg}\n{raw}"
            self._preview.set_preview_text(msg, suffix=p.suffix.lower())
            return

        self._current_file = str(p.resolve()) if p.exists() else str(p)
        parts = self._relative_parts(str(p))
        self._crumb.setText(" > ".join(parts))
        suffix = p.suffix.lower()
        if suffix in _SHEET_EXTS:
            self._md_text = None
            self._md_mode_bar.hide()
            self._open_xlsx(p)
            return
        if suffix in _DOCX_EXTS:
            self._md_text = None
            self._md_mode_bar.hide()
            self._open_docx(p)
            return
        if suffix in _PDF_EXTS:
            self._md_text = None
            self._md_mode_bar.hide()
            self._open_pdf(p)
            return
        if suffix and suffix not in _TEXT_EXTS:
            self._md_text = None
            self._md_mode_bar.hide()
            self._preview_stack.setCurrentWidget(self._preview)
            self._preview.set_preview_text(
                f"（二进制或未支持预览的类型）\n{p.name}", suffix=suffix
            )
            return
        try:
            data = p.read_bytes()
        except OSError as exc:
            self._md_text = None
            self._md_mode_bar.hide()
            self._preview_stack.setCurrentWidget(self._preview)
            self._preview.set_preview_text(f"无法读取：{exc}", suffix=suffix)
            return
        truncated = False
        if len(data) > _MAX_PREVIEW_BYTES:
            data = data[:_MAX_PREVIEW_BYTES]
            truncated = True
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("utf-8", errors="replace")
        if truncated:
            text += "\n\n…（已截断预览）"
        if suffix in _MD_EXTS:
            self._show_markdown(text, suffix=suffix)
            return
        self._md_text = None
        self._md_mode_bar.hide()
        self._preview_stack.setCurrentWidget(self._preview)
        self._preview.set_preview_text(text, suffix=suffix)

    def _open_docx(self, path: Path) -> None:
        self._preview_stack.setCurrentWidget(self._preview)
        try:
            from components.test_mgmt.test_mgmt_attachment_extract import (
                extract_attachment,
            )
        except Exception as exc:  # noqa: BLE001
            self._preview.set_preview_text(
                f"无法加载文档解析：{exc}", suffix=".docx"
            )
            return
        result = extract_attachment(
            str(path),
            max_chars_per_file=_MAX_DOCX_PREVIEW_CHARS,
            include_vision=False,
        )
        if not result.ok:
            err = str(result.error or "解析失败").strip()
            self._preview.set_preview_text(
                f"{err}\n{path.name}", suffix=".docx"
            )
            return
        text = str(result.text or "").strip()
        if not text:
            self._preview.set_preview_text(
                f"（文档无文本内容）\n{path.name}", suffix=".docx"
            )
            return
        if getattr(result, "truncated", False):
            text += "\n\n…（已截断预览）"
        self._preview.set_preview_text(text, suffix=".docx")

    def _open_pdf(self, path: Path) -> None:
        self._preview_stack.setCurrentWidget(self._preview)
        try:
            from components.test_mgmt.test_mgmt_attachment_extract import (
                extract_attachment,
            )
        except Exception as exc:  # noqa: BLE001
            self._preview.set_preview_text(
                f"无法加载 PDF 解析：{exc}", suffix=".pdf"
            )
            return
        result = extract_attachment(
            str(path),
            max_chars_per_file=_MAX_DOCX_PREVIEW_CHARS,
            include_vision=False,
        )
        if not result.ok:
            err = str(result.error or "解析失败").strip()
            self._preview.set_preview_text(
                f"{err}\n{path.name}", suffix=".pdf"
            )
            return
        text = str(result.text or "").strip()
        if not text:
            self._preview.set_preview_text(
                f"（PDF 无文本内容）\n{path.name}", suffix=".pdf"
            )
            return
        if result.truncated:
            text += "\n\n…（已截断预览）"
        self._preview.set_preview_text(text, suffix=".pdf")

    def _open_xlsx(self, path: Path) -> None:
        try:
            from openpyxl import load_workbook
        except Exception as exc:  # noqa: BLE001
            self._preview_stack.setCurrentWidget(self._preview)
            self._preview.set_preview_text(
                f"无法加载 openpyxl：{exc}\n请确认已安装 openpyxl。",
                suffix=path.suffix.lower(),
            )
            return
        try:
            wb = load_workbook(str(path), read_only=True, data_only=True)
        except Exception as exc:  # noqa: BLE001
            self._preview_stack.setCurrentWidget(self._preview)
            self._preview.set_preview_text(
                f"无法打开表格：{exc}", suffix=path.suffix.lower()
            )
            return
        try:
            names = list(wb.sheetnames)
            self._sheet_path = str(path)
            self._sheet_names = names
            self._sheet_combo.blockSignals(True)
            self._sheet_combo.clear()
            self._sheet_combo.addItems(names)
            self._sheet_combo.blockSignals(False)
            self._preview_stack.setCurrentWidget(self._sheet_page)
            if names:
                self._load_sheet(wb, names[0])
            else:
                self._sheet_table.clear()
                self._sheet_table.setRowCount(0)
                self._sheet_table.setColumnCount(0)
        finally:
            wb.close()

    def _on_sheet_changed(self, index: int) -> None:
        if index < 0 or not self._sheet_path or index >= len(self._sheet_names):
            return
        name = self._sheet_names[index]
        try:
            from openpyxl import load_workbook

            wb = load_workbook(self._sheet_path, read_only=True, data_only=True)
        except Exception:
            return
        try:
            self._load_sheet(wb, name)
        finally:
            wb.close()

    def _load_sheet(self, workbook, sheet_name: str) -> None:
        if sheet_name not in workbook.sheetnames:
            return
        ws = workbook[sheet_name]
        rows: list[list[str]] = []
        max_col = 0
        truncated_rows = False
        truncated_cols = False
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= _MAX_SHEET_ROWS:
                truncated_rows = True
                break
            values = list(row) if row else []
            while values and values[-1] is None:
                values.pop()
            if len(values) > _MAX_SHEET_COLS:
                truncated_cols = True
                values = values[:_MAX_SHEET_COLS]
            cells = [("" if c is None else str(c)) for c in values]
            max_col = max(max_col, len(cells))
            rows.append(cells)
        for r in rows:
            if len(r) < max_col:
                r.extend([""] * (max_col - len(r)))

        self._sheet_table.clear()
        self._sheet_table.setRowCount(len(rows))
        self._sheet_table.setColumnCount(max_col)
        headers = [_excel_col_label(c) for c in range(max_col)]
        self._sheet_table.setHorizontalHeaderLabels(headers)
        for r, row in enumerate(rows):
            for c, val in enumerate(row):
                self._sheet_table.setItem(r, c, QTableWidgetItem(val))
        if truncated_rows or truncated_cols:
            note = QTableWidgetItem(
                f"…已截断预览（最多 {_MAX_SHEET_ROWS} 行 × {_MAX_SHEET_COLS} 列）"
            )
            self._sheet_table.insertRow(self._sheet_table.rowCount())
            self._sheet_table.setItem(self._sheet_table.rowCount() - 1, 0, note)

    def apply_theme(self) -> None:
        fg = text_primary()
        muted = text_muted()
        dark = is_app_dark()
        if dark:
            preview_bg = "#1A1D23"
            tree_bg = "#14171C"
            bar_bg = "#1E2228"
            line = "rgba(232, 241, 244, 0.38)"
            hover = "rgba(255,255,255,0.06)"
            selected = "rgba(255,255,255,0.10)"
        else:
            preview_bg = "#FFFFFF"
            tree_bg = "#F5F7F7"
            bar_bg = "#EEF1F1"
            line = "rgba(28, 36, 35, 0.28)"
            hover = "rgba(0,0,0,0.04)"
            selected = "rgba(0,0,0,0.07)"

        self._split.setStyleSheet(
            f"""
            QSplitter#TestMgmtFileSplit::handle {{
                background-color: {line};
                width: 1px;
                margin: 0;
                border: none;
            }}
            """
        )
        self.setStyleSheet(
            f"""
            QWidget#TestMgmtFileBrowser {{ background: transparent; }}
            QLabel#TestMgmtFileBrowserEmpty {{
                color: {muted};
                font-size: 12px;
                padding: 24px;
            }}
            QWidget#TestMgmtFilePreviewPane {{
                background: {preview_bg};
            }}
            QWidget#TestMgmtFilePreviewHeader {{
                background: {bar_bg};
                border-bottom: 1px solid {line};
            }}
            QWidget#TestMgmtFileTreePane {{
                background: {tree_bg};
            }}
            QLabel#TestMgmtFileBreadcrumb {{
                color: {muted};
                font-size: 12px;
                padding: 8px 12px;
                background: transparent;
                border: none;
            }}
            QWidget#TestMgmtMdModeBar {{
                background: transparent;
            }}
            QPushButton#TestMgmtMdModeBtn {{
                background: transparent;
                color: {muted};
                border: 1px solid {line};
                border-radius: 4px;
                padding: 2px 10px;
                font-size: 11px;
                min-height: 22px;
            }}
            QPushButton#TestMgmtMdModeBtn:checked {{
                background: {selected};
                color: {fg};
                border-color: {line};
                font-weight: 600;
            }}
            QPushButton#TestMgmtMdModeBtn:hover {{
                background: {hover};
                color: {fg};
            }}
            QLabel#TestMgmtFileTreeTitle {{
                color: {fg};
                font-size: 12px;
                font-weight: 600;
                padding: 8px 10px;
                background: {bar_bg};
                border-bottom: 1px solid {line};
            }}
            QTreeView#TestMgmtFileTree {{
                background: {tree_bg};
                border: none;
                outline: none;
                color: {fg};
                font-size: 12px;
                padding: 4px 2px;
                show-decoration-selected: 1;
            }}
            QTreeView#TestMgmtFileTree::item {{
                min-height: 22px;
                padding: 2px 4px;
                border: none;
                border-radius: 4px;
            }}
            QTreeView#TestMgmtFileTree::item:hover {{
                background: {hover};
            }}
            QTreeView#TestMgmtFileTree::item:selected {{
                background: {selected};
                color: {fg};
            }}
            QPlainTextEdit#TestMgmtFilePreview {{
                background: {preview_bg};
                border: none;
                color: {fg};
                font-family: Consolas, "Cascadia Mono", "Courier New", monospace;
                font-size: 12px;
                padding: 4px 8px 4px 0;
            }}
            QTextBrowser#TestMgmtMdPreview {{
                background: {preview_bg};
                border: none;
                color: {fg};
                padding: 12px 16px;
            }}
            QComboBox#TestMgmtSheetCombo {{
                background: {bar_bg};
                color: {fg};
                border: none;
                border-bottom: 1px solid {line};
                padding: 6px 10px;
                font-size: 12px;
            }}
            QComboBox#TestMgmtSheetCombo::drop-down {{
                border: none;
                width: 20px;
            }}
            QComboBox#TestMgmtSheetCombo QAbstractItemView {{
                background: {preview_bg};
                color: {fg};
                selection-background-color: {selected};
                border: 1px solid {line};
            }}
            QTableWidget#TestMgmtSheetTable {{
                background: {preview_bg};
                color: {fg};
                border: none;
                gridline-color: {line};
                font-size: 12px;
                outline: none;
            }}
            QTableWidget#TestMgmtSheetTable::item {{
                padding: 2px 6px;
            }}
            QTableWidget#TestMgmtSheetTable::item:selected {{
                background: {selected};
                color: {fg};
            }}
            QHeaderView::section {{
                background: {bar_bg};
                color: {muted};
                border: none;
                border-right: 1px solid {line};
                border-bottom: 1px solid {line};
                padding: 4px 6px;
                font-size: 11px;
            }}
            """
        )
        # 刷新高亮色 / Markdown 文档样式
        if self._current_file:
            suffix = Path(self._current_file).suffix.lower()
            if suffix not in _SHEET_EXTS:
                self._preview._highlighter.set_profile(
                    kind=(
                        "json"
                        if suffix == ".json"
                        else "py"
                        if suffix in {".py", ".pyi"}
                        else ""
                    ),
                    dark=dark,
                )
            if self._md_text is not None:
                self._md.apply_document_theme()
        self._preview._line_area.update()
