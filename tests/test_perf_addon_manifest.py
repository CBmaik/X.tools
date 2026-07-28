"""Unit tests for page-performance addon discovery (no Node required for missing case)."""

import json
import os
from pathlib import Path

from utils.perf_addon.manifest import (
    AddonInfo,
    resolve_addon,
    install_hint,
    _from_manifest,
    browsers_dir_usable,
    resolve_browsers_env,
)


def test_install_hint_mentions_addons_path():
    hint = install_hint(runtime_base=r"C:\App")
    assert "addons" in hint
    assert "pagePerformance" in hint


def test_resolve_addon_missing(tmp_path: Path):
    assert resolve_addon(runtime_base=str(tmp_path)) is None


def test_resolve_addon_release_layout(tmp_path: Path):
    root = tmp_path / "addons" / "pagePerformance"
    (root / "bin").mkdir(parents=True)
    entry = root / "bin" / "perf-server.js"
    entry.write_text("// stub\n", encoding="utf-8")
    node_dir = root / "node"
    node_dir.mkdir()
    node_exe = node_dir / "node.exe"
    node_exe.write_bytes(b"MZ")  # fake exe presence for isfile check
    manifest = {
        "name": "pagePerformance",
        "version": "9.9.9",
        "entry": "bin/perf-server.js",
        "nodeRel": "node/node.exe",
        "defaultPort": 17890,
        "browsersPath": "ms-playwright",
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    info = resolve_addon(runtime_base=str(tmp_path))
    assert info is not None
    assert isinstance(info, AddonInfo)
    assert info.version == "9.9.9"
    assert info.source == "addons"
    assert info.entry_abs == str(entry)
    assert os.path.isfile(info.node_exe)


def test_from_manifest_rejects_missing_entry(tmp_path: Path):
    root = tmp_path / "pagePerformance"
    root.mkdir()
    (root / "node").mkdir()
    (root / "node" / "node.exe").write_bytes(b"MZ")
    data = {"entry": "bin/missing.js", "nodeRel": "node/node.exe"}
    assert _from_manifest(str(root), "addons", data) is None


def test_browsers_dir_usable_requires_chromium(tmp_path: Path):
    empty = tmp_path / "ms-playwright"
    empty.mkdir()
    assert not browsers_dir_usable(str(empty))
    assert not browsers_dir_usable(str(tmp_path / "missing"))
    good = tmp_path / "browsers"
    (good / "chromium-1228").mkdir(parents=True)
    assert browsers_dir_usable(str(good))


def test_resolve_browsers_env_skips_empty_bundle(tmp_path: Path):
    root = tmp_path / "pagePerformance"
    root.mkdir()
    (root / "ms-playwright").mkdir()
    info = AddonInfo(
        root=str(root),
        version="1",
        entry="bin/perf-server.js",
        node_exe="node",
        default_port=17890,
        browsers_path="ms-playwright",
        source="dev",
    )
    assert resolve_browsers_env(info) is None

    (root / "ms-playwright" / "chromium_headless_shell-1228").mkdir()
    assert resolve_browsers_env(info) == str(root / "ms-playwright")
