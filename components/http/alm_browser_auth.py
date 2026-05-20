from __future__ import annotations

import json
import re
import shutil
import os
import time
import tempfile
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from .alm_credentials_store import load_alm_credentials
from .alm_request_worker import ALM_POST_BODY, ALM_POST_URL
from .alm_session_store import derive_authorization_from_cookie, save_alm_session


ALM_LOGIN_URL = "https://alm.chint.com/project/"
EDGE_USER_DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Edge", "User Data")


def _candidate_edge_paths() -> list[str]:
    candidates: list[str] = []
    program_files = os.environ.get("ProgramFiles", r"C:\\Program Files")
    program_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\\Program Files (x86)")
    candidates.extend(
        [
            os.path.join(program_files_x86, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(program_files, "Microsoft", "Edge", "Application", "msedge.exe"),
        ]
    )

    for root in (
        Path(program_files_x86) / "Microsoft" / "Edge" / "Application",
        Path(program_files) / "Microsoft" / "Edge" / "Application",
    ):
        if not root.exists():
            continue
        for child in sorted(root.iterdir(), reverse=True):
            exe = child / "msedge.exe"
            if exe.exists():
                candidates.append(str(exe))
    return candidates


def find_edge_executable() -> str | None:
    seen: set[str] = set()
    for path in _candidate_edge_paths():
        normalized = os.path.abspath(path)
        if normalized in seen:
            continue
        seen.add(normalized)
        if os.path.exists(normalized):
            return normalized
    return None


def _iter_edge_profile_dirs() -> list[str]:
    profile_dirs: list[str] = []
    user_data = Path(EDGE_USER_DATA_DIR)
    if not user_data.exists():
        return profile_dirs

    preferred = ["Default"]
    preferred.extend(sorted(p.name for p in user_data.iterdir() if p.is_dir() and p.name.lower().startswith("profile ")))
    seen: set[str] = set()
    for profile in preferred:
        normalized = profile.strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        if (user_data / normalized).exists():
            profile_dirs.append(normalized)
    return profile_dirs


def _serialize_cookie(cookies: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for cookie in cookies:
        name = str(cookie.get("name", "")).strip()
        value = str(cookie.get("value", "")).strip()
        if not name:
            continue
        parts.append(f"{name}={value}")
    return "; ".join(parts)


def _build_validation_result(status: int, response_text: str, cookie_header: str, authorization: str | None, profile_dir: str) -> dict[str, str]:
    result = {
        "status": str(status),
        "source": "browser",
        "cookie_count": str(len([part for part in cookie_header.split(";") if part.strip()])),
        "cookie": cookie_header,
        "profile_dir": profile_dir,
        "response_preview": response_text.strip() or "(empty response)",
    }
    if authorization:
        result["authorization"] = authorization
    return result


def _clone_edge_profile(profile_dir: str) -> str:
    source_root = Path(EDGE_USER_DATA_DIR)
    if not source_root.exists():
        raise RuntimeError("未找到 Edge 用户目录。")

    source_profile = source_root / profile_dir
    if not source_profile.exists():
        raise RuntimeError(f"未找到 Edge 配置文件夹：{profile_dir}")

    temp_root = Path(tempfile.mkdtemp(prefix=f"alm-edge-{profile_dir.replace(' ', '_')}-"))
    shutil.copy2(source_root / "Local State", temp_root / "Local State")

    skip_names = {
        "cache",
        "code cache",
        "gpucache",
        "dawngraphitecache",
        "dawnwebgpucache",
        "crashpad",
        "sessions",
        "session storage",
        "local storage",
        "indexeddb",
        "webstorage",
        "shared_proto_db",
        "file system",
        "service worker",
        "sync data",
        "sync extension settings",
        "platform notifications",
        "safe browsing network",
        "edgepushstoragewithwinrt",
        "edgecoupons",
        "extension state",
        "site characteristics database",
        "browsermetrics",
        "provenancedata",
        "provenancedatatensors",
        "provenancedataallowlist",
        "origintrials",
        "autofill",
        "ad blocking",
        "visualcompanion",
        "edge shopping",
        "edge wallet",
        "edgelanguagedetectionmodel",
        "edge cloud config",
        "edge notifications",
        "component_crx_cache",
        "firstpartysetspreloaded",
        "meipreload",
        "hyphen-data",
        "speech recognition",
        "typosquatting",
        "trust protection lists",
        "trusttokentokencommitments",
    }

    def _should_skip(name: str) -> bool:
        lower = name.lower()
        return (
            lower in skip_names
            or lower.startswith("cache")
            or lower.startswith("temp")
            or lower.startswith("singleton")
            or lower.startswith("lock")
            or lower.startswith("session_")
            or lower.startswith("tabs_")
            or lower.startswith("data_")
            or lower.startswith("index")
        )

    target_profile = temp_root / profile_dir
    for root, dirs, files in os.walk(source_profile):
        rel_root = Path(root).relative_to(source_profile)
        destination_root = target_profile / rel_root
        destination_root.mkdir(parents=True, exist_ok=True)

        dirs[:] = [name for name in dirs if not _should_skip(name)]
        for file_name in files:
            if _should_skip(file_name):
                continue
            source_file = Path(root) / file_name
            destination_file = destination_root / file_name
            try:
                shutil.copy2(source_file, destination_file)
            except OSError:
                continue
    return str(temp_root)


def _keep_single_page(context, page_url: str = ALM_LOGIN_URL):
    pages = list(context.pages)
    active_page = pages[0] if pages else context.new_page()
    for extra_page in pages[1:]:
        try:
            extra_page.close()
        except Exception:
            pass
    try:
        active_page.goto(page_url, wait_until="domcontentloaded", timeout=30000)
    except PlaywrightTimeoutError:
        pass
    return active_page


def _load_login_credentials() -> tuple[str, str]:
    credentials = load_alm_credentials()
    username = str(credentials.get("username", "")).strip()
    password = str(credentials.get("password", ""))
    if not username or not password:
        raise RuntimeError("未保存 ALM 账号或密码，请先点击登录并保存")
    return username, password


def _first_available_locator(locators):
    for locator in locators:
        try:
            if locator.count() > 0:
                candidate = locator.first
                candidate.wait_for(state="visible", timeout=1000)
                return candidate
        except Exception:
            continue
    return None


def _login_with_saved_credentials(page, username: str, password: str) -> bool:
    password_locator = _first_available_locator(
        [
            page.get_by_label(re.compile(r"密码")),
            page.get_by_placeholder(re.compile(r"密码")),
            page.locator("input[autocomplete='current-password']"),
            page.locator("input[type='password']"),
        ]
    )
    if password_locator is None:
        return False

    username_locator = _first_available_locator(
        [
            page.get_by_label(re.compile(r"(账号|账户|用户名|邮箱)")),
            page.get_by_placeholder(re.compile(r"(账号|账户|用户名|邮箱)")),
            page.locator("input[autocomplete='username']"),
            page.locator("input[name*='user' i]"),
            page.locator("input[type='text']"),
            page.locator("input[type='email']"),
        ]
    )
    if username_locator is not None:
        try:
            username_locator.fill(username, timeout=5000)
        except Exception:
            pass

    password_locator.fill(password, timeout=5000)

    submit_locator = _first_available_locator(
        [
            page.get_by_role("button", name=re.compile(r"登录")),
            page.locator("button[type='submit']"),
            page.locator("input[type='submit']"),
        ]
    )
    if submit_locator is not None:
        submit_locator.click(timeout=5000)
    else:
        password_locator.press("Enter")
    return True


class AlmBrowserAuthSignals(QObject):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)


class AlmBrowserAuthTask(QRunnable):
    def __init__(self, timeout_seconds: int = 120):
        super().__init__()
        self.timeout_seconds = max(10, int(timeout_seconds))
        self.signals = AlmBrowserAuthSignals()

    def run(self) -> None:
        try:
            result = refresh_alm_session_via_browser(self.timeout_seconds)
            self.signals.finished.emit(result)
        except Exception as exc:
            self.signals.error.emit(str(exc))


def refresh_alm_session_via_browser(timeout_seconds: int = 120) -> dict[str, str]:
    edge_executable = find_edge_executable()
    if not edge_executable:
        raise RuntimeError("未找到 Microsoft Edge 可执行文件。")

    profile_dirs = _iter_edge_profile_dirs()
    if not profile_dirs:
        raise RuntimeError("未找到可用的 Edge 用户配置目录。")

    with sync_playwright() as playwright:
        username, password = _load_login_credentials()
        last_error: str | None = None
        for profile_dir in profile_dirs:
            cloned_user_data_dir: str | None = None
            try:
                cloned_user_data_dir = _clone_edge_profile(profile_dir)
                context = playwright.chromium.launch_persistent_context(
                    user_data_dir=cloned_user_data_dir,
                    executable_path=edge_executable,
                    headless=False,
                    locale="zh-CN",
                )
            except Exception as exc:
                if cloned_user_data_dir and os.path.exists(cloned_user_data_dir):
                    shutil.rmtree(cloned_user_data_dir, ignore_errors=True)
                last_error = f"{profile_dir}: {exc}"
                continue

            try:
                page = _keep_single_page(context, ALM_LOGIN_URL)
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=15000)
                except PlaywrightTimeoutError:
                    pass
                page.bring_to_front()
                try:
                    page.wait_for_selector("input[type='password']", timeout=15000)
                except PlaywrightTimeoutError:
                    pass
                _login_with_saved_credentials(page, username, password)

                deadline = time.time() + timeout_seconds
                best_cookie = ""
                best_authorization = ""
                best_cookie_count = 0
                last_preview = ""

                while time.time() < deadline:
                    cookies = context.cookies([ALM_LOGIN_URL])
                    best_cookie_count = len(cookies)
                    cookie_header = _serialize_cookie(cookies)
                    if not cookie_header:
                        time.sleep(2)
                        continue

                    best_cookie = cookie_header
                    best_authorization = derive_authorization_from_cookie(cookie_header) or ""

                    response = context.request.post(
                        ALM_POST_URL,
                        headers={
                            "Content-Type": "application/json;charset=UTF-8",
                            **({"Authorization": best_authorization} if best_authorization else {}),
                        },
                        data=json.dumps(ALM_POST_BODY, ensure_ascii=False),
                    )
                    status = int(response.status)
                    last_preview = response.text()
                    if status == 200:
                        save_alm_session(
                            cookie=best_cookie,
                            authorization=best_authorization or None,
                            source=f"browser:{profile_dir}",
                        )
                        return _build_validation_result(
                            status=status,
                            response_text=last_preview,
                            cookie_header=best_cookie,
                            authorization=best_authorization or None,
                            profile_dir=profile_dir,
                        )

                    time.sleep(2)

                last_error = f"{profile_dir}: 浏览器已获取 cookie，但接口预检未通过"
                if last_preview:
                    last_error = f"{last_error} ({last_preview[:200]})"
            except Exception as exc:
                last_error = f"{profile_dir}: {exc}"
            finally:
                try:
                    context.close()
                finally:
                    if cloned_user_data_dir and os.path.exists(cloned_user_data_dir):
                        shutil.rmtree(cloned_user_data_dir, ignore_errors=True)

        raise RuntimeError(last_error or "未能从浏览器获取 ALM 登录态。")
