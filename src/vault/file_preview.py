"""Wiki file preview cards, agent reads and Import as document.

Previews are JSON built here (table, text, track plot, archive listing); the raw file is never served inline
for them. Nothing is extracted from archives; XML is parsed with DTDs refused.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import tarfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.vault import file_types, store as vs
from src.vault.store import VaultError

_TEXT_LANG = {".json": "json", ".geojson": "json", ".yaml": "yaml", ".yml": "yaml", ".xml": "xml", ".gpx": "xml",
              ".kml": "xml", ".csv": "plaintext", ".tsv": "plaintext", ".txt": "plaintext", ".log": "plaintext",
              ".ics": "plaintext", ".vcf": "plaintext"}
_TRACK_EXTS = (".gpx", ".kml", ".geojson")
_OFFICE_IMPORT = (".docx", ".pptx", ".xlsx", ".xls")


def _c():
    from src import constants
    return constants


# ── trust and use ─────────────────────────────────────────────────────────

def level(owner, rel: str) -> str:
    """Trust level of the wiki file at ``rel``: the recorded copy's (followed back through moves / copies);
    no record (imports, files dropped in the folder) = untrusted unknown."""
    from src.vault import history as vault_history, trust as vault_trust
    cur, seen = rel, set()
    for _ in range(_c().VAULT_FILE_TRUST_HOPS):
        if cur in seen:
            break
        seen.add(cur)
        got = vault_history.media_level(owner, cur)
        if got:
            return got
        cur = vault_history.file_origin(owner, cur)
        if not cur:
            break
    return vault_trust.UNKNOWN


def used_in(owner, rel: str) -> List[Dict[str, Any]]:
    """Pages whose links name the wiki file ``rel`` (same resolution as the editor)."""
    from core.database import VaultLink, VaultPage
    from src.vault import extras as vault_extras
    want = os.path.basename(rel).lower()
    sess = vs._default_session()
    try:
        links = vs._owner_filter(sess.query(VaultLink.src_id, VaultLink.target), VaultLink.owner, owner or None).all()
        ids = {src for src, target in links
               if os.path.basename(str(target or "").strip().replace("\\", "/")).lower() == want
               and vault_extras.find_file(owner, str(target).strip()) == rel}
        if not ids:
            return []
        pages = vs._owner_filter(sess.query(VaultPage.id, VaultPage.path), VaultPage.owner, owner or None) \
            .filter(VaultPage.id.in_(list(ids))).all()
    finally:
        sess.close()
    out = [{"id": pid, "path": path, "title": Path(path).stem} for pid, path in pages]
    out.sort(key=lambda p: p["title"].lower())
    return out


# ── reading ───────────────────────────────────────────────────────────────

def _locate(owner, rel: str) -> Tuple[Path, str]:
    from src.vault import extras as vault_extras
    path, _media = vault_extras.file_for(owner or None, rel)
    return path, vs.rel_path(vs.owner_root(owner or None), path)


def _head(path: Path, cap: int) -> Tuple[bytes, bool]:
    """Up to ``cap`` bytes, never through a link; (data, cut)."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as fh:
        data = fh.read(cap + 1)
    return data[:cap], len(data) > cap


def _decode(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        if exc.start >= len(data) - 3:
            return data[:exc.start].decode("utf-8")
        return data.decode("cp1252", errors="replace")


def read_text(owner, rel: str) -> Dict[str, Any]:
    """Text of a data file for the agent: {path, text, truncated, level}; VaultError for other types."""
    path, rel = _locate(owner, rel)
    if file_types.group_of(path.name) != "data":
        raise VaultError(f"{rel} is a {file_types.group_of(path.name) or 'binary'} file; only data files "
                         "(csv, json, xml, gpx, ...) are read as text")
    cap = _c().VAULT_PREVIEW_TEXT_MAX_CHARS
    data, cut = _head(path, cap * 4)
    text = _decode(data)
    truncated = cut or len(text) > cap
    return {"path": rel, "text": text[:cap], "truncated": truncated, "size": path.stat().st_size,
            "level": level(owner, rel)}


# ── previews ──────────────────────────────────────────────────────────────

def _table(text: str, ext: str, cut: bool) -> Dict[str, Any]:
    c = _c()
    delim = "\t" if ext == ".tsv" else ","
    if ext == ".csv":
        try:
            delim = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|").delimiter
        except csv.Error:
            pass
    rows: List[List[str]] = []
    count, width = 0, 0
    try:
        for row in csv.reader(io.StringIO(text), delimiter=delim):
            if not row:
                continue
            count += 1
            width = max(width, len(row))
            if len(rows) <= c.VAULT_PREVIEW_TABLE_ROWS:
                rows.append([cell[:200] for cell in row[:c.VAULT_PREVIEW_TABLE_COLS]])
    except csv.Error:
        pass
    header, body = (rows[0], rows[1:]) if rows else ([], [])
    return {"kind": "table", "delimiter": delim, "columns": header, "rows": body[:c.VAULT_PREVIEW_TABLE_ROWS],
            "row_count": max(count - 1, 0), "column_count": width, "partial": cut,
            "truncated": count - 1 > c.VAULT_PREVIEW_TABLE_ROWS}


def _text(text: str, ext: str, cut: bool) -> Dict[str, Any]:
    cap = _c().VAULT_PREVIEW_TEXT_MAX_CHARS
    if ext in (".json", ".geojson") and not cut and len(text) <= cap * 4:
        try:
            text = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
        except ValueError:
            pass
    return {"kind": "text", "lang": _TEXT_LANG.get(ext, "plaintext"), "text": text[:cap],
            "truncated": cut or len(text) > cap}


class _Refused(Exception):
    pass


def _refuse(*_a):
    raise _Refused("DTDs and entities are not read")


def _iso(value: str) -> Optional[datetime]:
    s = str(value or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _xml_shapes(data: bytes, partial: bool) -> Tuple[List[Tuple[str, List[Tuple[float, float]]]], List[datetime]]:
    """(shapes [(line|point|polygon, [(lat, lon)])], times) of GPX / KML."""
    from xml.parsers import expat
    shapes: List[Tuple[str, List[Tuple[float, float]]]] = []
    times: List[datetime] = []
    stack: List[str] = []
    buf: List[str] = []
    cur: Dict[str, Any] = {"line": None}

    def start(name, attrs):
        local = name.rsplit(":", 1)[-1]
        stack.append(local)
        buf.clear()
        if local in ("trkseg", "rte") or (local == "Track" and ":" in name):
            cur["line"] = []
            shapes.append(("line", cur["line"]))
        elif local in ("trkpt", "rtept", "wpt"):
            try:
                pt = (float(attrs["lat"]), float(attrs["lon"]))
            except (KeyError, ValueError):
                return
            if local == "wpt":
                shapes.append(("point", [pt]))
            else:
                if cur["line"] is None:
                    cur["line"] = []
                    shapes.append(("line", cur["line"]))
                cur["line"].append(pt)

    def end(name):
        local = name.rsplit(":", 1)[-1]
        text = "".join(buf).strip()
        buf.clear()
        if stack:
            stack.pop()
        if local in ("time", "when"):
            t = _iso(text)
            if t:
                times.append(t)
        elif local == "coordinates":
            pts = []
            for tup in text.split():
                bits = tup.split(",")
                try:
                    pts.append((float(bits[1]), float(bits[0])))
                except (IndexError, ValueError):
                    continue
            kind = "polygon" if {"Polygon", "LinearRing"} & set(stack) else (
                "point" if stack and stack[-1] == "Point" else "line")
            if pts:
                shapes.append((kind, pts))
        elif local == "coord" and cur["line"] is not None:
            bits = text.split()
            try:
                cur["line"].append((float(bits[1]), float(bits[0])))
            except (IndexError, ValueError):
                pass
        elif local in ("trkseg", "rte", "Track"):
            cur["line"] = None

    p = expat.ParserCreate()
    p.StartDoctypeDeclHandler = _refuse
    p.EntityDeclHandler = _refuse
    p.UnparsedEntityDeclHandler = _refuse
    p.ExternalEntityRefHandler = _refuse
    p.StartElementHandler = start
    p.EndElementHandler = end
    p.CharacterDataHandler = buf.append
    try:
        p.Parse(data, not partial)
    except expat.ExpatError:
        if not shapes:
            raise
    return [(k, pts) for k, pts in shapes if pts], times


def _geojson_shapes(text: str) -> Tuple[List[Tuple[str, List[Tuple[float, float]]]], List[datetime]]:
    shapes: List[Tuple[str, List[Tuple[float, float]]]] = []

    def pts(coords) -> List[Tuple[float, float]]:
        out = []
        for c in coords or []:
            try:
                out.append((float(c[1]), float(c[0])))
            except (TypeError, IndexError, ValueError):
                continue
        return out

    def geom(g, depth=0):
        if not isinstance(g, dict) or depth > 20:
            return
        t, co = g.get("type"), g.get("coordinates")
        if t == "FeatureCollection":
            for f in g.get("features") or []:
                geom(f, depth + 1)
        elif t == "Feature":
            geom(g.get("geometry"), depth + 1)
        elif t == "GeometryCollection":
            for x in g.get("geometries") or []:
                geom(x, depth + 1)
        elif t == "Point":
            shapes.append(("point", pts([co])))
        elif t == "MultiPoint":
            shapes.extend(("point", [p]) for p in pts(co))
        elif t == "LineString":
            shapes.append(("line", pts(co)))
        elif t == "MultiLineString":
            shapes.extend(("line", pts(x)) for x in co or [])
        elif t == "Polygon":
            shapes.extend(("polygon", pts(x)) for x in (co or [])[:1])
        elif t == "MultiPolygon":
            shapes.extend(("polygon", pts(x[0])) for x in co or [] if x)

    geom(json.loads(text))
    return [(k, p) for k, p in shapes if p], []


def _haversine(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371008.8 * math.asin(min(1.0, math.sqrt(h)))


def _track(shapes, times) -> Dict[str, Any]:
    """Shapes projected into a 1000-wide box (equirectangular, north up), thinned; distance, points, times."""
    c = _c()
    shapes = [(k, [p for p in pts if -90 <= p[0] <= 90 and -180 <= p[1] <= 180]) for k, pts in shapes]
    shapes = [(k, pts) for k, pts in shapes if pts]
    total = sum(len(p) for _k, p in shapes)
    out: Dict[str, Any] = {"points": total, "shapes": [], "distance_m": 0.0}
    if not total:
        return out
    out["distance_m"] = round(sum(_haversine(a, b) for k, pts in shapes if k == "line"
                                  for a, b in zip(pts, pts[1:])), 1)
    lats = [p[0] for _k, pts in shapes for p in pts]
    lons = [p[1] for _k, pts in shapes for p in pts]
    kx = math.cos(math.radians((min(lats) + max(lats)) / 2))
    w, h = (max(lons) - min(lons)) * kx, max(lats) - min(lats)
    scale = 1000.0 / max(w, h, 1e-9)
    step = max(1, math.ceil(total / c.VAULT_PREVIEW_TRACK_MAX_POINTS))
    for kind, pts in shapes[:c.VAULT_PREVIEW_TRACK_MAX_SHAPES]:
        keep = pts[::step] + ([pts[-1]] if len(pts) > 1 and (len(pts) - 1) % step else [])
        out["shapes"].append({"kind": kind, "pts": [[round((lon - min(lons)) * kx * scale, 1),
                                                     round((max(lats) - lat) * scale, 1)] for lat, lon in keep]})
    out.update(width=round(max(w * scale, 1.0), 1), height=round(max(h * scale, 1.0), 1),
               bbox=[min(lats), min(lons), max(lats), max(lons)])
    if times:
        out.update(start=min(times).isoformat(), end=max(times).isoformat(),
                   duration_s=int((max(times) - min(times)).total_seconds()))
    return out


def _archive(path: Path, ext: str) -> Dict[str, Any]:
    from core import archive_guard as data_archive
    c = _c()
    cap = c.VAULT_PREVIEW_ARCHIVE_MAX_ENTRIES
    out: Dict[str, Any] = {"kind": "archive", "entries": [], "count": 0, "truncated": False}
    name = path.name.lower()
    if ext == ".zip":
        try:
            with zipfile.ZipFile(path) as zf:
                infos = zf.infolist()
        except (zipfile.BadZipFile, OSError) as exc:
            return {**out, "error": f"Not a readable zip ({exc})"}
        for info in infos:
            if data_archive.bomb_entry(info):
                return {**out, "count": len(infos),
                        "error": f"A file in the zip is compressed suspiciously well: {info.filename[:120]}"}
        out["count"] = len(infos)
        for info in infos[:cap]:
            out["entries"].append({"name": info.filename, "size": info.file_size, "packed": info.compress_size,
                                   "date": "%04d-%02d-%02dT%02d:%02d:%02d" % info.date_time, "dir": info.is_dir(),
                                   "encrypted": bool(info.flag_bits & 1),
                                   "unsafe": not data_archive.safe_name(info.filename)})
        out["truncated"] = len(infos) > cap
        return out
    if ext == ".7z":
        return {**out, "note": "No listing for .7z files here; download it to open."}
    if ext == ".gz" and not name.endswith(".tar.gz"):
        return {**out, **_gzip_member(path)}
    return {**out, **_tar(path, compressed=ext != ".tar")}


def _gzip_member(path: Path) -> Dict[str, Any]:
    """One gzip member: original name (header) and size (trailer, mod 4 GiB)."""
    import struct
    if path.stat().st_size < 18:
        return {"error": "Not a readable gzip file"}
    with open(path, "rb") as fh:
        head = fh.read(10 + 1024)
        fh.seek(-4, 2)
        size = struct.unpack("<I", fh.read(4))[0]
    name = path.name[:-3]
    if len(head) > 10 and head[3] & 0x08:
        rest = head[10:]
        if head[3] & 0x04 and len(rest) > 2:
            rest = rest[2 + int.from_bytes(rest[:2], "little"):]
        end = rest.find(b"\x00")
        if end > 0:
            name = os.path.basename(rest[:end].decode("latin-1"))
    return {"entries": [{"name": name, "size": size, "packed": path.stat().st_size, "date": "", "dir": False}],
            "count": 1}


class _Budget(Exception):
    pass


class _Counted(io.RawIOBase):
    """Decompressed stream that stops past ``limit`` bytes (tar.gz listing reads every header)."""

    def __init__(self, raw, limit: int):
        self.raw, self.limit, self.read_n = raw, limit, 0

    def readable(self):
        return True

    def readinto(self, b):
        data = self.raw.read(len(b))
        self.read_n += len(data)
        if self.read_n > self.limit:
            raise _Budget()
        b[:len(data)] = data
        return len(data)


def _tar(path: Path, *, compressed: bool) -> Dict[str, Any]:
    import gzip
    c = _c()
    cap = c.VAULT_PREVIEW_ARCHIVE_MAX_ENTRIES
    entries: List[Dict[str, Any]] = []
    count = 0
    out: Dict[str, Any] = {}
    limit = c.ARCHIVE_TAR_MAX_RATIO * max(path.stat().st_size, 1)
    try:
        with open(path, "rb") as raw:
            src = io.BufferedReader(_Counted(gzip.GzipFile(fileobj=raw), limit)) if compressed else raw
            with tarfile.open(fileobj=src, mode="r|" if compressed else "r:") as tf:
                for m in tf:
                    count += 1
                    if len(entries) < cap:
                        entries.append({"name": m.name, "size": m.size, "packed": None, "dir": m.isdir(),
                                        "date": datetime.fromtimestamp(m.mtime, timezone.utc).strftime(
                                            "%Y-%m-%dT%H:%M:%SZ") if m.mtime else "",
                                        "link": m.issym() or m.islnk()})
    except _Budget:
        out["error"] = "The archive is compressed suspiciously well; listing stopped."
    except (tarfile.TarError, OSError, EOFError) as exc:
        if not entries:
            return {"error": f"Not a readable tar archive ({exc})"}
    return {**out, "entries": entries, "count": count, "truncated": count > cap}


def preview(owner, rel: str) -> Dict[str, Any]:
    """Card data for wiki file ``rel``: {name, path, size, group, ext, url, download_url, inline, used_in,
    trusted, preview: {kind, ...}}."""
    from urllib.parse import quote
    from src.vault import trust as vault_trust
    path, rel = _locate(owner, rel)
    ext = file_types.ext_of(path.name)
    group = file_types.group_of(path.name) or ""
    url = "/api/vault/file?path=" + quote(rel)
    lvl = level(owner, rel)
    out: Dict[str, Any] = {"name": path.name, "path": rel, "size": path.stat().st_size, "group": group,
                           "ext": ext.lstrip("."), "url": url, "download_url": url + "&download=1",
                           "inline": file_types.inline(path.name), "used_in": used_in(owner, rel),
                           "trusted": vault_trust.is_trusted(lvl), "trust": vault_trust.label(lvl)}
    if group == "data":
        data, cut = _head(path, _c().VAULT_PREVIEW_SCAN_MAX_BYTES)
        text = _decode(data)
        if ext in (".csv", ".tsv"):
            out["preview"] = _table(text, ext, cut)
        else:
            out["preview"] = _text(text, ext, cut)
            if ext in _TRACK_EXTS:
                try:
                    shapes, times = (_geojson_shapes(text) if ext == ".geojson" else _xml_shapes(data, cut))
                    out["preview"]["track"] = _track(shapes, times)
                except Exception as exc:  # noqa: BLE001  # bad / refused XML: the text preview stays
                    out["preview"]["track_error"] = str(exc)[:200] or "No track in this file"
    elif group == "archive":
        out["preview"] = _archive(path, ext)
    elif group == "document" and ext != ".pdf":
        out["preview"] = {"kind": "office", "importable": ext in _OFFICE_IMPORT or ext == ".doc"}
    elif ext == ".pdf":
        out["preview"] = {"kind": "pdf"}
    else:
        out["preview"] = {"kind": "media"}
    return out


# ── Import as document ────────────────────────────────────────────────────

def import_document(owner, rel: str) -> Dict[str, Any]:
    """Office wiki file -> Library document (text via markitdown; .doc via the legacy reader). Version source
    from the file's trust: trusted = ``file``, else ``outside``."""
    import uuid
    from core.database import Document, DocumentVersion, SessionLocal
    from src.documents.wiki import OUTSIDE_VERSION_SOURCE
    from src.vault import trust as vault_trust
    path, rel = _locate(owner, rel)
    ext = file_types.ext_of(path.name)
    if ext in _OFFICE_IMPORT:
        from src.documents.markitdown_runtime import convert_to_markdown
        try:
            text = convert_to_markdown(str(path))
        except RuntimeError as exc:
            raise VaultError(str(exc))
    elif ext == ".doc":
        from src.documents.processor import _process_legacy_word_document
        text = _process_legacy_word_document(str(path), path.name)
    else:
        raise VaultError(f"{path.name}: only Word, Excel and PowerPoint files import as documents")
    text = (text or "").strip()
    if not text:
        raise VaultError(f"{path.name}: no readable text")
    text = text[:_c().WORKSPACE_LIBRARY_MAX_CHARS]
    trusted = vault_trust.is_trusted(level(owner, rel))
    doc_id = str(uuid.uuid4())
    title = path.stem[:200]
    with SessionLocal() as db:
        db.add(Document(id=doc_id, session_id=None, title=title, language="markdown", current_content=text,
                        version_count=1, is_active=True, owner=owner or None, area="library"))
        db.add(DocumentVersion(id=str(uuid.uuid4()), document_id=doc_id, version_number=1, content=text,
                               summary=f"Imported from the wiki file {rel}",
                               source="file" if trusted else OUTSIDE_VERSION_SOURCE))
        db.commit()
    try:
        from core import hooks
        hooks.run("automations.fire_event", "document_created", owner or None,
                  data={"document_id": doc_id, "title": title})
    except Exception:
        pass
    return {"id": doc_id, "title": title, "trusted": trusted}
