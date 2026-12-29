"""Data export / backup zip and its import.

Secrets redacted (passphrase -> ``secrets.enc``). Zip signed by this install restored as-is;
foreign zip: markdown only, untrusted, under ``Inbox/<name>/``.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import logging
import os
import re
import shutil
import sqlite3
import stat
import time
import uuid
import zipfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Tuple

from core import archive_guard
from src import constants as C
from src.data import registry as reg

logger = logging.getLogger(__name__)

MANIFEST = "manifest.json"
SIGNATURE = "manifest.sig"
SECRETS = "secrets.enc"
KEYVAULT_SECRETS_STORE = "keyvault:KEYVAULT_DIR"
HISTORY_ROWS = "history/rows.jsonl"
VECTORS = "vectors"
_SQLITE_MAGIC = b"SQLite format 3\x00"
_SIGN_CONTEXT = b"outis-data-archive-v1"
_CHUNK = 1024 * 1024
_ROW_LIMIT_KEY = "DATA_IMPORT_MAX_TABLE_ROWS"
MODES = ("replace", "merge")


class ArchiveError(Exception):
    """Zip can't be made or read (user-facing)."""


def _c():
    from src import constants
    return constants


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def _raw_db():
    """Raw DBAPI connection, foreign keys off."""
    import core.database as database
    raw = database.engine.raw_connection()
    try:
        cur = raw.cursor()
        try:
            cur.execute("PRAGMA foreign_keys=OFF")
        except Exception:
            pass
        yield raw
    finally:
        try:
            raw.rollback()
        except Exception:
            pass
        try:
            raw.cursor().execute("PRAGMA foreign_keys=ON")
        except Exception:
            pass
        raw.close()


def existing_tables(raw) -> set:
    rows = raw.cursor().execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    return {r[0] for r in rows}


def _columns(raw, table: str) -> Tuple[List[str], List[str]]:
    """(columns, primary key columns) of table."""
    rows = raw.cursor().execute(f'PRAGMA table_info("{table}")').fetchall()
    cols = [r[1] for r in rows]
    pk = [r[1] for r in sorted((r for r in rows if r[5]), key=lambda r: r[5])]
    return cols, pk


def _enc(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"$b": base64.b64encode(bytes(value)).decode("ascii")}
    return value


def _dec(value: Any) -> Any:
    if isinstance(value, dict) and set(value) == {"$b"}:
        return base64.b64decode(value["$b"])
    return value


# ── secrets ───────────────────────────────────────────────────────────────

def _is_secret_key(name: Any) -> bool:
    from src.settings.scrub import is_secret_key
    return isinstance(name, str) and is_secret_key(name)


def _app_encrypted(value: Any) -> bool:
    return isinstance(value, str) and value.startswith("enc:")


def _plain_secret(value: str) -> Dict[str, Any]:
    """Secret for secrets.enc; app-encrypted values re-encrypted on import."""
    if _app_encrypted(value):
        from core import secret_storage
        return {"v": secret_storage.decrypt(value), "enc": True}
    return {"v": value, "enc": False}


def _restore_secret(item: Dict[str, Any]) -> str:
    value = str(item.get("v") or "")
    if item.get("enc") and value:
        from core import secret_storage
        return secret_storage.encrypt(value)
    return value


def _redact(obj: Any, loc: List[Any], found: List[Tuple[List[Any], Any]], key: Any = None) -> Any:
    """Deep-blank secret-shaped values; ``found`` gets (location, original)."""
    if isinstance(obj, dict):
        return {k: _redact(v, loc + [k], found, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact(v, loc + [i], found, key) for i, v in enumerate(obj)]
    if isinstance(obj, str) and obj and (_is_secret_key(key) or _app_encrypted(obj)):
        found.append((loc, obj))
        return ""
    return obj


def _get_at(obj: Any, loc: List[Any]) -> Any:
    for part in loc:
        if isinstance(obj, dict) and isinstance(part, str):
            obj = obj.get(part)
        elif isinstance(obj, list) and isinstance(part, int) and 0 <= part < len(obj):
            obj = obj[part]
        else:
            return None
    return obj


def _set_at(obj: Any, loc: List[Any], value: Any) -> bool:
    if not loc:
        return False
    parent = _get_at(obj, loc[:-1])
    last = loc[-1]
    if isinstance(parent, dict) and isinstance(last, str):
        parent[last] = value
        return True
    if isinstance(parent, list) and isinstance(last, int) and 0 <= last < len(parent):
        parent[last] = value
        return True
    return False


def _fernet(passphrase: str, salt: bytes, iterations: int):
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations)
    return Fernet(base64.urlsafe_b64encode(kdf.derive(passphrase.encode("utf-8"))))


def encrypt_secrets(payload: Dict[str, Any], passphrase: str) -> bytes:
    iterations = int(_c().DATA_SECRETS_KDF_ITERATIONS)
    salt = os.urandom(16)
    token = _fernet(passphrase, salt, iterations).encrypt(json.dumps(payload).encode("utf-8"))
    return json.dumps({"kdf": "pbkdf2-sha256", "iterations": iterations,
                       "salt": base64.b64encode(salt).decode("ascii"),
                       "token": token.decode("ascii")}).encode("utf-8")


def decrypt_secrets(data: bytes, passphrase: str) -> Dict[str, Any]:
    from cryptography.fernet import InvalidToken
    try:
        box = json.loads(data.decode("utf-8"))
        iterations = int(box["iterations"])
        if box.get("kdf") != "pbkdf2-sha256" or not 100_000 <= iterations <= 10_000_000:
            raise ValueError("unknown key derivation")
        f = _fernet(passphrase, base64.b64decode(box["salt"]), iterations)
        out = json.loads(f.decrypt(box["token"].encode("ascii")).decode("utf-8"))
    except InvalidToken:
        raise ArchiveError("Wrong passphrase for the secrets in this file.")
    except (ValueError, KeyError, TypeError) as exc:
        raise ArchiveError(f"The secrets in this file can't be read ({exc}).")
    if not isinstance(out, dict):
        raise ArchiveError("The secrets in this file can't be read.")
    return out


# ── signing ───────────────────────────────────────────────────────────────

def _sign_key() -> bytes:
    from core import secret_storage
    return hmac.new(secret_storage._load_or_create_key(), _SIGN_CONTEXT, hashlib.sha256).digest()


def sign(manifest_bytes: bytes) -> str:
    return hmac.new(_sign_key(), manifest_bytes, hashlib.sha256).hexdigest()


def verify(manifest_bytes: bytes, signature: str) -> bool:
    try:
        return hmac.compare_digest(sign(manifest_bytes), str(signature or "").strip())
    except Exception:
        return False


# ── writing ───────────────────────────────────────────────────────────────

class _Writer:
    """Zip writer hashing every entry for manifest."""

    def __init__(self, target):
        # ``target`` may be open fd; path never reopened.
        self._fh = None if isinstance(target, (str, os.PathLike)) else target
        self.zf = zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True)
        self.entries: Dict[str, Dict[str, Any]] = {}

    @contextmanager
    def open(self, name: str):
        if name in self.entries:
            raise ArchiveError(f"duplicate entry {name}")
        digest = hashlib.sha256()
        size = [0]
        with self.zf.open(name, "w", force_zip64=True) as raw:
            def write(data: bytes) -> None:
                digest.update(data)
                size[0] += len(data)
                raw.write(data)
            yield write
        self.entries[name] = {"sha256": digest.hexdigest(), "size": size[0]}

    def add_bytes(self, name: str, data: bytes) -> None:
        with self.open(name) as write:
            write(data)

    def add_file(self, name: str, path: Path) -> None:
        with self.open(name) as write, open(path, "rb") as fh:
            while True:
                chunk = fh.read(_CHUNK)
                if not chunk:
                    break
                write(chunk)

    def close(self) -> None:
        try:
            self.zf.close()
        finally:
            if self._fh is not None and not self._fh.closed:
                try:
                    os.fchmod(self._fh.fileno(), 0o600)
                finally:
                    self._fh.close()


def _walk_files(root: Path) -> Iterator[Tuple[str, Path]]:
    """Regular files under ``root`` (no symlinks) as (posix rel, path)."""
    for dirpath, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(dirpath, d)))
        for f in sorted(files):
            path = Path(dirpath) / f
            try:
                if path.is_symlink() or not path.is_file() or f.endswith(".tmp"):
                    continue
            except OSError:
                continue
            yield path.relative_to(root).as_posix(), path


_SQLITE_SIDE = ("-wal", "-shm", "-journal")


def _is_sqlite(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(len(_SQLITE_MAGIC)) == _SQLITE_MAGIC
    except OSError:
        return False


def _add_db_or_file(w: "_Writer", name: str, path: Path) -> None:
    """A live SQLite file goes in as a consistent, vacuumed copy (backup API: committed WAL pages included, free
    pages dropped); any other file as is."""
    import tempfile
    if not _is_sqlite(path):
        w.add_file(name, path)
        return
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "copy.db"
        s_conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
        d_conn = sqlite3.connect(str(copy))
        try:
            s_conn.backup(d_conn)
            d_conn.execute("VACUUM")
        finally:
            s_conn.close()
            d_conn.close()
        w.add_file(name, copy)


def _prefs_without_sync_keys(data: Dict[str, Any]) -> Dict[str, Any]:
    """user_prefs.json minus TickTick token / cursor keys."""
    from src.data.owner_data import TICKTICK_PREF_KEYS
    out = {k: v for k, v in data.items() if k not in TICKTICK_PREF_KEYS}
    users = out.get("_users")
    if isinstance(users, dict):
        out["_users"] = {u: ({k: v for k, v in slot.items() if k not in TICKTICK_PREF_KEYS}
                             if isinstance(slot, dict) else slot) for u, slot in users.items()}
    return out


def _export_json_file(w: _Writer, name: str, const: str, path: Path, redacted: Dict[str, list],
                      secrets: Dict[str, list]) -> None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        w.add_file(name, path)
        return
    prefs = const == "USER_PREFS_FILE" and isinstance(data, dict)
    if prefs:
        data = _prefs_without_sync_keys(data)
    found: List[Tuple[List[Any], Any]] = []
    data = _redact(data, [], found)
    store = f"file:{const}"
    if found:
        redacted[store] = [loc for loc, _v in found]
        secrets[store] = [{"loc": loc, **_plain_secret(v)} for loc, v in found]
    if not found and not prefs:
        w.add_file(name, path)
        return
    w.add_bytes(name, json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))


def _mcp_secret_paths(col: str, parsed: Any, value: str) -> Optional[List[List[Any]]]:
    """Secret places in ``mcp_servers`` row key matcher misses. None = not this case."""
    if col == "env" and isinstance(parsed, dict):
        return [[k] for k, v in parsed.items() if isinstance(v, str) and v]
    if col == "args" and isinstance(parsed, list):
        out: List[List[Any]] = []
        for i, item in enumerate(parsed):
            if not isinstance(item, str) or not item.startswith("-"):
                continue
            flag, eq, val = item.partition("=")
            if not _is_secret_key(flag.lstrip("-")):
                continue
            if eq:
                if val:
                    out.append([i])
            elif i + 1 < len(parsed) and isinstance(parsed[i + 1], str) and parsed[i + 1]:
                out.append([i + 1])
        return out
    if col == "url":
        from urllib.parse import parse_qsl, urlsplit
        try:
            query = parse_qsl(urlsplit(value).query, keep_blank_values=False)
        except ValueError:
            return None
        return [[]] if any(_is_secret_key(k) for k, _v in query) else None
    return None


def _export_table(w: _Writer, raw, area_id: str, table: str, redacted: Dict[str, list],
                  secrets: Dict[str, list]) -> int:
    cols, pk = _columns(raw, table)
    name = f"areas/{area_id}/tables/{table}.jsonl"
    store = f"table:{table}"
    locs: list = []
    vals: list = []
    count = 0
    quoted = ", ".join(f'"{c}"' for c in cols)
    with w.open(name) as write:
        write((json.dumps({"table": table, "columns": cols, "pk": pk}) + "\n").encode("utf-8"))
        scope, scope_args = reg.row_scope(table, area_id)
        for row in raw.cursor().execute(f'SELECT {quoted} FROM "{table}" WHERE {scope}', scope_args):
            row = list(row)
            pk_key = json.dumps([row[cols.index(p)] for p in pk]) if pk else None
            for i, col in enumerate(cols):
                value = row[i]
                if not isinstance(value, str) or not value:
                    continue
                found: List[Tuple[List[Any], Any]] = []
                mcp_paths = None
                if table == "mcp_servers" and col in ("env", "args", "url") \
                        and not (_is_secret_key(col) or _app_encrypted(value)):
                    try:
                        parsed_mcp = json.loads(value) if col != "url" else None
                    except ValueError:
                        parsed_mcp = None
                    mcp_paths = _mcp_secret_paths(col, parsed_mcp, value)
                if _is_secret_key(col) or _app_encrypted(value) or mcp_paths == [[]]:
                    found.append(([], value))
                    row[i] = ""
                elif mcp_paths:
                    cleaned = _redact(parsed_mcp, [], found)
                    for path in mcp_paths:
                        original = _get_at(parsed_mcp, path)
                        if isinstance(original, str) and original and _get_at(cleaned, path):
                            found.append((path, original))
                            _set_at(cleaned, path, "")
                    if found:
                        row[i] = json.dumps(cleaned, ensure_ascii=False)
                elif value[:1] in "{[":
                    try:
                        parsed = json.loads(value)
                    except ValueError:
                        parsed = None
                    if isinstance(parsed, (dict, list)):
                        cleaned = _redact(parsed, [], found)
                        if found:
                            row[i] = json.dumps(cleaned, ensure_ascii=False)
                if found and pk_key is not None:
                    for loc, v in found:
                        locs.append([pk_key, col, *loc])
                        vals.append({"loc": [pk_key, col, *loc], **_plain_secret(v)})
            write((json.dumps([_enc(v) for v in row], ensure_ascii=False) + "\n").encode("utf-8"))
            count += 1
    if locs:
        redacted[store] = locs
        secrets[store] = vals
    return count


def _export_vectors(w: "_Writer", say: Callable[[str], None]) -> List[str]:
    """Copy local vector stores into ``vectors/``; SQLite via backup API."""
    done: List[str] = []
    for const in reg.VECTOR_PATHS:
        root = Path(reg.path_of(const))
        if not root.is_dir():
            continue
        say(f"Vectors: {const}")
        files = [(rel, f) for rel, f in _walk_files(root) if not rel.endswith(_SQLITE_SIDE)]
        if not files:
            continue
        for rel, f in files:
            _add_db_or_file(w, f"{VECTORS}/{const}/{rel}", f)
        done.append(const)
    return done


def _history_db() -> Path:
    return Path(_c().VAULT_HISTORY_DIR) / "history.db"


def _history_rows(owner_dirs: Iterable[str], cats: Iterable[str]) -> List[Dict[str, Any]]:
    """History rows of pages whose latest path is in ``cats``."""
    path = _history_db()
    if not path.is_file():
        return []
    wanted_dirs, wanted_cats = set(owner_dirs), set(cats)
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM vault_versions ORDER BY id")]
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    latest: Dict[Tuple[str, str], str] = {}
    for r in rows:
        where = r.get("path") or r.get("prev_path")
        if where:
            latest[(r["owner_dir"], r["page_id"])] = where
    return [r for r in rows if r["owner_dir"] in wanted_dirs
            and reg.vault_category(latest.get((r["owner_dir"], r["page_id"]), "")) in wanted_cats]


def estimate_size(area_ids: Iterable[str]) -> int:
    """Rough uncompressed export bytes."""
    total = 0
    chosen = reg.areas(area_ids)
    for a in chosen:
        for const in a.paths:
            p = Path(reg.path_of(const))
            if p.is_file():
                total += p.stat().st_size
            elif p.is_dir():
                total += sum(f.stat().st_size for _r, f in _walk_files(p))
    cats = set(reg.vault_categories_of(a.id for a in chosen))
    if cats:
        from src.vault import store as vs
        for _owner, root in vs.known_owner_roots():
            total += sum(f.stat().st_size for _r, f in _walk_files(root))
        hist = Path(_c().VAULT_HISTORY_DIR)
        if hist.is_dir():
            total += sum(f.stat().st_size for _r, f in _walk_files(hist))
    if any(a.tables for a in chosen):
        try:
            total += os.path.getsize(_c().APP_DB)
        except OSError:
            pass
    return total


def check_free_space(dest_dir: str, area_ids: Iterable[str]) -> None:
    need = estimate_size(area_ids) + int(_c().DATA_BACKUP_FREE_MARGIN_BYTES)
    os.makedirs(dest_dir, exist_ok=True)
    free = shutil.disk_usage(dest_dir).free
    if free < need:
        raise ArchiveError(f"Not enough free disk space for the backup: about {need // 2**20} MB needed, "
                           f"{free // 2**20} MB free.")


def _table_digest(raw, table: str) -> List[Any]:
    """Row count + sha256 over rows, for tables without updated_at."""
    digest = hashlib.sha256()
    count = 0
    cur = raw.cursor()
    try:
        rows = cur.execute(f'SELECT * FROM "{table}" ORDER BY rowid')
    except sqlite3.OperationalError:
        rows = cur.execute(f'SELECT * FROM "{table}" ORDER BY 1')
    for row in rows:
        count += 1
        digest.update(repr(tuple(row)).encode("utf-8", "surrogatepass"))
        digest.update(b"\n")
    return [count, digest.hexdigest()]


def fingerprint(area_ids: Iterable[str]) -> Dict[str, Any]:
    """Cheap area summary for change detection."""
    out: Dict[str, Any] = {}
    chosen = reg.areas(area_ids)
    with _raw_db() as raw:
        have = existing_tables(raw)
        for a in chosen:
            for t in a.tables:
                if t not in have:
                    continue
                cols, _pk = _columns(raw, t)
                if "updated_at" in cols:
                    out[f"t:{t}"] = list(raw.cursor().execute(
                        f'SELECT COUNT(*), MAX(updated_at) FROM "{t}"').fetchone())
                else:
                    out[f"t:{t}"] = _table_digest(raw, t)
    for a in chosen:
        for const in a.paths:
            p = Path(reg.path_of(const))
            files = [p] if p.is_file() else [f for _r, f in _walk_files(p)] if p.is_dir() else []
            sts = [f.stat() for f in files]
            out[f"p:{const}"] = [len(sts), sum(s.st_size for s in sts), max((s.st_mtime_ns for s in sts), default=0)]
    if reg.vault_categories_of(a.id for a in chosen):
        from src.vault import store as vs
        sts = [f.stat() for _o, root in vs.known_owner_roots() for _r, f in _walk_files(root)]
        out["vault"] = [len(sts), sum(s.st_size for s in sts), max((s.st_mtime_ns for s in sts), default=0)]
    return out


def write_archive(dest: str, *, area_ids: Iterable[str], user: Optional[str], kind: str = "export",
                  passphrase: Optional[str] = None,
                  progress: Optional[Callable[[str], None]] = None,
                  include_vectors: bool = False) -> Dict[str, Any]:
    """Write zip to ``dest`` (0600); return manifest. ``include_vectors``."""
    from src.vault import store as vs
    chosen = reg.areas(area_ids)
    if not chosen:
        raise ArchiveError("Pick at least one area.")
    say = progress or (lambda _m: None)
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    # Never follow planted symlink.
    fd = os.open(dest, os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    w = _Writer(os.fdopen(fd, "w+b"))
    redacted: Dict[str, list] = {}
    secrets: Dict[str, list] = {}
    counts: Dict[str, Dict[str, Any]] = {}
    owners: Dict[str, Any] = {}
    fp = fingerprint(a.id for a in chosen)
    try:
        with _raw_db() as raw:
            raw.cursor().execute("BEGIN")
            have = existing_tables(raw)
            for a in chosen:
                n: Dict[str, Any] = {"tables": {}, "files": 0, "pages": 0}
                for t in reg.tables_of(a):
                    if t in have:
                        say(f"{a.label}: {t}")
                        n["tables"][t] = _export_table(w, raw, a.id, t, redacted, secrets)
                counts[a.id] = n
        for a in chosen:
            n = counts[a.id]
            for const in a.paths:
                p = Path(reg.path_of(const))
                base = f"areas/{a.id}/files/{const}"
                if p.is_file():
                    if p.suffix == ".json":
                        _export_json_file(w, base, const, p, redacted, secrets)
                    else:
                        _add_db_or_file(w, base, p)
                    n["files"] += 1
                elif p.is_dir():
                    say(f"{a.label}: files")
                    for rel, f in _walk_files(p):
                        if rel.endswith(_SQLITE_SIDE):
                            continue
                        _add_db_or_file(w, f"{base}/{rel}", f)
                        n["files"] += 1
        cats_all = set(reg.vault_categories_of(a.id for a in chosen))
        if cats_all:
            say("Wiki pages")
            for owner, root in vs.known_owner_roots():
                odir = vs.owner_dir_name(owner)
                owners[odir] = owner
                from src.vault.export import _walk
                for rel, path, _st in _walk(root):
                    cat = reg.vault_category(rel)
                    for a in chosen:
                        if cat in a.vault:
                            w.add_file(f"areas/{a.id}/vault/{odir}/{rel}", path)
                            if rel.lower().endswith(".md"):
                                counts[a.id]["pages"] += 1
                            break
            say("Wiki history")
            rows = _history_rows(owners.keys(), cats_all)
            blobs = set()
            with w.open(HISTORY_ROWS) as write:
                for r in rows:
                    write((json.dumps(r, ensure_ascii=False) + "\n").encode("utf-8"))
                    if r.get("blob"):
                        blobs.add((r["owner_dir"], r["page_id"], r["blob"]))
            from src.vault import history as vault_history
            for odir, pid, blob in sorted(blobs):
                f = vault_history._blob_dir(odir, pid) / blob
                if f.is_file() and not f.is_symlink():
                    w.add_file(f"history/blobs/{vault_history._dir_part(odir)}/{vault_history._dir_part(pid)}/{blob}", f)
            counts["_history"] = {"rows": len(rows), "blobs": len(blobs)}
        vectors = _export_vectors(w, say) if include_vectors else []
        if passphrase and any("KEYVAULT_DIR" in a.paths for a in chosen):
            from src.trust.keyvault import store as keyvault
            vault_values = keyvault.export_values()
            if vault_values:
                secrets[KEYVAULT_SECRETS_STORE] = [{"loc": ["keyvault"], "v": vault_values}]
        has_secrets = bool(passphrase) and bool(secrets)
        if has_secrets:
            w.add_bytes(SECRETS, encrypt_secrets(secrets, passphrase or ""))
        manifest = {
            "format": _c().DATA_EXPORT_FORMAT, "version": _c().DATA_EXPORT_VERSION, "app": "Outis",
            "kind": kind, "created_at": _now_iso(), "created_by": user or "",
            "areas": [a.id for a in chosen], "owners": owners, "counts": counts,
            "redacted": redacted, "secrets": "encrypted" if has_secrets else "none",
            "fingerprint": fp, "entries": w.entries,
        }
        if vectors:
            manifest["vectors"] = vectors
        body = json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=1).encode("utf-8")
        w.zf.writestr(MANIFEST, body)
        w.zf.writestr(SIGNATURE, sign(body))
    except BaseException:
        w.close()
        try:
            os.remove(dest)
        except OSError:
            pass
        raise
    w.close()
    return manifest


# ── reading ───────────────────────────────────────────────────────────────

_safe_name = archive_guard.safe_name
bomb_entry = archive_guard.bomb_entry


def _check_zip(zf: zipfile.ZipFile) -> List[zipfile.ZipInfo]:
    c = _c()
    infos = zf.infolist()
    if len(infos) > c.DATA_IMPORT_MAX_FILES:
        raise ArchiveError(f"Too many files in the zip (more than {c.DATA_IMPORT_MAX_FILES}).")
    total = 0
    seen = set()
    for info in infos:
        name = info.filename
        if name in seen:
            raise ArchiveError(f"Duplicate entry in the zip: {name}")
        seen.add(name)
        if not _safe_name(name):
            raise ArchiveError(f"Unsafe file name in the zip: {name[:120]!r}")
        mode = (info.external_attr >> 16) & 0o170000
        if mode and mode not in (stat.S_IFREG, stat.S_IFDIR):
            raise ArchiveError(f"Links and special files are not allowed in the zip: {name[:120]}")
        if info.file_size > c.DATA_IMPORT_MAX_ENTRY_BYTES:
            raise ArchiveError(f"A file in the zip is too large: {name[:120]}")
        if bomb_entry(info):
            raise ArchiveError(f"A file in the zip is compressed suspiciously well: {name[:120]}")
        total += info.file_size
        if total > c.DATA_IMPORT_MAX_BYTES:
            raise ArchiveError("The zip is too large once unpacked.")
    return infos


_MANIFEST_KEYS = {"format": str, "version": int, "kind": str, "created_at": str, "areas": list,
                  "owners": dict, "counts": dict, "redacted": dict, "secrets": str, "entries": dict}


def _check_manifest(m: Any) -> Dict[str, Any]:
    c = _c()
    if not isinstance(m, dict):
        raise ArchiveError("The manifest is not an object.")
    for key, typ in _MANIFEST_KEYS.items():
        if not isinstance(m.get(key), typ):
            raise ArchiveError(f"The manifest has no valid {key!r}.")
    if m["format"] != c.DATA_EXPORT_FORMAT:
        raise ArchiveError("This zip is not an Outis data export.")
    if m["version"] > c.DATA_EXPORT_VERSION or m["version"] < 1:
        raise ArchiveError(f"This export is format version {m['version']}; this Outis reads up to "
                           f"{c.DATA_EXPORT_VERSION}. Update Outis first.")
    if any(a not in reg.AREA_IDS for a in m["areas"]):
        raise ArchiveError("The manifest names an unknown area.")
    for odir, owner in m["owners"].items():
        from src.vault import store as vs
        if owner is not None and not isinstance(owner, str):
            raise ArchiveError("The manifest has an invalid owner.")
        if vs.owner_dir_name(owner) != odir:
            raise ArchiveError("The manifest's owner folders don't match their owners.")
    for name, meta in m["entries"].items():
        if not _safe_name(name) or not isinstance(meta, dict) or not isinstance(meta.get("sha256"), str) \
                or not isinstance(meta.get("size"), int):
            raise ArchiveError("The manifest's file list is invalid.")
    return m


def _allowed_entry(name: str, manifest: Dict[str, Any]) -> bool:
    if name in (MANIFEST, SIGNATURE, SECRETS, HISTORY_ROWS) or name.endswith("/"):
        return True
    parts = name.split("/")
    if parts[0] == "history":
        return len(parts) == 5 and parts[1] == "blobs"
    if parts[0] == VECTORS:
        listed = manifest.get("vectors")
        return len(parts) >= 3 and isinstance(listed, list) and parts[1] in listed \
            and parts[1] in reg.VECTOR_PATHS
    if parts[0] != "areas" or len(parts) < 4 or parts[1] not in manifest["areas"]:
        return False
    a = reg.area(parts[1])
    if parts[2] == "tables":
        return len(parts) == 4 and parts[3].endswith(".jsonl") and parts[3][:-6] in reg.tables_of(a)
    if parts[2] == "files":
        return parts[3] in a.paths
    if parts[2] == "vault":
        return len(parts) >= 5 and bool(parts[-1]) and bool(a.vault) and parts[3] in manifest["owners"]
    return False


class Archive:
    """Opened, checked zip. ``trusted``: signed by this install."""

    def __init__(self, path: str):
        self.path = path
        try:
            self.zf = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, OSError) as exc:
            raise ArchiveError(f"Not a readable zip file ({exc}).")
        try:
            self.infos = _check_zip(self.zf)
            self.names = {i.filename for i in self.infos}
            self.manifest: Optional[Dict[str, Any]] = None
            self.trusted = False
            self.signed = False
            self._verified = False
            is_ours = False
            if MANIFEST in self.names:
                if self.zf.getinfo(MANIFEST).file_size > _c().DATA_IMPORT_MAX_MANIFEST_BYTES:
                    raise ArchiveError("The zip's manifest.json is too large.")
                body = self.zf.read(MANIFEST)
                try:
                    data = json.loads(body.decode("utf-8"))
                except ValueError:
                    data = None
                is_ours = isinstance(data, dict) and data.get("format") == _c().DATA_EXPORT_FORMAT
            if MANIFEST in self.names and is_ours:
                self.manifest = _check_manifest(data)
                self.signed = SIGNATURE in self.names
                self.trusted = (self.signed and self.zf.getinfo(SIGNATURE).file_size <= 1024
                                and verify(body, self.zf.read(SIGNATURE).decode("ascii", "replace")))
                if self.trusted:
                    bad = [n for n in self.names if not _allowed_entry(n, self.manifest)]
                    if bad:
                        raise ArchiveError(f"Unexpected file in the zip: {bad[0][:120]}")
                    missing = [n for n in self.manifest["entries"] if n not in self.names]
                    if missing:
                        raise ArchiveError(f"The zip is incomplete: {missing[0][:120]} is missing.")
                    # Every file must be in signed list.
                    extra = sorted({n for n in self.names if not n.endswith("/")}
                                   - {MANIFEST, SIGNATURE} - set(self.manifest["entries"]))
                    if extra:
                        raise ArchiveError(f"Unexpected file in the zip: {extra[0][:120]} is not in the manifest.")
        except BaseException:
            self.zf.close()
            raise

    def close(self) -> None:
        self.zf.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    @contextmanager
    def open(self, name: str):
        """Read entry; hash checked at end."""
        meta = (self.manifest or {}).get("entries", {}).get(name) if self.trusted else None
        digest = hashlib.sha256()
        with self.zf.open(name) as raw:
            class _Reader(io.RawIOBase):
                def readable(self):
                    return True

                def readinto(self, b):
                    data = raw.read(len(b))
                    digest.update(data)
                    b[:len(data)] = data
                    return len(data)
            reader = io.BufferedReader(_Reader(), buffer_size=_CHUNK)
            yield reader
            while reader.read(_CHUNK):
                pass
        if meta is not None and digest.hexdigest() != meta["sha256"]:
            raise ArchiveError(f"{name} does not match the manifest (the zip was changed or is damaged).")

    def read(self, name: str) -> bytes:
        with self.open(name) as fh:
            return fh.read()

    def verify_all(self) -> None:
        """Check every entry's size and sha256 before writing."""
        if not self.trusted or self._verified:
            return
        infos = {i.filename: i for i in self.infos}
        for name, meta in self.manifest["entries"].items():
            info = infos.get(name)
            if info is None or info.file_size != meta["size"]:
                raise ArchiveError(f"{name[:120]} does not match the manifest (the zip was changed or is damaged).")
            digest = hashlib.sha256()
            with self.zf.open(name) as fh:
                while True:
                    chunk = fh.read(_CHUNK)
                    if not chunk:
                        break
                    digest.update(chunk)
            if digest.hexdigest() != meta["sha256"]:
                raise ArchiveError(f"{name[:120]} does not match the manifest (the zip was changed or is damaged).")
        self._verified = True

    def entries_under(self, prefix: str) -> List[str]:
        return sorted(n for n in self.names if n.startswith(prefix) and not n.endswith("/"))

    def areas(self) -> List[str]:
        if self.manifest is None:
            return []
        return [a for a in self.manifest["areas"] if a in reg.AREA_IDS]


def _confined(root: Path, rel: str) -> Path:
    from core.path_confinement import is_inside
    dest = (root / rel)
    if not is_inside(root, dest):
        raise ArchiveError(f"Unsafe path in the zip: {rel[:120]}")
    return dest


def _write_stream(dest: Path, src) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "wb") as out:
            shutil.copyfileobj(src, out, _CHUNK)
        os.replace(tmp, dest)
    finally:
        if tmp.exists():
            tmp.unlink()


def _remove(path: Path) -> None:
    try:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()
    except OSError as exc:
        logger.warning("Could not remove %s: %s", path, exc)


# ── preview (dry run) ─────────────────────────────────────────────────────

def _current_counts(a: reg.Area) -> Dict[str, Any]:
    from src.vault import store as vs
    out: Dict[str, Any] = {"tables": {}, "files": 0, "pages": 0}
    with _raw_db() as raw:
        have = existing_tables(raw)
        for t in reg.tables_of(a):
            if t in have:
                scope, scope_args = reg.row_scope(t, a.id)
                out["tables"][t] = raw.cursor().execute(f'SELECT COUNT(*) FROM "{t}" WHERE {scope}',
                                                        scope_args).fetchone()[0]
    for const in a.paths:
        p = Path(reg.path_of(const))
        out["files"] += 1 if p.is_file() else sum(1 for _ in _walk_files(p)) if p.is_dir() else 0
    if a.vault:
        from src.vault.export import _walk
        for _owner, root in vs.known_owner_roots():
            out["pages"] += sum(1 for rel, _p, _s in _walk(root)
                                if rel.lower().endswith(".md") and reg.vault_category(rel) in a.vault)
    return out


def _merge_conflicts(arc: Archive, a: reg.Area) -> int:
    """Incoming rows / files that already exist."""
    n = 0
    with _raw_db() as raw:
        have = existing_tables(raw)
        for t in reg.tables_of(a):
            name = f"areas/{a.id}/tables/{t}.jsonl"
            if name not in arc.names or t not in have:
                continue
            cur_cols, _ = _columns(raw, t)
            with arc.open(name) as fh:
                head = json.loads(fh.readline())
                pk = [p for p in head.get("pk") or [] if p in cur_cols]
                if not pk:
                    continue
                idx = [head["columns"].index(p) for p in pk]
                where = " AND ".join(f'"{p}" = ?' for p in pk)
                cur = raw.cursor()
                for line in fh:
                    row = json.loads(line)
                    if cur.execute(f'SELECT 1 FROM "{t}" WHERE {where} LIMIT 1',
                                   [_dec(row[i]) for i in idx]).fetchone():
                        n += 1
    for const in a.paths:
        base = f"areas/{a.id}/files/{const}"
        target = Path(reg.path_of(const))
        for name in arc.entries_under(base):
            rel = name[len(base) + 1:]
            if (target / rel if rel else target).exists():
                n += 1
    return n


def preview(arc: Archive, *, passphrase: Optional[str] = None) -> Dict[str, Any]:
    """Dry run: what import would do, per area."""
    if not arc.trusted:
        md = _foreign_markdown(arc)
        return {"trusted": False, "signed": arc.signed, "outis": arc.manifest is not None,
                "kind": (arc.manifest or {}).get("kind", "foreign"),
                "created_at": (arc.manifest or {}).get("created_at"),
                "areas": [], "inbox_pages": len(md),
                "note": ("Not signed by this Outis: only its markdown pages can be imported, as untrusted "
                         "pages in the wiki folder Inbox/.")}
    m = arc.manifest or {}
    secrets_ok = None
    if m.get("secrets") == "encrypted":
        if passphrase:
            try:
                decrypt_secrets(arc.read(SECRETS), passphrase)
                secrets_ok = True
            except ArchiveError:
                secrets_ok = False
    out = []
    for aid in arc.areas():
        a = reg.area(aid)
        inc = (m.get("counts") or {}).get(aid) or {}
        out.append({"id": aid, "label": a.label, "reset": a.reset, "incoming": inc,
                    "current": _current_counts(a), "merge_conflicts": _merge_conflicts(arc, a)})
    return {"trusted": True, "signed": True, "outis": True, "kind": m.get("kind"),
            "created_at": m.get("created_at"), "created_by": m.get("created_by"),
            "secrets": m.get("secrets"), "secrets_ok": secrets_ok,
            "history_rows": ((m.get("counts") or {}).get("_history") or {}).get("rows", 0), "areas": out}


# ── restore ───────────────────────────────────────────────────────────────

def _secret_values(arc: Archive, passphrase: Optional[str]) -> Dict[str, Dict[str, Any]]:
    """{store: {loc json: item}} from secrets.enc (empty without passphrase)."""
    if not passphrase or (arc.manifest or {}).get("secrets") != "encrypted" or SECRETS not in arc.names:
        return {}
    payload = decrypt_secrets(arc.read(SECRETS), passphrase)
    out: Dict[str, Dict[str, Any]] = {}
    for store, items in payload.items():
        if isinstance(items, list):
            out[store] = {json.dumps(i.get("loc")): i for i in items if isinstance(i, dict)}
    return out


def _restore_table(arc: Archive, raw, a: reg.Area, table: str, mode: str,
                   secret_vals: Dict[str, Dict[str, Any]]) -> int:
    name = f"areas/{a.id}/tables/{table}.jsonl"
    if name not in arc.names:
        return 0
    cur_cols, cur_pk = _columns(raw, table)
    if not cur_cols:
        return 0
    store = f"table:{table}"
    locs = [l for l in ((arc.manifest or {}).get("redacted") or {}).get(store, []) if isinstance(l, list) and len(l) >= 2]
    cur = raw.cursor()
    current: Dict[str, Any] = {}
    for loc in locs:
        pk_key, col, *path = loc
        if col not in cur_cols or not cur_pk:
            continue
        try:
            pk_vals = json.loads(pk_key)
        except (TypeError, ValueError):
            continue
        if len(pk_vals) != len(cur_pk):
            continue
        where = " AND ".join(f'"{p}" = ?' for p in cur_pk)
        row = cur.execute(f'SELECT "{col}" FROM "{table}" WHERE {where}', pk_vals).fetchone()
        if row is None or not row[0]:
            continue
        if path:
            try:
                current[json.dumps(loc)] = _get_at(json.loads(row[0]), path)
            except (TypeError, ValueError):
                continue
        else:
            current[json.dumps(loc)] = row[0]
    scope, scope_args = reg.row_scope(table, a.id)
    scoped = reg.scope_of(a.id, table)
    if mode == "replace":
        cur.execute(f'DELETE FROM "{table}" WHERE {scope}', scope_args)
    limit = int(getattr(_c(), _ROW_LIMIT_KEY))
    count = 0
    with arc.open(name) as fh:
        head = json.loads(fh.readline())
        cols = head.get("columns") if isinstance(head, dict) else None
        if not isinstance(cols, list) or head.get("table") != table:
            raise ArchiveError(f"{name} has no valid header.")
        keep = [i for i, col in enumerate(cols) if col in cur_cols]
        if not keep:
            return 0
        names = ", ".join(f'"{cols[i]}"' for i in keep)
        verb = "INSERT OR IGNORE" if mode == "merge" else "INSERT"
        sql = f'{verb} INTO "{table}" ({names}) VALUES ({", ".join("?" for _ in keep)})'
        batch: List[List[Any]] = []
        for line in fh:
            row = json.loads(line)
            if not isinstance(row, list) or len(row) != len(cols):
                raise ArchiveError(f"{name} has a malformed row.")
            if scoped and (scoped[0] not in cols or _dec(row[cols.index(scoped[0])]) not in scoped[1]):
                continue
            batch.append([_dec(row[i]) for i in keep])
            count += 1
            if count > limit:
                raise ArchiveError(f"{name} has more than {limit} rows.")
            if len(batch) >= 500:
                cur.executemany(sql, batch)
                batch = []
        if batch:
            cur.executemany(sql, batch)
    vals = secret_vals.get(store, {})
    for loc in locs:
        key = json.dumps(loc)
        item = vals.get(key)
        value = _restore_secret(item) if item else current.get(key)
        if not value or not cur_pk:
            continue
        pk_key, col, *path = loc
        if col not in cur_cols:
            continue
        pk_vals = json.loads(pk_key)
        where = " AND ".join(f'"{p}" = ?' for p in cur_pk)
        if path:
            row = cur.execute(f'SELECT "{col}" FROM "{table}" WHERE {where}', pk_vals).fetchone()
            if row is None or not row[0]:
                continue
            try:
                obj = json.loads(row[0])
            except ValueError:
                continue
            if _set_at(obj, path, value):
                cur.execute(f'UPDATE "{table}" SET "{col}" = ? WHERE {where}',
                            [json.dumps(obj, ensure_ascii=False), *pk_vals])
        else:
            cur.execute(f'UPDATE "{table}" SET "{col}" = ? WHERE {where}', [value, *pk_vals])
    return count


def _restore_json_file(arc: Archive, name: str, const: str, dest: Path, mode: str,
                       secret_vals: Dict[str, Dict[str, Any]]) -> None:
    if mode == "merge" and dest.exists():
        return
    store = f"file:{const}"
    locs = ((arc.manifest or {}).get("redacted") or {}).get(store, [])
    if not locs and const != "USER_PREFS_FILE":
        with arc.open(name) as fh:
            _write_stream(dest, fh)
        return
    try:
        data = json.loads(arc.read(name).decode("utf-8"))
    except ValueError:
        with arc.open(name) as fh:
            _write_stream(dest, fh)
        return
    current: Any = None
    if dest.is_file():
        try:
            current = json.loads(dest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            current = None
    vals = secret_vals.get(store, {})
    for loc in locs:
        if not isinstance(loc, list):
            continue
        item = vals.get(json.dumps(loc))
        value = _restore_secret(item) if item else _get_at(current, loc)
        if value:
            _set_at(data, loc, value)
    if const == "USER_PREFS_FILE" and isinstance(data, dict) and isinstance(current, dict):
        # TickTick token / cursor never exported: keep local.
        from src.data.owner_data import TICKTICK_PREF_KEYS
        for k in TICKTICK_PREF_KEYS:
            if k in current:
                data[k] = current[k]
        cur_users = current.get("_users") if isinstance(current.get("_users"), dict) else {}
        users = data.get("_users") if isinstance(data.get("_users"), dict) else None
        for u, slot in cur_users.items():
            if not isinstance(slot, dict):
                continue
            kept = {k: v for k, v in slot.items() if k in TICKTICK_PREF_KEYS}
            if kept:
                if users is None:
                    data["_users"] = users = {}
                users.setdefault(u, {}).update(kept)
    from core.atomic_io import atomic_write_json
    dest.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(str(dest), data, indent=2)


def _restore_paths(arc: Archive, a: reg.Area, mode: str, secret_vals: Dict[str, Dict[str, Any]]) -> int:
    n = 0
    for const in a.paths:
        base = f"areas/{a.id}/files/{const}"
        target = Path(reg.path_of(const))
        if base in arc.names:
            if target.suffix == ".json":
                _restore_json_file(arc, base, const, target, mode, secret_vals)
            elif mode == "replace" or not target.exists():
                with arc.open(base) as fh:
                    _write_stream(target, fh)
            n += 1
            continue
        names = arc.entries_under(base + "/")
        if mode == "replace":
            _remove(target)
            if const.endswith("_DIR"):
                target.mkdir(parents=True, exist_ok=True)
        if not names:
            continue
        target.mkdir(parents=True, exist_ok=True)
        for name in names:
            rel = name[len(base) + 1:]
            dest = _confined(target, rel)
            if mode == "merge" and dest.exists():
                continue
            with arc.open(name) as fh:
                _write_stream(dest, fh)
            n += 1
    return n


def _restore_history(arc: Archive, cats: set, mode: str, owner_dirs: Iterable[str]) -> int:
    """Restore history rows of restored pages so trust kept."""
    from src.vault import history as vault_history
    if HISTORY_ROWS not in arc.names:
        return 0
    rows: List[Dict[str, Any]] = []
    with arc.open(HISTORY_ROWS) as fh:
        for line in fh:
            r = json.loads(line)
            if isinstance(r, dict) and r.get("owner_dir") in owner_dirs and r.get("page_id"):
                rows.append(r)
    latest: Dict[Tuple[str, str], str] = {}
    for r in rows:
        where = r.get("path") or r.get("prev_path")
        if where:
            latest[(r["owner_dir"], r["page_id"])] = where
    rows = [r for r in rows if reg.vault_category(latest.get((r["owner_dir"], r["page_id"]), "")) in cats]
    if not rows:
        return 0
    cols = ("owner_dir", "owner", "page_id", "path", "prev_path", "ts", "author", "session", "job",
            "reason", "op", "hash", "size", "blob", "trust")
    pages = {(r["owner_dir"], r["page_id"]) for r in rows}
    added = 0
    with vault_history._db() as conn:
        existing = {(o, p) for o, p in conn.execute("SELECT DISTINCT owner_dir, page_id FROM vault_versions")}
        if mode == "replace":
            for odir, pid in pages & existing:
                conn.execute("DELETE FROM vault_versions WHERE owner_dir=? AND page_id=?", (odir, pid))
                _remove(vault_history._blob_dir(odir, pid))
            skip = set()
        else:
            skip = pages & existing
        for r in rows:
            key = (r["owner_dir"], r["page_id"])
            if key in skip:
                continue
            conn.execute(f"INSERT INTO vault_versions ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                         [r.get(c) for c in cols])
            added += 1
    for name in arc.entries_under("history/blobs/"):
        _h, _b, odir, pid, blob = name.split("/")
        match = [k for k in pages if vault_history._dir_part(k[0]) == odir and vault_history._dir_part(k[1]) == pid]
        if not match or match[0] in skip:
            continue
        dest = _confined(vault_history.history_root(), f"{odir}/{pid}/{blob}")
        if not dest.exists():
            with arc.open(name) as fh:
                _write_stream(dest, fh)
    return added


def _drop_vault_index(owner, cats: set) -> None:
    """Index rows of pages in ``cats``."""
    from core.database import VaultChunk, VaultLink, VaultPage
    from src.vault import store as vs
    sess = vs._default_session()
    try:
        ids = [p.id for p in vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all()
               if reg.vault_category(p.path or "") in cats]
        from core.database import in_chunks
        for part in in_chunks(ids):
            sess.query(VaultLink).filter(VaultLink.src_id.in_(part)).delete(synchronize_session=False)
            from core.database import VaultDocLink
            sess.query(VaultDocLink).filter(VaultDocLink.src_id.in_(part)).delete(synchronize_session=False)
            sess.query(VaultChunk).filter(VaultChunk.page_id.in_(part)).delete(synchronize_session=False)
            sess.query(VaultPage).filter(VaultPage.id.in_(part)).delete(synchronize_session=False)
        sess.commit()
    finally:
        sess.close()


def _restore_vault(arc: Archive, chosen: List[reg.Area], modes: Dict[str, str]) -> Dict[str, int]:
    """Signed zips: write pages via vault_store after history."""
    from src.vault import history as vault_history, store as vs
    stats = {"pages": 0, "files": 0, "history": 0}
    owners = (arc.manifest or {}).get("owners") or {}
    by_mode: Dict[str, set] = {"replace": set(), "merge": set()}
    for a in chosen:
        by_mode[modes.get(a.id, "replace")].update(a.vault)
    for mode, cats in by_mode.items():
        if not cats:
            continue
        for odir, owner in owners.items():
            root = vs.owner_root(owner, create=True)
            if mode == "replace":
                with vs._LOCK:
                    for rel, path in list(_walk_files(root)):
                        if not any(p.startswith(".") for p in rel.split("/")) and reg.vault_category(rel) in cats:
                            _remove(path)
                _drop_vault_index(owner, cats)
            stats["history"] += _restore_history(arc, cats, mode, [odir])
            with vault_history.actor("system", reason="import"):
                for a in chosen:
                    if modes.get(a.id, "replace") != mode:
                        continue
                    base = f"areas/{a.id}/vault/{odir}/"
                    for name in arc.entries_under(base):
                        rel = name[len(base):]
                        if reg.vault_category(rel) not in a.vault:
                            continue
                        try:
                            dest = vs.confine(root, rel)
                        except vs.VaultError:
                            stats["skipped"] = stats.get("skipped", 0) + 1
                            continue
                        if mode == "merge" and dest.exists():
                            continue
                        if rel.lower().endswith(".md"):
                            text = arc.read(name).decode("utf-8", errors="replace")
                            with vs._LOCK:
                                vs._atomic_write(dest, text)
                            stats["pages"] += 1
                        else:
                            with arc.open(name) as fh:
                                _write_stream(dest, fh)
                            stats["files"] += 1
    return stats


def _foreign_markdown(arc: Archive) -> List[Tuple[str, str]]:
    """(zip name, path) of foreign zip's markdown / text files."""
    out = []
    for name in sorted(arc.names):
        if name.endswith("/") or not name.lower().endswith((".md", ".markdown", ".txt")):
            continue
        parts = name.split("/")
        if any(p.startswith(".") or p == "__MACOSX" for p in parts):
            continue
        if parts[0] == "areas" and len(parts) > 4 and parts[2] == "vault":
            rel = "/".join(parts[4:])
        elif parts[0] in ("areas", "history"):
            continue
        else:
            rel = name
        out.append((name, rel))
    return out


def import_foreign(arc: Archive, owner: Optional[str], *, name: str = "") -> Dict[str, Any]:
    """Foreign zip: markdown -> ``Inbox/<name>/``, untrusted."""
    from src.automations import notebook_jobs
    from src.constants import NOTEBOOK_IMPORT_MAX_BYTES
    md = _foreign_markdown(arc)
    if not md:
        raise ArchiveError("Nothing to import: this zip is not signed by this Outis and has no markdown pages.")
    buf = io.BytesIO()
    total = 0
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as out:
        for zname, rel in md:
            data = arc.read(zname)
            total += len(data)
            if total > NOTEBOOK_IMPORT_MAX_BYTES:
                raise ArchiveError("The markdown in this zip is too large for one wiki import.")
            out.writestr(rel, data)
    try:
        result = notebook_jobs.import_files(owner, [(f"{name or Path(arc.path).stem}.zip", buf.getvalue())],
                                            name=name or "Import")
    except notebook_jobs.JobError as exc:
        raise ArchiveError(str(exc))
    return {"trusted": False, "inbox": result}


_CHAT_FTS_TRIGGERS = ("chat_messages_fts_ai", "chat_messages_fts_ad", "chat_messages_fts_au")


def _pause_chat_index(raw, chosen: List[reg.Area], modes: Dict[str, str], have: set) -> bool:
    """Replacing chat_messages: drop its per-row search-index triggers (~0.6 ms a row) in this transaction and
    empty the map so :func:`core.database._migrate_chat_messages_fts` rebuilds the index in one pass after
    commit (~25x faster). Rollback brings the triggers back. True when paused."""
    if not any("chat_messages" in a.tables and modes.get(a.id, "replace") == "replace" for a in chosen):
        return False
    if not {"chat_messages", "chat_messages_fts", "chat_messages_fts_map"} <= have:
        return False
    cur = raw.cursor()
    found = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='chat_messages'")}
    if not set(_CHAT_FTS_TRIGGERS) <= found:
        return False
    for name in _CHAT_FTS_TRIGGERS:
        cur.execute(f'DROP TRIGGER "{name}"')
    cur.execute("DELETE FROM chat_messages_fts_map")
    return True


def restore(arc: Archive, *, area_ids: Iterable[str], modes: Optional[Dict[str, str]] = None,
            passphrase: Optional[str] = None, progress: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """Restore chosen areas of signed zip. ``modes``: area -> replace (default) or merge."""
    if not arc.trusted:
        raise ArchiveError("Only zips signed by this Outis can be restored; others import into Inbox/.")
    say = progress or (lambda _m: None)
    modes = {k: v for k, v in (modes or {}).items() if v in MODES}
    wanted = [a for a in arc.areas() if a in set(area_ids)]
    chosen = reg.areas(wanted)
    if not chosen:
        raise ArchiveError("None of the chosen areas is in this zip.")
    say("Checking the zip")
    arc.verify_all()
    secret_vals = _secret_values(arc, passphrase)
    summary: Dict[str, Any] = {"areas": {}, "trusted": True}
    with _raw_db() as raw:
        have = existing_tables(raw)
        try:
            raw.cursor().execute("BEGIN IMMEDIATE")
            reindex_chats = _pause_chat_index(raw, chosen, modes, have)
            for a in chosen:
                mode = modes.get(a.id, "replace")
                rows = 0
                for t in (t for t in reg.tables_of(a) if t in have):
                    say(f"{a.label}: {t}")
                    rows += _restore_table(arc, raw, a, t, mode, secret_vals)
                summary["areas"][a.id] = {"mode": mode, "rows": rows}
            if "project_chats" in have:
                raw.cursor().execute(
                    'DELETE FROM project_chats WHERE session_id NOT IN (SELECT id FROM sessions) '
                    'OR project_id NOT IN (SELECT id FROM projects)')
            raw.commit()
        except BaseException:
            raw.rollback()
            raise
    from core import private_chats
    private_chats.load()
    if reindex_chats:
        say("Chats: search index")
        import core.database as database
        database._migrate_chat_messages_fts()
    for a in chosen:
        mode = modes.get(a.id, "replace")
        say(f"{a.label}: files")
        summary["areas"][a.id]["files"] = _restore_paths(arc, a, mode, secret_vals)
        if "KEYVAULT_DIR" in a.paths and secret_vals.get(KEYVAULT_SECRETS_STORE):
            from src.trust.keyvault import store as keyvault
            item = next(iter(secret_vals[KEYVAULT_SECRETS_STORE].values()), {})
            summary["areas"][a.id]["vault_entries_reencrypted"] = keyvault.restore_values(item.get("v"))
    if any(a.vault for a in chosen):
        say("Wiki pages")
        summary["vault"] = _restore_vault(arc, chosen, modes)
    if any(a.id in reg.HARVEST_RESET_AREAS and modes.get(a.id, "replace") == "replace" for a in chosen):
        try:
            from src.organise import harvest_sources as organise_harvest_sources
            summary["harvest_marks_cleared"] = organise_harvest_sources.forget_all(
                chats="chats" not in {a.id for a in chosen})
        except Exception:
            logger.warning("Import: harvest marks not cleared", exc_info=True)
    return summary


def default_name(kind: str, now_utc: Optional[datetime] = None) -> str:
    """``outis-<kind>-20261117-140500.zip``: sortable, in the user's zone."""
    from core.timefmt import user_now
    return f"outis-{kind}-{user_now(now_utc).strftime(_c().DISPLAY_FILE_STAMP_FMT)}.zip"
