"""Minimal Playwright smoke: example.com title assert + screenshot.

When executed via agent tool `e2e_run`, the host injects:
  - E2E_OUTPUT_DIR / OUTPUT_DIR
  - e2e_shot(page, name) helper

Standalone (no wrapper): falls back to ./output/e2e and page.screenshot.
"""

from __future__ import annotations

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

OUTPUT_DIR = Path(os.environ.get("E2E_OUTPUT_DIR") or "output/e2e")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    page.goto("https://example.com", wait_until="domcontentloaded")
    assert "Example" in page.title()
    try:
        e2e_shot(page, "smoke_example")  # type: ignore[name-defined]
    except NameError:
        page.screenshot(path=str(OUTPUT_DIR / "smoke_example.png"), full_page=True)
    browser.close()
