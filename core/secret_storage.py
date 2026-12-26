"""
secret_storage.py

Fernet-based symmetric encryption for secrets stored in the SQLite DB and the JSON files of the data
folder. The key lives at `data/.app_key`, mode 0o600, generated on first use. `data/` is gitignored so
the key never ships with the repo.

Threat model: protects against SQLite-file exfiltration (stolen backup, leaked container layer,
sibling-tenant read). Does **not** protect against a process compromise — anyone who can read this
module's memory or the key file has plaintext.

Encrypted values carry an `enc:` prefix. Plaintext (legacy) values pass through `decrypt()` unchanged.

A key is only generated while nothing encrypted is stored. Otherwise a missing or damaged key file means
secrets that a new key could never read: `encrypt()` refuses, `key_report()` says so, and the user either
restores the file or gives those secrets up with `python -m core.secret_storage new-key`.
"""

import binascii
import base64
import logging
import os
import re
import sys
import time
import uuid
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.exc import DontWrapMixin

from core.platform_compat import safe_chmod
from src.constants import APP_KEY_FILE

logger = logging.getLogger(__name__)

_KEY_PATH = Path(APP_KEY_FILE)
_PREFIX = "enc:"
_TOKEN_IN_FILE = re.compile(rb"enc:(gAAAA[A-Za-z0-9_\-]+=*)")
_FERNET_VERSION = 0x80
_FERNET_MIN_BYTES = 73  # version, time, IV, one block, HMAC
_fernet: Fernet | None = None


class SecretKeyUnavailable(RuntimeError, DontWrapMixin):
    """Key file missing or damaged while encrypted secrets are stored."""


def _problem_text(what: str) -> str:
    return (f"The key file {_KEY_PATH.name} in the data folder {what}, so stored passwords and API keys cannot be "
            f"read and new ones cannot be saved. Restore {_KEY_PATH.name} from a backup. If it is lost, run "
            "`python -m core.secret_storage new-key` in the app folder and enter the passwords and keys again.")


def _read_key() -> bytes | None:
    """Key bytes, None when there is no file; SecretKeyUnavailable when the file is no key."""
    try:
        key = _KEY_PATH.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise SecretKeyUnavailable(_problem_text(f"cannot be opened ({type(exc).__name__})")) from exc
    try:
        Fernet(key)
    except (ValueError, TypeError) as exc:
        raise SecretKeyUnavailable(_problem_text("is damaged")) from exc
    return key


def _write_new_key() -> bytes:
    """Create the key file whole and 0600; a key another process made first wins."""
    _KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = _KEY_PATH.with_name(f"{_KEY_PATH.name}.tmp.{uuid.uuid4().hex}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(Fernet.generate_key())
            fh.flush()
            os.fsync(fh.fileno())
        safe_chmod(tmp, 0o600)
        try:
            os.link(tmp, _KEY_PATH)
        except FileExistsError:
            pass
        except OSError:  # no hard links here
            if not _KEY_PATH.exists():
                os.replace(tmp, _KEY_PATH)
    finally:
        tmp.unlink(missing_ok=True)
    logger.info("Generated new app key at %s", _KEY_PATH)
    return _KEY_PATH.read_bytes()


def _load_or_create_key() -> bytes:
    key = _read_key()
    if key is not None:
        return key
    if next(stored_tokens(), None) is not None:
        raise SecretKeyUnavailable(_problem_text("is missing"))
    return _write_new_key()


def _get_fernet(*, create: bool = True) -> Fernet:
    global _fernet
    if _fernet is None:
        key = _load_or_create_key() if create else _read_key()
        if key is None:
            raise SecretKeyUnavailable(_problem_text("is missing"))
        _fernet = Fernet(key)
    return _fernet


def _is_token(text: str) -> bool:
    try:
        raw = base64.b64decode(text.encode("ascii"), altchars=b"-_", validate=True)
    except (ValueError, binascii.Error):
        return False
    return len(raw) >= _FERNET_MIN_BYTES and raw[0] == _FERNET_VERSION


def encrypt(plaintext: str) -> str:
    """Encrypt a string. Empty input passes through; so does a value already encrypted with our key.
    Raises SecretKeyUnavailable while the key is lost."""
    if not plaintext:
        return plaintext or ""
    fernet = _get_fernet()
    if is_encrypted(plaintext):
        try:
            fernet.decrypt(plaintext[len(_PREFIX):].encode("ascii"))
            return plaintext
        except InvalidToken:
            pass
    token = fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")
    return _PREFIX + token


def decrypt(value: str) -> str:
    """Decrypt an encrypted value. Plaintext (legacy) passes through unchanged. Returns "" on decryption
    failure so a corrupt or rotated-key row degrades to "unconfigured" rather than 500."""
    if not value:
        return value or ""
    if not is_encrypted(value):
        return value
    try:
        return _get_fernet(create=False).decrypt(value[len(_PREFIX):].encode("ascii")).decode("utf-8")
    except InvalidToken:
        logger.error("Failed to decrypt stored secret — wrong key or corrupt token")
        return ""
    except Exception as e:
        logger.error(f"Decrypt failure: {e}")
        return ""


def is_encrypted(value: str) -> bool:
    """``enc:`` plus the shape of a Fernet token, whatever key made it."""
    return bool(value) and value.startswith(_PREFIX) and _is_token(value[len(_PREFIX):])


def _stored_columns():
    """(table, column) of the database holding encrypted values."""
    from core.database import Base, EncryptedText
    for table in Base.metadata.tables.values():
        for col in table.columns:
            if isinstance(col.type, EncryptedText) or (table.name, col.name) in _PLAIN_TYPED_COLUMNS:
                yield table.name, col.name


_PLAIN_TYPED_COLUMNS = {("email_accounts", name) for name in (
    "imap_password", "smtp_password", "oauth_access_token", "oauth_refresh_token")}


def stored_tokens():
    """(where, token) of every encrypted value in the database and the data folder's JSON files."""
    from core.database import engine
    from sqlalchemy import inspect, text
    tables: dict[str, set] = {}
    with engine.connect() as conn:
        inspector = inspect(conn)
        names = set(inspector.get_table_names())
        for table, column in _stored_columns():
            if table not in names:
                continue
            if table not in tables:
                tables[table] = {c["name"] for c in inspector.get_columns(table)}
            if column not in tables[table]:
                continue
            for (value,) in conn.execute(text(f"SELECT {column} FROM {table} WHERE {column} LIKE 'enc:%'")):
                if is_encrypted(value):
                    yield table, value[len(_PREFIX):]
    for path in sorted(_KEY_PATH.parent.glob("*.json")):
        try:
            data = path.read_bytes()
        except OSError:
            continue
        for match in _TOKEN_IN_FILE.finditer(data):
            token = match.group(1).decode("ascii")
            if _is_token(token):
                yield path.name, token


def key_report() -> dict:
    """{"ok", "total", "unreadable", "where", "detail"}: does the key read what is stored?"""
    found = list(stored_tokens())
    try:
        key = _read_key()
        problem = _problem_text("is missing") if key is None and found else None
    except SecretKeyUnavailable as exc:
        key, problem = None, str(exc)
    if problem:
        return {"ok": False, "total": len(found), "unreadable": len(found),
                "where": sorted({w for w, _ in found}), "detail": problem}
    bad = []
    if found:
        fernet = Fernet(key)
        for where, token in found:
            try:
                fernet.decrypt(token.encode("ascii"))
            except InvalidToken:
                bad.append(where)
    if bad:
        detail = (f"{len(bad)} of {len(found)} stored passwords and API keys were encrypted with another key file "
                  f"and cannot be read (in: {', '.join(sorted(set(bad)))}). Put the {_KEY_PATH.name} that belongs "
                  "to them back into the data folder and restart, or enter them again.")
    else:
        detail = f"{len(found)} stored passwords and API keys can be read." if found else "No stored secrets yet."
    return {"ok": not bad, "total": len(found), "unreadable": len(bad), "where": sorted(set(bad)), "detail": detail}


def check_key_at_start() -> None:
    """Startup log line for a missing, damaged or wrong key."""
    try:
        report = key_report()
    except Exception:
        logger.warning("Stored secrets were not checked", exc_info=True)
        return
    if not report["ok"]:
        logger.error("%s Key file: %s", report["detail"], _KEY_PATH)


def replace_key() -> str:
    """Give up what the current key cannot read: a new key, any old file kept next to it. Returns its name or ""."""
    kept = ""
    owner = _KEY_PATH.parent.stat()
    if _KEY_PATH.exists():
        aside = _KEY_PATH.with_name(f"{_KEY_PATH.name}.old-{time.strftime('%Y%m%d-%H%M%S')}")
        os.replace(_KEY_PATH, aside)
        kept = aside.name
    _write_new_key()
    if hasattr(os, "geteuid") and os.geteuid() == 0:  # run as root in the container
        os.chown(_KEY_PATH, owner.st_uid, owner.st_gid)
    return kept


def secret_header(name) -> bool:
    """Header name carrying a credential (``SECRET_HEADER_MARKS`` in its lower-cased name)."""
    from src.constants import SECRET_HEADER_MARKS
    low = str(name or "").strip().lower()
    return bool(low) and any(mark in low for mark in SECRET_HEADER_MARKS)


def public_headers(headers) -> dict:
    """``headers`` without credential headers; JSON text accepted; anything else = {}."""
    if isinstance(headers, str):
        import json
        for _ in range(3):
            try:
                headers = json.loads(headers)
            except (TypeError, ValueError):
                return {}
            if not isinstance(headers, str):
                break
    if not isinstance(headers, dict):
        return {}
    return {str(k): v for k, v in headers.items() if not secret_header(k)}


def redact_headers(headers) -> dict:
    """``headers`` for display / export: credential values replaced by ``[redacted]``."""
    if not isinstance(headers, dict):
        return {}
    return {str(k): ("[redacted]" if secret_header(k) else v) for k, v in headers.items()}


def _main(argv: list) -> int:
    if argv != ["new-key"]:
        print("Usage: python -m core.secret_storage new-key")
        return 2
    report = key_report()
    if report["ok"]:
        print(f"Nothing to do: {report['detail']}")
        return 0
    if report["unreadable"] < report["total"]:
        print(f"Not replaced: the current key still reads some secrets. {report['detail']}")
        return 1
    kept = replace_key()
    print("New key written." + (f" The old file is kept as {kept}." if kept else ""))
    print("Restart Outis, then enter the stored passwords and API keys again.")
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
