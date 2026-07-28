"""QAbstractTableModel for PointsTable — on-demand cell data (true virtual scrolling)."""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt, pyqtSignal
from PyQt6.QtGui import QColor


class PointsTableModel(QAbstractTableModel):
    """Lazy table model backed by ``table.points_data`` and optional cell overrides."""

    COL_CHECK = 0
    COL_INDEX = 1

    # 发布时间新鲜度等级
    _FRESHNESS_NORMAL = 0      # 🟢 正常
    _FRESHNESS_DELAYED = 1     # 🟡 延迟
    _FRESHNESS_ABNORMAL = 2    # 🔴 异常
    _FRESHNESS_NODATA = 3      # ⚪ 无数据
    _FRESHNESS_OFF = 4         # 不适用（只写测点等）

    # 自定义数据角色：延迟/异常/@online_status正常态的圆点信息（dict: symbol+color）
    FRESHNESS_DOT_ROLE = Qt.ItemDataRole.UserRole + 1

    # 自定义数据角色：上报策略标签列表（list[dict]: tag + color_key + suffix）
    SYNC_TAGS_ROLE = Qt.ItemDataRole.UserRole + 2

    # 自定义数据角色：读写类型标签（dict: tag + color_key）
    READ_WRITE_ROLE = Qt.ItemDataRole.UserRole + 3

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
        # key: (row, time_col) — 服务表入参/出参时间分列缓存
        self._freshness_level_by_row: Dict[Tuple[int, int], int] = {}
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

        # 新鲜度颜色（轻量视觉表现，引用 design tokens）
        from utils.design_tokens import color as design_color
        self._freshness_normal_color = QColor(design_color("primary"))        # 🟢 正常：主色（teal）圆点+文本
        self._freshness_delayed_color = QColor(design_color("muted"))         # 🟡 延迟：略暗淡（灰）
        self._freshness_abnormal_color = QColor(design_color("destructive"))  # 🔴 异常：警告色（红）
        self._freshness_nodata_color = QColor(design_color("muted"))          # ⚪ 无数据：灰色占位

        # 次体颜色：上报策略等次要信息列
        if is_app_dark():
            self._text_secondary_color = QColor(199, 199, 199)
        else:
            self._text_secondary_color = QColor(82, 82, 82)

    def apply_theme(self) -> None:
        """主题切换后刷新视口内单元格与表头文字颜色。"""
        self._update_theme_colors()
        self._header_foregrounds.clear()
        for key in list(self._cell_overrides.keys()):
            if key[1] == self.COL_INDEX:
                del self._cell_overrides[key]
        self.refresh_all()
        if self._horizontal_header_labels:
            last = len(self._horizontal_header_labels) - 1
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, last)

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

        if role == Qt.ItemDataRole.ToolTipRole:
            return self._tooltip_for_cell(row, col)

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
                    ts_text = str(view.get("publish_time", "") or "").strip()
                    if not editing:
                        level = self._calculate_freshness_level(row)
                        handled, value = self._freshness_cell_data(
                            role,
                            ts_text=ts_text,
                            level=level,
                            is_online_status=self._is_online_status_point(row),
                            editing=False,
                        )
                        if handled:
                            return value
                    if role == Qt.ItemDataRole.DisplayRole:
                        return ts_text
                    if role == Qt.ItemDataRole.ForegroundRole:
                        return self._publish_time_color if ts_text else None
                    if role == self.FRESHNESS_DOT_ROLE:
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
            # 无快照且非编辑：无数据占位（仅发布时间列）
            if not view and not editing and col == pub_cols[1]:
                level = self._calculate_freshness_level(row)
                handled, value = self._freshness_cell_data(
                    role,
                    ts_text="",
                    level=level,
                    is_online_status=False,
                    editing=False,
                )
                if handled:
                    return value
            if role == Qt.ItemDataRole.ForegroundRole and col == pub_cols[1]:
                return None
            return '' if role == Qt.ItemDataRole.DisplayRole else None

        # 事件「输出测点」列：可导航时与发布值同色超链接
        if (
            getattr(table, 'is_event_data', False)
            and col == 6
            and role in (Qt.ItemDataRole.UserRole, Qt.ItemDataRole.ForegroundRole)
        ):
            point = self._point_at_row(row)
            if point and self._event_output_point_nav_key(point):
                if role == Qt.ItemDataRole.UserRole:
                    return "hyperlink"
                return self._hyperlink_color
            return None

        # 服务「入参值/出参值」列：有值时可点开历史抽屉（同发布值）
        if (
            getattr(table, "is_service_data", False)
            and col in (5, 8)
            and role
            in (Qt.ItemDataRole.UserRole, Qt.ItemDataRole.ForegroundRole)
        ):
            point = self._point_at_row(row)
            if point:
                io_val = (
                    self._service_input_display(point)[0]
                    if col == 5
                    else self._service_output_display(point)[0]
                )
                if str(io_val or "").strip():
                    if role == Qt.ItemDataRole.UserRole:
                        return "hyperlink"
                    return self._hyperlink_color
            return None

        # 服务「入参时间/出参时间」：复用测点发布时间新鲜度
        if (
            getattr(table, "is_service_data", False)
            and col in (6, 9)
            and role
            in (
                Qt.ItemDataRole.DisplayRole,
                Qt.ItemDataRole.ForegroundRole,
                self.FRESHNESS_DOT_ROLE,
            )
        ):
            editing = row in getattr(table, "editing_rows", set())
            if not editing:
                point = self._point_at_row(row)
                if point:
                    _ts_ms, ts_text, param_key = self._service_io_snapshot_meta(
                        point, output=(col == 9)
                    )
                    # 无时间戳时保持空占位（不显示测点表的「—」）
                    if str(ts_text or "").strip():
                        level = self._calculate_service_io_freshness_level(row, col)
                        handled, value = self._freshness_cell_data(
                            role,
                            ts_text=ts_text,
                            level=level,
                            is_online_status=self._is_online_status_key(param_key),
                            editing=False,
                        )
                        if handled:
                            return value
                    elif role == self.FRESHNESS_DOT_ROLE:
                        return None
                    elif role == Qt.ItemDataRole.ForegroundRole:
                        return None
                    # DisplayRole：落回下方 _display_text_for_column（空串）

        if role != Qt.ItemDataRole.DisplayRole and col != self.COL_INDEX:
            # 上报策略 / 读写列仅测点表有；服务/事件同号列是发布时间或操作，勿串标签
            sync_col = self._column_for_field("sync")
            rw_col = self._column_for_field("readWrite")
            if sync_col is not None and col == sync_col:
                if role == Qt.ItemDataRole.ForegroundRole:
                    return self._text_secondary_color
                if role == self.SYNC_TAGS_ROLE:
                    return self._sync_tags_for_row(row)
            if (
                rw_col is not None
                and col == rw_col
                and role == self.READ_WRITE_ROLE
            ):
                point = self._point_at_row(row)
                return self._read_write_tag(point)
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
        for row in rows:
            self._clear_freshness_cache_for_row(row)
        # 服务表：入参值/时间(5/6) + 隐藏发布列(10/11)
        if getattr(self._table, "is_service_data", False):
            left, right = 5, 11
        else:
            left, right = pub_cols[0], pub_cols[1]
        roles = [
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ForegroundRole,
            Qt.ItemDataRole.UserRole,
            self.FRESHNESS_DOT_ROLE,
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
        # 服务表：入参值/时间随 data_type=service 快照一并刷新
        if getattr(self._table, "is_service_data", False):
            left, right = 5, 11
        else:
            left, right = pub_cols[0], pub_cols[1]
        roles = [
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ForegroundRole,
            Qt.ItemDataRole.UserRole,
            self.FRESHNESS_DOT_ROLE,
        ]
        self._freshness_level_by_row.clear()
        self.dataChanged.emit(
            self.index(0, left),
            self.index(self._display_rows - 1, right),
            roles,
        )

    def refresh_visible_publish_freshness(
        self, top_row: int | None = None, bottom_row: int | None = None
    ) -> int:
        """视口发布时间列新鲜度刷新：仅 level 变化时 emit dataChanged。

        Returns:
            实际触发重绘的行数（任一时间列变化即计 1）。
        """
        if self._display_rows <= 0:
            return 0
        pub_cols = self._publish_column_indices()
        if not pub_cols:
            return 0
        is_service = bool(getattr(self._table, "is_service_data", False))
        # 服务表隐藏「发布时间」，新鲜度落在入参时间(6)/出参时间(9)
        time_cols = (6, 9) if is_service else (pub_cols[1],)
        if top_row is None or bottom_row is None:
            viewport_range = getattr(self._table, "viewport_row_range", None)
            if callable(viewport_range):
                top_row, bottom_row = viewport_range(buffer=0)
            else:
                top_row, bottom_row = 0, self._display_rows - 1
        top = max(0, int(top_row or 0))
        bottom = min(self._display_rows - 1, int(bottom_row if bottom_row is not None else -1))
        if top > bottom:
            return 0

        roles = [
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ForegroundRole,
            self.FRESHNESS_DOT_ROLE,
        ]
        changed = 0
        for row in range(top, bottom + 1):
            row_changed = False
            for time_col in time_cols:
                if is_service:
                    level = self._calculate_service_io_freshness_level(row, time_col)
                else:
                    level = self._calculate_freshness_level(row)
                cache_key = (row, time_col)
                prev = self._freshness_level_by_row.get(cache_key)
                if prev == level:
                    continue
                self._freshness_level_by_row[cache_key] = level
                idx = self.index(row, time_col)
                self.dataChanged.emit(idx, idx, roles)
                row_changed = True
            if row_changed:
                changed += 1
        return changed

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

    def _is_online_status_point(self, row: int) -> bool:
        """判断指定行的测点是否为 @online_status 在线状态测点。

        @online_status 测点始终使用当前时间戳，正常态也需显示时间格式。
        """
        point = self._point_at_row(row)
        if not point:
            return False
        return self._is_online_status_key(str(point.get("key", "") or ""))

    @staticmethod
    def _is_online_status_key(key: str) -> bool:
        from utils.mqtt_processing.timestamp_manager import ONLINE_STATUS_POINT_KEY

        return str(key or "").strip() == ONLINE_STATUS_POINT_KEY

    def _clear_freshness_cache_for_row(self, row: int) -> None:
        to_del = [k for k in self._freshness_level_by_row if k[0] == row]
        for k in to_del:
            self._freshness_level_by_row.pop(k, None)

    def _freshness_cell_data(
        self,
        role: int,
        *,
        ts_text: str,
        level: int,
        is_online_status: bool,
        editing: bool,
    ) -> Tuple[bool, Any]:
        """发布时间新鲜度展示：返回 (handled, value)。"""
        if role not in (
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ForegroundRole,
            self.FRESHNESS_DOT_ROLE,
        ):
            return False, None

        text = str(ts_text or "").strip()
        if text:
            if not editing:
                if level == self._FRESHNESS_NORMAL:
                    if is_online_status:
                        if role == Qt.ItemDataRole.DisplayRole:
                            return True, text
                        if role == Qt.ItemDataRole.ForegroundRole:
                            return True, self._publish_time_color
                        return True, {"symbol": "●", "color": self._freshness_normal_color}
                    if role == Qt.ItemDataRole.DisplayRole:
                        return True, "● 正常"
                    if role == Qt.ItemDataRole.ForegroundRole:
                        return True, self._freshness_normal_color
                    return True, None
                if level == self._FRESHNESS_DELAYED:
                    if role == Qt.ItemDataRole.DisplayRole:
                        return True, "● 延迟"
                    if role == Qt.ItemDataRole.ForegroundRole:
                        return True, self._freshness_delayed_color
                    return True, None
                if level == self._FRESHNESS_ABNORMAL:
                    if role == Qt.ItemDataRole.DisplayRole:
                        return True, text
                    if role == Qt.ItemDataRole.ForegroundRole:
                        return True, self._publish_time_color
                    return True, {"symbol": "●", "color": self._freshness_abnormal_color}
            # 编辑态或 OFF：时间 + 默认色
            if role == Qt.ItemDataRole.DisplayRole:
                return True, text
            if role == Qt.ItemDataRole.ForegroundRole:
                return True, self._publish_time_color
            return True, None

        if not editing and level == self._FRESHNESS_NODATA:
            if role == Qt.ItemDataRole.DisplayRole:
                return True, "—"
            if role == Qt.ItemDataRole.ForegroundRole:
                return True, self._freshness_nodata_color
            return True, None
        if role == Qt.ItemDataRole.DisplayRole:
            return True, ""
        if role == Qt.ItemDataRole.ForegroundRole:
            return True, None
        return True, None

    def _lookup_device_point(self, key: str) -> Optional[dict]:
        key = str(key or "").strip()
        if not key:
            return None
        supplier = getattr(self._table, "device_points_supplier", None)
        device_points = None
        if callable(supplier):
            try:
                device_points = supplier()
            except Exception:
                device_points = None
        if not isinstance(device_points, list):
            return None
        for p in device_points:
            if isinstance(p, dict) and str(p.get("key", "") or "") == key:
                return p
        return None

    def _service_io_snapshot_meta(
        self, point: dict, *, output: bool
    ) -> Tuple[int, str, str]:
        """服务入/出参时间元数据：(ts_ms, formatted_text, param_key)。"""
        from components.common.service_input_keys import parse_service_input_keys
        from utils.service_publish_keys import make_service_publish_key

        table = self._table
        raw = point.get("val") if output else point.get("key")
        param_keys = parse_service_input_keys(raw)
        sid = str(point.get("identifier", "") or "").strip()
        store = getattr(table, "publish_snapshot_store", None)
        best_ts = 0
        best_pk = ""
        if store is not None and sid and param_keys:
            for pk in param_keys:
                composite = make_service_publish_key(sid, pk)
                if not composite:
                    continue
                snap = store.get(composite)
                if snap is None:
                    continue
                try:
                    ts = int(snap.ts or 0)
                except (TypeError, ValueError):
                    ts = 0
                if ts > best_ts:
                    best_ts = ts
                    best_pk = str(pk)
        if best_ts > 0:
            return (
                best_ts,
                self._format_service_placeholder_ts(table, best_ts),
                best_pk or (param_keys[0] if param_keys else ""),
            )

        fallback_field = "output_ts" if output else "input_ts"
        raw_ts = point.get(fallback_field, "")
        ts_text = self._format_service_placeholder_ts(table, raw_ts)
        ts_ms = 0
        try:
            if raw_ts not in (None, "", 0, "0"):
                ts_ms = int(float(raw_ts))
        except (TypeError, ValueError):
            ts_ms = 0
        return ts_ms, ts_text, param_keys[0] if param_keys else ""

    def _calculate_service_io_freshness_level(self, row: int, col: int) -> int:
        """服务入参/出参时间新鲜度：周期取关联测点 loop。"""
        from utils.publish_freshness import freshness_level_from_ts
        from utils.sync_config_helper import get_first_loop_period_ms, normalize_read_write

        point = self._point_at_row(row)
        if not point:
            return self._FRESHNESS_OFF
        ts_ms, ts_text, param_key = self._service_io_snapshot_meta(
            point, output=(col == 9)
        )
        if ts_ms <= 0:
            return self._FRESHNESS_NODATA if not ts_text else self._FRESHNESS_OFF

        device_pt = self._lookup_device_point(param_key) if param_key else None
        if device_pt is not None and normalize_read_write(device_pt) == "w":
            return self._FRESHNESS_OFF
        period_ms = get_first_loop_period_ms(device_pt) if device_pt else None
        return freshness_level_from_ts(ts_ms, period_ms=period_ms)

    def _period_ms_for_freshness(self, point: dict):
        """新鲜度周期 T：测点/服务用自身 loop；事件用输出测点 loop。"""
        from utils.sync_config_helper import get_first_loop_period_ms

        table = self._table
        if not getattr(table, "is_event_data", False):
            return get_first_loop_period_ms(point)

        out_key = ""
        if hasattr(table, "extract_publish_key_from_point"):
            out_key = str(table.extract_publish_key_from_point(point) or "")
        if not out_key:
            out_key = self._event_output_point_nav_key(point) or ""
        if not out_key:
            return None

        device_pt = self._lookup_device_point(out_key)
        if device_pt is None:
            return None
        return get_first_loop_period_ms(device_pt)

    def _calculate_freshness_level(self, row: int) -> int:
        """基于上报周期与发布时间戳计算发布时间新鲜度等级。

        测点/服务/事件统一：NORMAL = Δt < T+5s；DELAYED = Δt < 3T；否则 ABNORMAL。
        事件行的 T 取输出测点 loop 周期（找不到则默认 60s）。
        只写测点：返回 OFF（不显示新鲜度）。
        无数据（ts=0 或无快照）：返回 NODATA。
        """
        from utils.publish_freshness import freshness_level_from_ts
        from utils.sync_config_helper import normalize_read_write

        table = self._table
        point = self._point_at_row(row)
        if not point:
            return self._FRESHNESS_OFF

        # 只写测点不显示新鲜度状态
        if normalize_read_write(point) == 'w':
            return self._FRESHNESS_OFF

        # 获取发布快照
        key = table.extract_publish_key_from_point(point)
        if not key:
            return self._FRESHNESS_OFF
        store = getattr(table, "publish_snapshot_store", None)
        if store is None:
            return self._FRESHNESS_OFF
        snap = store.get(key)
        if snap is None or snap.ts <= 0:
            return self._FRESHNESS_NODATA

        period_ms = self._period_ms_for_freshness(point)
        return freshness_level_from_ts(
            snap.ts,
            period_ms=period_ms,
        )

    def _sync_tags_for_row(self, row: int) -> list[dict]:
        """返回该行测点的上报策略标签列表（供委托绘制彩色 Tag）。"""
        point = self._point_at_row(row)
        if not point:
            return []
        from utils.sync_config_helper import get_sync_tags
        return get_sync_tags(point)

    def _read_write_tag(self, point: dict) -> Optional[dict]:
        """返回读写类型标签数据（供委托绘制胶囊形标签）。"""
        from utils.sync_config_helper import normalize_read_write
        rw = normalize_read_write(point)
        mapping = {
            'r': {'tag': '只读', 'color_key': 'read_write_r'},
            'w': {'tag': '只写', 'color_key': 'read_write_w'},
            'rw': {'tag': '读写', 'color_key': 'read_write_rw'},
        }
        return mapping.get(rw)

    def _publish_column_indices(self) -> Optional[Tuple[int, int]]:
        table = self._table
        if getattr(table, 'is_event_data', False):
            return 7, 8
        if getattr(table, 'is_service_data', False):
            return 10, 11
        return 5, 6

    def _column_for_field(self, field: str) -> Optional[int]:
        table = self._table
        if getattr(table, 'is_event_data', False):
            mapping = {
                'type': 2, 'code': 3, 'key': 4, 'expression': 5, 'val': 6,
                'publish_val': 7, 'ts': 8, 'started': 9, 'is_started': 9,
            }
        elif getattr(table, 'is_service_data', False):
            mapping = {
                '_name': 2, 'ServiceName': 2, 'identifier': 3, 'key': 4,
                'input_val': 5, 'input_ts': 6, 'val': 7,
                'output_val': 8, 'output_ts': 9,
                'publish_val': 10, 'ts': 11,
            }
        else:
            mapping = {
                '_name': 2, 'key': 3, 'val': 4, 'publish_val': 5, 'ts': 6, 'sync': 7, 'readWrite': 8,
            }
        return mapping.get(field)

    def _action_column_index(self) -> int:
        table = self._table
        fn = getattr(table, "_action_column_index", None)
        if callable(fn):
            return int(fn())
        if getattr(table, "is_event_data", False):
            return 10
        if getattr(table, "is_service_data", False):
            return 12
        return 9

    def _cell_display_text(self, row: int, col: int) -> str:
        if self._is_add_row(row):
            return ''
        override = None if col == self.COL_INDEX else self._cell_overrides.get((row, col))
        if override:
            return str(override.get('text', '') or '')
        text = self.data(self.index(row, col), Qt.ItemDataRole.DisplayRole)
        return str(text) if text is not None else ''

    def _tooltip_for_cell(self, row: int, col: int) -> str | None:
        if col == self.COL_CHECK or col == self._action_column_index():
            return None
        # 事件「是否发布」为开关控件，不显示文本 tooltip
        if getattr(self._table, 'is_event_data', False) and col == 9:
            return None
        full = self._cell_display_text(row, col)
        if not full:
            return None
        table = self._table
        try:
            col_w = table.horizontalHeader().sectionSize(col)
            if col_w <= 0:
                return None
            padding = 16
            available = max(0, col_w - padding)
            fm = table.fontMetrics()
            elided = fm.elidedText(full, Qt.TextElideMode.ElideRight, available)
            if elided == full:
                return None
        except (RuntimeError, AttributeError):
            return full
        return full

    @staticmethod
    def _event_output_point_nav_key(point: dict) -> str:
        """事件行用于跳转测点的标识：优先 outParams.key，空则回退 val。"""
        if not isinstance(point, dict):
            return ""
        op = point.get("outParams") or []
        first = op[0] if isinstance(op, list) and op else {}
        if not isinstance(first, dict):
            return ""
        key = str(first.get("key", "") or "").strip()
        if key:
            return key
        return str(first.get("val", "") or "").strip()

    @staticmethod
    def _format_service_placeholder_ts(table, raw_ts) -> str:
        """Format service input/output timestamp placeholder columns."""
        if raw_ts in (None, '', 0, '0'):
            return ''
        fmt = getattr(table, 'data_formatter', None)
        if fmt is not None and hasattr(fmt, 'format_timestamp'):
            try:
                return str(fmt.format_timestamp(raw_ts) or '')
            except Exception:
                pass
        formatter = getattr(table, "format_timestamp", None)
        if callable(formatter):
            try:
                return str(formatter(raw_ts) or "")
            except Exception:
                pass
        return str(raw_ts)

    def _service_io_display_from_keys(
        self, point: dict, param_keys: list, *, fallback_val_field: str, fallback_ts_field: str
    ) -> tuple[str, str]:
        """按复合 key 列表从 PublishSnapshotStore 取服务入/出参展示。"""
        table = self._table
        from utils.service_publish_keys import make_service_publish_key

        sid = str(point.get("identifier", "") or "").strip()
        store = getattr(table, "publish_snapshot_store", None)
        vals: list[str] = []
        best_ts = 0
        if store is not None and sid and param_keys:
            for pk in param_keys:
                composite = make_service_publish_key(sid, pk)
                if not composite:
                    continue
                snap = store.get(composite)
                if snap is None:
                    continue
                vals.append(str(snap.publish_val or ""))
                try:
                    ts = int(snap.ts or 0)
                except (TypeError, ValueError):
                    ts = 0
                if ts > best_ts:
                    best_ts = ts
        if vals:
            return " · ".join(vals), self._format_service_placeholder_ts(
                table, best_ts if best_ts > 0 else ""
            )
        return (
            str(point.get(fallback_val_field, "") or ""),
            self._format_service_placeholder_ts(table, point.get(fallback_ts_field, "")),
        )

    def _service_input_display(self, point: dict) -> tuple[str, str]:
        """服务入参值/时间：优先 PublishSnapshotStore 复合 key，否则回退 row 字段。"""
        from components.common.service_input_keys import parse_service_input_keys

        return self._service_io_display_from_keys(
            point,
            parse_service_input_keys(point.get("key")),
            fallback_val_field="input_val",
            fallback_ts_field="input_ts",
        )

    def _service_output_display(self, point: dict) -> tuple[str, str]:
        """服务出参值/时间：优先 PublishSnapshotStore 复合 key，否则回退 row 字段。"""
        from components.common.service_input_keys import parse_service_input_keys

        return self._service_io_display_from_keys(
            point,
            parse_service_input_keys(point.get("val")),
            fallback_val_field="output_val",
            fallback_ts_field="output_ts",
        )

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
            if col == 9:
                # 「是否发布」由 ToggleSwitch 渲染，文本列留空
                return ''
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
                return self._service_input_display(point)[0]
            if col == 6:
                return self._service_input_display(point)[1]
            if col == 7:
                from components.common.service_input_keys import format_service_input_keys_for_table
                val = point.get('val', '')
                if val is None or val == 'None':
                    return ''
                return format_service_input_keys_for_table(val)
            if col == 8:
                return self._service_output_display(point)[0]
            if col == 9:
                return self._service_output_display(point)[1]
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
        if col == 7:
            from utils.sync_config_helper import format_sync_for_table
            return format_sync_for_table(point)
        if col == 8:
            tag = self._read_write_tag(point)
            return tag.get('tag', '') if tag else ''
        return ''
