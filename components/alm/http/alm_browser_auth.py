from __future__ import annotations

import json
import re
import shutil
import os
import threading
import time
import tempfile
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from .alm_credentials_store import (
    BROWSER_KIND_CHROME,
    BROWSER_KIND_EDGE,
    DEFAULT_BROWSER_KIND,
    load_alm_credentials,
    normalize_alm_browser_kind,
)
from .alm_request_worker import ALM_POST_URL, build_alm_task_request_body
from components.alm.support.alm_logger import global_logger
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

_BROWSER_USER_DATA: dict[str, str] = {
    BROWSER_KIND_EDGE: os.path.join(
        os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Edge", "User Data"
    ),
    BROWSER_KIND_CHROME: os.path.join(
        os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "User Data"
    ),
}

_PROFILE_COPY_DIRS = ("Local Storage",)

_EXTRACT_ALM_TOKENS_JS = """() => {
    const read = (key) => {
        try { return localStorage.getItem(key) || ''; } catch (e) { return ''; }
    };
    const parse = (raw) => {
        try { return JSON.parse(raw); } catch (e) { return null; }
    };
    const orgJwt = parse(read('_ones_json_ones_org_jwt')) || {};
    const loginInfo = parse(read('_ones_json_login_info')) || {};
    let latestRefresh = '';
    try {
        const logs = JSON.parse(read('ONES_LOGOUT_LOGS') || '[]');
        if (Array.isArray(logs)) {
            for (let i = logs.length - 1; i >= 0; i -= 1) {
                const data = (logs[i] && logs[i].data) || {};
                const cand = String(data.new_refresh_token || data.refresh_token || '').trim();
                if (cand) { latestRefresh = cand; break; }
            }
        }
    } catch (e) {}
    const access = String(
        orgJwt.access_token || loginInfo.token || loginInfo.access_token || ''
    ).trim();
    const refresh = String(
        orgJwt.refresh_token || loginInfo.refresh_token || latestRefresh || ''
    ).trim();
    return {
        access_token: access,
        refresh_token: refresh,
        user_name: String(read('user_name') || '').trim(),
        user_id: String(read('user_id') || loginInfo.uuid || '').trim(),
    };
}"""


def _candidate_browser_paths(kind: str) -> list[str]:
    kind = normalize_alm_browser_kind(kind)
    candidates: list[str] = []
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    program_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local_app = os.environ.get("LOCALAPPDATA", "")

    if kind == BROWSER_KIND_CHROME:
        candidates.extend(
            [
                os.path.join(program_files, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(program_files_x86, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(local_app, "Google", "Chrome", "Application", "chrome.exe"),
            ]
        )
        for root in (
            Path(program_files) / "Google" / "Chrome" / "Application",
            Path(program_files_x86) / "Google" / "Chrome" / "Application",
        ):
            if not root.exists():
                continue
            for child in sorted(root.iterdir(), reverse=True):
                exe = child / "chrome.exe"
                if exe.exists():
                    candidates.append(str(exe))
        return candidates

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


def find_browser_executable(kind: str = DEFAULT_BROWSER_KIND) -> str | None:
    seen: set[str] = set()
    for path in _candidate_browser_paths(kind):
        normalized = os.path.abspath(path)
        if normalized in seen:
            continue
        seen.add(normalized)
        if os.path.exists(normalized):
            return normalized
    return None


def _browser_user_data_root(kind: str) -> Path:
    return Path(_BROWSER_USER_DATA.get(normalize_alm_browser_kind(kind), ""))


def iter_browser_profile_dirs(kind: str = DEFAULT_BROWSER_KIND) -> list[str]:
    profile_dirs: list[str] = []
    user_data = _browser_user_data_root(kind)
    if not user_data.exists():
        return profile_dirs

    preferred = ["Default"]
    preferred.extend(
        sorted(
            p.name
            for p in user_data.iterdir()
            if p.is_dir() and p.name.lower().startswith("profile ")
        )
    )
    seen: set[str] = set()
    for profile in preferred:
        normalized = profile.strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        if (user_data / normalized).exists():
            profile_dirs.append(normalized)
    return profile_dirs


def _browser_display_name(kind: str) -> str:
    return "Chrome" if normalize_alm_browser_kind(kind) == BROWSER_KIND_CHROME else "Edge"


def _launch_args_for_kind(kind: str) -> list[str]:
    args = [
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-session-crashed-bubble",
        "--disable-restore-session-state",
    ]
    if normalize_alm_browser_kind(kind) == BROWSER_KIND_EDGE:
        args.append(
            "--disable-features=msEdgeWelcomePage,msEdgeOnRampFRE,msEdgeFirstRunExperience"
        )
    return args


def _launch_persistent_auth_context(
    playwright,
    *,
    kind: str,
    user_data_dir: str,
    headless: bool,
    executable_path: str,
):
    return playwright.chromium.launch_persistent_context(
        user_data_dir=user_data_dir,
        executable_path=executable_path,
        headless=bool(headless),
        locale="zh-CN",
        args=_launch_args_for_kind(kind),
    )


def _copy_path_best_effort(src: Path, dst: Path) -> bool:
    try:
        if not src.exists():
            return False
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            if dst.exists():
                shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(
                src,
                dst,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("LOCK", "*.lock"),
            )
            return True
        shutil.copy2(src, dst)
        return True
    except Exception as exc:
        global_logger.warning("[ALM] profile copy failed %s -> %s: %s", src, dst, exc)
        return False


def _create_auth_user_data_dir(kind: str, profile_name: str) -> str:
    """只克隆 Local Storage：现代浏览器 Cookie 已 App-Bound 加密，LS 即可复用登录态。"""
    kind = normalize_alm_browser_kind(kind)
    src_root = _browser_user_data_root(kind)
    src_profile = src_root / profile_name
    temp_root = tempfile.mkdtemp(prefix=f"alm-{kind}-auth-{profile_name.replace(' ', '_')}-")
    dst_profile = Path(temp_root) / "Default"
    dst_profile.mkdir(parents=True, exist_ok=True)

    if not src_profile.exists():
        global_logger.warning("[ALM] browser profile missing: %s", src_profile)
        return temp_root

    storage_copied = False
    for rel in _PROFILE_COPY_DIRS:
        src = src_profile / rel
        if src.is_dir() and _copy_path_best_effort(src, dst_profile / rel):
            storage_copied = True

    if storage_copied:
        global_logger.info(
            "[ALM] cloned browser Local Storage kind=%s profile=%s -> %s",
            kind,
            profile_name,
            temp_root,
        )
    else:
        global_logger.warning(
            "[ALM] weak profile clone kind=%s profile=%s (Local Storage missing)",
            kind,
            profile_name,
        )
    return temp_root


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
    browser_kind: str = DEFAULT_BROWSER_KIND,
) -> None:
    kind = normalize_alm_browser_kind(browser_kind)
    source = f"browser:{kind}:{profile_dir}"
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


def _close_extra_pages(context, keep_page) -> None:
    for page in list(getattr(context, "pages", []) or []):
        if page is keep_page:
            continue
        if not _is_discardable_browser_page(page):
            continue
        try:
            page.close()
        except Exception:
            pass


def _is_discardable_browser_page(page) -> bool:
    """只关掉空白/NTP 页，避免误关登录/OAuth 弹窗。"""
    try:
        url = str(getattr(page, "url", "") or "").strip().lower()
    except Exception:
        return False
    if not url or url == "about:blank":
        return True
    if url.startswith("chrome://newtab") or url.startswith("edge://newtab"):
        return True
    if url.startswith("chrome://new-tab-page") or url.startswith("edge://new-tab-page"):
        return True
    return False


def _keep_single_page(context, page_url: str = ALM_LOGIN_URL):
    pages = list(context.pages)
    active_page = pages[0] if pages else context.new_page()
    _close_extra_pages(context, active_page)
    try:
        active_page.goto(page_url, wait_until="domcontentloaded", timeout=30000)
    except PlaywrightTimeoutError:
        pass
    _close_extra_pages(context, active_page)
    return active_page


def _install_blank_page_guard(context, active_page) -> None:
    """仅自动关闭随后弹出的空白/NTP 页，保留登录相关页面。"""

    def close_blank_page(page) -> None:
        if page is active_page:
            return

        def _maybe_close() -> None:
            if page is active_page:
                return
            if not _is_discardable_browser_page(page):
                return
            try:
                page.close()
            except Exception:
                pass

        threading.Timer(0.4, _maybe_close).start()

    try:
        context.on("page", close_blank_page)
    except Exception:
        pass


def _load_login_credentials() -> tuple[str, str]:
    """返回已保存账号密码；缺失时返回空串（允许仅复用浏览器会话）。"""
    credentials = load_alm_credentials()
    username = str(credentials.get("username", "")).strip()
    password = str(credentials.get("password", ""))
    return username, password


def _has_password_fallback(username: str, password: str) -> bool:
    return bool(username.strip() and password)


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
    def __init__(
        self,
        timeout_seconds: int = 120,
        *,
        headless: bool = True,
        browser_kind: str = DEFAULT_BROWSER_KIND,
    ):
        super().__init__()
        self.timeout_seconds = max(10, int(timeout_seconds))
        self.headless = bool(headless)
        self.browser_kind = normalize_alm_browser_kind(browser_kind)
        self.signals = AlmBrowserAuthSignals()
        self._cancel_lock = threading.Lock()
        self._cancelled = False
        self._browser_context = None

    def cancel(self) -> None:
        with self._cancel_lock:
            self._cancelled = True
            context = self._browser_context
        if context is not None:
            try:
                context.close()
            except Exception:
                pass

    def is_cancelled(self) -> bool:
        with self._cancel_lock:
            return self._cancelled

    def _bind_context(self, context) -> None:
        with self._cancel_lock:
            self._browser_context = context
            cancelled = self._cancelled
        if cancelled and context is not None:
            try:
                context.close()
            except Exception:
                pass

    def _clear_context(self) -> None:
        with self._cancel_lock:
            self._browser_context = None

    def run(self) -> None:
        try:
            if self.is_cancelled():
                raise RuntimeError("浏览器登录已取消")
            result = refresh_alm_session_via_browser(
                self.timeout_seconds,
                headless=self.headless,
                browser_kind=self.browser_kind,
                should_cancel=self.is_cancelled,
                on_context=self._bind_context,
            )
            if self.is_cancelled():
                raise RuntimeError("浏览器登录已取消")
            self.signals.finished.emit(result)
        except Exception as exc:
            if self.is_cancelled() and "取消" in str(exc):
                self.signals.error.emit("浏览器登录已取消")
            else:
                self.signals.error.emit(str(exc))
        finally:
            self._clear_context()


def _probe_alm_api(context, cookie_header: str, authorization: str) -> tuple[int, str]:
    response = context.request.post(
        ALM_POST_URL,
        headers={
            "Content-Type": "application/json;charset=UTF-8",
            **({"Authorization": authorization} if authorization else {}),
        },
        data=json.dumps(
            build_alm_task_request_body(),
            ensure_ascii=False,
        ),
    )
    return int(response.status), response.text()


def _extract_alm_tokens_from_page(page) -> dict[str, str]:
    try:
        raw = page.evaluate(_EXTRACT_ALM_TOKENS_JS)
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    return {
        "access_token": str(raw.get("access_token") or "").strip(),
        "refresh_token": str(raw.get("refresh_token") or "").strip(),
        "user_name": str(raw.get("user_name") or "").strip(),
        "user_id": str(raw.get("user_id") or "").strip(),
    }


def _try_persist_session_from_local_storage(
    *,
    context,
    page,
    kind: str,
    profile_dir: str,
    wait_seconds: float = 12.0,
) -> dict[str, str] | None:
    """
    现代 Chrome/Edge Cookie 多为 App-Bound 加密，克隆后往往解不开；
    但 Local Storage 里仍有 ones access_token / refresh_token，可直接复用。
    """
    deadline = time.time() + max(2.0, float(wait_seconds))
    tokens: dict[str, str] = {}
    while time.time() < deadline:
        tokens = _extract_alm_tokens_from_page(page)
        if tokens.get("access_token"):
            break
        time.sleep(0.8)
    access_token = tokens.get("access_token", "")
    if not access_token:
        return None

    authorization = (
        access_token if access_token.lower().startswith("bearer ") else f"Bearer {access_token}"
    )
    try:
        status, preview = _probe_alm_api(context, "", authorization)
    except Exception as exc:
        global_logger.info(
            "[ALM] storage-token probe error kind=%s profile=%s: %s",
            kind,
            profile_dir,
            exc,
        )
        return None
    if status != 200:
        global_logger.info(
            "[ALM] storage-token probe status=%s kind=%s profile=%s",
            status,
            kind,
            profile_dir,
        )
        return None

    refresh_token = tokens.get("refresh_token", "")
    oauth_payload: dict[str, Any] = {
        "access_token": access_token[7:].strip()
        if access_token.lower().startswith("bearer ")
        else access_token,
        "token_type": "Bearer",
    }
    if refresh_token:
        oauth_payload["refresh_token"] = refresh_token

    cookies = _collect_alm_context_cookies(context)
    cookie_header = _serialize_cookie(cookies)
    if cookie_header:
        merged = update_ones_lt_in_cookie(cookie_header, oauth_payload["access_token"])
        if merged:
            save_alm_session(cookie=merged)

    apply_oauth_token_response(
        oauth_payload,
        source=f"browser-storage:{kind}:{profile_dir}",
    )
    global_logger.info(
        "[ALM] browser session reuse ok via localStorage kind=%s profile=%s user=%s",
        kind,
        profile_dir,
        tokens.get("user_name") or tokens.get("user_id") or "",
    )
    return _build_validation_result(
        status=status,
        response_text=preview,
        cookie_header=cookie_header
        or update_ones_lt_in_cookie("", oauth_payload["access_token"])
        or "",
        authorization=authorization,
        profile_dir=profile_dir,
    )


def _password_login_until_ready(
    *,
    context,
    page,
    oauth_token_payload: dict[str, Any],
    username: str,
    password: str,
    timeout_seconds: int,
    should_cancel: Callable[[], bool],
    kind: str,
    profile_dir: str,
    allow_auto_fill: bool = True,
) -> dict[str, str] | None:
    deadline = time.time() + timeout_seconds
    last_login_attempt = 0.0
    forced_oauth_retry = False
    last_preview = ""
    can_fill = allow_auto_fill and _has_password_fallback(username, password)

    while time.time() < deadline:
        if should_cancel():
            raise RuntimeError("浏览器登录已取消")

        # 登录过程中优先读 Local Storage（不必等 Cookie）
        stored = _try_persist_session_from_local_storage(
            context=context,
            page=page,
            kind=kind,
            profile_dir=profile_dir,
            wait_seconds=0.5,
        )
        if stored is not None:
            return stored

        if can_fill and time.time() - last_login_attempt >= 2:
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
            time.sleep(1.0)
            continue

        authorization = derive_authorization_from_cookie(cookie_header) or ""
        try:
            status, last_preview = _probe_alm_api(context, cookie_header, authorization)
        except Exception as exc:
            last_preview = str(exc)
            time.sleep(1.0)
            continue

        if status != 200:
            time.sleep(1.0)
            continue

        refresh_token = _extract_refresh_token_from_browser(context, page, cookie_header)
        if can_fill and not oauth_token_payload and not refresh_token and not forced_oauth_retry:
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
            cookie_header = _serialize_cookie(cookies)
            authorization = derive_authorization_from_cookie(cookie_header) or authorization
            refresh_token = _extract_refresh_token_from_browser(
                context, page, cookie_header
            )

        if oauth_token_payload:
            global_logger.info("[ALM] browser login captured oauth/token response")
        elif refresh_token:
            global_logger.info(
                "[ALM] browser login captured refresh_token from browser storage"
            )
        else:
            global_logger.warning(
                "[ALM] browser login ok but refresh_token missing; cookie_keys=%s",
                [str(c.get("name", "")) for c in cookies],
            )
        _persist_browser_session(
            profile_dir=profile_dir,
            best_cookie=cookie_header,
            best_authorization=authorization,
            oauth_token_payload=oauth_token_payload,
            refresh_token=refresh_token,
            browser_kind=kind,
        )
        return _build_validation_result(
            status=status,
            response_text=last_preview,
            cookie_header=cookie_header,
            authorization=authorization or None,
            profile_dir=profile_dir,
        )

    return None


def refresh_alm_session_via_browser(
    timeout_seconds: int = 120,
    *,
    headless: bool = True,
    browser_kind: str = DEFAULT_BROWSER_KIND,
    should_cancel: Callable[[], bool] | None = None,
    on_context: Callable[[Any], None] | None = None,
) -> dict[str, str]:
    kind = normalize_alm_browser_kind(browser_kind)
    display = _browser_display_name(kind)
    browser_executable = find_browser_executable(kind)
    if not browser_executable:
        raise RuntimeError(f"未找到 {display} 可执行文件。")

    profile_dirs = iter_browser_profile_dirs(kind)
    if not profile_dirs:
        raise RuntimeError(f"未找到可用的 {display} 用户配置目录。")

    def _cancelled() -> bool:
        return bool(should_cancel and should_cancel())

    username, password = _load_login_credentials()
    can_fill = _has_password_fallback(username, password)
    headed = not bool(headless)
    global_logger.info(
        "[ALM] browser auth kind=%s exe=%s profiles=%s password_fallback=%s "
        "headless=%s (reuse always headless)",
        kind,
        browser_executable,
        profile_dirs,
        can_fill,
        bool(headless),
    )

    with sync_playwright() as playwright:
        last_error: str | None = None

        # 1) Local Storage 复用始终无头，避免有头窗口闪一下就被关掉
        for profile_dir in profile_dirs:
            if _cancelled():
                raise RuntimeError("浏览器登录已取消")
            cloned_user_data_dir: str | None = None
            context = None
            try:
                cloned_user_data_dir = _create_auth_user_data_dir(kind, profile_dir)
                context = _launch_persistent_auth_context(
                    playwright,
                    kind=kind,
                    user_data_dir=cloned_user_data_dir,
                    headless=True,
                    executable_path=browser_executable,
                )
                if on_context is not None:
                    on_context(context)
                page = _keep_single_page(context, ALM_LOGIN_URL)
                _install_blank_page_guard(context, page)
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=15000)
                except PlaywrightTimeoutError:
                    pass
                result = _try_persist_session_from_local_storage(
                    context=context,
                    page=page,
                    kind=kind,
                    profile_dir=profile_dir,
                )
                if result is not None:
                    return result
                last_error = f"{display}/{profile_dir}: Local Storage 会话预检未通过"
            except Exception as exc:
                last_error = f"{display}/{profile_dir}: {exc}"
                global_logger.warning(
                    "[ALM] profile reuse failed kind=%s profile=%s: %s",
                    kind,
                    profile_dir,
                    exc,
                )
            finally:
                if context is not None:
                    try:
                        context.close()
                    except Exception:
                        pass
                if cloned_user_data_dir and os.path.exists(cloned_user_data_dir):
                    shutil.rmtree(cloned_user_data_dir, ignore_errors=True)

        # 2) 交互/密码登录：有头模式保持窗口直到拿到登录态（或超时）
        if can_fill or headed:
            mode = "password" if can_fill else "manual"
            global_logger.info(
                "[ALM] falling back to %s login kind=%s headed=%s",
                mode,
                kind,
                headed,
            )
            empty_dir = tempfile.mkdtemp(prefix=f"alm-{kind}-auth-{mode}-")
            context = None
            try:
                if _cancelled():
                    raise RuntimeError("浏览器登录已取消")
                context = _launch_persistent_auth_context(
                    playwright,
                    kind=kind,
                    user_data_dir=empty_dir,
                    headless=not headed,
                    executable_path=browser_executable,
                )
                if on_context is not None:
                    on_context(context)
                oauth_token_payload: dict[str, Any] = {}

                def _on_oauth_response_pwd(response, target=oauth_token_payload) -> None:
                    _capture_oauth_token_response(response, target)

                context.on("response", _on_oauth_response_pwd)
                page = _keep_single_page(context, ALM_LOGIN_URL)
                _install_blank_page_guard(context, page)
                result = _password_login_until_ready(
                    context=context,
                    page=page,
                    oauth_token_payload=oauth_token_payload,
                    username=username,
                    password=password,
                    timeout_seconds=timeout_seconds,
                    should_cancel=_cancelled,
                    kind=kind,
                    profile_dir=mode,
                    allow_auto_fill=can_fill,
                )
                if result is not None:
                    return result
                last_error = (
                    f"{display}: 账号密码填表后接口预检仍未通过"
                    if can_fill
                    else f"{display}: 有头模式下等待手动登录超时"
                )
            except Exception as exc:
                last_error = f"{display}/{mode}: {exc}"
            finally:
                if context is not None:
                    try:
                        context.close()
                    except Exception:
                        pass
                if os.path.exists(empty_dir):
                    shutil.rmtree(empty_dir, ignore_errors=True)

        hint_parts = [
            f"未能从 {display} 获取 ALM 登录态",
            f"已尝试配置：{', '.join(profile_dirs)}",
        ]
        if not can_fill and not headed:
            hint_parts.append(
                "未保存账号密码且为无头模式；请开启有头模式手动登录，或补全账号密码"
            )
        elif not can_fill:
            hint_parts.append(
                "未保存账号密码；请在弹出的浏览器中完成登录，或补全账号密码后重试"
            )
        if last_error:
            hint_parts.append(last_error)
        raise RuntimeError("。".join(hint_parts) + "。")
