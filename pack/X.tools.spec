# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for X.tools.

Avoid importing the ``utils.xiaotai`` package root during binary dependency
analysis (PyInstaller isolated subprocess crash on Windows). Collect xiaotai
leaf modules from the filesystem instead.
"""
import os

from PyInstaller.utils.hooks import collect_submodules

PROJECT_ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

EXCLUDED_MODULES = [
    # ML / data stack not used by X.tools (often installed globally and pulled in by PyInstaller).
    "torch",
    "transformers",
    "sklearn",
    "scipy",
    "pandas",
    "matplotlib",
    "networkx",
    "redis",
    "sympy",
    "sqlalchemy",
    "xlrd",
    "openpyxl",
    "numpy",
    # .NET / REPL / dev tooling from the global Python environment.
    "pythonnet",
    "clr_loader",
    "IPython",
    "jedi",
    "parso",
    "traitlets",
    "pygments",
    "prompt_toolkit",
    "astroid",
    "stack_data",
    "matplotlib_inline",
    "pure_eval",
    "executing",
    "werkzeug",
    "pytest",
    # Windows COM helpers not referenced by the app.
    "win32com",
    "win32api",
    "pythoncom",
    "pywintypes",
    "pywin32",
    "win32",
    # Packaging tools not needed inside a frozen runtime.
    "setuptools",
    "pkg_resources",
    "_distutils_hack",
]


def collect_tree_modules(relative_dir: str) -> list[str]:
    """Collect import names for every .py file under a project directory."""
    base = os.path.join(PROJECT_ROOT, relative_dir)
    modules: list[str] = []
    for root, _dirs, files in os.walk(base):
        for filename in files:
            if not filename.endswith(".py") or filename == "__init__.py":
                continue
            rel_path = os.path.relpath(os.path.join(root, filename), PROJECT_ROOT)
            modules.append(rel_path.replace(os.sep, ".")[:-3])
    return modules


def dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


hiddenimports = [
    "main_window",
    "page_manager",
    "utils.folder_manager",
    "utils.logger",
    "utils.memory_monitor",
    "utils.path_manager",
    "utils.env_diagnostic",
    "components.table.shared.l2_refresh_service",
    "utils.mqtt",
    "utils.mqtt_engine",
    "utils.mqtt_engine.connection_pool",
    "paho.mqtt.client",
    "paho.mqtt.publish",
    "paho.mqtt.subscribe",
    "paho.mqtt.properties",
    "paho.mqtt.reasoncodes",
    "paho.mqtt.enums",
]

hiddenimports += collect_submodules("components")
hiddenimports += collect_submodules("utils", filter=lambda name: name != "utils.xiaotai")
hiddenimports += collect_tree_modules(os.path.join("utils", "xiaotai"))
hiddenimports = dedupe(hiddenimports)

icon_path = os.path.join(PROJECT_ROOT, "creatives", "X.tools.ico")
icon_arg = icon_path if os.path.isfile(icon_path) else None

a = Analysis(
    [os.path.join(PROJECT_ROOT, "main.py")],
    pathex=[PROJECT_ROOT],
    binaries=[],
    datas=[
        (os.path.join(PROJECT_ROOT, "creatives"), "creatives"),
        (os.path.join(PROJECT_ROOT, "version.txt"), "."),
        (os.path.join(PROJECT_ROOT, "utils", "xiaotai", "config"), "utils/xiaotai/config"),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDED_MODULES,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="X.tools",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_arg,
)
