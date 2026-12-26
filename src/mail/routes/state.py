"""Email routes: read cache, IMAP connection pool, list / folder caches."""

from core.lru import LRU
from ..route_helpers import _imap_connect, _POOL_HOOKS
from src.constants import EMAIL_IMAP_NOOP_SKIP_SECONDS


_READ_CACHE = LRU(256, ttl=30 * 60.0)


def _read_cache_key(account_id, folder, uid, owner=""):
    # SECURITY: owner in key; no shared bodies via per-user default
    return (account_id or "", folder, str(uid), owner)


def _read_cache_get(key):
    return _READ_CACHE.get(key) or None


def _read_cache_put(key, value):
    _READ_CACHE.put(key, value)


def cached_email_read(account_id, folder, uid, owner=""):
    """Cached /read result (preview, else full) or None; no IMAP."""
    base = _read_cache_key(account_id, folder, uid, owner=owner)
    for full in (0, 1):
        hit = _read_cache_get(base + (full,))
        if isinstance(hit, dict):
            return hit
    return None


def _imap_socket_quiet(conn) -> bool:
    """Nothing unread on the socket; a server BYE / close shows as readable."""
    import select as _select
    try:
        sock = conn.socket()
        if getattr(sock, "pending", None) and sock.pending():
            return False
        readable, _, _ = _select.select([sock], [], [], 0)
        return not readable
    except Exception:
        return False


def register(router, ctx):
    """Add read cache, IMAP connection pool, list / folder caches to `router`; closure state shared via `ctx`."""

    import asyncio as _asyncio
    import time as _time
    import threading as _threading

    _LIST_CACHE = {}
    _LIST_TTL = 45.0
    _FOLDER_CACHE = {}
    _FOLDER_TTL = 5 * 60.0
    _IMAP_POOL = {}
    _IMAP_IDLE_MAX = 60.0
    _WARMING_READS = set()
    _WARM_READ_LIMIT = 6
    _WARM_MAX_BYTES = 192 * 1024
    _WARM_RECENT_SECONDS = 7 * 24 * 60 * 60
    _pool_lock = _threading.Lock()

    def _pooled_connect(account_id, owner=""):
        """Pooled IMAP conn or fresh; release via _pooled_release. SECURITY: key (account_id, owner)."""
        pool_key = (account_id, owner)
        now = _time.monotonic()
        with _pool_lock:
            entry = _IMAP_POOL.get(pool_key)
            if entry:
                conn, last_used = entry
                if (now - last_used) < _IMAP_IDLE_MAX:
                    try:
                        if not ((now - last_used) < EMAIL_IMAP_NOOP_SKIP_SECONDS and _imap_socket_quiet(conn)):
                            conn.noop()
                        del _IMAP_POOL[pool_key]
                        return conn, True
                    except Exception:
                        try: conn.logout()
                        except Exception: pass
                        del _IMAP_POOL[pool_key]
                else:
                    try: conn.logout()
                    except Exception: pass
                    del _IMAP_POOL[pool_key]
        return _imap_connect(account_id, owner=owner), False

    def _pooled_release(account_id, conn, ok=True, owner=""):
        # SECURITY: same (account_id, owner) key as _pooled_connect
        if not ok:
            try: conn.logout()
            except Exception: pass
            return
        with _pool_lock:
            _IMAP_POOL[(account_id, owner)] = (conn, _time.monotonic())

    def _invalidate_imap_pool(account_id=None, owner=""):
        """Close pooled handles on manual refresh; selected mailbox may lag provider."""
        with _pool_lock:
            for key, (conn, _last_used) in list(_IMAP_POOL.items()):
                key_account, key_owner = key if isinstance(key, tuple) and len(key) == 2 else (key, "")
                if account_id is not None and key_account != (account_id or ""):
                    continue
                if owner and key_owner != owner:
                    continue
                _IMAP_POOL.pop(key, None)
                try:
                    conn.logout()
                except Exception:
                    pass

    def _list_cache_key(account_id, folder, filter_, limit, offset, from_addr=""):
        return (account_id or "", folder, filter_, int(limit), int(offset), from_addr or "")

    def _list_cache_get(key):
        v = _LIST_CACHE.get(key)
        if not v: return None
        if v[0] < _time.monotonic():
            _LIST_CACHE.pop(key, None)
            return None
        return v[1]

    def _list_cache_put(key, value):
        _LIST_CACHE[key] = (_time.monotonic() + _LIST_TTL, value)
        if len(_LIST_CACHE) > 64:
            for k in list(_LIST_CACHE.keys())[:-32]:
                _LIST_CACHE.pop(k, None)

    def _folder_cache_get(account_id, owner):
        key = (account_id or "", owner or "")
        v = _FOLDER_CACHE.get(key)
        if not v:
            return None
        if v[0] < _time.monotonic():
            _FOLDER_CACHE.pop(key, None)
            return None
        return v[1]

    def _folder_cache_get_stale(account_id, owner):
        v = _FOLDER_CACHE.get((account_id or "", owner or ""))
        return v[1] if v else None

    def _folder_cache_put(account_id, owner, value):
        _FOLDER_CACHE[(account_id or "", owner or "")] = (_time.monotonic() + _FOLDER_TTL, value)
        if len(_FOLDER_CACHE) > 32:
            for k in list(_FOLDER_CACHE.keys())[:-16]:
                _FOLDER_CACHE.pop(k, None)

    def _invalidate_list_cache(account_id=None, folder=None):
        """Drop list cache entries stale after a flag mutation. No args: clear all."""
        if account_id is None and folder is None:
            _LIST_CACHE.clear()
            return
        for k in list(_LIST_CACHE.keys()):
            k_acct = k[0] if len(k) > 0 else ""
            k_folder = k[1] if len(k) > 1 else ""
            if (account_id is None or k_acct == (account_id or "")) and \
               (folder is None or k_folder == folder):
                _LIST_CACHE.pop(k, None)

    def _update_list_cache_seen(account_id, folder, uid, seen: bool):
        uid_s = str(uid)
        for key, (expires_at, value) in list(_LIST_CACHE.items()):
            if key[0] != (account_id or "") or key[1] != folder:
                continue
            emails = list((value or {}).get("emails") or [])
            changed = False
            if seen and key[2] == "unread":
                kept = [e for e in emails if str((e or {}).get("uid") or "") != uid_s]
                if len(kept) != len(emails):
                    value = dict(value)
                    value["emails"] = kept
                    value["total"] = max(0, int(value.get("total") or 0) - (len(emails) - len(kept)))
                    changed = True
            else:
                for e in emails:
                    if str((e or {}).get("uid") or "") == uid_s:
                        e["is_read"] = bool(seen)
                        changed = True
            if changed:
                _LIST_CACHE[key] = (expires_at, value)

    router._email_pool = {
        "connect": _pooled_connect,
        "release": _pooled_release,
        "list_cache_get": _list_cache_get,
        "list_cache_put": _list_cache_put,
        "list_cache_key": _list_cache_key,
        "read_cache_get": _read_cache_get,
        "read_cache_put": _read_cache_put,
        "read_cache_key": _read_cache_key,
    }
    _POOL_HOOKS["connect"] = _pooled_connect
    _POOL_HOOKS["release"] = _pooled_release

    ctx._WARMING_READS = _WARMING_READS
    ctx._WARM_MAX_BYTES = _WARM_MAX_BYTES
    ctx._WARM_READ_LIMIT = _WARM_READ_LIMIT
    ctx._WARM_RECENT_SECONDS = _WARM_RECENT_SECONDS
    ctx._folder_cache_get = _folder_cache_get
    ctx._folder_cache_get_stale = _folder_cache_get_stale
    ctx._folder_cache_put = _folder_cache_put
    ctx._invalidate_imap_pool = _invalidate_imap_pool
    ctx._invalidate_list_cache = _invalidate_list_cache
    ctx._list_cache_get = _list_cache_get
    ctx._list_cache_key = _list_cache_key
    ctx._list_cache_put = _list_cache_put
    ctx._pooled_connect = _pooled_connect
    ctx._pooled_release = _pooled_release
    ctx._update_list_cache_seen = _update_list_cache_seen
