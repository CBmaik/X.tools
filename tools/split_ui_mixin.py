"""Split main_window_alm/ui_mixin.py into ALM vs workspace shell mixins."""
from __future__ import annotations

import ast
import pathlib
import textwrap

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "main_window_alm" / "ui_mixin.py"
OUT_DIR = ROOT / "main_window_alm"

CLASS_NAMES: dict[str, str] = {
    "alm_panel_ui": "AlmPanelUiMixin",
    "page_shell": "AlmPageShellMixin",
    "http_preview_ui": "AlmHttpPreviewUiMixin",
}

METHOD_GROUPS: dict[str, list[str]] = {
    "alm_panel_ui": [
        "_build_alm_left_panel",
        "_alm_tab_button_text",
        "_update_alm_work_items_tab_count",
        "_update_alm_defects_tab_count",
        "_update_alm_test_plans_tab_count",
        "_build_alm_defects_page",
        "_build_alm_test_plan_page",
        "_build_alm_tab_placeholder",
        "_apply_alm_page_theme",
        "_refresh_alm_member_cards_theme",
        "_build_mqtt_page",
    ],
    "page_shell": [
        "_build_left_panel",
        "_build_header",
        "_refresh_app_page_header_window_controls",
        "_section_label",
    ],
    "http_preview_ui": [
        "_apply_http_workspace_theme",
        "_build_http_page",
        "_preview_table",
    ],
}

MIXIN_HEADER = """\
from __future__ import annotations

from main_window_alm.mixin_imports import *  # noqa: F403


"""


def main() -> None:
    source_text = SOURCE.read_text(encoding="utf-8")
    lines = source_text.splitlines(keepends=True)
    tree = ast.parse(source_text)

    class_node = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "AlmUiMixin"
    )
    methods_by_name = {
        n.name: n for n in class_node.body if isinstance(n, ast.FunctionDef)
    }

    assigned: set[str] = set()
    for names in METHOD_GROUPS.values():
        assigned.update(names)

    missing = set(methods_by_name) - assigned
    extra = assigned - set(methods_by_name)
    if missing:
        raise SystemExit(f"Unassigned methods: {sorted(missing)}")
    if extra:
        raise SystemExit(f"Unknown methods in groups: {sorted(extra)}")

    for group, names in METHOD_GROUPS.items():
        class_name = CLASS_NAMES[group]
        body_parts: list[str] = []
        for name in names:
            node = methods_by_name[name]
            body_parts.append("".join(lines[node.lineno - 1 : node.end_lineno]))

        module = (
            MIXIN_HEADER
            + f"\n\nclass {class_name}:\n"
            + '    """ALM mixin: '
            + group.replace("_", " ")
            + '"""\n'
            + "".join(body_parts)
        )
        out_path = OUT_DIR / f"{group}_mixin.py"
        out_path.write_text(module, encoding="utf-8")
        print(f"wrote {out_path.name} ({len(names)} methods)")

    compose = textwrap.dedent(
        """\
        from __future__ import annotations

        from main_window_alm.alm_panel_ui_mixin import AlmPanelUiMixin
        from main_window_alm.http_preview_ui_mixin import AlmHttpPreviewUiMixin
        from main_window_alm.page_shell_mixin import AlmPageShellMixin


        class AlmUiMixin(AlmPanelUiMixin, AlmPageShellMixin, AlmHttpPreviewUiMixin):
            \"\"\"ALM / HTTP 工作区 UI：组合页面壳、ALM 与 HTTP 预览构建。\"\"\"


        __all__ = ["AlmUiMixin"]
        """
    )
    (OUT_DIR / "ui_mixin.py").write_text(compose, encoding="utf-8")
    print("wrote ui_mixin.py (composer)")


if __name__ == "__main__":
    main()
