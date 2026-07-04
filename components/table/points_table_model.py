"""QAbstractTableModel for PointsTable — on-demand cell data (true virtual scrolling)."""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt, pyqtSignal
from PyQt6.QtGui import QColor


class PointsTableModel(QAbstractTableModel):
    """Lazy table model backed by ``table.points_data`` and optional cell overrides."""

    COL_CHECK = 0
    COL_INDEX = 1

    publish_changed = pyqtSignal(int)

    def __init__(self, table, column_count: int, parent=None):
        super().__init__(parent)
        self._table = table
        self._column_count = column_count
        self._display_rows = 0
        self._horizontal_header_labels: list[str] = []
        self._header_foregrounds: Dict[int, QColor] = {}
        self._cell_overrides: Dict[Tuple[int, int], Dict[str, Any]] = {}
        self._publish_overrides: Dict[int, Dict[str, Any]] = {}
        self._update_theme_colors()

    def _update_theme_colors(self) -> None:
        from utils.theme_palette import is_app_dark

        if is_app_dark():
            self._hyperlink_color = QColor(0, 152, 255)
            self._publish_time_color = QColor(199, 199, 199)
            self._index_color = QColor(199, 199, 199)
        else:
            self._hyperlink_color = QColor(0, 90, 158)
            self._publish_time_color = QColor(82, 82, 82)
            self._index_color = QColor(38, 38, 38)

    def apply_theme(self) -> None:
        """主题切换后刷新视口内单元格与表头文字颜色。"""
        self._update_theme_colors()
        for key in list(self._cell_overrides.keys()):
            if key[1] == self.COL_INDEX:
                del self._cell_overrides[key]
        table = self._table
        if hasattr(table, "viewport_row_range"):
            try:
                top, bottom = table.viewport_row_range(buffer=8)
            except (RuntimeError, Exception):
                top, bottom = -1, -1
            if top <= bottom and self._display_rows > 0:
                roles = [
                    Qt.ItemDataRole.DisplayRole,
                    Qt.ItemDataRole.ForegroundRole,
                    Qt.ItemDataRole.BackgroundRole,
                ]
                self.dataChanged.emit(
                    self.index(top, 0),
                    self.index(
                        min(bottom, self._display_rows - 1),
                        self._column_count - 1,
                    ),
                    roles,
                )
                return
        self.refresh_all()

    # ------------------------------------------------------------------ rows
    def rowCount(self, parent=QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return self._display_rows

    def columnCount(self, parent=QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return self._column_count

    def set_display_row_count(self, count: int) -> None:
        count = max(0, int(count))
        if count == self._display_rows:
            return
        self.beginResetModel()
        self._display_rows = count
        self.endResetModel()

    def refresh_all(self) -> None:
        if self._display_rows <= 0 or self._column_count <= 0:
            self.beginResetModel()
            self.endResetModel()
            return
        top_left = self.index(0, 0)
        bottom_right = self.index(self._display_rows - 1, self._column_count - 1)
        self.dataChanged.emit(
            top_left,
            bottom_right,
            [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ForegroundRole, Qt.ItemDataRole.BackgroundRole],
        )

    def clear_display_rows(self) -> None:
        """清空显示行数，优先使用 removeRows 避免全表 reset。"""
        if self._display_rows <= 0:
            return
        self.beginRemoveRows(QModelIndex(), 0, self._display_rows - 1)
        self._display_rows = 0
        self._cell_overrides.clear()
        self._publish_overrides.clear()
        self.endRemoveRows()

    def notify_rows_changed(
        self,
        top_row: int,
        bottom_row: int,
        columns: Optional[Tuple[int, ...]] = None,
    ) -> None:
        """精确刷新指定行/列矩形（避免全表 dataChanged）。"""
        if self._display_rows <= 0 or self._column_count <= 0:
            return
        top_row = max(0, min(top_row, self._display_rows - 1))
        bottom_row = max(0, min(bottom_row, self._display_rows - 1))
        if top_row > bottom_row:
            return

        if columns:
            left = max(0, min(columns))
            right = min(self._column_count - 1, max(columns))
        else:
            left, right = 0, self._column_count - 1

        roles = [
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.CheckStateRole,
            Qt.ItemDataRole.ForegroundRole,
            Qt.ItemDataRole.UserRole,
        ]
        self.dataChanged.emit(
            self.index(top_row, left),
            self.index(bottom_row, right),
            roles,
        )

    def notify_viewport_changed(self, buffer: int = 15) -> None:
        """仅刷新当前视口行（fill_data 轻量刷新用）。"""
        table = self._table
        top, bottom = 0, max(0, self._display_rows - 1)
        try:
            top, bottom = table.viewport_row_range(buffer=buffer)
        except Exception:
            pass
        if bottom >= top:
            self.notify_rows_changed(top, bottom)

    def notify_data_changed(self) -> None:
        """轻量刷新：行数不变时避免 beginResetModel/endResetModel。"""
        if self._display_rows <= 0:
            return
        self.notify_viewport_changed(buffer=15)

    def clear_transient_state(self) -> None:
        """搜索/排序切换时清除行级 override（行号映射已变）。"""
        self._cell_overrides.clear()
        self._publish_overrides.clear()

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation != Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            if 0 <= section < len(self._horizontal_header_labels):
                return self._horizontal_header_labels[section]
            return None
        if role == Qt.ItemDataRole.ForegroundRole:
            return self._header_foregrounds.get(section)
        return None

    def setHeaderData(self, section, orientation, value, role=Qt.ItemDataRole.EditRole):
        """支持 SortUI 等通过 setHeaderData 更新表头文字（含排序箭头后缀）。"""
        if orientation != Qt.Orientation.Horizontal:
            return False
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            return False
        text = '' if value is None else str(value)
        while len(self._horizontal_header_labels) <= section:
            self._horizontal_header_labels.append('')
        if self._horizontal_header_labels[section] == text:
            return True
        self._horizontal_header_labels[section] = text
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, section, section)
        return True

    def set_horizontal_header_labels(self, labels) -> None:
        self._horizontal_header_labels = [str(x) if x is not None else '' for x in labels]
        if self._horizontal_header_labels:
            last = len(self._horizontal_header_labels) - 1
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, last)

    def set_header_foreground(self, column: int, brush) -> None:
        if brush is None:
            self._header_foregrounds.pop(column, None)
        else:
            self._header_foregrounds[column] = brush.color() if hasattr(brush, 'color') else brush
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, column, column)

    def insert_display_row(self, row: int) -> None:
        row = max(0, min(row, self._display_rows))
        self.beginInsertRows(QModelIndex(), row, row)
        self._display_rows += 1
        self._shift_overrides(row, 1)
        self.endInsertRows()

    def remove_display_row(self, row: int) -> None:
        if row < 0 or row >= self._display_rows:
            return
        self.beginRemoveRows(QModelIndex(), row, row)
        self._display_rows -= 1
        self._shift_overrides(row, -1)
        self.endRemoveRows()

    def _shift_overrides(self, from_row: int, delta: int) -> None:
        if delta == 0:
            return
        new_cells: Dict[Tuple[int, int], Dict[str, Any]] = {}
        for (r, c), val in self._cell_overrides.items():
            if delta > 0 and r >= from_row:
                new_cells[(r + 1, c)] = val
            elif delta < 0 and r == from_row:
                continue
            elif delta < 0 and r > from_row:
                new_cells[(r - 1, c)] = val
            else:
                new_cells[(r, c)] = val
        self._cell_overrides = new_cells

        new_pub: Dict[int, Dict[str, Any]] = {}
        for r, val in self._publish_overrides.items():
            if delta > 0 and r >= from_row:
                new_pub[r + 1] = val
            elif delta < 0 and r == from_row:
                continue
            elif delta < 0 and r > from_row:
                new_pub[r - 1] = val
            else:
                new_pub[r] = val
        self._publish_overrides = new_pub

    # ------------------------------------------------------------------ data
    def flags(self, index: QModelIndex):
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        table = self._table
        if self._is_add_row(index.row()):
            return Qt.ItemFlag.ItemIsEnabled
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if index.column() == self.COL_CHECK and index.row() not in getattr(table, 'editing_rows', set()):
            return base | Qt.ItemFlag.ItemIsUserCheckable
        return base

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row, col = index.row(), index.column()
        table = self._table

        if self._is_add_row(row):
            return None

        if col == self.COL_CHECK:
            if role == Qt.ItemDataRole.CheckStateRole:
                checked = bool(getattr(table, 'checkbox_states', {}).get(row, False))
                return Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
            return None

        override = None if col == self.COL_INDEX else self._cell_overrides.get((row, col))
        if override:
            if role == Qt.ItemDataRole.DisplayRole:
                return override.get('text', '')
            if role == Qt.ItemDataRole.UserRole:
                return override.get('user_role')
            if role == Qt.ItemDataRole.ForegroundRole:
                return override.get('foreground')

        pub_cols = self._publish_column_indices()
        if pub_cols and col in pub_cols:
            editing = row in getattr(self._table, 'editing_rows', set())
            view = self._publish_view_for_row(row)
            if view:
                if col == pub_cols[0]:
                    if role == Qt.ItemDataRole.DisplayRole:
                        val = str(view.get("publish_val", "") or "").strip()
                        return val if val else ""
                    if role == Qt.ItemDataRole.UserRole:
                        val = str(view.get("publish_val", "") or "").strip()
                        return "hyperlink" if val else None
                    if role == Qt.ItemDataRole.ForegroundRole:
                        val = str(view.get("publish_val", "") or "").strip()
                        return self._hyperlink_color if val else None
                if col == pub_cols[1]:
                    if role == Qt.ItemDataRole.DisplayRole:
                        ts_text = str(view.get("publish_time", "") or "").strip()
                        return ts_text if ts_text else ""
                    if role == Qt.ItemDataRole.ForegroundRole:
                        if str(view.get("publish_time", "") or "").strip():
                            return self._publish_time_color
                        return None
            if editing:
                pub = self._publish_overrides.get(row)
                if pub:
                    if col == pub_cols[0]:
                        if role == Qt.ItemDataRole.DisplayRole and 'publish_val' in pub:
                            cached = str(pub.get('publish_val', '') or '').strip()
                            if cached:
                                return cached
                        if role == Qt.ItemDataRole.UserRole and (
                            'is_hyperlink' in pub or 'publish_val' in pub
                        ):
                            if pub.get('is_hyperlink') or str(pub.get('publish_val', '') or '').strip():
                                return 'hyperlink'
                            return None
                        if role == Qt.ItemDataRole.ForegroundRole and 'publish_val' in pub:
                            if pub.get('is_hyperlink') or str(pub.get('publish_val', '') or '').strip():
                                return self._hyperlink_color
                            return None
                    if col == pub_cols[1]:
                        if role == Qt.ItemDataRole.DisplayRole and 'publish_time' in pub:
                            cached = str(pub.get('publish_time', '') or '').strip()
                            if cached:
                                return cached
                        if role == Qt.ItemDataRole.ForegroundRole and 'publish_time' in pub:
                            if str(pub.get('publish_time', '') or '').strip():
                                return self._publish_time_color
                            return None
            if role == Qt.ItemDataRole.ForegroundRole and col == pub_cols[1]:
                return None
            return '' if role == Qt.ItemDataRole.DisplayRole else None

        if role != Qt.ItemDataRole.DisplayRole and col != self.COL_INDEX:
            return None

        if col == self.COL_INDEX:
            if role == Qt.ItemDataRole.DisplayRole:
                return str(row + 1)
            if role == Qt.ItemDataRole.ForegroundRole:
                return self._index_color
            return None

        if role != Qt.ItemDataRole.DisplayRole:
            return None

        point = self._point_at_row(row)
        if not point:
            return ''

        return self._display_text_for_column(col, point, row)

    def setData(self, index: QModelIndex, value, role: int = Qt.ItemDataRole.EditRole) -> bool:
        if not index.isValid():
            return False
        row, col = index.row(), index.column()
        table = self._table
        if col != self.COL_CHECK or role != Qt.ItemDataRole.CheckStateRole:
            return False
        if self._is_add_row(row):
            return False

        is_checked = value == Qt.CheckState.Checked
        old = bool(getattr(table, 'checkbox_states', {}).get(row, False))
        table.checkbox_states[row] = is_checked
        if is_checked and not old:
            table._checked_count = getattr(table, '_checked_count', 0) + 1
        elif not is_checked and old:
            table._checked_count = max(0, getattr(table, '_checked_count', 0) - 1)
        table.checkbox_state_changed.emit(table._checked_count > 0)
        table.checkbox_count_changed.emit(table._checked_count)
        self.dataChanged.emit(index, index, [Qt.ItemDataRole.CheckStateRole])
        return True

    # ------------------------------------------------------------------ API
    def set_cell(
        self,
        row: int,
        col: int,
        *,
        text: str = '',
        user_role=None,
        foreground=None,
    ) -> None:
        if row < 0 or col < 0 or col >= self._column_count:
            return
        if col == self.COL_INDEX:
            return
        pub_cols = self._publish_column_indices()
        if pub_cols and col in pub_cols:
            pub = dict(self._publish_overrides.get(row, {}))
            if col == pub_cols[0]:
                pub['publish_val'] = text
                pub['is_hyperlink'] = user_role == 'hyperlink' or bool(str(text).strip())
            else:
                pub['publish_time'] = text
            self._publish_overrides[row] = pub
        else:
            entry: Dict[str, Any] = {
                'text': text,
                'user_role': user_role,
            }
            stored_fg = self._stored_foreground(foreground)
            if stored_fg is not None:
                entry['foreground'] = stored_fg
            self._cell_overrides[(row, col)] = entry
        idx = self.index(row, col)
        self.dataChanged.emit(idx, idx)

    @staticmethod
    def _stored_foreground(foreground) -> Any | None:
        if foreground is None:
            return None
        try:
            from PyQt6.QtCore import Qt
            from PyQt6.QtGui import QBrush

            if isinstance(foreground, QBrush):
                if foreground.style() == Qt.BrushStyle.NoBrush:
                    return None
                if not foreground.color().isValid():
                    return None
            return foreground
        except Exception:
            return None

    def clear_cell(self, row: int, col: int) -> None:
        self._cell_overrides.pop((row, col), None)
        pub_cols = self._publish_column_indices()
        if pub_cols and col in pub_cols:
            pub = dict(self._publish_overrides.get(row, {}))
            if col == pub_cols[0]:
                pub.pop('publish_val', None)
                pub.pop('is_hyperlink', None)
            else:
                pub.pop('publish_time', None)
            if pub:
                self._publish_overrides[row] = pub
            else:
                self._publish_overrides.pop(row, None)
        idx = self.index(row, col)
        if idx.isValid():
            self.dataChanged.emit(idx, idx)

    def clear_row_edit_overrides(self, row: int) -> None:
        """退出编辑态：清除该行 override，使 data() 重新从 points_data 读取。"""
        if row < 0 or row >= self._display_rows:
            return
        action_col = max(0, self._column_count - 1)
        changed = False
        for col in list(range(self._column_count)):
            if col == self.COL_CHECK or col == action_col:
                continue
            if (row, col) in self._cell_overrides:
                del self._cell_overrides[(row, col)]
                changed = True
        if row in self._publish_overrides:
            del self._publish_overrides[row]
            changed = True
        if changed:
            top_left = self.index(row, 1)
            bottom_right = self.index(row, max(1, self._column_count - 2))
            if top_left.isValid() and bottom_right.isValid():
                self.dataChanged.emit(
                    top_left,
                    bottom_right,
                    [
                        Qt.ItemDataRole.DisplayRole,
                        Qt.ItemDataRole.ForegroundRole,
                        Qt.ItemDataRole.UserRole,
                    ],
                )

    def set_publish_cells(
        self,
        row: int,
        publish_val: str,
        publish_time: str,
        *,
        is_hyperlink: bool = False,
    ) -> None:
        """编辑态临时覆盖发布列展示；常规展示由 PublishSnapshotStore 驱动。"""
        val = '' if publish_val is None else str(publish_val).strip()
        ts_text = publish_time or ''
        pub_cols = self._publish_column_indices()
        editing = row in getattr(self._table, 'editing_rows', set())
        if not editing:
            if pub_cols:
                top_left = self.index(row, pub_cols[0])
                bottom_right = self.index(row, pub_cols[1])
                if top_left.isValid() and bottom_right.isValid():
                    self.dataChanged.emit(top_left, bottom_right)
            return
        if not val and not ts_text:
            removed = self._publish_overrides.pop(row, None) is not None
            if removed and pub_cols:
                top_left = self.index(row, pub_cols[0])
                bottom_right = self.index(row, pub_cols[1])
                if top_left.isValid() and bottom_right.isValid():
                    self.dataChanged.emit(top_left, bottom_right)
            return
        self._publish_overrides[row] = {
            'publish_val': val,
            'publish_time': ts_text,
            'is_hyperlink': is_hyperlink or bool(val),
        }
        if not pub_cols:
            return
        top_left = self.index(row, pub_cols[0])
        bottom_right = self.index(row, pub_cols[1])
        self.dataChanged.emit(top_left, bottom_right)
        self.publish_changed.emit(row)

    def apply_publish_batch(self, row_map: Dict[int, str]) -> None:
        """批量刷新发布列：按连续行分段合并 dataChanged。"""
        pub_cols = self._publish_column_indices()
        if not pub_cols or not row_map:
            return
        rows = sorted(r for r in row_map if 0 <= r < self._display_rows)
        if not rows:
            return
        left, right = pub_cols[0], pub_cols[1]
        roles = [
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ForegroundRole,
            Qt.ItemDataRole.UserRole,
        ]
        seg_start = rows[0]
        seg_prev = rows[0]
        for row in rows[1:]:
            if row == seg_prev + 1:
                seg_prev = row
                continue
            self.dataChanged.emit(
                self.index(seg_start, left),
                self.index(seg_prev, right),
                roles,
            )
            self.publish_changed.emit(seg_prev)
            seg_start = seg_prev = row
        self.dataChanged.emit(
            self.index(seg_start, left),
            self.index(seg_prev, right),
            roles,
        )
        self.publish_changed.emit(seg_prev)

    def refresh_publish_columns(self) -> None:
        """首开灌 store 后刷新全部显示行的发布列。"""
        if self._display_rows <= 0:
            return
        pub_cols = self._publish_column_indices()
        if not pub_cols:
            return
        left, right = pub_cols[0], pub_cols[1]
        roles = [
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ForegroundRole,
            Qt.ItemDataRole.UserRole,
        ]
        self.dataChanged.emit(
            self.index(0, left),
            self.index(self._display_rows - 1, right),
            roles,
        )

    def merge_publish_prefetch(self, prefetch: Dict[str, Dict[str, Any]], top_row: int, bottom_row: int) -> None:
        """将预取结果写入 PublishSnapshotStore 并刷新视口行。"""
        if top_row > bottom_row or not prefetch:
            return
        bridge = getattr(self._table, "publish_display_bridge", None)
        if bridge is not None:
            bridge.prefetch_to_store_and_refresh(prefetch, top_row, bottom_row)

    def get_field_display_text(self, row: int, field: str) -> str:
        """读取字段当前展示文本（override 优先，供 RealtimeUpdater 变更检测）。"""
        col = self._column_for_field(field)
        if col is None or row < 0 or row >= self._display_rows:
            return ''

        if field in ('publish_val', 'ts'):
            if row in getattr(self._table, 'editing_rows', set()):
                pub = self._publish_overrides.get(row, {})
                if field == 'publish_val' and 'publish_val' in pub:
                    return str(pub.get('publish_val', ''))
                if field == 'ts' and 'publish_time' in pub:
                    return str(pub.get('publish_time', ''))
            if field == 'publish_val':
                view = self._publish_view_for_row(row)
                if view:
                    return str(view.get('publish_val', '') or '')
            if field == 'ts':
                view = self._publish_view_for_row(row)
                if view:
                    return str(view.get('publish_time', '') or '')
            return ''

        override = self._cell_overrides.get((row, col))
        if override is not None and 'text' in override:
            return str(override.get('text', ''))

        idx = self.index(row, col)
        if not idx.isValid():
            return ''
        val = self.data(idx, Qt.ItemDataRole.DisplayRole)
        return '' if val is None else str(val)

    def apply_realtime_updates(self, row: int, updates: Dict[str, str]) -> bool:
        """批量写入实时变更，合并为一次 dataChanged（跳过 item 兼容层）。"""
        if row < 0 or row >= self._display_rows or not updates:
            return False

        min_col = None
        max_col = None
        changed = False
        publish_touched = False

        for field, new_value in updates.items():
            new_value = '' if new_value is None else str(new_value)
            if self.get_field_display_text(row, field) == new_value:
                continue

            col = self._column_for_field(field)
            if col is None:
                continue

            changed = True
            min_col = col if min_col is None else min(min_col, col)
            max_col = col if max_col is None else max(max_col, col)

            if field == 'publish_val':
                if row not in getattr(self._table, 'editing_rows', set()):
                    continue
                pub = dict(self._publish_overrides.get(row, {}))
                pub['publish_val'] = new_value
                pub['is_hyperlink'] = bool(new_value.strip())
                self._publish_overrides[row] = pub
                publish_touched = True
            elif field == 'ts':
                if row not in getattr(self._table, 'editing_rows', set()):
                    continue
                pub = dict(self._publish_overrides.get(row, {}))
                pub['publish_time'] = new_value
                self._publish_overrides[row] = pub
                publish_touched = True
            else:
                self._cell_overrides[(row, col)] = {'text': new_value}

        if not changed or min_col is None or max_col is None:
            return False

        roles = [
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ForegroundRole,
            Qt.ItemDataRole.UserRole,
        ]
        self.dataChanged.emit(self.index(row, min_col), self.index(row, max_col), roles)
        if publish_touched:
            self.publish_changed.emit(row)
        return True

    # ------------------------------------------------------------------ helpers
    def _is_add_row(self, row: int) -> bool:
        table = self._table
        if table.is_in_search_mode() if hasattr(table, 'is_in_search_mode') else False:
            return False
        visible_total = table.get_display_row_count()
        return row == visible_total and row < self._display_rows

    def _point_at_row(self, row: int):
        table = self._table
        return table.get_point_for_display_row(row)

    def _publish_view_for_row(self, row: int) -> Optional[Dict[str, str]]:
        """从 PublishSnapshotStore 构造发布列展示字典。"""
        point = self._point_at_row(row)
        if not point:
            return None
        table = self._table
        key = table.extract_publish_key_from_point(point)
        if not key:
            return None
        store = getattr(table, "publish_snapshot_store", None)
        if store is None:
            return None
        snap = store.get(key)
        if snap is None:
            return None
        publish_val = str(snap.publish_val or "").strip()
        publish_time = (
            table.format_timestamp(snap.ts) if snap.ts > 0 else ""
        )
        return {"publish_val": publish_val, "publish_time": publish_time}

    def _publish_column_indices(self) -> Optional[Tuple[int, int]]:
        table = self._table
        if getattr(table, 'is_event_data', False):
            return 7, 8
        if getattr(table, 'is_service_data', False):
            return 6, 7
        return 5, 6

    def _column_for_field(self, field: str) -> Optional[int]:
        table = self._table
        if getattr(table, 'is_event_data', False):
            mapping = {
                'type': 2, 'code': 3, 'key': 4, 'expression': 5, 'val': 6,
                'publish_val': 7, 'ts': 8,
            }
        elif getattr(table, 'is_service_data', False):
            mapping = {
                'ServiceName': 2, 'identifier': 3, 'key': 4, 'val': 5,
                'publish_val': 6, 'ts': 7,
            }
        else:
            mapping = {
                '_name': 2, 'key': 3, 'val': 4, 'publish_val': 5, 'ts': 6,
            }
        return mapping.get(field)

    def _display_text_for_column(self, col: int, point: dict, row: int) -> str:
        table = self._table
        fmt = getattr(table, 'data_formatter', None)

        if getattr(table, 'is_event_data', False):
            if col == 2:
                et = point.get('type', '')
                return fmt.get_event_type_display(et) if fmt else str(et)
            if col == 3:
                return str(point.get('code', ''))
            if col == 4:
                op = point.get('outParams', [{}])
                return str(op[0].get('key', '') if op else '')
            if col == 5:
                return str(point.get('expression', ''))
            if col == 6:
                op = point.get('outParams', [{}])
                val = op[0].get('val', '') if op else ''
                return table._get_display_text(val)
            return ''

        if getattr(table, 'is_service_data', False):
            if col == 2:
                return str(point.get('ServiceName', ''))
            if col == 3:
                return str(point.get('identifier', ''))
            if col == 4:
                from components.common.service_input_keys import format_service_input_keys_for_table
                key = point.get('key', '')
                return format_service_input_keys_for_table(key)
            if col == 5:
                from components.common.service_input_keys import format_service_input_keys_for_table
                val = point.get('val', '')
                if val is None or val == 'None':
                    return ''
                return format_service_input_keys_for_table(val)
            return ''

        if col == 2:
            return str(point.get('_name', ''))
        if col == 3:
            return str(point.get('key', '') or point.get('identifier', ''))
        if col == 4:
            val = point.get('val', '')
            unit = point.get('unit', '')
            if val is None or val == 'None':
                text = ''
            else:
                text = table._get_display_text(val)
            if unit and unit != 'None' and text:
                return f"{text}  {unit}"
            return text
        return ''
