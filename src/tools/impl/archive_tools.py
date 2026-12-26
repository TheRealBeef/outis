"""``extract_archive`` into new workspace folder."""
from __future__ import annotations

import asyncio
import json
import os
import posixpath
import tarfile
from typing import Any, BinaryIO, Dict, List, Optional, Tuple

from src import constants as C


def _archive_kind(name: str) -> Optional[str]:
    low = name.lower()
    if low.endswith(C.ARCHIVE_ZIP_SUFFIXES):
        return "zip"
    if low.endswith(C.ARCHIVE_TAR_SUFFIXES):
        return "tar"
    return None


def _stem(name: str) -> str:
    low = name.lower()
    for suffix in sorted(C.ARCHIVE_ZIP_SUFFIXES + C.ARCHIVE_TAR_SUFFIXES, key=len, reverse=True):
        if low.endswith(suffix):
            return name[: -len(suffix)] or "archive"
    return name or "archive"


def _new_folder(root, parent: str, last: str, made: List[str]) -> str:
    """Create ``parent/last`` (free name when ``free``)."""
    from src.workspace import files as wf
    base = f"{parent}/{last}" if parent else last
    wf.resolve(root, base, must_exist=False)
    parents, last = wf._split(base)
    fd = wf._open_dir(root, parents, create=True, made=made)
    try:
        last = wf._free_name(fd, last)
        try:
            os.mkdir(last, 0o755, dir_fd=fd)
        except OSError:
            raise wf._bad()
    finally:
        os.close(fd)
    target = "/".join([*parents, last])
    made.append(target)
    return target


def _extract_tar(root, target: str, label: str, stream: BinaryIO, archive_size: int, budget,
                 written: List[Tuple[str, int, str]], skipped: List[Dict[str, str]],
                 made: List[str]) -> None:
    """Extract tar into new folder ``target``. Regular files only."""
    from src.workspace import files as wf
    try:
        tf = tarfile.open(fileobj=stream, mode="r:*")
    except (tarfile.TarError, OSError, EOFError):
        raise wf.WorkspaceError(f"{label}: not a readable tar archive.", 400)
    dest = os.path.join(root.path, target)
    seen, total = 0, 0
    cap = wf.zip_entry_cap(budget)
    limit = max(archive_size, 1) * C.ARCHIVE_TAR_MAX_RATIO
    with tf:
        try:
            for member in tf:
                seen += 1
                if seen > cap:
                    raise wf.WorkspaceError(f"{label}: more than {cap} entries.", 413)
                if member.isdir():
                    continue
                name = member.name[:200]
                if member.issym() or member.islnk():
                    skipped.append({"name": name, "reason": "link"})
                    continue
                if not member.isfile():
                    skipped.append({"name": name, "reason": "special file"})
                    continue
                try:
                    rel = wf.clean(member.name)
                except wf.WorkspaceError:
                    skipped.append({"name": name, "reason": "unsafe or hidden path"})
                    continue
                try:
                    tarfile.data_filter(member, dest)
                except tarfile.FilterError as exc:
                    skipped.append({"name": name, "reason": f"refused ({type(exc).__name__})"})
                    continue
                total += max(member.size, 0)
                if total > limit:
                    raise wf.WorkspaceError(f"{label}: unpacks to more than {C.ARCHIVE_TAR_MAX_RATIO}x its size.", 413)
                src = tf.extractfile(member)
                if src is None:
                    skipped.append({"name": name, "reason": "unreadable"})
                    continue
                try:
                    with src:
                        written.append(wf._write_new(root, f"{target}/{rel}", src, budget, made))
                except wf.WorkspaceError as exc:
                    if exc.status == 413:
                        raise
                    skipped.append({"name": name, "reason": str(exc)})
        except (tarfile.TarError, EOFError, OSError) as exc:
            raise wf.WorkspaceError(f"{label}: damaged tar archive ({type(exc).__name__}).", 400)


def _workspace_rel(ws: str, raw: str, what: str) -> str:
    """Clean workspace-relative form of model-supplied path."""
    from src.tools.execution import _resolve_tool_path
    try:
        resolved = _resolve_tool_path(raw)
    except ValueError as exc:
        raise ValueError(f"{what}: {exc}")
    rel = os.path.relpath(resolved, os.path.realpath(ws))
    if rel == "." or rel == ".." or rel.startswith(".." + os.sep) or os.path.isabs(rel):
        raise ValueError(f"{what} must be inside the workspace")
    return rel.replace(os.sep, "/")


def extract_archive(owner: Optional[str], ws: str, path: str, into: str = "") -> Dict[str, Any]:
    """Extract ``path`` into new folder of ``ws``.

    Returns {"folder", "extracted", "skipped"}; raises ValueError / WorkspaceError.
    """
    from src.workspace import files as wf
    root = wf.Root(os.path.realpath(ws), "path", alias=True)
    rel = _workspace_rel(ws, path, "path")
    _abs, rel = wf.resolve(root, rel)
    name = rel.rsplit("/", 1)[-1]
    kind = _archive_kind(name)
    if kind is None:
        raise ValueError(f"{name}: not a .zip or .tar archive; for .7z or other formats use bash (7z, unzip) in the sandbox")
    if into:
        target_rel = _workspace_rel(ws, into, "into")
        tpath, target_rel = wf.resolve(root, target_rel, must_exist=False)
        if os.path.lexists(tpath):
            raise ValueError(f"into: {root.display(target_rel)} already exists; name a new folder")
        parent, last = posixpath.split(target_rel)
    else:
        parent, last = posixpath.split(rel)[0], _stem(name)
    budget = wf._Budget()
    written: List[Tuple[str, int, str]] = []
    skipped: List[Dict[str, str]] = []
    made: List[str] = []
    fh, size, apath, _ = wf.open_file(root, rel)
    try:
        if kind == "zip":
            folder = wf._extract_zip(root, parent, f"{last}.zip", fh, budget, written, skipped, made)
        else:
            folder = _new_folder(root, parent, wf.clean(last.replace("/", "_")), made)
            _extract_tar(root, folder, name, fh, size, budget, written, skipped, made)
    except wf.WorkspaceError as exc:
        wf._rollback(root, written, made)
        if exc.status == 413:
            raise wf.WorkspaceError(f"{exc} Nothing was extracted.", 413)
        raise
    finally:
        fh.close()
    prov = wf.provenance(owner, str(apath))
    if prov is not None:
        wf._record(owner, root, written, bool(prov.get("outside")) or not wf.is_own_upload(owner, str(apath)))
    else:
        wf.mark_agent_written(owner, [os.path.join(root.path, r) for r, _s, _h in written], ws=root.path)
    wf.share_agent_written([os.path.join(root.path, r) for r, _s, _h in written], ws=root.path,
                           made_dirs=[os.path.join(root.path, d) for d in made])
    return {"folder": root.display(folder), "extracted": len(written), "skipped": skipped}


def _args(content: str) -> Dict[str, Any]:
    text = (content or "").strip()
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, dict):
            return data
    return {"path": text.split("\n", 1)[0].strip()} if text else {}


class ExtractArchiveTool:
    async def execute(self, content: str, ctx: dict) -> dict:
        from src.workspace import files as wf
        from src.tools.execution import get_active_workspace
        args = _args(content)
        path = str(args.get("path") or "").strip()
        into = str(args.get("into") or "").strip()
        if not path:
            from src.tools.utils import invalid_args
            return invalid_args("extract_archive: path required")
        ws = get_active_workspace()
        if not ws:
            return {"error": "extract_archive: no workspace is set for this chat", "exit_code": 1}
        try:
            result = await asyncio.to_thread(extract_archive, (ctx or {}).get("owner"), ws, path, into)
        except (ValueError, wf.WorkspaceError) as exc:
            return {"error": f"extract_archive: {exc}", "exit_code": 1}
        skipped = result["skipped"]
        lines = [f"Extracted {result['extracted']} file(s) into {result['folder']} (new folder; "
                 "the user can move it to Trash in the Workspace window)."]
        if skipped:
            shown = "; ".join(f"{s['name']} ({s['reason']})" for s in skipped[:20])
            more = f"; +{len(skipped) - 20} more" if len(skipped) > 20 else ""
            lines.append(f"Skipped {len(skipped)}: {shown}{more}")
        return {"output": "\n".join(lines), "exit_code": 0, **result}
