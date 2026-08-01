"""测试管理 Agent 会话持久化（项目树 / 新建任务闭环）。"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_PROJECT_ID = "default"
DEFAULT_PROJECT_NAME = "测试管理"
DEFAULT_SESSION_TITLE = "新任务"


def agent_ui_root() -> Path:
    """定位 TestManagement/agent_ui（优先 path_manager 资源根）。"""
    candidates: list[Path] = []
    try:
        from utils.path_manager import PathManager

        base = Path(PathManager().get_base_path())
        candidates.append(base / "TestManagement" / "agent_ui")
        candidates.append(base.parent / "TestManagement" / "agent_ui")
    except Exception:
        pass
    here = Path(__file__).resolve()
    candidates.append(here.parents[2] / "TestManagement" / "agent_ui")
    candidates.append(Path.cwd() / "TestManagement" / "agent_ui")
    for path in candidates:
        parent = path.parent
        if parent.is_dir():
            return path.resolve()
    return (here.parents[2] / "TestManagement" / "agent_ui").resolve()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(value: str) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def format_relative_time(iso: str, *, now: datetime | None = None) -> str:
    """树节点右侧相对时间文案。"""
    dt = _parse_iso(iso)
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    delta = current - dt.astimezone(timezone.utc)
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return "刚刚"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}分钟前"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}小时前"
    days = hours // 24
    if days < 30:
        return f"{days}天前"
    if days < 365:
        months = max(1, days // 30)
        return f"{months}个月前"
    years = max(1, days // 365)
    return f"{years}年前"


def title_from_user_text(text: str, *, max_chars: int = 28) -> str:
    """首条用户消息生成会话标题。"""
    cleaned = re.sub(r"\s+", " ", str(text or "").strip())
    if not cleaned:
        return DEFAULT_SESSION_TITLE
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 1] + "…"


@dataclass
class ProjectNode:
    id: str
    name: str
    path: str | None = None


@dataclass
class TaskSession:
    id: str
    project_id: str
    title: str
    created_at: str
    updated_at: str
    active_skill_id: str | None = None
    messages: list[dict[str, str]] = field(default_factory=list)
    timeline: list[dict[str, Any]] = field(default_factory=list)
    plan_mode: bool = False
    plan_phase: str = "idle"
    plan: dict[str, Any] | None = None
    pending_ask: dict[str, Any] | None = None
    composer_draft: str = ""

    def to_index_entry(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "active_skill_id": self.active_skill_id,
        }

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["messages"] = [
            {"role": str(m.get("role", "")), "content": str(m.get("content", ""))}
            for m in self.messages
            if isinstance(m, dict)
        ]
        data["timeline"] = [
            dict(item) for item in (self.timeline or []) if isinstance(item, dict)
        ]
        if self.plan is None:
            data["plan"] = None
        if self.pending_ask is None:
            data["pending_ask"] = None
        data["composer_draft"] = str(self.composer_draft or "")
        return data

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "TaskSession":
        messages: list[dict[str, str]] = []
        for item in raw.get("messages") or []:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "").strip()
            content = str(item.get("content") or "")
            if role not in {"user", "assistant", "system"}:
                continue
            messages.append({"role": role, "content": content})
        timeline: list[dict[str, Any]] = []
        for item in raw.get("timeline") or []:
            if isinstance(item, dict) and item.get("kind"):
                timeline.append(dict(item))
        plan_raw = raw.get("plan")
        plan = plan_raw if isinstance(plan_raw, dict) else None
        ask_raw = raw.get("pending_ask")
        pending_ask = ask_raw if isinstance(ask_raw, dict) else None
        phase = str(raw.get("plan_phase") or "idle").strip() or "idle"
        if phase not in {"idle", "planning", "ready", "executing", "awaiting_choice"}:
            phase = "idle"
        return cls(
            id=str(raw.get("id") or "").strip() or uuid.uuid4().hex,
            project_id=str(raw.get("project_id") or DEFAULT_PROJECT_ID).strip()
            or DEFAULT_PROJECT_ID,
            title=str(raw.get("title") or DEFAULT_SESSION_TITLE).strip()
            or DEFAULT_SESSION_TITLE,
            created_at=str(raw.get("created_at") or _utc_now_iso()),
            updated_at=str(raw.get("updated_at") or _utc_now_iso()),
            active_skill_id=(
                str(raw.get("active_skill_id")).strip()
                if raw.get("active_skill_id")
                else None
            ),
            messages=messages,
            timeline=timeline,
            plan_mode=bool(raw.get("plan_mode")),
            plan_phase=phase,
            plan=plan,
            pending_ask=pending_ask,
            composer_draft=str(raw.get("composer_draft") or ""),
        )


class SessionStore:
    """sessions.json 索引 + sessions/{id}.json 消息体。"""

    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root is not None else agent_ui_root()
        self.index_path = self.root / "sessions.json"
        self.sessions_dir = self.root / "sessions"
        self._ensure_layout()

    def _ensure_layout(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        if not self.index_path.is_file():
            # 空索引：项目目录在「对话开始 / ensure_project」时再写入
            self._write_index({"projects": [], "sessions": []})

    def _read_index(self) -> dict[str, Any]:
        self._ensure_layout()
        try:
            raw = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = {}
        if not isinstance(raw, dict):
            raw = {}
        projects = raw.get("projects")
        sessions = raw.get("sessions")
        if not isinstance(projects, list):
            projects = []
        if not isinstance(sessions, list):
            sessions = []
        return {"projects": projects, "sessions": sessions}

    def _atomic_write_text(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)

    def _write_index(self, data: dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        payload = {
            "projects": data.get("projects") if isinstance(data.get("projects"), list) else [],
            "sessions": data.get("sessions") if isinstance(data.get("sessions"), list) else [],
        }
        self._atomic_write_text(
            self.index_path,
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        )

    def _session_path(self, session_id: str) -> Path:
        safe = re.sub(r"[^a-zA-Z0-9_-]", "_", str(session_id or "").strip())
        return self.sessions_dir / f"{safe}.json"

    def list_projects(self, *, only_with_sessions: bool = False) -> list[ProjectNode]:
        index = self._read_index()
        out: list[ProjectNode] = []
        seen: set[str] = set()
        for item in index["projects"]:
            if not isinstance(item, dict):
                continue
            pid = str(item.get("id") or "").strip()
            name = str(item.get("name") or "").strip() or pid
            if not pid or pid in seen:
                continue
            seen.add(pid)
            path = str(item.get("path") or "").strip() or None
            out.append(ProjectNode(id=pid, name=name, path=path))
        if only_with_sessions:
            with_sessions = {s.project_id for s in self.list_sessions()}
            out = [p for p in out if p.id in with_sessions]
        return out

    def get_project(self, project_id: str) -> ProjectNode | None:
        pid = str(project_id or "").strip()
        if not pid:
            return None
        for project in self.list_projects():
            if project.id == pid:
                return project
        return None

    def ensure_project(
        self,
        project_id: str,
        name: str | None = None,
        *,
        path: str | None = None,
    ) -> ProjectNode:
        """确保项目写入索引（对话开始挂树时调用）。"""
        pid = str(project_id or "").strip() or DEFAULT_PROJECT_ID
        label = str(name or "").strip() or (
            DEFAULT_PROJECT_NAME if pid == DEFAULT_PROJECT_ID else pid
        )
        folder = str(path or "").strip() or None
        index = self._read_index()
        projects = [
            p
            for p in index["projects"]
            if isinstance(p, dict) and str(p.get("id") or "").strip()
        ]
        found = False
        for item in projects:
            if str(item.get("id") or "") == pid:
                if label and str(item.get("name") or "") != label:
                    item["name"] = label
                if folder:
                    item["path"] = folder
                found = True
                break
        if not found:
            entry: dict[str, Any] = {"id": pid, "name": label}
            if folder:
                entry["path"] = folder
            projects.append(entry)
        index["projects"] = projects
        self._write_index(index)
        return ProjectNode(id=pid, name=label, path=folder)

    @staticmethod
    def make_project_id(name: str) -> str:
        """由显示名或路径生成稳定 project_id。"""
        import hashlib

        label = str(name or "").strip() or DEFAULT_PROJECT_NAME
        digest = hashlib.sha1(label.encode("utf-8")).hexdigest()[:10]
        return f"p_{digest}"

    def list_sessions(self, project_id: str | None = None) -> list[TaskSession]:
        """仅用索引轻量字段填充（不读 sessions/{id}.json）。"""
        index = self._read_index()
        target = str(project_id or "").strip() or None
        entries: list[TaskSession] = []
        for item in index["sessions"]:
            if not isinstance(item, dict):
                continue
            sid = str(item.get("id") or "").strip()
            if not sid:
                continue
            pid = str(item.get("project_id") or DEFAULT_PROJECT_ID)
            if target is not None and pid != target:
                continue
            entries.append(
                TaskSession(
                    id=sid,
                    project_id=pid,
                    title=str(item.get("title") or DEFAULT_SESSION_TITLE).strip()
                    or DEFAULT_SESSION_TITLE,
                    created_at=str(item.get("created_at") or _utc_now_iso()),
                    updated_at=str(item.get("updated_at") or _utc_now_iso()),
                    active_skill_id=(
                        str(item.get("active_skill_id")).strip()
                        if item.get("active_skill_id")
                        else None
                    ),
                    messages=[],
                    timeline=[],
                )
            )
        entries.sort(
            key=lambda s: (s.updated_at, s.created_at, s.id),
            reverse=True,
        )
        return entries

    def get_session(self, session_id: str) -> TaskSession | None:
        sid = str(session_id or "").strip()
        if not sid:
            return None
        path = self._session_path(sid)
        if path.is_file():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                # 损坏：备份，勿用空索引项冒充完整会话
                try:
                    bak = path.with_suffix(path.suffix + ".corrupt.bak")
                    path.replace(bak)
                except OSError:
                    pass
                return None
            if isinstance(raw, dict):
                return TaskSession.from_dict(raw)
            return None
        # 文件不存在时才回退索引（无 messages）
        for item in self._read_index()["sessions"]:
            if isinstance(item, dict) and str(item.get("id") or "") == sid:
                return TaskSession.from_dict(item)
        return None

    def create_session(
        self,
        project_id: str = DEFAULT_PROJECT_ID,
        title: str = DEFAULT_SESSION_TITLE,
        *,
        project_name: str | None = None,
        project_path: str | None = None,
    ) -> TaskSession:
        pid = str(project_id or DEFAULT_PROJECT_ID).strip() or DEFAULT_PROJECT_ID
        self.ensure_project(pid, project_name, path=project_path)
        now = _utc_now_iso()
        session = TaskSession(
            id=uuid.uuid4().hex,
            project_id=pid,
            title=str(title or DEFAULT_SESSION_TITLE).strip() or DEFAULT_SESSION_TITLE,
            created_at=now,
            updated_at=now,
            active_skill_id=None,
            messages=[],
        )
        self.save_session(session)
        return session

    def save_session(self, session: TaskSession) -> TaskSession:
        session.updated_at = _utc_now_iso()
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        path = self._session_path(session.id)
        self._atomic_write_text(
            path,
            json.dumps(session.to_dict(), ensure_ascii=False, indent=2) + "\n",
        )
        existing = self.get_project(session.project_id)
        self.ensure_project(
            session.project_id,
            existing.name if existing else None,
        )
        index = self._read_index()
        sessions = [
            item
            for item in index["sessions"]
            if isinstance(item, dict) and str(item.get("id") or "") != session.id
        ]
        sessions.append(session.to_index_entry())
        index["sessions"] = sessions
        self._write_index(index)
        return session

    def delete_session(self, session_id: str) -> bool:
        sid = str(session_id or "").strip()
        if not sid:
            return False
        path = self._session_path(sid)
        deleted = False
        if path.is_file():
            try:
                path.unlink()
                deleted = True
            except OSError:
                pass
        index = self._read_index()
        before = len(index["sessions"])
        index["sessions"] = [
            item
            for item in index["sessions"]
            if not (isinstance(item, dict) and str(item.get("id") or "") == sid)
        ]
        if len(index["sessions"]) != before:
            deleted = True
            self._write_index(index)
        return deleted

    def remove_project(self, project_id: str) -> bool:
        """删除项目及其下全部会话，并从索引移除项目。"""
        pid = str(project_id or "").strip()
        if not pid:
            return False
        changed = False
        for session in list(self.list_sessions(pid)):
            if self.delete_session(session.id):
                changed = True
        index = self._read_index()
        before = len(index["projects"])
        index["projects"] = [
            item
            for item in index["projects"]
            if not (isinstance(item, dict) and str(item.get("id") or "") == pid)
        ]
        if len(index["projects"]) != before:
            changed = True
            self._write_index(index)
        return changed

    def rename_session(self, session_id: str, title: str) -> TaskSession | None:
        session = self.get_session(session_id)
        if session is None:
            return None
        session.title = str(title or "").strip() or DEFAULT_SESSION_TITLE
        return self.save_session(session)

    def touch_session(self, session_id: str) -> TaskSession | None:
        session = self.get_session(session_id)
        if session is None:
            return None
        return self.save_session(session)

    def latest_session_id(self, project_id: str | None = None) -> str | None:
        sessions = self.list_sessions(project_id)
        if not sessions:
            return None
        return sessions[0].id
