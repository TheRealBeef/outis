"""Pure data models; persistence via SessionManager."""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional, TYPE_CHECKING

from core import hooks

if TYPE_CHECKING:
    from .session_manager import SessionManager

_SESSION_MANAGER_INSTANCE: Optional["SessionManager"] = None


def set_session_manager_instance(manager: "SessionManager"):
    global _SESSION_MANAGER_INSTANCE
    _SESSION_MANAGER_INSTANCE = manager


def get_session_manager_instance() -> Optional["SessionManager"]:
    return _SESSION_MANAGER_INSTANCE


set_session_manager = set_session_manager_instance
get_session_manager = get_session_manager_instance


@dataclass
class ChatMessage:
    """One chat message."""
    role: str
    content: str
    metadata: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        result = {"role": self.role, "content": self.content}
        if self.metadata:
            result["metadata"] = self.metadata
        return result

    def get(self, key: str, default=None):
        """Dict-like access."""
        return getattr(self, key, default)


class _EndpointHeaders:
    """``Session.headers``: the stored public headers plus the bound endpoint's auth, resolved on first read (hook
    ``session.endpoint_auth``) and held in memory only; never persisted."""

    def __set_name__(self, owner, name):
        self._slot = "_" + name

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        value = obj.__dict__.get(self._slot)
        if value is None:
            value = obj.__dict__[self._slot] = {}
        bound = (obj.__dict__.get("endpoint_id"), obj.__dict__.get("endpoint_url"))
        if obj.__dict__.get("_auth_for", bound) != bound or not obj.__dict__.get("_auth_resolved"):
            from core.secret_storage import secret_header
            if obj.__dict__.get("_auth_for", bound) != bound and obj.__dict__.get("_auth_auto"):
                for k in [k for k in value if secret_header(k)]:
                    del value[k]
            obj.__dict__.update(_auth_resolved=True, _auth_for=bound)
            if not any(secret_header(k) for k in value):
                for found in hooks.run("session.endpoint_auth", obj):
                    if isinstance(found, dict) and found:
                        value.update({k: v for k, v in found.items() if secret_header(k)})
                        obj.__dict__["_auth_auto"] = True
                        break
        return value

    def __set__(self, obj, value):
        obj.__dict__[self._slot] = dict(value) if isinstance(value, dict) else {}
        obj.__dict__.update(_auth_resolved=False, _auth_auto=False)
        obj.__dict__.pop("_auth_for", None)


def row_headers(row) -> Dict[str, str]:
    """Call headers of a stored session row (``core.database.Session``): its public headers plus the bound
    endpoint's auth, resolved now."""
    from core.secret_storage import public_headers, secret_header
    out = public_headers(getattr(row, "headers", None))
    for found in hooks.run("session.endpoint_auth", row):
        if isinstance(found, dict) and found:
            out.update({k: v for k, v in found.items() if secret_header(k)})
            break
    return out


@dataclass
class Session:
    """Chat session data. ``.history`` authoritative; ``_history`` aliases it."""

    id: str
    name: str
    endpoint_url: str
    model: str
    archived: bool = False
    headers: Optional[Dict[str, str]] = field(default=_EndpointHeaders(), repr=False)
    history: List[ChatMessage] = None
    owner: Optional[str] = None
    is_important: bool = False
    message_count: int = 0
    memory_extraction_enabled: bool = True
    memory_injection_enabled: bool = True
    skill_injection_enabled: bool = True
    thinking_mode: str = ""
    temperature_override: Optional[float] = None
    cwd: Optional[str] = None
    endpoint_id: Optional[str] = None

    def __post_init__(self):
        if self.history is None:
            self.history = []

    @property
    def _history(self) -> List[ChatMessage]:
        """Alias for ``history``."""
        return self.history

    @_history.setter
    def _history(self, messages: List[ChatMessage]):
        self.history = messages

    def add_message(self, message: ChatMessage):
        """Append message, bump message_count; persist via SessionManager if set."""
        self.history.append(message)
        self.message_count = len(self.history)

        if _SESSION_MANAGER_INSTANCE:
            if _SESSION_MANAGER_INSTANCE._persist_message(self.id, message) is False:
                # Never keep (show) a row the DB does not have
                from core.session_manager import drop_unsaved
                drop_unsaved(self, message)

    def get_context_messages(self) -> List[Dict[str, Any]]:
        """Messages in LLM API format; slash replies and compaction marker rows excluded. Registered transforms
        (event ``context_messages``, src/chat/context_messages.py) add stop lines, trails, grants."""
        messages = [
            msg.to_dict()
            for msg in self.history
            if (msg.metadata or {}).get("source") != "slash" and not (msg.metadata or {}).get("compaction_event")
        ]
        for transform in hooks.callbacks("context_messages"):
            messages = transform(self, messages)
        return messages

    def get(self, key: str, default=None):
        """Dict-like access."""
        return getattr(self, key, default)

    def __getitem__(self, key: str):
        """session['field'] access."""
        return getattr(self, key)
