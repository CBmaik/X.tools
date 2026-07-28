# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for X.tools."""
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
    # Optional / leaked deps not used by the frozen app.
    "websockets",
    "websocket",
    "clr",
]


def _dest_name(entry) -> str:
    """Normalize TOC entry dest path (PyInstaller 5/6 tuple shapes)."""
    if isinstance(entry, (tuple, list)) and len(entry) >= 1:
        return str(entry[0]).replace("\\", "/").lower()
    return str(entry).replace("\\", "/").lower()


def _filter_binaries(binaries):
    """Drop unused Qt software OpenGL and PDF plugins (~24MB)."""
    drop_names = (
        "opengl32sw.dll",
        "qt6pdf.dll",
        "qt6pdfwidgets.dll",
        "qtpdf",
    )
    out = []
    for entry in binaries:
        name = _dest_name(entry)
        base = name.rsplit("/", 1)[-1]
        if any(tok in name or base == tok for tok in drop_names):
            continue
        if base.endswith(".dll") and "pdf" in base and "qt" in base:
            continue
        out.append(entry)
    return out


def _filter_datas(datas):
    """Keep only zh_CN Qt translations; drop other locale packs."""
    out = []
    for entry in datas:
        name = _dest_name(entry)
        is_qt_translation = (
            ("/translations/" in name or name.startswith("translations/"))
            and ("pyqt" in name or "/qt6/" in name or name.startswith("qt6/"))
        )
        if is_qt_translation:
            if "zh_cn" in name or "zh-cn" in name:
                out.append(entry)
            continue
        # Defensive: PDF-related Qt data if any.
        if "qt6pdf" in name or "/qtpdf" in name:
            continue
        out.append(entry)
    return out


def dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


# Root modules loaded via importlib (not under components/utils) + MQTT client hooks.
hiddenimports = [
    "main_window",
    "main_window_ai_mixin",
    "page_manager",
    "sidebar",
    "tooltip",
    "window_base",
    "paho.mqtt.client",
    "paho.mqtt.publish",
    "paho.mqtt.subscribe",
    "paho.mqtt.properties",
    "paho.mqtt.reasoncodes",
    "paho.mqtt.enums",
]

hiddenimports += collect_submodules("components")
hiddenimports += collect_submodules("utils")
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
        (os.path.join(PROJECT_ROOT, "update_log.txt"), "."),
        # NOTE: Do NOT bundle pagePerformance/, addons/, node_modules/, data/, or Playwright
        # browsers into the main EXE. Runtime writes config/, logs/, MessageBody/, data/
        # next to the EXE. Page-performance ships as a separate zip
        # (scripts/build_perf_addon.ps1 -> pack/dist/pagePerformance-addon.zip) extracted to
        # <EXE_DIR>/addons/pagePerformance/ at runtime.
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDED_MODULES,
    noarchive=False,
    optimize=0,
)

a.binaries = _filter_binaries(a.binaries)
a.datas = _filter_datas(a.datas)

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
