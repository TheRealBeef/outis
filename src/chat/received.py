"""Which sent messages reached a chat: a client that lost the connection asks before it sends one again.
STORED = in the chat; PREPARING = its request still runs and may fail."""
import threading
from collections import OrderedDict

from src.constants import CLIENT_MESSAGE_ID_CHARS, CLIENT_MESSAGE_IDS_KEPT

META_KEY = "client_message_id"
HEADER = "X-Outis-Message"  # on the reply of a send: "stored" or "none"
STORED, PREPARING, UNKNOWN = "stored", "preparing", ""
_LOCK = threading.Lock()
_SEEN: "OrderedDict[tuple, str]" = OrderedDict()  # stored ids stay here when compaction drops the message


def clean_id(raw) -> str:
    text = str(raw or "").strip()
    return text if len(text) <= CLIENT_MESSAGE_ID_CHARS else ""


def _stored(session_id: str, message_id: str, session) -> bool:
    if any((getattr(m, "metadata", None) or {}).get(META_KEY) == message_id
           for m in list(getattr(session, "history", None) or [])):
        return True
    from src.chat.request import incognito_has
    return incognito_has(session_id, META_KEY, message_id)


def state(session_id: str, message_id: str, session=None) -> str:
    if not message_id:
        return UNKNOWN
    if _stored(session_id, message_id, session):
        return STORED
    with _LOCK:
        return _SEEN.get((session_id, message_id), UNKNOWN)


def take(session_id: str, message_id: str, session=None) -> str:
    """Accept the message (UNKNOWN), or what is known of it already."""
    if not message_id:
        return UNKNOWN
    if _stored(session_id, message_id, session):
        return STORED
    with _LOCK:
        known = _SEEN.get((session_id, message_id), UNKNOWN)
        if known == UNKNOWN:
            _SEEN[(session_id, message_id)] = PREPARING
            while len(_SEEN) > CLIENT_MESSAGE_IDS_KEPT:
                _SEEN.popitem(last=False)
        return known


def settle(session_id: str, message_id: str, session=None) -> str:
    """Its request ended: stored, or forgotten."""
    stored = _stored(session_id, message_id, session)
    with _LOCK:
        if stored:
            _SEEN[(session_id, message_id)] = STORED
        else:
            _SEEN.pop((session_id, message_id), None)
    return STORED if stored else UNKNOWN


def removing(_db, session_id: str, rows) -> None:
    """``messages.removing``: a message cut from the chat may be sent again."""
    metas = [str(getattr(r, "meta_data", None) or "") for r in rows]
    with _LOCK:
        for key in [k for k, v in _SEEN.items() if k[0] == session_id and v == STORED]:
            if any(f'"{key[1]}"' in m for m in metas):
                _SEEN.pop(key, None)
