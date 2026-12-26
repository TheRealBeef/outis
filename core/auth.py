"""Multi-user auth: bcrypt passwords, session tokens, TOTP. Config in auth.json."""

import enum
import functools
import json
import os
import secrets
import threading
import time
import logging
from pathlib import Path
from typing import Optional, Dict, Any, List

import bcrypt
import pyotp

logger = logging.getLogger(__name__)


from core.atomic_io import atomic_write_json as _atomic_write_json  # noqa: E402

DEFAULT_PRIVILEGES = {
    "can_use_agent": True,
    "can_use_bash": False,
    "can_use_documents": True,
    "can_use_research": True,
    "can_generate_images": True,
    "can_manage_memory": True,
    "max_messages_per_day": 0,
    "allowed_models": [],
    "allowed_models_restricted": False,
    "block_all_models": False,
}

ADMIN_PRIVILEGES = {k: (True if isinstance(v, bool) else (0 if isinstance(v, int) else [])) for k, v in DEFAULT_PRIVILEGES.items()}
ADMIN_PRIVILEGES["allowed_models_restricted"] = False
ADMIN_PRIVILEGES["block_all_models"] = False

from src.constants import AUTH_FILE, PASSWORD_MIN_LENGTH, USERNAME_MAX_LENGTH
from core.owner_identity import RESERVED_AUTH_USERNAMES
DEFAULT_AUTH_PATH = AUTH_FILE
TOKEN_TTL = 60 * 60 * 24 * 7

# Reserved for sentinels / internal owners, never logins.
RESERVED_USERNAMES = frozenset(RESERVED_AUTH_USERNAMES)


def normalize_known_username(users: Dict[str, Any], username: str | None) -> Optional[str]:
    """Normalized username only if it exists in the user map."""
    key = str(username or "").strip().lower()
    if not key or key not in users:
        return None
    return key


def username_problem(username: str) -> Optional[str]:
    """Why a new username is refused; None = fine. Names end up in URLs, files and mail headers."""
    name = str(username or "").strip()
    if not name:
        return "Username is required"
    if len(name) > USERNAME_MAX_LENGTH:
        return f"Usernames can have at most {USERNAME_MAX_LENGTH} characters"
    if name in (".", "..") or any(c in "/\\?#%" or not c.isprintable() for c in name):
        return "Usernames cannot contain / \\ ? # % or control characters"
    return None


def privileges_problem(privileges: Any) -> Optional[str]:
    """Why a privilege update is refused; None = fine. Unknown keys are ignored."""
    if not isinstance(privileges, dict):
        return "Privileges must be an object"
    for key, default in DEFAULT_PRIVILEGES.items():
        if key not in privileges:
            continue
        value = privileges[key]
        if isinstance(default, bool):
            ok, kind = isinstance(value, bool), "true or false"
        elif isinstance(default, int):
            ok, kind = isinstance(value, int) and not isinstance(value, bool) and value >= 0, "a whole number, 0 or more"
        else:
            ok, kind = isinstance(value, list) and all(isinstance(v, str) for v in value), "a list of names"
        if not ok:
            return f"{key} must be {kind}"
    return None


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def password_too_long(password: str) -> bool:
    """Bcrypt 5 raises past 72 bytes; such passwords refused."""
    from src.constants import PASSWORD_MAX_BYTES
    return len((password or "").encode("utf-8")) > PASSWORD_MAX_BYTES


@functools.lru_cache(maxsize=1)
def _no_user_hash() -> str:
    return _hash_password("")


def _verify_password(password: str, hashed: str) -> bool:
    if password_too_long(password):
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def _totp_counter(secret: str, code: str, after: Optional[int] = None) -> Optional[int]:
    """Matched TOTP step (+-1) or None; ``after`` blocks replay."""
    code = str(code or "").strip()
    if not code.isdigit():
        return None
    totp = pyotp.TOTP(secret)
    now = int(time.time())
    for offset in (-1, 0, 1):
        counter = totp.timecode(_dt_from_ts(now)) + offset
        if after is not None and counter <= after:
            continue
        if secrets.compare_digest(totp.generate_otp(counter), code):
            return counter
    return None


def _dt_from_ts(ts: int):
    import datetime as _dt
    return _dt.datetime.fromtimestamp(ts, tz=_dt.timezone.utc)


def _take_backup_code(codes: List[str], code: str) -> Optional[str]:
    """constant-time backup-code match; returns stored one."""
    code = str(code or "").strip()
    found = None
    for stored in codes or []:
        if isinstance(stored, str) and secrets.compare_digest(stored.encode(), code.encode()):
            found = stored
    return found


class AuthFileDamaged(RuntimeError):
    """auth.json exists but cannot be read: no setup, no sign-in, no write until it is repaired."""


def _read_auth_file(path: str) -> Dict[str, Any]:
    """Parsed auth.json, usernames lower-cased; ValueError when its shape is wrong."""
    with open(path, "r", encoding="utf-8") as f:
        config = json.load(f)
    if not isinstance(config, dict):
        raise ValueError("not a JSON object")
    if "users" in config:
        users = config["users"]
        if not isinstance(users, dict) or not all(isinstance(row, dict) for row in users.values()):
            raise ValueError("'users' is not a map of accounts")
        config["users"] = {k.strip().lower(): v for k, v in users.items()}
    return config


class SetAdminResult(enum.Enum):
    """AuthManager.set_admin outcome, one per response case."""
    OK = "ok"
    USER_NOT_FOUND = "user_not_found"
    NOT_AUTHORIZED = "not_authorized"
    LAST_ADMIN = "last_admin"  # would remove last admin


class AuthManager:
    """Multi-user password + session-token auth."""

    def __init__(self, auth_path: str = DEFAULT_AUTH_PATH):
        self.auth_path = auth_path
        self._sessions_path = os.path.join(os.path.dirname(auth_path), "sessions.json")
        self._config: Dict[str, Any] = {}
        # User-facing reason while auth.json is unreadable; None = fine
        self.damaged: Optional[str] = None
        self._sessions: Dict[str, Dict[str, Any]] = {}
        self._sessions_lock = threading.RLock()
        self._config_lock = threading.Lock()
        self._setup_lock = threading.Lock()
        self._load()
        self._load_sessions()
        self._drop_reserved_loaded_users()

    def _load(self):
        try:
            self._config = _read_auth_file(self.auth_path)
            logger.info("Auth config loaded")
        except FileNotFoundError:
            self._config = {}
            logger.info("No auth config found — first-run setup required")
        except (OSError, ValueError) as e:
            self._config = {}
            self.damaged = (f"The accounts file {os.path.basename(self.auth_path)} in the data folder cannot be "
                            "read, so nobody can sign in. Repair it or restore it from a backup, then restart Outis.")
            logger.error("%s Path: %s (%s: %s)", self.damaged, self.auth_path, type(e).__name__, e)

    def _load_sessions(self):
        """Load session tokens, pruning expired."""
        try:
            if os.path.exists(self._sessions_path):
                with open(self._sessions_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                now = time.time()
                self._sessions = {k: v for k, v in data.items() if v.get("expiry", 0) > now}
                pruned = len(data) - len(self._sessions)
                if pruned > 0:
                    self._save_sessions()
                logger.info(f"Loaded {len(self._sessions)} session(s) from disk")
        except Exception as e:
            logger.error(f"Failed to load sessions: {e}")
            self._sessions = {}

    def _save_sessions(self):
        """Persist session tokens (atomic, locked)."""
        try:
            with self._sessions_lock:
                snapshot = dict(self._sessions)
            _atomic_write_json(self._sessions_path, snapshot, mode=0o600)
        except Exception as e:
            logger.error(f"Failed to save sessions: {e}")

    def _drop_reserved_loaded_users(self):
        """Fail closed on hand-edited rows that collide with sentinels."""
        users = self._config.get("users")
        if not isinstance(users, dict):
            return
        normalized = {}
        removed = []
        for username, data in users.items():
            key = str(username or "").strip().lower()
            if not key:
                continue
            if key in RESERVED_USERNAMES:
                removed.append(key)
                continue
            normalized[key] = data
        if removed or normalized != users:
            with self._config_lock:
                self._config["users"] = normalized
                self._save()
        if removed:
            logger.warning(
                "Removed reserved username(s) from auth config: %s",
                ", ".join(sorted(set(removed))),
            )

    def _save(self):
        if self.damaged:
            raise AuthFileDamaged(self.damaged)
        _atomic_write_json(self.auth_path, self._config, indent=2, mode=0o600)

    @property
    def users(self) -> Dict[str, Any]:
        return self._config.get("users", {})

    @property
    def signup_enabled(self) -> bool:
        return self._config.get("signup_enabled", False)

    @signup_enabled.setter
    def signup_enabled(self, value: bool):
        with self._config_lock:
            self._config["signup_enabled"] = value
            self._save()

    @property
    def is_configured(self) -> bool:
        """Accounts exist. A damaged file counts: setup must not reopen over it."""
        return bool(self.damaged) or len(self.users) > 0

    def policy(self) -> dict:
        """Public auth policy constants for frontend."""
        return {
            "password_min_length": PASSWORD_MIN_LENGTH,
            "reserved_usernames": sorted(RESERVED_USERNAMES),
            "signup_enabled": self.signup_enabled,
            "session_days": TOKEN_TTL // 86400,
        }


    def setup(self, username: str, password: str) -> bool:
        """First-run admin setup; only with no users."""
        with self._setup_lock:
            if self.is_configured:
                return False
            return self.create_user(username, password, is_admin=True)

    def create_user(self, username: str, password: str, is_admin: bool = False) -> bool:
        username = username.strip().lower()
        if username_problem(username):
            return False
        if username in RESERVED_USERNAMES:
            logger.warning("Refused to create reserved username '%s'", username)
            return False
        with self._config_lock:
            if username in self.users or username in self.trashed_users:
                return False
            if "users" not in self._config:
                self._config["users"] = {}
            self._config["users"][username] = {
                "password_hash": _hash_password(password),
                "created": time.time(),
                "is_admin": is_admin,
                "privileges": dict(ADMIN_PRIVILEGES if is_admin else DEFAULT_PRIVILEGES),
            }
            self._save()
        logger.info(f"Created user '{username}' (admin={is_admin})")
        return True

    def delete_user(self, username: str, requesting_user: str) -> bool:
        """Move user to Trash; sessions + API tokens revoked now."""
        username = username.strip().lower()
        with self._config_lock:
            if username not in self.users:
                return False
            if username == requesting_user:
                return False
            if not self.users.get(requesting_user, {}).get("is_admin"):
                return False
            # Revoke API tokens first; store down = fail closed.
            try:
                from core.database import get_db_session, ApiToken
                with get_db_session() as db:
                    removed_tokens = db.query(ApiToken).filter(ApiToken.owner == username).delete()
                if removed_tokens:
                    logger.info(
                        f"Revoked {removed_tokens} API token(s) owned by deleted user '{username}'"
                    )
            except Exception:
                logger.warning(f"Failed to revoke API tokens for deleted user '{username}'")
                return False
            try:
                from core.device_sessions import revoke_all
                revoke_all(username)
            except Exception:
                logger.warning(f"Failed to revoke device sessions for deleted user '{username}'")
            row = self._config["users"].pop(username)
            self._config.setdefault("trashed_users", {})[username] = {
                "row": row, "trashed_at": time.time(), "trashed_by": requesting_user}
            self._save()
        revoked = 0
        with self._sessions_lock:
            to_drop = [tok for tok, sess in self._sessions.items()
                       if (sess or {}).get("username") == username]
            for tok in to_drop:
                self._sessions.pop(tok, None)
                revoked += 1
        if revoked:
            self._save_sessions()
        logger.info(f"Deleted user '{username}' (by {requesting_user}); revoked {revoked} active session(s)")
        return True

    def rename_user(self, old_username: str, new_username: str, requesting_user: str) -> bool:
        """Rename user in config and sessions. Admin only."""
        old_username = old_username.strip().lower()
        new_username = new_username.strip().lower()
        requesting_user = (requesting_user or "").strip().lower()
        if not old_username or username_problem(new_username):
            return False
        if new_username in RESERVED_USERNAMES:
            logger.warning("Refused to rename '%s' into reserved username '%s'", old_username, new_username)
            return False
        with self._config_lock:
            if old_username not in self.users:
                return False
            if new_username in self.users or new_username in self.trashed_users:
                return False
            if not self.users.get(requesting_user, {}).get("is_admin"):
                return False
            self._config.setdefault("users", {})[new_username] = self._config["users"].pop(old_username)
            self._save()

        renamed_sessions = 0
        with self._sessions_lock:
            for sess in self._sessions.values():
                sess_user = str((sess or {}).get("username") or "").strip().lower()
                if sess_user == old_username:
                    sess["username"] = new_username
                    renamed_sessions += 1
        if renamed_sessions:
            self._save_sessions()
        logger.info(
            "Renamed user '%s' -> '%s' (by %s); updated %d active session(s)",
            old_username, new_username, requesting_user, renamed_sessions,
        )
        return True

    @property
    def trashed_users(self) -> Dict[str, Any]:
        t = self._config.get("trashed_users")
        return t if isinstance(t, dict) else {}

    def restore_user(self, username: str) -> str:
        username = (username or "").strip().lower()
        with self._config_lock:
            entry = self.trashed_users.get(username)
            if not isinstance(entry, dict) or not isinstance(entry.get("row"), dict):
                return "missing"
            if username in self.users:
                return "taken"
            self._config.setdefault("users", {})[username] = entry["row"]
            del self._config["trashed_users"][username]
            self._save()
        logger.info("Restored user '%s' from the Trash", username)
        return "ok"

    def purge_trashed_user(self, username: str) -> bool:
        """Drop removed user's auth row for good (caller purges data)."""
        username = (username or "").strip().lower()
        with self._config_lock:
            if username not in self.trashed_users:
                return False
            del self._config["trashed_users"][username]
            self._save()
        logger.info("Purged user '%s' from the Trash", username)
        return True

    def is_admin(self, username: str) -> bool:
        return self.users.get(username, {}).get("is_admin", False)

    def list_users(self) -> List[Dict[str, Any]]:
        return [
            {"username": u, "is_admin": d.get("is_admin", False), "privileges": self.get_privileges(u)}
            for u, d in self.users.items()
        ]

    def get_privileges(self, username: str) -> Dict[str, Any]:
        """User privileges; admins get all."""
        user = self.users.get(username, {})
        if user.get("is_admin"):
            return dict(ADMIN_PRIVILEGES)
        stored = user.get("privileges", {})
        return {**DEFAULT_PRIVILEGES, **stored}

    def set_privileges(self, username: str, privileges: Dict[str, Any]) -> bool:
        """Update user privileges; not admins'."""
        if privileges_problem(privileges):
            return False
        username = username.strip().lower()
        with self._config_lock:
            if username not in self.users:
                return False
            if self.users[username].get("is_admin"):
                return False
            current = self.get_privileges(username)
            for k, v in privileges.items():
                if k in DEFAULT_PRIVILEGES:
                    current[k] = v
            self._config["users"][username]["privileges"] = current
            self._save()
        logger.info(f"Updated privileges for '{username}': {current}")
        return True

    def set_admin(self, username: str, is_admin: bool,
                  requesting_user: str) -> SetAdminResult:
        """Promote / demote user. Admin only; never removes last admin."""
        username = (username or "").strip().lower()
        requesting_user = (requesting_user or "").strip().lower()
        is_admin = bool(is_admin)
        with self._config_lock:
            target = self._config.get("users", {}).get(username)
            if target is None:
                return SetAdminResult.USER_NOT_FOUND
            if not self.users.get(requesting_user, {}).get("is_admin"):
                return SetAdminResult.NOT_AUTHORIZED
            currently_admin = bool(target.get("is_admin"))
            if currently_admin == is_admin:
                return SetAdminResult.OK
            if currently_admin and not is_admin:
                admin_count = sum(1 for d in self.users.values() if d.get("is_admin"))
                if admin_count <= 1:
                    return SetAdminResult.LAST_ADMIN
            if is_admin:
                target["is_admin"] = True
                target["privileges_before_admin"] = dict(
                    target.get("privileges") or DEFAULT_PRIVILEGES
                )
                target["privileges"] = dict(ADMIN_PRIVILEGES)
            else:
                # Tokens first; store down = still admin
                from core.database import ApiToken, get_db_session
                with get_db_session() as db:
                    db.query(ApiToken).filter(ApiToken.owner == username).delete()
                # restore stash, never ADMIN_PRIVILEGES
                target["privileges"] = dict(
                    target.pop("privileges_before_admin", None)
                    or DEFAULT_PRIVILEGES
                )
                target["is_admin"] = False
            self._save()
        logger.info("Set is_admin=%s for '%s' (by '%s')", is_admin, username, requesting_user)
        return SetAdminResult.OK

    def reset_user_password(self, username: str, new_password: str, requesting_user: str) -> bool:
        """Admin resets non-admin account, revokes its sessions."""
        username = username.strip().lower()
        with self._config_lock:
            target = self.users.get(username)
            if not self.is_admin(requesting_user) or not target or target.get("is_admin"):
                return False
            self._config["users"][username]["password_hash"] = _hash_password(new_password)
            self._save()
            self.revoke_user_sessions(username)
        try:
            from core.device_sessions import revoke_all
            revoke_all(username)
        except Exception:
            logger.warning("Could not revoke device sessions for '%s'", username)
        logger.info("Password reset for '%s' by '%s'", username, requesting_user)
        return True

    def change_password(self, username: str, current_password: str, new_password: str) -> bool:
        username = username.strip().lower()
        if username not in self.users:
            return False
        if not _verify_password(current_password, self.users[username]["password_hash"]):
            return False
        with self._config_lock:
            self._config["users"][username]["password_hash"] = _hash_password(new_password)
            self._save()
        return True


    def totp_enabled(self, username: str) -> bool:
        user = self.users.get(username.strip().lower(), {})
        return bool(user.get("totp_enabled"))

    def totp_generate_secret(self, username: str) -> Optional[str]:
        """New TOTP secret (not yet enabled)."""
        username = username.strip().lower()
        if username not in self.users:
            return None
        secret = pyotp.random_base32()
        with self._config_lock:
            self._config["users"][username]["totp_secret_pending"] = secret
            self._save()
        return secret

    def totp_get_provisioning_uri(self, username: str, secret: str) -> str:
        """otpauth:// URI for QR code."""
        totp = pyotp.TOTP(secret)
        return totp.provisioning_uri(name=username, issuer_name="Outis")

    def totp_confirm_enable(self, username: str, code: str) -> bool:
        """Verify code against pending secret, then enable 2FA."""
        username = username.strip().lower()
        user = self.users.get(username, {})
        secret = user.get("totp_secret_pending")
        if not secret:
            return False
        counter = _totp_counter(secret, code)
        if counter is None:
            return False
        with self._config_lock:
            self._config["users"][username]["totp_secret"] = secret
            self._config["users"][username]["totp_enabled"] = True
            self._config["users"][username]["totp_last_counter"] = counter
            self._config["users"][username].pop("totp_secret_pending", None)
            backup = [secrets.token_hex(4) for _ in range(8)]
            self._config["users"][username]["totp_backup_codes"] = backup
            self._save()
        logger.info(f"2FA enabled for '{username}'")
        return True

    def totp_verify(self, username: str, code: str) -> bool:
        """Verify TOTP code for login."""
        username = username.strip().lower()
        user = self.users.get(username, {})
        if not user.get("totp_enabled"):
            return True
        secret = user.get("totp_secret")
        if not secret:
            # no secret: fail closed
            return False
        with self._config_lock:
            record = self._config.get("users", {}).get(username) or {}
            backup = list(record.get("totp_backup_codes") or [])
            stored = _take_backup_code(backup, code)
            if stored is not None:
                backup.remove(stored)
                record["totp_backup_codes"] = backup
                self._save()
                logger.info(f"Backup code used for '{username}' ({len(backup)} remaining)")
                return True
            last = record.get("totp_last_counter")
            counter = _totp_counter(secret, code, after=last if isinstance(last, int) else None)
            if counter is None:
                return False
            record["totp_last_counter"] = counter
            self._save()
        return True

    def totp_disable(self, username: str, password: str) -> bool:
        """Disable 2FA; needs password."""
        username = username.strip().lower()
        if not self.verify_password(username, password):
            return False
        with self._config_lock:
            self._config["users"][username].pop("totp_secret", None)
            self._config["users"][username].pop("totp_secret_pending", None)
            self._config["users"][username].pop("totp_backup_codes", None)
            self._config["users"][username].pop("totp_last_counter", None)
            self._config["users"][username]["totp_enabled"] = False
            self._save()
        logger.info(f"2FA disabled for '{username}'")
        return True


    def verify_password(self, username: str, password: str) -> bool:
        username = username.strip().lower()
        user = self.users.get(username)
        # Unknown names cost one hash too: timing must not tell which accounts exist
        matches = _verify_password(password, user["password_hash"] if user else _no_user_hash())
        return matches and user is not None

    def create_session(self, username: str, password: str) -> Optional[str]:
        """Verify credentials; session token or None."""
        username = username.strip().lower()
        if not self.verify_password(username, password):
            return None
        return self.create_session_trusted(username)

    def create_session_trusted(self, username: str, remember: bool = False, *, ttl: Optional[int] = None,
                               device_id: Optional[str] = None) -> Optional[str]:
        """Session token for verified user; ``remember`` / ``ttl`` / ``device_id``."""
        username = username.strip().lower()
        token = secrets.token_hex(32)
        with self._config_lock:
            if username not in self.users:
                logger.warning("Refused to issue session for missing user '%s'", username)
                return None
            with self._sessions_lock:
                record = {
                    "username": username,
                    "expiry": time.time() + (int(ttl) if ttl else TOKEN_TTL),
                    "remember": bool(remember),
                }
                if device_id:
                    record["device_id"] = str(device_id)
                self._sessions[token] = record
        self._save_sessions()
        return token

    def revoke_device_sessions(self, device_ids) -> int:
        """Drop WebView sessions made from these devices; returns count."""
        wanted = {str(d) for d in device_ids or () if d}
        if not wanted:
            return 0
        with self._sessions_lock:
            drop = [t for t, s in self._sessions.items() if (s or {}).get("device_id") in wanted]
            for token in drop:
                self._sessions.pop(token, None)
        if drop:
            self._save_sessions()
        return len(drop)

    def validate_token(self, token: Optional[str]) -> bool:
        if not token or self.damaged:
            return False
        expired = False
        deleted_user = False
        with self._sessions_lock:
            session = self._sessions.get(token)
            if session is None:
                return False
            if time.time() > session["expiry"]:
                self._sessions.pop(token, None)
                expired = True
            else:
                if session.get("username") not in self.users:
                    self._sessions.pop(token, None)
                    deleted_user = True
        if expired or deleted_user:
            self._save_sessions()
            return False
        return True

    def session_seconds_left(self, token: Optional[str]) -> Optional[int]:
        """Seconds until token expiry, or None."""
        if not token:
            return None
        with self._sessions_lock:
            session = self._sessions.get(token)
            expiry = session.get("expiry") if isinstance(session, dict) else None
        if not isinstance(expiry, (int, float)):
            return None
        left = int(expiry - time.time())
        return left if left > 0 else None

    def session_remembered(self, token: Optional[str]) -> bool:
        """Token issued with remember-me."""
        if not token:
            return False
        with self._sessions_lock:
            session = self._sessions.get(token)
        return isinstance(session, dict) and session.get("remember", True) is not False

    def session_device_id(self, token: Optional[str]) -> Optional[str]:
        """Device a WebView session came from; None for browser login."""
        if not token:
            return None
        with self._sessions_lock:
            session = self._sessions.get(token)
        value = session.get("device_id") if isinstance(session, dict) else None
        return str(value) if value else None

    def get_username_for_token(self, token: Optional[str]) -> Optional[str]:
        """Username for a valid token."""
        if not token or self.damaged:
            return None
        expired = False
        deleted_user = False
        with self._sessions_lock:
            session = self._sessions.get(token)
            if session is None:
                return None
            if time.time() > session["expiry"]:
                self._sessions.pop(token, None)
                expired = True
            else:
                _u = session["username"]
                # SECURITY: orphan check
                if _u not in self.users:
                    self._sessions.pop(token, None)
                    deleted_user = True
                else:
                    return _u
        if expired or deleted_user:
            self._save_sessions()
        return None

    def revoke_token(self, token: str):
        with self._sessions_lock:
            self._sessions.pop(token, None)
        self._save_sessions()

    def revoke_user_sessions(self, username: str, except_token: Optional[str] = None) -> int:
        """Revoke user's browser sessions, optionally keeping one."""
        username = username.strip().lower()
        revoked = 0
        with self._sessions_lock:
            to_drop = [
                token for token, session in self._sessions.items()
                if token != except_token and (session or {}).get("username") == username
            ]
            for token in to_drop:
                self._sessions.pop(token, None)
                revoked += 1
            if revoked:
                self._save_sessions()
        return revoked

    def status(self, token: Optional[str]) -> Dict[str, Any]:
        username = self.get_username_for_token(token)
        authenticated = username is not None
        result = {
            "configured": self.is_configured,
            "problem": self.damaged,
            "authenticated": authenticated,
            "username": username,
            "is_admin": self.is_admin(username) if username else False,
        }
        if authenticated:
            result["privileges"] = self.get_privileges(username)
        return result


_SHARED_AUTH: Dict[str, Any] = {"key": None, "auth": None}
_SHARED_AUTH_LOCK = threading.Lock()


def shared_auth() -> "AuthManager":
    """AuthManager for reads (is_configured / is_admin / get_privileges), re-read only when auth.json
    changes. Privilege checks built a new one per call: auth.json + sessions.json read (and two log lines)
    per tool check / request. A patched ``AuthManager`` (tests) is called as before, uncached."""
    cls = globals().get("AuthManager")
    if cls is not _REAL_AUTH_MANAGER:
        return cls()
    path = AuthManager.__init__.__defaults__[0]
    try:
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        key = (path, None)
    with _SHARED_AUTH_LOCK:
        if _SHARED_AUTH["key"] == key and _SHARED_AUTH["auth"] is not None:
            return _SHARED_AUTH["auth"]
    auth = AuthManager()
    with _SHARED_AUTH_LOCK:
        _SHARED_AUTH.update(key=key, auth=auth)
    return auth


_REAL_AUTH_MANAGER = AuthManager

