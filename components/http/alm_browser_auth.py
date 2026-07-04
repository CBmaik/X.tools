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
from .alm_request_worker import ALM_POST_URL, build_alm_task_request_body
from utils.logger import global_logger
from .alm_session_store import (
    apply_oauth_token_response,
    derive_authorization_from_cookie,
    extract_cookie_value,
    save_alm_session,
    update_ones_lt_in_cookie,
)


ALM_LOGIN_URL = "https://alm.chint.com/project/"
ALM_BASE_URL = "https://alm.chint.com/"
ALM_IDENTITY_URL = "https://alm.chint.com/identity/"
REFRESH_COOKIE_KEYS = (
    "ones-rt",
    "ones_rt",
    "refresh_token",
    "ones-refresh-token",
    "ones_refresh_token",
)
ALM_COOKIE_URLS = (
    ALM_BASE_URL,
    ALM_LOGIN_URL,
    ALM_IDENTITY_URL,
)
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


def _capture_oauth_token_response(response, target: dict[str, Any]) -> None:
    try:
        url = str(getattr(response, "url", "") or "")
        if "/identity/oauth/token" not in url:
            return
        if str(getattr(response.request, "method", "")).upper() != "POST":
            return
        if int(getattr(response, "status", 0) or 0) != 200:
            return
        payload = response.json()
        if not isinstance(payload, dict):
            return
        if not str(payload.get("access_token", "")).strip():
            return
        target.clear()
        target.update(payload)
    except Exception:
        return


def _collect_alm_context_cookies(context) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for url in ALM_COOKIE_URLS:
        try:
            for cookie in context.cookies(url):
                name = str(cookie.get("name", "")).strip()
                if name:
                    merged[name] = cookie
        except Exception:
            continue
    return list(merged.values())


def _extract_refresh_token_from_cookies(cookies: list[dict[str, Any]]) -> str:
    for key in REFRESH_COOKIE_KEYS:
        for cookie in cookies:
            if str(cookie.get("name", "")).strip() != key:
                continue
            value = str(cookie.get("value", "")).strip()
            if value:
                return value
    for cookie in cookies:
        name = str(cookie.get("name", "")).strip().lower()
        if "refresh" not in name:
            continue
        value = str(cookie.get("value", "")).strip()
        if value:
            return value
    return ""


def _extract_refresh_token_from_storage(page) -> str:
    try:
        token = page.evaluate(
            """() => {
                const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
                const pick = (value) => {
                    const text = String(value || '').trim();
                    return uuid.test(text) ? text : '';
                };
                const deepFind = (value, depth) => {
                    if (depth <= 0 || value == null) return '';
                    if (typeof value === 'string') return pick(value);
                    if (Array.isArray(value)) {
                        for (const item of value) {
                            const found = deepFind(item, depth - 1);
                            if (found) return found;
                        }
                        return '';
                    }
                    if (typeof value === 'object') {
                        for (const field of ['refresh_token', 'refreshToken', 'rt']) {
                            const candidate = pick(value[field]);
                            if (candidate) return candidate;
                        }
                        for (const key of Object.keys(value)) {
                            if (/refresh/i.test(key)) {
                                const candidate = pick(value[key]);
                                if (candidate) return candidate;
                            }
                        }
                        for (const key of Object.keys(value)) {
                            const found = deepFind(value[key], depth - 1);
                            if (found) return found;
                        }
                    }
                    return '';
                };
                const scanStore = (store) => {
                    for (let i = 0; i < store.length; i += 1) {
                        const key = store.key(i) || '';
                        const raw = store.getItem(key) || '';
                        if (/refresh/i.test(key)) {
                            const direct = pick(raw);
                            if (direct) return direct;
                        }
                        if (!/auth|token|session|oauth|ones/i.test(key)) {
                            continue;
                        }
                        try {
                            const parsed = JSON.parse(raw);
                            const found = deepFind(parsed, 4);
                            if (found) return found;
                        } catch (err) {
                            /* ignore */
                        }
                    }
                    return '';
                };
                return scanStore(localStorage) || scanStore(sessionStorage) || '';
            }"""
        )
    except Exception:
        return ""
    return str(token or "").strip()


def _extract_refresh_token_from_browser(context, page, cookie_header: str) -> str:
    for key in REFRESH_COOKIE_KEYS:
        value = extract_cookie_value(cookie_header, key)
        if value:
            return value

    cookies = _collect_alm_context_cookies(context)
    token = _extract_refresh_token_from_cookies(cookies)
    if token:
        return token

    return _extract_refresh_token_from_storage(page)


def _force_alm_oauth_login(
    context,
    page,
    username: str,
    password: str,
    oauth_token_payload: dict[str, Any],
    *,
    wait_seconds: int = 20,
) -> None:
    try:
        context.clear_cookies()
    except Exception:
        pass

    try:
        page.goto(ALM_LOGIN_URL, wait_until="domcontentloaded", timeout=30000)
    except PlaywrightTimeoutError:
        pass

    deadline = time.time() + max(5, int(wait_seconds))
    login_submitted = False
    while time.time() < deadline:
        if oauth_token_payload:
            return
        if not login_submitted:
            try:
                login_submitted = _login_with_saved_credentials(page, username, password)
            except Exception:
                login_submitted = False
        time.sleep(1)


def _persist_browser_session(
    *,
    profile_dir: str,
    best_cookie: str,
    best_authorization: str,
    oauth_token_payload: dict[str, Any],
    refresh_token: str,
) -> None:
    source = f"browser:{profile_dir}"
    if oauth_token_payload:
        access_token = str(oauth_token_payload.get("access_token", "")).strip()
        merged_cookie = (
            update_ones_lt_in_cookie(best_cookie, access_token)
            if access_token
            else best_cookie
        )
        if merged_cookie:
            save_alm_session(cookie=merged_cookie)
        apply_oauth_token_response(oauth_token_payload, source=source)
        return

    save_kwargs: dict[str, Any] = {
        "cookie": best_cookie,
        "authorization": best_authorization or None,
        "source": source,
    }
    if refresh_token:
        save_kwargs["refresh_token"] = refresh_token
    save_alm_session(**save_kwargs)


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


def _create_edge_auth_profile(profile_dir: str) -> str:
    return tempfile.mkdtemp(prefix=f"alm-edge-auth-{profile_dir.replace(' ', '_')}-")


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


def _install_single_page_guard(context, active_page) -> None:
    def close_extra_page(page) -> None:
        if page is active_page:
            return
        try:
            page.close()
        except Exception:
            pass

    try:
        context.on("page", close_extra_page)
    except Exception:
        pass


def _load_login_credentials() -> tuple[str, str]:
    credentials = load_alm_credentials()
    username = str(credentials.get("username", "")).strip()
    password = str(credentials.get("password", ""))
    if not username or not password:
        raise RuntimeError("未保存 ALM 账号或密码，请先点击登录并保存")
    return username, password


def _first_available_locator(locators, visible_timeout: int = 1000):
    for locator in locators:
        try:
            if locator.count() > 0:
                candidate = locator.first
                candidate.wait_for(state="visible", timeout=visible_timeout)
                return candidate
        except Exception:
            continue
    return None


def _fill_input(locator, value: str) -> bool:
    try:
        locator.click(timeout=3000)
        locator.fill(value, timeout=5000)
        try:
            if locator.input_value(timeout=1000) == value:
                return True
        except Exception:
            pass
        locator.press("Control+A", timeout=1000)
        locator.type(value, timeout=5000)
        return True
    except Exception:
        return False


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
        _fill_input(username_locator, username)

    if not _fill_input(password_locator, password):
        return False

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
    def __init__(self, timeout_seconds: int = 120, *, headless: bool = True):
        super().__init__()
        self.timeout_seconds = max(10, int(timeout_seconds))
        self.headless = bool(headless)
        self.signals = AlmBrowserAuthSignals()

    def run(self) -> None:
        try:
            result = refresh_alm_session_via_browser(
                self.timeout_seconds,
                headless=self.headless,
            )
            self.signals.finished.emit(result)
        except Exception as exc:
            self.signals.error.emit(str(exc))


def refresh_alm_session_via_browser(
    timeout_seconds: int = 120,
    *,
    headless: bool = True,
) -> dict[str, str]:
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
                cloned_user_data_dir = _create_edge_auth_profile(profile_dir)
                context = playwright.chromium.launch_persistent_context(
                    user_data_dir=cloned_user_data_dir,
                    executable_path=edge_executable,
                    headless=bool(headless),
                    locale="zh-CN",
                    args=[
                        "--no-first-run",
                        "--no-default-browser-check",
                        "--disable-session-crashed-bubble",
                        "--disable-restore-session-state",
                        "--disable-features=msEdgeWelcomePage,msEdgeOnRampFRE,msEdgeFirstRunExperience",
                    ],
                )
            except Exception as exc:
                if cloned_user_data_dir and os.path.exists(cloned_user_data_dir):
                    shutil.rmtree(cloned_user_data_dir, ignore_errors=True)
                last_error = f"{profile_dir}: {exc}"
                continue

            try:
                oauth_token_payload: dict[str, Any] = {}

                def _on_oauth_response(response) -> None:
                    _capture_oauth_token_response(response, oauth_token_payload)

                context.on("response", _on_oauth_response)

                page = _keep_single_page(context, ALM_LOGIN_URL)
                _install_single_page_guard(context, page)
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=15000)
                except PlaywrightTimeoutError:
                    pass

                deadline = time.time() + timeout_seconds
                last_login_attempt = 0.0
                best_cookie = ""
                best_authorization = ""
                last_preview = ""
                forced_oauth_retry = False

                while time.time() < deadline:
                    if time.time() - last_login_attempt >= 2:
                        last_login_attempt = time.time()
                        try:
                            if _login_with_saved_credentials(page, username, password):
                                try:
                                    page.wait_for_load_state("domcontentloaded", timeout=5000)
                                except Exception:
                                    pass
                        except Exception:
                            pass

                    cookies = _collect_alm_context_cookies(context)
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
                        data=json.dumps(
                            build_alm_task_request_body(),
                            ensure_ascii=False,
                        ),
                    )
                    status = int(response.status)
                    last_preview = response.text()
                    if status == 200:
                        refresh_token = _extract_refresh_token_from_browser(context, page, best_cookie)
                        if not oauth_token_payload and not refresh_token and not forced_oauth_retry:
                            forced_oauth_retry = True
                            global_logger.info("[ALM] no refresh_token yet, forcing oauth login flow")
                            _force_alm_oauth_login(
                                context,
                                page,
                                username,
                                password,
                                oauth_token_payload,
                            )
                            cookies = _collect_alm_context_cookies(context)
                            best_cookie = _serialize_cookie(cookies)
                            best_authorization = derive_authorization_from_cookie(best_cookie) or best_authorization
                            refresh_token = _extract_refresh_token_from_browser(context, page, best_cookie)
                        if oauth_token_payload:
                            global_logger.info("[ALM] browser login captured oauth/token response")
                        elif refresh_token:
                            global_logger.info("[ALM] browser login captured refresh_token from browser storage")
                        else:
                            global_logger.warning(
                                "[ALM] browser login ok but refresh_token missing; cookie_keys=%s",
                                [str(c.get("name", "")) for c in cookies],
                            )
                        _persist_browser_session(
                            profile_dir=profile_dir,
                            best_cookie=best_cookie,
                            best_authorization=best_authorization,
                            oauth_token_payload=oauth_token_payload,
                            refresh_token=refresh_token,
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
