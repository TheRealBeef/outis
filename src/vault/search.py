"""Vault search, FTS5 + vectors fused by RRF."""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from src.vault import store as vs
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

_FTS = "vault_chunks_fts"
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_TERM = re.compile(r"\w+", re.UNICODE)
_FTS_OPTIONS = "prefix='2 3', tokenize='porter unicode61 remove_diacritics 2'"
_STOPWORDS = frozenset(
    "a an and are as at be but by can do does for from had has have how i if in into is it its me my "
    "no not of on or our so than that the their them then there these this those to was we were what "
    "when where which who why will with you your about after before should could would".split())

_GENERATION = 0


def generation() -> int:
    return _GENERATION


def _bump() -> None:
    global _GENERATION
    _GENERATION += 1


# ── schema ────────────────────────────────────────────────────────────────

def ensure_schema(sess) -> bool:
    """Create FTS5 table if missing. False when unavailable (plain match fallback)."""
    from sqlalchemy import text
    try:
        if sess.get_bind().dialect.name != "sqlite":
            return False
        found = sess.execute(text("SELECT sql FROM sqlite_master WHERE name = :n"), {"n": _FTS}).first()
        if found is None:
            sess.execute(text(
                f"CREATE VIRTUAL TABLE IF NOT EXISTS {_FTS} USING fts5("
                f"owner_key UNINDEXED, page_id UNINDEXED, title, meta, heading, body, {_FTS_OPTIONS})"))
        elif "prefix" not in str(found[0] or "").lower():
            _rebuild_fts(sess)
        return True
    except Exception as exc:
        logger.debug("Vault full-text index unavailable: %s", exc)
        return False


def _rebuild_fts(sess) -> None:
    """Recreate FTS table with prefix index, refill from ``vault_chunks``."""
    from sqlalchemy import text
    from core.database import VaultChunk, VaultPage
    sess.execute(text(f"DROP TABLE IF EXISTS {_FTS}"))
    sess.execute(text(
        f"CREATE VIRTUAL TABLE {_FTS} USING fts5("
        f"owner_key UNINDEXED, page_id UNINDEXED, title, meta, heading, body, {_FTS_OPTIONS})"))
    pages = {p.id: p for p in sess.query(VaultPage).all()}
    n = 0
    for c in sess.query(VaultChunk).order_by(VaultChunk.pk).yield_per(500):
        p = pages.get(c.page_id)
        if p is None:
            continue
        fm = loads_or(p.frontmatter, {})
        title = p.title or Path(p.path).stem
        meta = _meta_text(title, fm, loads_or(p.tags, []), loads_or(p.aliases, []))
        sess.execute(text(
            f"INSERT INTO {_FTS}(rowid, owner_key, page_id, title, meta, heading, body) "
            "VALUES (:r, :o, :p, :t, :m, :h, :b)"),
            {"r": c.pk, "o": _okey(c.owner), "p": c.page_id, "t": title, "m": meta,
             "h": " ".join(loads_or(c.heading_path, [])), "b": c.text or ""})
        n += 1
    _bump()
    logger.info("Vault full-text index rebuilt with prefix search (%d sections)", n)


def _okey(owner) -> str:
    return "" if owner is None else "u:" + str(owner)


# ── chunking ──────────────────────────────────────────────────────────────

def _split_long(text: str, limit: int) -> List[str]:
    if len(text) <= limit:
        return [text]
    parts, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        while len(para) > limit:
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(para[:limit])
            para = para[limit:]
        if cur and len(cur) + len(para) + 2 > limit:
            parts.append(cur)
            cur = para
        else:
            cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        parts.append(cur)
    return parts


def chunk_body(body: str) -> List[Tuple[List[str], str]]:
    """``[(heading_path, text)]`` per heading section; long sections split."""
    from src.constants import VAULT_CHUNK_MAX_CHARS
    out: List[Tuple[List[str], str]] = []
    stack: List[Tuple[int, str]] = []
    buf: List[str] = []
    in_code = False

    def flush():
        txt = "\n".join(buf).strip()
        path = [h for _lvl, h in stack]
        if txt or path:
            for part in _split_long(txt, VAULT_CHUNK_MAX_CHARS) if txt else [""]:
                out.append((path, part))

    for line in (body or "").splitlines():
        if _FENCE.match(line):
            in_code = not in_code
        m = None if in_code else _HEADING.match(line)
        if m:
            flush()
            buf = []
            level = len(m.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, m.group(2).strip()))
            continue
        buf.append(line)
    flush()
    return out or [([], "")]


def _meta_text(title: str, fm: Dict[str, Any], tags: Iterable[str], aliases: Iterable[str]) -> str:
    from src.vault.meta import as_list
    bits = [" ".join(aliases), " ".join(tags), str(fm.get("summary") or ""),
            " ".join(as_list(fm.get("entities"))), str(fm.get("type") or "")]
    return " ".join(b for b in bits if b).replace("[[", " ").replace("]]", " ")


# ── index maintenance ─────────────────────────────────────────────────────

def _delete_chunks(sess, page_ids: Sequence[str], fts: bool) -> None:
    from sqlalchemy import text
    from core.database import VaultChunk
    if not page_ids:
        return
    pks = [pk for (pk,) in sess.query(VaultChunk.pk).filter(VaultChunk.page_id.in_(list(page_ids))).all()]
    if fts and pks:
        from core.database import in_chunks
        for batch in in_chunks(pks):
            sess.execute(text(f"DELETE FROM {_FTS} WHERE rowid IN ({','.join(str(int(p)) for p in batch)})"))
    sess.query(VaultChunk).filter(VaultChunk.page_id.in_(list(page_ids))).delete(synchronize_session=False)
    _bump()


def reindex_page(sess, owner, page_id: str, title: str, body: str, page_hash: Optional[str],
                 fm: Optional[Dict[str, Any]] = None, tags: Iterable[str] = (),
                 aliases: Iterable[str] = ()) -> int:
    """Replace page sections in index. Returns count."""
    from sqlalchemy import text
    from core.database import VaultChunk
    fts = ensure_schema(sess)
    tags, aliases = list(tags), list(aliases)
    from src.vault import moc as vault_moc
    if vault_moc.live(fm):
        from core.database import VaultPage
        row = sess.get(VaultPage, page_id)
        body = vault_moc.expand(sess, owner, body, row.path if row is not None else "")
    ctx = _context_key(title, fm, tags)
    meta = _meta_text(title, fm or {}, tags, aliases)
    new_parts = list(enumerate(chunk_body(body)))
    olds = sess.query(VaultChunk).filter(VaultChunk.page_id == page_id).order_by(VaultChunk.ord).all()
    same_head = bool(olds) and _fts_head(sess, fts, olds[0].pk) == (title, meta, _okey(owner))
    by_slot = {(o.ord, o.heading_path or "[]", o.text or ""): o for o in olds} if same_head else {}
    kept_rows = []
    for i, (path, part) in new_parts:
        hit = by_slot.pop((i, json.dumps(path), part or ""), None)
        if hit is not None:
            kept_rows.append(hit)
    stale = [o for o in olds if o not in kept_rows] if same_head else olds
    keep_vecs: Dict[Tuple[str, str], Tuple[bytes, str]] = {}
    for old in stale:
        if old.vec is not None and str(old.vec_model or "").endswith(":" + ctx):
            keep_vecs[(old.heading_path or "[]", old.text or "")] = (old.vec, old.vec_model)
    if stale:
        pks = [o.pk for o in stale]
        if fts:
            from core.database import in_chunks
            for part in in_chunks(pks):
                sess.execute(text(f"DELETE FROM {_FTS} WHERE rowid IN ({','.join(str(int(x)) for x in part)})"))
        sess.query(VaultChunk).filter(VaultChunk.pk.in_(pks)).delete(synchronize_session=False)
        for o in stale:
            if o in sess:
                sess.expunge(o)
    if kept_rows and page_hash is not None:
        sess.query(VaultChunk).filter(VaultChunk.pk.in_([o.pk for o in kept_rows])).update(
            {VaultChunk.page_hash: page_hash}, synchronize_session=False)
    kept_slots = {(o.ord, o.heading_path or "[]", o.text or "") for o in kept_rows}
    rows = []
    for i, (path, part) in new_parts:
        hp = json.dumps(path)
        if (i, hp, part or "") in kept_slots:
            continue
        row = VaultChunk(owner=owner, page_id=page_id, ord=i, heading_path=hp,
                         anchor=path[-1] if path else "", text=part, page_hash=page_hash)
        kept = keep_vecs.get((row.heading_path, part or ""))
        if kept:
            row.vec, row.vec_model = kept
        sess.add(row)
        rows.append((row, path, part))
    if stale or rows:
        _bump()
    sess.flush()
    if fts:
        for row, path, part in rows:
            sess.execute(text(
                f"INSERT INTO {_FTS}(rowid, owner_key, page_id, title, meta, heading, body) "
                "VALUES (:r, :o, :p, :t, :m, :h, :b)"),
                {"r": row.pk, "o": _okey(owner), "p": page_id, "t": title, "m": meta,
                 "h": " ".join(path), "b": part})
    return len(new_parts)


def _fts_head(sess, fts: bool, pk: int):
    """(title, meta, owner key) on a chunk's FTS row; None without FTS / row."""
    from sqlalchemy import text
    if not fts:
        return None
    row = sess.execute(text(f"SELECT title, meta, owner_key FROM {_FTS} WHERE rowid = :r"), {"r": int(pk)}).first()
    return tuple(row) if row is not None else None


def remove_page(sess, page_id: str) -> None:
    _delete_chunks(sess, [page_id], ensure_schema(sess))


def index_from_row(sess, owner, page, body: str) -> int:
    """Reindex from ``vault_pages`` row and body."""
    fm = loads_or(page.frontmatter, {})
    return reindex_page(sess, owner, page.id, page.title or Path(page.path).stem, body, page.hash, fm,
                        loads_or(page.tags, []), loads_or(page.aliases, []))


_FRESH_AT: Dict[Any, Any] = {}


def ensure_fresh(sess, owner) -> int:
    """Reindex changed pages, drop gone ones. Returns pages reindexed. Skipped while the wiki generation is the
    one last found fresh (page rows and chunks change together, and every page write bumps it): this
    compared every page with every chunk twice per chat turn."""
    import time as _time
    from src.constants import VAULT_TREE_CACHE_SECONDS
    key = (sess.get_bind(), owner)
    gen = vs.generation() if vs.generation_tracked() else None
    hit = _FRESH_AT.get(key)
    if gen is not None and hit and hit[0] == gen and _time.monotonic() - hit[1] < VAULT_TREE_CACHE_SECONDS:
        return 0
    n = _ensure_fresh(sess, owner)
    if gen is not None:
        _FRESH_AT[key] = (vs.generation(), _time.monotonic())
    return n


def _ensure_fresh(sess, owner) -> int:
    from sqlalchemy import and_, exists, or_
    from core.database import VaultChunk, VaultPage
    if owner is None:
        page_owner, chunk_owner = VaultPage.owner.is_(None), VaultChunk.owner.is_(None)
    else:
        page_owner, chunk_owner = VaultPage.owner == owner, VaultChunk.owner == owner
    hashed = exists().where(and_(VaultChunk.page_id == VaultPage.id, chunk_owner, or_(
        VaultChunk.page_hash == VaultPage.hash, and_(VaultChunk.page_hash.is_(None), VaultPage.hash.is_(None)))))
    stale = sess.query(VaultPage).filter(page_owner, ~hashed).all()
    gone = {pid for (pid,) in sess.query(VaultChunk.page_id).filter(chunk_owner, ~exists().where(
        and_(VaultPage.id == VaultChunk.page_id, page_owner))).distinct()}
    if not stale and not gone:
        return 0
    root = vs.owner_root(owner)
    with vs._LOCK:
        if gone:
            _delete_chunks(sess, sorted(gone), ensure_schema(sess))
        for p in stale:
            try:
                text_ = vs.confine(root, p.path).read_text(encoding="utf-8", errors="replace")
            except (OSError, vs.VaultError):
                continue
            index_from_row(sess, owner, p, vs.split_frontmatter(text_)[1])
        sess.commit()
    return len(stale)


# ── vectors (optional) ────────────────────────────────────────────────────

_EMBEDDER: Any = None
_EMBEDDER_FAILED_AT = 0.0
_EMBEDDER_RETRY_SECONDS = 600
_EMBEDDER_FAIL_REASON = ""


def vectors_on() -> bool:
    """Embed sections when ``wiki_vectors`` on."""
    try:
        from src.models.vector_switches import wiki_vectors_enabled
        return wiki_vectors_enabled()
    except Exception:
        return False


def _embedder():
    """Shared embedding client, built on first use."""
    global _EMBEDDER, _EMBEDDER_FAILED_AT, _EMBEDDER_FAIL_REASON
    if _EMBEDDER is not None:
        return _EMBEDDER
    if _EMBEDDER_FAILED_AT and time.monotonic() - _EMBEDDER_FAILED_AT < _EMBEDDER_RETRY_SECONDS:
        return None
    _EMBEDDER_FAIL_REASON = "no embedding model is available (Settings > Roles > Embeddings)"
    try:
        from src.models.embeddings import get_embedding_client
        _EMBEDDER = get_embedding_client()
    except Exception as exc:
        logger.warning("Vault vectors: no embedding client (%s)", exc)
        _EMBEDDER = None
        _EMBEDDER_FAIL_REASON = f"no embedding model: {type(exc).__name__}: {str(exc)[:160]}"
    if _EMBEDDER is None:
        _EMBEDDER_FAILED_AT = time.monotonic()
    return _EMBEDDER


_BUILDING = False


def _ready_embedder():
    """Embedding client if built, else None; first call builds in background."""
    global _BUILDING
    if _EMBEDDER is not None:
        return _EMBEDDER
    if not _BUILDING:
        import threading

        def _build():
            global _BUILDING
            try:
                _embedder()
            finally:
                _BUILDING = False

        _BUILDING = True
        threading.Thread(target=_build, name="vault-embedder", daemon=True).start()
    return None


_EMBED_FORMAT = "e2"


def _model_name(client) -> str:
    return f"{getattr(client, 'model', '')}@{getattr(client, 'url', '')}"[:190] + "|" + _EMBED_FORMAT


def _encode(client, texts: List[str], query: bool = False):
    """Unit vectors; ``query``: client's ``encode_query`` when it has one ."""
    import numpy as np
    fn = getattr(client, "encode_query", None) if query else None
    raw = fn(list(texts)) if callable(fn) else client.encode(list(texts), normalize_embeddings=True)
    vecs = np.asarray(raw, dtype="float32")
    if vecs.ndim == 1:
        vecs = vecs.reshape(1, -1)
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    return vecs / np.where(norms == 0, 1, norms)


def _embed_text(page_title: str, path_json: Optional[str], text_: Optional[str],
                fm: Optional[Dict[str, Any]] = None, tags: Iterable[str] = ()) -> str:
    """Section embed text with page context header."""
    fm = fm or {}
    path = " > ".join(loads_or(path_json, []))
    head = [page_title, path]
    kind = str(fm.get("type") or "").strip()
    summary = " ".join(str(fm.get("summary") or "").split())[:240]
    tag_line = " ".join("#" + str(t) for t in list(tags)[:8])
    context = " | ".join(x for x in (kind, summary, tag_line) if x)
    if context:
        head.append(context)
    return ("\n".join(h for h in head if h) + f"\n{text_ or ''}").strip()[:2000]


def _context_key(page_title: str, fm: Optional[Dict[str, Any]], tags: Iterable[str]) -> str:
    """Hash of section page context (ends vec_model)."""
    import hashlib
    fm = fm or {}
    raw = "\x1f".join([page_title or "", str(fm.get("type") or ""), str(fm.get("summary") or ""),
                       " ".join(str(t) for t in list(tags)[:8])])
    return hashlib.sha1(raw.encode("utf-8", errors="replace")).hexdigest()[:10]


def _model_matches(column, model: str):
    """SQL condition: vector by ``model`` (any context)."""
    return column.startswith(model + ":", autoescape=True)


def embed_pending(sess, owner, limit: int, client=None, strict: bool = False) -> int:
    """Embed sections lacking current vector. Returns count. ``strict`` raises RuntimeError with reason; else quiet
    0.
    """
    from core.database import VaultChunk, VaultPage
    if limit <= 0 or not vectors_on():
        return 0
    client = client if client is not None else _embedder()
    if client is None:
        if strict and vs._owner_filter(sess.query(VaultChunk.pk), VaultChunk.owner, owner).first() is not None:
            raise RuntimeError(_EMBEDDER_FAIL_REASON or "no embedding model is available")
        return 0
    model = _model_name(client)
    q = vs._owner_filter(sess.query(VaultChunk), VaultChunk.owner, owner).filter(
        (VaultChunk.vec.is_(None)) | (VaultChunk.vec_model.is_(None))
        | ~_model_matches(VaultChunk.vec_model, model)).order_by(VaultChunk.pk).limit(limit)
    rows = q.all()
    if not rows:
        return 0
    pages = {p.id: p for p in sess.query(VaultPage).filter(VaultPage.id.in_({r.page_id for r in rows})).all()}

    def _input(r) -> Tuple[str, str]:
        p = pages.get(r.page_id)
        if p is None:
            return _embed_text("", r.heading_path, r.text), _context_key("", {}, ())
        title, fm, tags = p.title or Path(p.path).stem, loads_or(p.frontmatter, {}), loads_or(p.tags, [])
        return _embed_text(title, r.heading_path, r.text, fm, tags), _context_key(title, fm, tags)
    inputs = [_input(r) for r in rows]
    try:
        vecs = _encode(client, [text_ for text_, _ctx in inputs])
    except Exception as exc:
        logger.warning("Vault vectors: embedding failed (%s)", exc)
        if strict:
            raise RuntimeError(f"embedding failed: {type(exc).__name__}: {str(exc)[:160]}") from None
        return 0
    for row, vec, (_text, ctx) in zip(rows, vecs, inputs):
        row.vec = vec.tobytes()
        row.vec_model = f"{model}:{ctx}"
    sess.commit()
    _bump()
    return len(rows)


_VEC_CACHE: Dict[Tuple[str, str], Tuple[int, List[int], List[str], Any]] = {}
_QUERY_CACHE: "Dict[Tuple[str, str], Any]" = {}


def _section_matrix(sess, owner, model: str):
    """(pks, page_ids, float32 matrix) of owner's embedded sections."""
    import numpy as np
    from core.database import VaultChunk
    key = (_okey(owner), model)
    hit = _VEC_CACHE.get(key)
    if hit is not None and hit[0] == _GENERATION:
        return hit[1], hit[2], hit[3]
    rows = vs._owner_filter(sess.query(VaultChunk.pk, VaultChunk.page_id, VaultChunk.vec),
                            VaultChunk.owner, owner).filter(_model_matches(VaultChunk.vec_model, model)).all()
    rows = [r for r in rows if r.vec]
    if rows:
        width = len(rows[0].vec)
        rows = [r for r in rows if len(r.vec) == width]
        mat = np.frombuffer(b"".join(r.vec for r in rows), dtype="float32").reshape(len(rows), -1)
    else:
        mat = None
    out = ([r.pk for r in rows], [r.page_id for r in rows], mat)
    _VEC_CACHE[key] = (_GENERATION, *out)
    return out


def _query_vector(client, model: str, query: str):
    from src.constants import VAULT_SEARCH_QUERY_CACHE
    key = (model, query)
    vec = _QUERY_CACHE.pop(key, None)
    if vec is None:
        vec = _encode(client, [query], query=True)[0]
    _QUERY_CACHE[key] = vec
    while len(_QUERY_CACHE) > VAULT_SEARCH_QUERY_CACHE:
        _QUERY_CACHE.pop(next(iter(_QUERY_CACHE)))
    return vec


def _vector_ranks(sess, owner, query: str, allowed: set, client,
                  page_best: Optional[Dict[str, float]] = None) -> List[int]:
    """Chunk pks by cosine to query, best first. ``page_best``: filled with each allowed page's best
    calibrated section score (every embedded section, no floor; recall's word-only bar)."""
    import numpy as np
    from src.constants import VAULT_SEARCH_VEC_CANDIDATES, VAULT_SEARCH_VEC_MIN_SCORE
    model = _model_name(client)
    pks, page_ids, mat = _section_matrix(sess, owner, model)
    if mat is None or not pks:
        return []
    try:
        qv = _query_vector(client, model, query)
    except Exception as exc:
        logger.warning("Vault vectors: query embedding failed (%s)", exc)
        return []
    if mat.shape[1] != qv.shape[0]:
        return []
    scores = mat @ qv
    mask = np.fromiter((pid in allowed for pid in page_ids), dtype=bool, count=len(page_ids))
    scores = np.where(mask, scores, -1.0)
    order = np.argsort(-scores)[:VAULT_SEARCH_VEC_CANDIDATES]
    from src.models.embeddings import calibrate, raw_floor
    floor = raw_floor(VAULT_SEARCH_VEC_MIN_SCORE, getattr(client, "model", ""))
    if page_best is not None:
        raw: Dict[str, float] = {}
        for i in np.flatnonzero(mask):
            pid, sc = page_ids[i], float(scores[i])
            if sc > raw.get(pid, -2.0):
                raw[pid] = sc
        for pid, sc in raw.items():
            page_best[pid] = float(calibrate(sc, getattr(client, "model", "")))
    return [pks[i] for i in order if scores[i] >= floor]


# ── full text ─────────────────────────────────────────────────────────────

def _terms(text_: str) -> List[str]:
    return [t.lower() for t in _TERM.findall(text_ or "")][:24]


def _content_terms(terms: List[str]) -> List[str]:
    """Terms minus stopwords (all if only stopwords)."""
    kept = [t for t in terms if t not in _STOPWORDS]
    return kept or list(terms)


_FTS_MEMO: Dict[Any, Any] = {}
_FLIGHTS: Dict[Any, Any] = {}


def _flight(key):
    """One lock per memo key, so parallel recalls (wiki + entity) compute it once."""
    import threading
    with _FLIGHTS.setdefault("_guard", threading.Lock()):
        lock = _FLIGHTS.get(key)
        if lock is None:
            if len(_FLIGHTS) > 256:
                _FLIGHTS.clear()
                _FLIGHTS["_guard"] = threading.Lock()
            lock = _FLIGHTS[key] = threading.Lock()
        return lock


def _fts_ranks(sess, owner, terms: List[str], all_terms: Optional[set] = None) -> List[int]:
    """Chunk rowids by BM25. ``all_terms`` gets the rowids that hold every content term."""
    from sqlalchemy import text
    from src.constants import VAULT_SEARCH_FTS_CANDIDATES
    if not terms:
        return []
    core = _content_terms(terms)
    quoted = ['"' + t.replace('"', '""') + '"' for t in core]
    tries = [" ".join(quoted[:-1] + [quoted[-1] + "*"])]
    if len(quoted) > 1:
        tries.append(" OR ".join(quoted))
    gen = vs.generation() if vs.generation_tracked() else None
    for i, match in enumerate(tries):
        key = (sess.get_bind(), _okey(owner), match, gen)
        rows = _FTS_MEMO.get(key) if gen is not None else None
        if rows is None:
            import contextlib
            with (_flight(("fts",) + key) if gen is not None else contextlib.nullcontext()):
                rows = _FTS_MEMO.get(key) if gen is not None else None
                if rows is None:
                    try:
                        rows = sess.execute(text(
                            f"SELECT rowid, bm25({_FTS}, 0.0, 0.0, 6.0, 3.0, 2.0, 1.0) AS r FROM {_FTS} "
                            f"WHERE {_FTS} MATCH :q AND owner_key = :o ORDER BY r LIMIT :n"),
                            {"q": match, "o": _okey(owner), "n": VAULT_SEARCH_FTS_CANDIDATES}).all()
                    except Exception as exc:
                        logger.debug("Vault full-text query failed (%s): %s", match, exc)
                        return []
                    if gen is not None:
                        if len(_FTS_MEMO) >= 128:
                            _FTS_MEMO.clear()
                        _FTS_MEMO[key] = rows
        if rows:
            if i == 0 and all_terms is not None:
                all_terms.update(int(r[0]) for r in rows)
            return [int(r[0]) for r in rows]
    return []


def _snippet(text_: str, terms: List[str], width: int = 160) -> str:
    flat = " ".join((text_ or "").split())
    if not flat:
        return ""
    low = flat.lower()
    hits = [low.find(t) for t in terms if t and low.find(t) >= 0]
    start = max(0, min(hits) - 50) if hits else 0
    out = flat[start:start + width]
    return ("…" if start else "") + out + ("…" if start + width < len(flat) else "")


# ── filters ───────────────────────────────────────────────────────────────

def _matches_where(fm: Dict[str, Any], where: Dict[str, str]) -> bool:
    for key, want in where.items():
        have = fm.get(key)
        if have is None:
            return False
        values = [str(x).lower() for x in have] if isinstance(have, (list, tuple)) else [str(have).lower()]
        if str(want).lower() not in values:
            return False
    return True


def _norm_entity(value: str) -> str:
    v = str(value or "").strip()
    if v.startswith("[[") and v.endswith("]]"):
        v = v[2:-2].split("|", 1)[0].removesuffix("\\")
    return v.rsplit("/", 1)[-1].strip().lower()


def _page_date(fm: Dict[str, Any], page) -> str:
    from src.vault.meta import DATE_FIELDS
    for key in DATE_FIELDS:
        v = fm.get(key)
        if v:
            return str(v)[:10]
    try:
        return vs._from_ts(page.mtime_ns / 1e9).date().isoformat() if page.mtime_ns else ""
    except Exception:
        return ""


def _allowed(page, fm: Dict[str, Any], ptags: List[str], *, tags, folder, where, types, entities,
             date_from, date_to) -> bool:
    from src.vault.meta import as_list
    if folder and not page.path.startswith(folder + "/"):
        return False
    if any(not any(t == want or t.startswith(want + "/") for t in ptags) for want in tags):
        return False
    if where and not _matches_where(fm, where):
        return False
    if types and str(fm.get("type") or "").lower() not in types:
        return False
    if entities:
        have = {_norm_entity(e) for e in as_list(fm.get("entities"))}
        if not all(e in have for e in entities):
            return False
    if date_from or date_to:
        d = _page_date(fm, page)
        if not d or (date_from and d < date_from) or (date_to and d > date_to):
            return False
    return True


# ── search ────────────────────────────────────────────────────────────────

def _body(root: Path, rel: str) -> str:
    try:
        path = vs.confine(root, rel)
        return vs.split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))[1]
    except (OSError, vs.VaultError):
        return ""


_AMBIGUOUS: set = set()


def _hit(page, fm, ptags, *, snippet="", anchor="", score=0.0, section="") -> Dict[str, Any]:
    title = Path(page.path).stem
    handle = page.path[:-3] if title.lower() in _AMBIGUOUS and page.path.lower().endswith(".md") else title
    return {"id": page.id, "path": page.path, "title": title, "tags": list(ptags), "frontmatter": dict(fm),
            "snippet": snippet, "heading": anchor or "",
            "citation": f"[[{handle}#{anchor}]]" if anchor else f"[[{handle}]]",
            "summary": str(fm.get("summary") or ""), "score": round(score, 6),
            "section": section or "",
            "stale": _stale(page, fm)}


def _stale(page, fm) -> str:
    from src.vault import stale as vault_stale
    try:
        return vault_stale.row_stale(page, fm)
    except Exception:
        return ""


def _stale_rank() -> float:
    from src.constants import VAULT_STALE_RANK
    return VAULT_STALE_RANK


def _substring_search(root, low, allowed_pages) -> List[Tuple[Tuple, Dict[str, Any]]]:
    out = []
    for p, fm, ptags in allowed_pages:
        title = Path(p.path).stem
        names = [title.lower()] + [a.lower() for a in loads_or(p.aliases, [])]
        snippet, rank, section = "", 0, ""
        if any(low in n for n in names):
            rank = 0 if title.lower().startswith(low) else 1
        else:
            body = _body(root, p.path)
            i = body.lower().find(low)
            if i < 0:
                continue
            rank = 2
            snippet = body[max(0, i - 60):i + 100].replace("\n", " ").strip()
            section = body[max(0, i - 200):i + 1000]
        out.append(((rank, p.path.lower()), _hit(p, fm, ptags, snippet=snippet, section=section)))
    return out


def _spans(terms: List[str], max_len: int = 3) -> List[str]:
    """1-3 word query spans not all stopwords."""
    out = []
    for n in range(max_len, 0, -1):
        for i in range(0, len(terms) - n + 1):
            span = terms[i:i + n]
            if all(t in _STOPWORDS for t in span) or len(" ".join(span)) < 3:
                continue
            out.append(" ".join(span))
    return list(dict.fromkeys(out))


def _norm_name(name: str) -> str:
    return " ".join(_terms(name))


_NAMES: Dict[str, Tuple[Any, Any, Tuple[str, List[str], List[str]]]] = {}


def _page_names(p) -> Tuple[str, List[str], List[str]]:
    """(title, normalised names, lower-cased names) of a page, kept while path / aliases hold."""
    hit = _NAMES.get(p.id)
    if hit is not None and hit[0] == p.path and hit[1] == p.aliases:
        return hit[2]
    title = Path(p.path).stem
    names = [title] + [str(a) for a in loads_or(p.aliases, [])]
    out = (title, [_norm_name(n) for n in names], [n.lower() for n in names])
    if len(_NAMES) > 200000:
        _NAMES.clear()
    _NAMES[p.id] = (p.path, p.aliases, out)
    return out


def _name_ranks(low: str, terms: List[str], allowed_pages) -> Tuple[List[str], List[str], Dict[str, str]]:
    """Title / alias matches: (whole-query list, span / term list, {page_id: exact name})."""
    whole, partial, exact = [], [], {}
    spans = _spans(terms)
    span_set = set(spans)
    content = list(_content_terms(terms))
    joined = " ".join(terms)
    for p, _fm, _t in allowed_pages:
        title, norms, low_names = _page_names(p)
        if any(low == n for n in low_names) or any(joined == n for n in norms if n):
            whole.append((0, title.lower(), p.id))
            exact.setdefault(p.id, low)
            continue
        if any(n.startswith(low) for n in low_names):
            whole.append((1, title.lower(), p.id))
            continue
        if len(low) >= 3 and any(low in n for n in low_names):
            whole.append((2, title.lower(), p.id))
            continue
        best = None
        for norm in norms:
            if not norm:
                continue
            if norm in span_set:
                best = min(best or (9,), (0, -len(norm)))
                exact.setdefault(p.id, norm)
                continue
            words = set(norm.split())
            if content and all(w in words for w in content):
                best = min(best or (9,), (1, -len(norm)))
        if best is not None:
            partial.append((best, title.lower(), p.id))
    whole.sort()
    partial.sort()
    return [pid for *_x, pid in whole], [pid for *_x, pid in partial], exact


def _expansion_ranks(sess, owner, named_ids: List[str], allowed_ids: set, by_id) -> List[str]:
    """Pages linking to named page, most links first."""
    from core.database import VaultLink
    from src.vault.meta import as_list
    if not named_ids:
        return []
    counts: Dict[str, int] = {}
    links = vs._owner_filter(sess.query(VaultLink.src_id, VaultLink.target_id), VaultLink.owner, owner) \
        .filter(VaultLink.target_id.in_(list(named_ids))).all()
    for src, _tgt in links:
        if src in allowed_ids and src not in named_ids:
            counts[src] = counts.get(src, 0) + 1
    names = set()
    for pid in named_ids:
        if pid in by_id:
            p = by_id[pid][0]
            names.add(Path(p.path).stem.lower())
            names.update(str(a).lower() for a in loads_or(p.aliases, []))
    if names:
        for pid, (p, fm, _t) in by_id.items():
            if pid in named_ids:
                continue
            listed = {_norm_entity(e) for e in as_list(fm.get("entities"))}
            if listed & names:
                counts[pid] = counts.get(pid, 0) + 2
    return [pid for pid, _n in sorted(counts.items(), key=lambda kv: (-kv[1], by_id[kv[0]][0].path.lower()))]


def _with_trust(sess, owner, hits: List[Dict[str, Any]], rows: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Each hit's trust level, from page history."""
    from src.vault import trust as vault_trust
    if not hits:
        return hits
    levels = vault_trust.page_levels(sess, owner, [rows[h["id"]] for h in hits if h["id"] in rows])
    for h in hits:
        h["trust"] = levels.get(h["id"], vault_trust.UNKNOWN)
    return hits


_PAGE_ROWS: Dict[Any, Any] = {}


def _page_rows(sess, owner):
    """The owner's page rows (column copies), parsed frontmatter / tags, plan flag and ambiguous stems, kept per
    wiki generation. Every search (two per chat turn: wiki + entity recall) loaded and parsed every page row
    (~0.1 s at 10k pages)."""
    import time as _time
    from src.constants import VAULT_TREE_CACHE_SECONDS
    key = (sess.get_bind(), owner)
    gen = vs.generation() if vs.generation_tracked() else None
    hit = _PAGE_ROWS.get(key)
    now = _time.monotonic()
    if gen is not None and hit and hit[0] == gen and now - hit[1] < VAULT_TREE_CACHE_SECONDS:
        return hit[2]
    if gen is not None:
        with _flight(("rows",) + key):
            hit = _PAGE_ROWS.get(key)
            if hit and hit[0] == gen and _time.monotonic() - hit[1] < VAULT_TREE_CACHE_SECONDS:
                return hit[2]
            return _load_page_rows(sess, owner, key, gen, now)
    return _load_page_rows(sess, owner, key, gen, now)


def _stem(path: str) -> str:
    """``Path(path).stem`` without a Path object."""
    name = path.rsplit("/", 1)[-1]
    dot = name.rfind(".")
    return name[:dot] if dot > 0 else name


def _load_page_rows(sess, owner, key, gen, now):
    """Column tuples; rows unchanged since the kept generation reused (no re-parse)."""
    from types import SimpleNamespace
    from core.database import VaultPage
    cols = [c.key for c in VaultPage.__mapper__.column_attrs]
    at_id = cols.index("id")
    held = _PAGE_ROWS.get(key) if gen is not None else None
    held_sig = held[3] if held and len(held) > 3 else {}
    held_parsed = {entry[0].id: entry for entry in held[2][1]} if held_sig else {}
    raw = vs._owner_filter(sess.query(*[getattr(VaultPage, c) for c in cols]), VaultPage.owner, owner).all()
    rows, parsed, sig = [], [], {}
    seen_titles: Dict[str, int] = {}
    for values in raw:
        values = tuple(values)
        pid = values[at_id]
        sig[pid] = values
        entry = held_parsed.get(pid) if held_sig.get(pid) == values else None
        if entry is None:
            p = SimpleNamespace(**dict(zip(cols, values)))
            try:
                fm = loads_or(p.frontmatter, {})
            except ValueError:
                fm = {}
            try:
                ptags = loads_or(p.tags, [])
            except ValueError:
                ptags = []
            entry = (p, fm, ptags, vs.is_plan_page(p.path, fm))
        rows.append(entry[0])
        parsed.append(entry)
        stem = _stem(entry[0].path).lower()
        seen_titles[stem] = seen_titles.get(stem, 0) + 1
    out = (rows, parsed, frozenset(t for t, n in seen_titles.items() if n > 1))
    if gen is not None:
        if len(_PAGE_ROWS) > 16:
            _PAGE_ROWS.clear()
        _PAGE_ROWS[key] = (gen, now, out, sig)
    return out


def search_pages(owner, text: str = "", *, tags: Optional[List[str]] = None, folder: str = "",
                 where: Optional[Dict[str, str]] = None, limit: Optional[int] = 20,
                 types: Optional[List[str]] = None, entities: Optional[List[str]] = None,
                 date_from: str = "", date_to: str = "", exclude_folders: Iterable[str] = (),
                 plans: bool = False, skip_section=None) -> Dict[str, Any]:
    """``{"hits": [...], "total": n, "mode": ...}``, best first, one hit per page. Plan notes only when ``plans``,
    ``Plans/`` folder or ``plan`` type. ``skip_section(path, heading_path)`` true = that section never
    matches nor is shown (the page's next-best section is).
    """
    from core.database import VaultChunk, VaultPage
    from src.constants import VAULT_EMBED_ON_SEARCH, VAULT_NAME_MATCH_RANK, VAULT_SEARCH_RRF_K
    tags = [t.lstrip("#") for t in (tags or []) if t]
    folder = (folder or "").strip().strip("/")
    where = dict(where or {})
    types = [str(t).lower() for t in (types or []) if str(t).strip()]
    entities = [_norm_entity(e) for e in (entities or []) if str(e).strip()]
    date_from, date_to = str(date_from or "")[:10], str(date_to or "")[:10]
    excluded = tuple(f.strip("/") + "/" for f in exclude_folders if str(f).strip("/"))
    low = (text or "").strip().lower()
    limit = None if limit is None else max(1, int(limit or 20))
    root = vs.owner_root(owner)
    sess = vs._default_session()
    try:
        rows, parsed, ambiguous = _page_rows(sess, owner)
        row_by_id = {p.id: p for p in rows}
        _AMBIGUOUS.clear()
        _AMBIGUOUS.update(ambiguous)
        allowed_pages = []
        plans = plans or vs.in_plans_folder(folder) or "plan" in types
        for p, fm, ptags, is_plan in parsed:
            if excluded and not folder and p.path.startswith(excluded):
                continue
            if not plans and is_plan:
                continue
            if _allowed(p, fm, ptags, tags=tags, folder=folder, where=where, types=types,
                        entities=entities, date_from=date_from, date_to=date_to):
                allowed_pages.append((p, fm, ptags))
        if not low:
            dated = date_from or date_to
            hits = [h for _k, h in sorted(
                (((_page_date(fm, p) if dated else "", p.path.lower()), _hit(p, fm, ptags))
                 for p, fm, ptags in allowed_pages), key=lambda kv: kv[0])]
            return {"hits": _with_trust(sess, owner, hits[:limit], row_by_id), "total": len(hits), "mode": "list"}

        if not ensure_schema(sess):
            found = sorted(_substring_search(root, low, allowed_pages), key=lambda h: h[0])
            return {"hits": _with_trust(sess, owner, [h for _k, h in found[:limit]], row_by_id),
                    "total": len(found), "mode": "substring"}
        ensure_fresh(sess, owner)
        by_id = {p.id: (p, fm, ptags) for p, fm, ptags in allowed_pages}
        terms = _terms(low)
        k = VAULT_SEARCH_RRF_K
        chunk_score: Dict[int, float] = {}
        all_term_pks: set = set()
        for rank, pk in enumerate(_fts_ranks(sess, owner, terms, all_term_pks)):
            chunk_score[pk] = chunk_score.get(pk, 0.0) + 1.0 / (k + rank + 1)
        mode = "fts"
        client = _ready_embedder() if vectors_on() else None
        vec_pks: set = set()
        page_meaning: Optional[Dict[str, float]] = None
        if client is not None:
            try:
                embed_pending(sess, owner, VAULT_EMBED_ON_SEARCH, client)
                page_meaning = {}
                for rank, pk in enumerate(_vector_ranks(sess, owner, low, set(by_id), client, page_meaning)):
                    chunk_score[pk] = chunk_score.get(pk, 0.0) + 1.0 / (k + rank + 1)
                    vec_pks.add(pk)
                mode = "hybrid"
            except Exception as exc:
                logger.warning("Vault vector search failed: %s", exc)
        whole, partial, exact = _name_ranks(low, terms, allowed_pages)
        named = list(dict.fromkeys(whole[:3] + [pid for pid in partial if pid in exact]))
        expanded = _expansion_ranks(sess, owner, named, set(by_id), by_id)
        alias_terms: List[str] = []
        for pid in named:
            title_terms = _terms(Path(by_id[pid][0].path).stem)
            if title_terms and not set(title_terms) <= set(terms):
                alias_terms.extend(title_terms)
        if alias_terms:
            for rank, pk in enumerate(_fts_ranks(sess, owner, list(dict.fromkeys(alias_terms)))):
                chunk_score[pk] = chunk_score.get(pk, 0.0) + 0.5 / (k + rank + 1)
        chunks = {}
        if chunk_score:
            for c in sess.query(VaultChunk).filter(VaultChunk.pk.in_(list(chunk_score))).all():
                if c.page_id in by_id and not (skip_section is not None and skip_section(
                        by_id[c.page_id][0].path, loads_or(c.heading_path, []))):
                    chunks[c.pk] = c
        page_score: Dict[str, float] = {}
        best: Dict[str, Any] = {}
        for pk, c in chunks.items():
            sc = chunk_score[pk]
            if sc > page_score.get(c.page_id, 0.0):
                page_score[c.page_id], best[c.page_id] = sc, c
        for weight, ranked in ((2.0, whole), (1.0, partial), (0.5, expanded)):
            for rank, pid in enumerate(ranked):
                page_score[pid] = page_score.get(pid, 0.0) + weight / (k + rank + 1)
        missing_best = [pid for pid in page_score if pid not in best]
        if missing_best:
            for c in sess.query(VaultChunk).filter(VaultChunk.page_id.in_(missing_best),
                                                   VaultChunk.ord == 0).all():
                if not (skip_section is not None and skip_section(
                        by_id[c.page_id][0].path, loads_or(c.heading_path, []))):
                    best[c.page_id] = c
        named = set(exact)
        for pid in page_score:
            if _stale(by_id[pid][0], by_id[pid][1]):
                page_score[pid] *= _stale_rank()
            if pid in named:
                page_score[pid] *= VAULT_NAME_MATCH_RANK
        ordered = sorted(page_score.items(), key=lambda kv: (-kv[1], by_id[kv[0]][0].path.lower()))
        by_meaning = {chunks[pk].page_id for pk in vec_pks if pk in chunks}
        by_name = set(whole) | set(partial)
        by_terms = {chunks[pk].page_id for pk in all_term_pks if pk in chunks}
        hits = []
        snip_terms = _content_terms(terms)
        for pid, score in ordered[:limit]:
            p, fm, ptags = by_id[pid]
            c = best.get(pid)
            hit = _hit(p, fm, ptags, snippet=_snippet(c.text if c else "", snip_terms),
                       anchor=(c.anchor if c else "") or "", score=score, section=(c.text if c else ""))
            hit["via"] = [v for v, on in (("meaning", pid in by_meaning), ("name", pid in by_name),
                                          ("terms", pid in by_terms)) if on]
            hit["meaning"] = round(page_meaning[pid], 4) if page_meaning and pid in page_meaning else None
            hits.append(hit)
        return {"hits": _with_trust(sess, owner, hits, row_by_id), "total": len(ordered), "mode": mode}
    finally:
        sess.close()


def embed_tick(limit: Optional[int] = None, errors: Optional[list] = None) -> int:
    """Background embed for all owners; failures appended to ``errors``."""
    from src.constants import VAULT_EMBED_BATCH
    if not vs.enabled() or not vectors_on():
        return 0
    done = 0
    for owner, _root in vs.known_owner_roots():
        sess = vs._default_session()
        try:
            ensure_schema(sess)
            ensure_fresh(sess, owner)
            done += embed_pending(sess, owner, limit or VAULT_EMBED_BATCH, strict=errors is not None)
        except Exception as exc:
            logger.warning("Vault embedding for %s failed: %s", vs.owner_dir_name(owner), exc)
            if errors is not None:
                why = str(exc)[:200] if isinstance(exc, RuntimeError) else f"{type(exc).__name__}: {str(exc)[:160]}"
                errors.append(f"{vs.owner_dir_name(owner)}: {why}")
        finally:
            sess.close()
    return done


# ── related pages ─────────────────────────────────────────────────────────

def related(owner, page_id: str, limit: Optional[int] = None) -> Dict[str, Any]:
    """Pages whose sections sit nearest this page's own (mean of its section vectors), best first: ``{"items":
    [{id, path, title, score, snippet}], "mode": "vectors"|"off"}``. Nothing is linked; the Links pane
    offers each with a Link button."""
    import numpy as np
    from core.database import VaultPage
    from src.constants import VAULT_RELATED_LIMIT, VAULT_RELATED_MIN_SCORE
    limit = max(1, int(limit or VAULT_RELATED_LIMIT))
    client = _ready_embedder() if vectors_on() else None
    if client is None:
        return {"items": [], "mode": "off"}
    sess = vs._default_session()
    try:
        ensure_schema(sess)
        model = _model_name(client)
        pks, page_ids, mat = _section_matrix(sess, owner, model)
        if mat is None or not pks:
            return {"items": [], "mode": "vectors"}
        own = np.fromiter((pid == page_id for pid in page_ids), dtype=bool, count=len(page_ids))
        if not own.any():
            return {"items": [], "mode": "vectors"}
        q = mat[own].mean(axis=0)
        norm = float(np.linalg.norm(q))
        if not norm:
            return {"items": [], "mode": "vectors"}
        scores = mat @ (q / norm)
        from src.models.embeddings import raw_floor
        floor = raw_floor(VAULT_RELATED_MIN_SCORE, getattr(client, "model", ""))
        best: Dict[str, Tuple[float, int]] = {}
        for i in np.argsort(-scores):
            pid = page_ids[i]
            sc = float(scores[i])
            if sc < floor:
                break
            if pid == page_id or pid in best:
                continue
            best[pid] = (sc, pks[i])
            if len(best) >= limit * 3:
                break
        rows = {p.id: p for p in vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner)
                .filter(VaultPage.id.in_(list(best))).all()} if best else {}
        from core.database import VaultChunk
        texts = {c.pk: c.text for c in sess.query(VaultChunk.pk, VaultChunk.text)
                 .filter(VaultChunk.pk.in_([pk for _s, pk in best.values()])).all()} if best else {}
        out = []
        for pid, (sc, pk) in sorted(best.items(), key=lambda kv: -kv[1][0]):
            p = rows.get(pid)
            if p is None or vs.is_plan_row(p):
                continue
            text_ = " ".join(str(texts.get(pk) or "").split())
            out.append({"id": pid, "path": p.path, "title": _stem(p.path), "score": round(sc, 4),
                        "snippet": text_[:160]})
            if len(out) >= limit:
                break
        return {"items": out, "mode": "vectors"}
    finally:
        sess.close()
