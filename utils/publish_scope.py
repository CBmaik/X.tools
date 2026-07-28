"""发布数据读写统一身份（tab + file_name + logical_path + data_type）。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Tuple

from utils.tab_device_paths import normalize_device_file_name

if TYPE_CHECKING:
    from utils.tab_publish_store import TabPublishStore

_VALID_DATA_TYPES = frozenset({"point", "event", "service"})


def normalize_publish_data_type(data_type: str | None) -> str:
    value = str(data_type or "point").strip().lower()
    return value if value in _VALID_DATA_TYPES else "point"


@dataclass(frozen=True)
class PublishScope:
    tab_title: str
    file_name: str
    logical_path: str
    data_type: str = "point"

    @classmethod
    def from_parts(
        cls,
        tab_title: str,
        file_name: str,
        data_type: str = "point",
    ) -> PublishScope:
        tab = str(tab_title or "").strip()
        fn = normalize_device_file_name(file_name)
        from utils.path_manager import global_path_manager

        messagebody_dir = global_path_manager.get_messagebody_path()
        logical = (
            os.path.join(messagebody_dir, tab, fn)
            if tab and fn
            else ""
        )
        return cls(
            tab_title=tab,
            file_name=fn,
            logical_path=logical,
            data_type=normalize_publish_data_type(data_type),
        )

    @classmethod
    def from_table(cls, table) -> PublishScope | None:
        tab_title = getattr(table, "tab_title", None)
        file_name = getattr(table, "file_name", None)
        if not file_name:
            file_path = getattr(table, "file_path", None)
            if file_path:
                file_name = os.path.basename(file_path)
        if not tab_title or not file_name:
            return None

        if getattr(table, "is_event_data", False):
            data_type = "event"
        elif getattr(table, "is_service_data", False):
            data_type = "service"
        else:
            data_type = "point"

        scope = cls.from_parts(tab_title, file_name, data_type=data_type)
        file_path = getattr(table, "file_path", None)
        if file_path:
            return cls(
                tab_title=scope.tab_title,
                file_name=scope.file_name,
                logical_path=os.path.normpath(file_path),
                data_type=scope.data_type,
            )
        return scope

    def publish_store(self) -> TabPublishStore:
        from utils.tab_publish_store import TabPublishStore

        return TabPublishStore.for_tab(self.tab_title)

    def file_name_candidates(self) -> Tuple[str, ...]:
        """legacy file_name 别名（无 .db 后缀等）。"""
        primary = self.file_name
        if not primary:
            return ()
        seen = {primary}
        out = [primary]
        if primary.lower().endswith(".db"):
            alt = primary[:-4]
            if alt and alt not in seen:
                seen.add(alt)
                out.append(alt)
        else:
            alt = f"{primary}.db"
            if alt not in seen:
                out.append(alt)
        return tuple(out)

    def paths_match(self, file_path: str) -> bool:
        if not file_path or not self.logical_path:
            return False
        return (
            os.path.normpath(file_path).lower()
            == os.path.normpath(self.logical_path).lower()
        )
