"""Browser speech runtime and models, kept on this server.

An admin downloads a pack once (the only time the server reaches the internet for it); every file is
checked against the size and SHA-256 pinned in ``src.constants``. Browsers load them only from
``SPEECH_ASSET_ROUTE`` and keep them in their own cache.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import os
import shutil
import tarfile
import threading
import time
from pathlib import Path
from typing import Callable, Iterator, Optional

from src.constants import (
    SPEECH_ASSET_ROUTE, SPEECH_ASSETS_DIR, SPEECH_DOWNLOAD_CHUNK, SPEECH_DOWNLOAD_TIMEOUT_SECONDS,
    SPEECH_HF_BASE, SPEECH_NPM_REGISTRY, SPEECH_RUNTIME_PACK, SPEECH_RUNTIME_SOURCES, SPEECH_STT_MODEL_PACKS,
)

logger = logging.getLogger(__name__)

MARKER = ".verified.json"

Opener = Callable[[str, int], tuple[int, Optional[int], Iterator[bytes]]]


class PackError(Exception):
    pass


def _root() -> Path:
    return Path(SPEECH_ASSETS_DIR)


def pack_ids() -> list[str]:
    return [SPEECH_RUNTIME_PACK, *SPEECH_STT_MODEL_PACKS]


def _rel_dir(pack_id: str) -> str:
    if pack_id == SPEECH_RUNTIME_PACK:
        return "runtime"
    if pack_id in SPEECH_STT_MODEL_PACKS:
        return f"models/{pack_id}"
    raise PackError(f"Unknown speech pack: {pack_id}")


def pack_files(pack_id: str) -> list[tuple[str, int, str]]:
    """``(path under the pack, size, sha256)`` for every file the pack serves."""
    if pack_id == SPEECH_RUNTIME_PACK:
        return [(name, size, sha) for _pkg, _ver, _integ, members in SPEECH_RUNTIME_SOURCES
                for _member, name, size, sha in members]
    if pack_id in SPEECH_STT_MODEL_PACKS:
        return [tuple(f) for f in SPEECH_STT_MODEL_PACKS[pack_id][4]]
    raise PackError(f"Unknown speech pack: {pack_id}")


def _catalog_digest(pack_id: str) -> str:
    return hashlib.sha256(json.dumps(pack_files(pack_id)).encode()).hexdigest()


def pack_dir(pack_id: str) -> Path:
    return _root() / _rel_dir(pack_id)


def installed(pack_id: str) -> bool:
    try:
        marker = json.loads((pack_dir(pack_id) / MARKER).read_text())
    except (OSError, ValueError):
        return False
    if marker.get("digest") != _catalog_digest(pack_id):
        return False
    d = pack_dir(pack_id)
    for path, size, _sha in pack_files(pack_id):
        try:
            if (d / path).stat().st_size != size:
                return False
        except OSError:
            return False
    return True


_JOBS: dict[str, dict] = {}
_LOCK = threading.Lock()


def _job_view(pack_id: str) -> dict:
    with _LOCK:
        job = dict(_JOBS.get(pack_id) or {})
    job.pop("cancel", None)
    job.pop("thread", None)
    job.pop("status_key", None)
    return job


def status() -> list[dict]:
    out = []
    for pid in pack_ids():
        files = pack_files(pid)
        total = sum(f[1] for f in files)
        job = _job_view(pid)
        if pid == SPEECH_RUNTIME_PACK:
            label, langs, kind = "Speech runtime (transformers.js + ONNX Runtime Web)", "", "runtime"
        else:
            label, _repo, _rev, langs, _f = SPEECH_STT_MODEL_PACKS[pid]
            kind = "stt"
        ok = installed(pid)
        out.append({
            "id": pid, "kind": kind, "label": label, "languages": langs, "size": total,
            "installed": ok,
            "state": job.get("state") or ("installed" if ok else "missing"),
            "done": job.get("done", total if ok else 0), "total": job.get("total", total),
            "error": job.get("error", ""),
            "url": f"{SPEECH_ASSET_ROUTE}/{_rel_dir(pid)}/",
        })
    return out


def browser_ready(model_id: str) -> bool:
    """Runtime and the model are both on this server."""
    return model_id in SPEECH_STT_MODEL_PACKS and installed(SPEECH_RUNTIME_PACK) and installed(model_id)


def _httpx_open(url: str, start: int = 0):
    import httpx
    headers = {"Range": f"bytes={start}-"} if start else {}
    client = httpx.Client(timeout=SPEECH_DOWNLOAD_TIMEOUT_SECONDS, follow_redirects=True)
    ctx = client.stream("GET", url, headers=headers)
    resp = ctx.__enter__()
    if resp.status_code not in (200, 206):
        ctx.__exit__(None, None, None)
        client.close()
        raise PackError(f"{url}: HTTP {resp.status_code}")
    length = resp.headers.get("content-length")
    total = int(length) if length and length.isdigit() else None

    def chunks():
        try:
            yield from resp.iter_bytes(SPEECH_DOWNLOAD_CHUNK)
        finally:
            ctx.__exit__(None, None, None)
            client.close()
    return resp.status_code, total, chunks()


def _progress(pack_id: str, add: int) -> None:
    with _LOCK:
        job = _JOBS.get(pack_id)
        if not job:
            return
        job["done"] = job.get("done", 0) + add
        key, done, total = job.get("status_key"), job["done"], job.get("total") or 0
    if key and total:
        _status_step(key, f"{min(100, round(done * 100 / total))}%")


def _status_step(key: str, text: str) -> None:
    try:
        from src.app import status
        status.job_step(key, text, count=False)
    except Exception:
        logger.debug("speech pack status record not updated", exc_info=True)


def _cancelled(pack_id: str) -> bool:
    with _LOCK:
        job = _JOBS.get(pack_id) or {}
    ev = job.get("cancel")
    return bool(ev and ev.is_set())


def _fetch_file(pack_id: str, url: str, dest: Path, size: int, sha256: str, opener: Opener) -> None:
    """Download with resume, then check size and SHA-256; a bad file is deleted."""
    part = dest.with_name(dest.name + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)
    start = part.stat().st_size if part.exists() else 0
    if start > size:
        part.unlink()
        start = 0
    h = hashlib.sha256()
    status_code, _total, chunks = opener(url, start)
    if start and status_code == 206:
        with part.open("rb") as fh:
            for block in iter(lambda: fh.read(SPEECH_DOWNLOAD_CHUNK), b""):
                h.update(block)
        _progress(pack_id, start)
        mode = "ab"
    else:
        mode = "wb"
    written = start if mode == "ab" else 0
    with part.open(mode) as fh:
        for block in chunks:
            if _cancelled(pack_id):
                raise PackError("Cancelled")
            written += len(block)
            if written > size:
                part.unlink(missing_ok=True)
                raise PackError(f"{dest.name}: larger than the pinned {size} bytes")
            fh.write(block)
            h.update(block)
            _progress(pack_id, len(block))
    if written != size or h.hexdigest() != sha256:
        part.unlink(missing_ok=True)
        raise PackError(f"{dest.name}: checksum mismatch")
    os.replace(part, dest)


def _tarball_url(pkg: str, version: str) -> str:
    base = pkg.split("/")[-1]
    return f"{SPEECH_NPM_REGISTRY}/{pkg}/-/{base}-{version}.tgz"


def _install_runtime(pack_id: str, opener: Opener) -> None:
    d = pack_dir(pack_id)
    d.mkdir(parents=True, exist_ok=True)
    for pkg, version, integrity, members in SPEECH_RUNTIME_SOURCES:
        if all((d / name).exists() and (d / name).stat().st_size == size for _m, name, size, _s in members):
            _progress(pack_id, sum(m[2] for m in members))
            continue
        algo, _, want = integrity.partition("-")
        h = hashlib.new(algo)
        buf = io.BytesIO()
        _status, _total, chunks = opener(_tarball_url(pkg, version), 0)
        for block in chunks:
            if _cancelled(pack_id):
                raise PackError("Cancelled")
            h.update(block)
            buf.write(block)
        if base64.b64encode(h.digest()).decode() != want:
            raise PackError(f"{pkg}@{version}: tarball integrity mismatch")
        buf.seek(0)
        with tarfile.open(fileobj=buf, mode="r:gz") as tar:
            for member, name, size, sha in members:
                fh = tar.extractfile(member)
                data = fh.read() if fh else b""
                if len(data) != size or hashlib.sha256(data).hexdigest() != sha:
                    raise PackError(f"{pkg}: {member} does not match the pinned checksum")
                tmp = d / (name + ".part")
                tmp.write_bytes(data)
                os.replace(tmp, d / name)
                _progress(pack_id, size)


def _install_model(pack_id: str, opener: Opener) -> None:
    _label, repo, revision, _langs, files = SPEECH_STT_MODEL_PACKS[pack_id]
    d = pack_dir(pack_id)
    for path, size, sha in files:
        dest = d / path
        if dest.exists() and dest.stat().st_size == size:
            _progress(pack_id, size)
            continue
        _fetch_file(pack_id, f"{SPEECH_HF_BASE}/{repo}/resolve/{revision}/{path}", dest, size, sha, opener)


def _verify_all(pack_id: str) -> None:
    d = pack_dir(pack_id)
    for path, size, sha in pack_files(pack_id):
        p = d / path
        h = hashlib.sha256()
        with p.open("rb") as fh:
            for block in iter(lambda: fh.read(SPEECH_DOWNLOAD_CHUNK), b""):
                h.update(block)
        if p.stat().st_size != size or h.hexdigest() != sha:
            p.unlink(missing_ok=True)
            raise PackError(f"{path}: checksum mismatch")
    (d / MARKER).write_text(json.dumps({"digest": _catalog_digest(pack_id), "verified_at": time.time()}))


def _run(pack_id: str, opener: Opener) -> None:
    try:
        if pack_id == SPEECH_RUNTIME_PACK:
            _install_runtime(pack_id, opener)
        else:
            _install_model(pack_id, opener)
        _verify_all(pack_id)
        state, error = "installed", ""
    except Exception as exc:
        logger.warning("speech pack %s failed: %s", pack_id, exc)
        state, error = ("cancelled" if str(exc) == "Cancelled" else "failed"), str(exc)[:300]
    with _LOCK:
        job = _JOBS.get(pack_id)
        key = None
        if job:
            job["state"], job["error"] = state, error
            job.pop("thread", None)
            key = job.pop("status_key", None)
    if key:
        try:
            from src.app import status
            status.job_end(key, {"installed": "done", "cancelled": "stopped"}.get(state, "failed"), error)
        except Exception:
            logger.debug("speech pack status record not ended", exc_info=True)


def start_download(pack_id: str, opener: Optional[Opener] = None, wait: bool = False, owner: object = None) -> dict:
    """Download ``pack_id`` in a thread; ``owner`` sees it in Running (speech_pack record)."""
    pack_files(pack_id)
    with _LOCK:
        job = _JOBS.get(pack_id)
        if job and job.get("state") == "downloading":
            return _public(job)
        total = sum(f[1] for f in pack_files(pack_id))
        job = {"state": "downloading", "done": 0, "total": total, "error": "", "cancel": threading.Event()}
        _JOBS[pack_id] = job
    try:
        from src.app import status
        from src.constants import SPEECH_PACK_STATUS_LABEL
        label = (SPEECH_STT_MODEL_PACKS.get(pack_id) or ("Speech runtime",))[0]
        job["status_key"] = status.job_start("speech_pack", pack_id, owner, title=f"Speech: {label}",
                                             base=SPEECH_PACK_STATUS_LABEL, href="#open=settings&page=voice")
    except Exception:
        logger.debug("speech pack status record not started", exc_info=True)
    t = threading.Thread(target=_run, args=(pack_id, opener or _httpx_open), daemon=True,
                         name=f"speech-pack-{pack_id}")
    job["thread"] = t
    t.start()
    if wait:
        t.join()
    return _job_view(pack_id)


def _public(job: dict) -> dict:
    return {k: v for k, v in job.items() if k not in ("cancel", "thread", "status_key")}


def cancel(pack_id: str) -> None:
    with _LOCK:
        job = _JOBS.get(pack_id)
    if job and job.get("cancel"):
        job["cancel"].set()


def delete(pack_id: str) -> None:
    cancel(pack_id)
    d = pack_dir(pack_id)
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)
    with _LOCK:
        job = _JOBS.pop(pack_id, None) or {}
    if job.get("status_key"):
        try:
            from src.app import status
            status.job_end(job["status_key"], "stopped")
        except Exception:
            logger.debug("speech pack status record not ended", exc_info=True)


def resolve(rel: str) -> Optional[Path]:
    """File for ``<runtime|models/<id>>/<path>``; only pinned files of installed packs."""
    rel = (rel or "").lstrip("/")
    for pid in pack_ids():
        prefix = _rel_dir(pid) + "/"
        if not rel.startswith(prefix):
            continue
        inner = rel[len(prefix):]
        if inner not in {p for p, _s, _h in pack_files(pid)} or not installed(pid):
            return None
        return pack_dir(pid) / inner
    return None
