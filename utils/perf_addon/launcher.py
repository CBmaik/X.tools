"""Start/stop the pagePerformance perf-server as a sidecar process."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from typing import Optional

from PyQt6.QtCore import QObject, pyqtSignal

from utils.perf_addon.client import PerfHttpClient
from utils.perf_addon.manifest import AddonInfo, DEFAULT_PORT, resolve_addon, resolve_browsers_env

_CREATE_NO_WINDOW = 0x08000000


class PerfAddonLauncher(QObject):
    """Owns the Node sidecar lifecycle for the performance addon."""

    started = pyqtSignal(str)  # base_url
    failed = pyqtSignal(str)
    stopped = pyqtSignal()

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._process: Optional[subprocess.Popen] = None
        self._addon: Optional[AddonInfo] = None
        self._port: int = DEFAULT_PORT
        self._base_url: str = ""
        self._owned_process = False

    @property
    def base_url(self) -> str:
        return self._base_url

    @property
    def port(self) -> int:
        return self._port

    @property
    def addon(self) -> Optional[AddonInfo]:
        return self._addon

    def refresh_addon(self) -> Optional[AddonInfo]:
        self._addon = resolve_addon()
        return self._addon

    def is_running(self) -> bool:
        if self._base_url and PerfHttpClient(self._base_url).is_healthy():
            return True
        return False

    def ensure_started(self) -> bool:
        """
        Ensure a healthy perf-server is available.

        Reuses a listening instance only if it advertises auth support (build >= 5).
        Stale servers (started before v1 API) are terminated and replaced.
        """
        addon = self.refresh_addon()
        if addon is None:
            self.failed.emit("addon_missing")
            return False

        start_port = int(addon.default_port or DEFAULT_PORT)
        for port in range(start_port, start_port + 20):
            url = f"http://127.0.0.1:{port}"
            client = PerfHttpClient(url)
            try:
                data = client.health()
            except Exception:
                continue
            if not PerfHttpClient.health_ok(data):
                continue
            if PerfHttpClient.health_supports_auth(data):
                self._port = port
                self._base_url = url
                self._owned_process = False
                self.started.emit(url)
                return True
            # Stale sidecar without auth — free the port and start current code
            self._kill_port_listener(port)
            time.sleep(0.4)

        for port in range(start_port, start_port + 20):
            if self._start_process(addon, port):
                url = f"http://127.0.0.1:{port}"
                if self._wait_healthy(url, timeout_s=25.0):
                    # Require auth feature so we never attach to a half-updated process
                    client = PerfHttpClient(url)
                    try:
                        data = client.health()
                    except Exception:
                        data = {}
                    if PerfHttpClient.health_supports_auth(data):
                        self._port = port
                        self._base_url = url
                        self._owned_process = True
                        self.started.emit(url)
                        return True
                self._kill_process()

        self.failed.emit("无法启动性能服务（端口占用或 Node 启动失败）")
        return False

    def stop(self) -> None:
        """Stop sidecar if this launcher started it."""
        if self._owned_process:
            self._kill_process()
        self._base_url = ""
        self._owned_process = False
        self.stopped.emit()

    def _kill_port_listener(self, port: int) -> None:
        """Best-effort kill of whatever is LISTENING on port (Windows/macOS/Linux)."""
        try:
            if sys.platform == "win32":
                out = subprocess.check_output(
                    ["netstat", "-ano", "-p", "tcp"],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    creationflags=_CREATE_NO_WINDOW,
                )
                pids: set[str] = set()
                needle = f":{port}"
                for line in out.splitlines():
                    if "LISTENING" not in line.upper():
                        continue
                    if needle not in line:
                        continue
                    parts = line.split()
                    if parts:
                        pids.add(parts[-1])
                for pid in pids:
                    if not pid.isdigit() or pid == "0":
                        continue
                    subprocess.run(
                        ["taskkill", "/F", "/PID", pid],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=_CREATE_NO_WINDOW,
                    )
            else:
                out = subprocess.check_output(
                    ["lsof", "-ti", f"TCP:{port}", "-sTCP:LISTEN"],
                    text=True,
                    stderr=subprocess.DEVNULL,
                )
                for pid in out.split():
                    if pid.isdigit():
                        subprocess.run(
                            ["kill", "-9", pid],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
        except Exception:
            pass

    def _start_process(self, addon: AddonInfo, port: int) -> bool:
        self._kill_process()
        env = os.environ.copy()
        env["PORT"] = str(port)
        # Writable runtime data: <app>/data/pagePerformance/{reports,.auth}
        try:
            from utils.path_manager import global_path_manager

            data_dir = global_path_manager.get_page_performance_data_path()
            env["PERF_DATA_DIR"] = data_dir
            os.makedirs(os.path.join(data_dir, "reports"), exist_ok=True)
            os.makedirs(os.path.join(data_dir, ".auth"), exist_ok=True)
        except Exception:
            env.pop("PERF_DATA_DIR", None)
        # Only override when addon ships a real Chromium cache; empty path must
        # not shadow %LOCALAPPDATA%\\ms-playwright (dev / incomplete zip).
        browsers = resolve_browsers_env(addon)
        if browsers:
            env["PLAYWRIGHT_BROWSERS_PATH"] = browsers
        else:
            env.pop("PLAYWRIGHT_BROWSERS_PATH", None)

        kwargs = {
            "args": [addon.node_exe, addon.entry_abs],
            "cwd": addon.root,
            "env": env,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = _CREATE_NO_WINDOW

        try:
            self._process = subprocess.Popen(**kwargs)
        except OSError:
            self._process = None
            return False
        return True

    def _wait_healthy(self, url: str, timeout_s: float = 20.0) -> bool:
        client = PerfHttpClient(url)
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            if self._process is not None and self._process.poll() is not None:
                return False
            if client.is_healthy():
                return True
            time.sleep(0.35)
        return False

    def _kill_process(self) -> None:
        proc = self._process
        self._process = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
