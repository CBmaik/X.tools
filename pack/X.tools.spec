# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for X.tools."""
import os

from PyInstaller.utils.hooks import collect_submodules

PROJECT_ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

# Default off for release packaging; build_exe.bat may set INCLUDE_TEST_MGMT=1.
INCLUDE_TEST_MGMT = os.environ.get("INCLUDE_TEST_MGMT", "0").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)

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
    # Test-mgmt-only document/OCR stack (never needed in default release).
    "docx",
    "python_docx",
    "pypdf",
    "rapidocr_onnxruntime",
    "onnxruntime",
    "cv2",
    "opencv",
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

if not INCLUDE_TEST_MGMT:
    EXCLUDED_MODULES = list(EXCLUDED_MODULES) + [
        "components.test_mgmt",
        # Embedded Chromium stack only used by 测试管理 browser tab.
        "PyQt6.QtWebEngineWidgets",
        "PyQt6.QtWebEngineCore",
        "PyQt6.QtWebEngine",
        "PyQt6.QtWebEngineQuick",
        "PyQt6.QtWebChannel",
        "PyQt6.QtQuick",
        "PyQt6.QtQuickWidgets",
        "PyQt6.QtQml",
        "PyQt6.QtQmlModels",
        "PyQt6.QtOpenGL",
        "PyQt6.QtPositioning",
        "PyQt6.QtMultimedia",
        "PyQt6.QtSensors",
    ]


def _is_test_mgmt_module(name: str) -> bool:
    """Match only test_mgmt package modules / its sidebar icon asset."""
    n = str(name or "").replace("\\", "/").lower()
    base = n.rsplit("/", 1)[-1]
    if n == "components.test_mgmt" or n.startswith("components.test_mgmt."):
        return True
    if "/components/test_mgmt/" in f"/{n}/" or n.startswith("components/test_mgmt/"):
        return True
    if base == "test_mgmt.png":
        return True
    return False


def _dest_name(entry) -> str:
    """Normalize TOC entry dest path (PyInstaller 5/6 tuple shapes)."""
    if isinstance(entry, (tuple, list)) and len(entry) >= 1:
        return str(entry[0]).replace("\\", "/").lower()
    return str(entry).replace("\\", "/").lower()


def _is_debug_qt_asset(name: str) -> bool:
    n = name.lower()
    base = n.rsplit("/", 1)[-1]
    return (
        ".debug." in base
        or base.endswith(".debug.pak")
        or base.endswith(".debug.bin")
        or base.endswith(".pdb")
    )


def _is_webengine_or_qml_asset(name: str) -> bool:
    """QtWebEngine / QML / Quick trees pulled only for embedded Chromium."""
    n = f"/{name.lower().replace(chr(92), '/')}/"
    tokens = (
        "webengine",
        "webchannel",
        "/qml/",
        "qt6qml",
        "qtqml",
        "qtquick",
        "quick3d",
        "qt6quick",
        "shadertools",
        "positioning",
        "multimediaquick",
        "qtwebengineprocess",
        "icudtl.dat",  # WebEngine ICU data (~10MB); widgets app does not need it
    )
    return any(tok in n for tok in tokens)


def _is_playwright_bloat(name: str) -> bool:
    """Drop Playwright driver docs/UI assets not required at runtime."""
    n = name.lower().replace("\\", "/")
    if "playwright/" not in n and not n.startswith("playwright"):
        return False
    bloat_tokens = (
        "/types/",
        ".d.ts",
        "/vite/",
        "traceviewer",
        "htmlreport",
        "/recorder/",
        "mcpbundle",
        "/protocol.yml",
        "readme",
        "license",
        ".map",
    )
    # Keep node.exe and core package/lib used by sync_api.
    if n.endswith("node.exe"):
        return False
    if "/package/lib/" in n and "/vite/" not in n and "mcpbundle" not in n:
        # Keep runtime JS under package/lib except vite/mcp UI bundles.
        if any(tok in n for tok in ("/vite/", "mcpbundle", "traceviewer", "htmlreport", "/recorder/")):
            return True
        return False
    return any(tok in n for tok in bloat_tokens)


def _filter_binaries(binaries):
    """Drop unused Qt plugins and optional heavy stacks."""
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
        if _is_debug_qt_asset(name):
            continue
        if not INCLUDE_TEST_MGMT and _is_webengine_or_qml_asset(name):
            continue
        if _is_playwright_bloat(name):
            continue
        if not INCLUDE_TEST_MGMT and _is_test_mgmt_module(name):
            continue
        out.append(entry)
    return out


def _filter_datas(datas):
    """Keep only zh_CN Qt translations; drop debug / WebEngine / bloat."""
    out = []
    for entry in datas:
        name = _dest_name(entry)
        is_qt_translation = (
            ("/translations/" in name or name.startswith("translations/"))
            and ("pyqt" in name or "/qt6/" in name or name.startswith("qt6/"))
        )
        if is_qt_translation:
            # WebEngine locale packs are huge and unused without WebEngine.
            if "qtwebengine" in name:
                if INCLUDE_TEST_MGMT and ("zh_cn" in name or "zh-cn" in name):
                    out.append(entry)
                continue
            if "zh_cn" in name or "zh-cn" in name:
                out.append(entry)
            continue
        if "qt6pdf" in name or "/qtpdf" in name:
            continue
        if _is_debug_qt_asset(name):
            continue
        if not INCLUDE_TEST_MGMT and _is_webengine_or_qml_asset(name):
            continue
        if _is_playwright_bloat(name):
            continue
        if not INCLUDE_TEST_MGMT and _is_test_mgmt_module(name):
            continue
        out.append(entry)
    return out


def _filter_toc(entries):
    """Drop excluded pure/binary TOC entries."""
    out = []
    for entry in entries:
        name = _dest_name(entry)
        if _is_debug_qt_asset(name):
            continue
        if not INCLUDE_TEST_MGMT and (
            _is_test_mgmt_module(name) or _is_webengine_or_qml_asset(name)
        ):
            continue
        if _is_playwright_bloat(name):
            continue
        # Module-name form (dotted) for pure.
        if not INCLUDE_TEST_MGMT:
            dotted = name.replace("/", ".")
            if dotted.startswith("pyqt6.qtwebengine") or dotted.startswith(
                "pyqt6.qtwebchannel"
            ):
                continue
            if dotted.startswith("pyqt6.qtquick") or dotted.startswith("pyqt6.qtqml"):
                continue
            if dotted.startswith("components.test_mgmt"):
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
    "components.common.packaged_features",
    "paho.mqtt.client",
    "paho.mqtt.publish",
    "paho.mqtt.subscribe",
    "paho.mqtt.properties",
    "paho.mqtt.reasoncodes",
    "paho.mqtt.enums",
]


def _collect_components_submodules() -> list[str]:
    def _keep(name: str) -> bool:
        if INCLUDE_TEST_MGMT:
            return True
        return not str(name).startswith("components.test_mgmt")

    try:
        return collect_submodules("components", filter=_keep)
    except TypeError:
        return [m for m in collect_submodules("components") if _keep(m)]


hiddenimports += _collect_components_submodules()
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
        # Default release also omits QtWebEngine (测试管理内嵌浏览器) and test_mgmt.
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
a.pure = _filter_toc(a.pure)
a.binaries = _filter_toc(a.binaries)
a.datas = _filter_toc(a.datas)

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
