"""Onboarding preference: packaged first-run gate + JSON merge."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from utils import onboarding_pref as pref


@pytest.fixture(autouse=True)
def _reset_cache():
    pref.invalidate_onboarding_pref_cache()
    yield
    pref.invalidate_onboarding_pref_cache()


def test_should_show_false_when_not_frozen(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(pref.sys, "frozen", False, raising=False)
    monkeypatch.setattr(pref, "_config_path", lambda: str(tmp_path / "app_preferences.json"))
    monkeypatch.setattr(pref, "resolve_onboarding_page_paths", lambda: [str(tmp_path / "a.png")])
    assert pref.should_show_onboarding() is False


def test_should_show_true_when_frozen_and_incomplete(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(pref.sys, "frozen", True, raising=False)
    monkeypatch.setattr(pref, "_config_path", lambda: str(tmp_path / "app_preferences.json"))
    monkeypatch.setattr(pref, "resolve_onboarding_page_paths", lambda: [str(tmp_path / "a.png")])
    assert pref.is_onboarding_completed() is False
    assert pref.should_show_onboarding() is True


def test_mark_completed_hides_and_merges_theme(monkeypatch, tmp_path: Path):
    path = tmp_path / "app_preferences.json"
    path.write_text(
        json.dumps({"theme_preference": "dark", "ui_motion": "on"}, ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.setattr(pref.sys, "frozen", True, raising=False)
    monkeypatch.setattr(pref, "_config_path", lambda: str(path))
    monkeypatch.setattr(pref, "resolve_onboarding_page_paths", lambda: [str(tmp_path / "a.png")])

    assert pref.should_show_onboarding() is True
    pref.mark_onboarding_completed()
    assert pref.should_show_onboarding() is False

    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["onboarding_completed"] is True
    assert data["theme_preference"] == "dark"
    assert data["ui_motion"] == "on"


def test_should_show_false_without_pages(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(pref.sys, "frozen", True, raising=False)
    monkeypatch.setattr(pref, "_config_path", lambda: str(tmp_path / "app_preferences.json"))
    monkeypatch.setattr(pref, "resolve_onboarding_page_paths", lambda: [])
    assert pref.should_show_onboarding() is False


def test_resolve_prefers_png_over_jpg(monkeypatch, tmp_path: Path):
    onboarding = tmp_path / "creatives" / "onboarding"
    onboarding.mkdir(parents=True)
    png = onboarding / "01_auto.png"
    jpg = onboarding / "01_auto.jpg"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    jpg.write_bytes(b"\xff\xd8\xff")

    class _PM:
        def get_resource_path(self, rel: str) -> str:
            return str(tmp_path / Path(rel))

    import utils.path_manager as pm

    monkeypatch.setattr(pm, "global_path_manager", _PM())
    monkeypatch.setattr(pref, "_PAGE_STEMS", ("creatives/onboarding/01_auto",))

    paths = pref.resolve_onboarding_page_paths()
    assert len(paths) == 1
    assert paths[0].replace("\\", "/").endswith("01_auto.png")


def test_resolve_falls_back_to_jpg(monkeypatch, tmp_path: Path):
    onboarding = tmp_path / "creatives" / "onboarding"
    onboarding.mkdir(parents=True)
    jpg = onboarding / "02_manual.jpg"
    jpg.write_bytes(b"\xff\xd8\xff")

    class _PM:
        def get_resource_path(self, rel: str) -> str:
            return str(tmp_path / Path(rel))

    import utils.path_manager as pm

    monkeypatch.setattr(pm, "global_path_manager", _PM())
    monkeypatch.setattr(pref, "_PAGE_STEMS", ("creatives/onboarding/02_manual",))

    paths = pref.resolve_onboarding_page_paths()
    assert len(paths) == 1
    assert paths[0].replace("\\", "/").endswith("02_manual.jpg")
