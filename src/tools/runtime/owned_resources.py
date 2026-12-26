"""Resolve owned selectors pre-execution; consume exact server identities."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import re
from typing import TYPE_CHECKING
from src.constants import ATTACHMENT_URI_PREFIX, URI_SCHEME_RE
from src.constants import WIKI_TOOLS
from core.owner_identity import own_rows, owner_known

if TYPE_CHECKING:
    from src.tools.runtime.authority import ExactOperation

from src.tools.runtime.resources import (
    FilesystemResource, FilesystemRoot, FilesystemScope, OwnedIdentityError, OwnedResource, OWNED_TOOL_NAMESPACES,
    ResourceIdentityError,
)

FOLDED_MEMORY_REVISION = "folded:"
_NOUN = {"documents": "document", "threads": "chat", "notes": "page", "memory": "memory",
         "attachments": "attachment"}
_LISTED_BY = {"documents": "manage_documents list", "threads": "list_sessions",
              "notes": "find_wiki",
              "memory": "manage_memory search / list", "attachments": "the chat's upload links"}


_NOTE_GONE = " (a deleted page is in the Trash; the user restores it there)"


def _not_found(namespace, identifier, extra=""):
    noun = _NOUN.get(namespace, "record")
    return OwnedIdentityError("not_found", f"No {noun} of yours matches id '{identifier}'{extra}. "
                              f"Look the id up with {_LISTED_BY.get(namespace, 'its list action')} and retry.")


def _ambiguous(namespace, identifier, ids, fix="pass more characters of the id (or the full id)"):
    from src.constants import OWNED_IDENTITY_CANDIDATES_SHOWN
    noun = _NOUN.get(namespace, "record")
    shown = sorted(ids)[:OWNED_IDENTITY_CANDIDATES_SHOWN]
    more = f" (+{len(ids) - len(shown)} more)" if len(ids) > len(shown) else ""
    nouns = "memories" if noun == "memory" else noun + "s"
    return OwnedIdentityError("ambiguous", f"'{identifier}' matches {len(ids)} {nouns}: {', '.join(shown)}{more}; "
                              f"{fix}.")


def _args(content):
    from src.tools.utils import tool_args
    try:
        return tool_args(content)
    except ValueError:
        raise ResourceIdentityError("Owned resource arguments must be an object") from None


def _selector(args, keys):
    values = [args[k] for k in keys if k in args and args[k] not in (None, "")]
    if any(not isinstance(v, str) or not v.strip() for v in values):
        raise ResourceIdentityError("Record selectors must be strings")
    values = [v.strip() for v in values]
    if len(set(values)) > 1:
        raise ResourceIdentityError("Conflicting record aliases")
    return values[0] if values else ""


def _doc_selector(args, keys):
    """Document selector; list anchors (``#document-<id>``) = bare id."""
    from src.documents.actions import document_ref_id
    _selector(args, keys)
    picked = {k: document_ref_id(args[k]) for k in keys if k in args and args[k] not in (None, "")}
    return _selector(picked, keys)


def _note_title_selector(args):
    """executor's order, first non-empty title / query / text."""
    for key in ("title", "query", "text"):
        value = args.get(key)
        if value in (None, ""):
            continue
        if not isinstance(value, str):
            raise ResourceIdentityError("Record selectors must be strings")
        if value.strip():
            return value.strip()
    return ""


def _revision(row, namespace):
    created = getattr(row, "created_at", None)
    updated = getattr(row, "updated_at", None)
    if created is None or not hasattr(created, "isoformat") or updated is None or not hasattr(updated, "isoformat"):
        raise ResourceIdentityError("Record has no observable revision")
    version = getattr(row, "version_count", "") if namespace == "documents" else ""
    if namespace == "documents" and type(version) is not int:
        raise ResourceIdentityError("Document version is unresolved")
    return f"{created.isoformat()}:{updated.isoformat()}:{version}"


def _record(namespace, owner, thread, row):
    if ((getattr(row, "owner", None) or "") != owner or not isinstance(getattr(row, "id", None), str)
            or row.id in {"", "*"}):
        raise ResourceIdentityError("Record ownership is unresolved")
    linked = str(getattr(row, "session_id", "") or "") if namespace == "documents" else row.id if namespace == "threads" else ""
    return OwnedResource(namespace, owner, thread, namespace, row.id, _revision(row, namespace), linked)


def _row(namespace, identifier, owner):
    if not str(identifier or "").strip():
        raise OwnedIdentityError("missing_arg", f"No {_NOUN.get(namespace, 'record')} id given. Look it up with "
                                 f"{_LISTED_BY.get(namespace, 'its list action')}.")
    if namespace == "notes":
        from src.vault import notes as vault_notes
        note = vault_notes.get_note(identifier, owner)
        if note is None:
            raise _not_found(namespace, identifier, _NOTE_GONE)
        return note
    from core.database import SessionLocal, Document, Session
    model = {"documents": Document, "threads": Session}[namespace]
    with SessionLocal() as db:
        row = db.query(model).filter(model.id == identifier, own_rows(model.owner, owner)).first()
        if row is None:
            raise _not_found(namespace, identifier)
        if namespace == "documents" and not row.is_active:
            raise OwnedIdentityError("trashed", f"Document '{identifier}' is in the Trash. The user restores it "
                                     "from the Documents Trash first; nothing was changed.")
        db.expunge(row)
        return row


@dataclass(frozen=True)
class AttachmentResource:
    record: OwnedResource
    file: FilesystemResource

    def __post_init__(self):
        if not isinstance(self.record, OwnedResource) or not isinstance(self.file, FilesystemResource) or self.file.root.owner != self.record.owner:
            raise ValueError("Malformed attachment identity")

    def to_dict(self):
        return {"record": self.record.to_dict(), "file": self.file.to_dict()}


def _attachment(identifier, owner, thread):
    from src.tools.utils import get_upload_handler
    handler = get_upload_handler()
    if handler is None:
        raise OwnedIdentityError("unavailable", "The upload store is not available right now; try again shortly.")
    info = handler.resolve_upload(identifier, owner=owner, allow_admin=False)
    if not isinstance(info, dict) or info.get("id") != identifier or (info.get("owner") or "") != owner:
        raise _not_found("attachments", identifier, " (removed, expired, or another account's upload)")
    base = handler.upload_dir
    if info.get("workspace") and handler._path_allowed(str(info.get("path") or "")):
        base = os.path.dirname(str(info["path"]))
    root = FilesystemRoot.seal(base, scope=FilesystemScope.PRIVATE, owner=owner)
    file = FilesystemResource.resolve(root, info.get("path"))
    if file.identity.kind != "file":
        raise ResourceIdentityError("Attachment must identify a file")
    revision = str(info.get("checksum_sha256") or info.get("hash") or info.get("uploaded_at") or "")
    if not revision:
        raise ResourceIdentityError("Attachment has no observable revision")
    return AttachmentResource(OwnedResource("attachments", owner, thread, "attachments", identifier, revision), file)


_REVISION_KEY_CONTEXT = b"odysseus/owned-record-revision/v1"


def _revision_key():
    """(key, persistent) for record revisions."""
    from src.trust.approvals.scopes import _grant_key
    base = _grant_key()
    if not base:
        from src.tools.runtime.remote_resources import _CONFIG_KEY
        return _CONFIG_KEY, False
    return hmac.new(base, _REVISION_KEY_CONTEXT, hashlib.sha256).digest(), True


def _stable_revision(value, key=None):
    return hmac.new(key or _revision_key()[0], str(value).encode(), hashlib.sha256).hexdigest()


def _picked(identifier, ids, prefix):
    """Exact id wins; else unique prefix (``prefix``)."""
    if identifier in ids:
        return [identifier]
    return sorted({i for i in ids if i.startswith(identifier)}) if prefix else []


def _folded_memories(owner):
    """Owner's folded atoms {id: row} (tombstoned, line on a page); {} when the vault index is unreadable."""
    try:
        from src.organise import fold as organise_fold
        return {r["id"]: r for r in organise_fold.folded_rows(owner, limit=10_000)
                if isinstance(r.get("id"), str) and r["id"] not in {"", "*"}}
    except Exception:
        return {}


def _trashed_memory_ids(owner):
    try:
        from src.memory import trash as memory_trash
        return {str((r.get("entry") or {}).get("id") or "") for r in memory_trash.list_trashed(owner)} - {""}
    except Exception:
        return set()


def _memory_record(identifier, owner, thread, *, prefix=False, folded=False):
    """Live atom by id / unique prefix; ``folded``: a folded atom too (delete removes its page line)."""
    from src.agent.ai_interaction import _memory_manager
    from src.memory.store import MemoryStoreUnreadable
    if _memory_manager is None:
        raise OwnedIdentityError("unavailable", "The memory store is not available right now; try again shortly.")
    identifier = str(identifier or "").strip()
    if not identifier or identifier == "*":
        raise OwnedIdentityError("not_found", "No memory id given. Look it up with manage_memory search / list.")
    try:
        rows = _memory_manager.load(owner=owner or None)
    except MemoryStoreUnreadable:
        raise OwnedIdentityError("unavailable", "The memory store is temporarily unreadable; try again shortly.")
    live = {row["id"]: row for row in rows if isinstance(row, dict) and (row.get("owner") or "") == owner
            and isinstance(row.get("id"), str) and row["id"] not in {"", "*"} and row.get("timestamp") is not None}
    hits = _picked(identifier, live, prefix)
    folded_rows = {}
    if (folded and identifier not in live) or not hits:
        folded_rows = _folded_memories(owner)
    if folded and identifier not in live:
        hits = _picked(identifier, live.keys() | folded_rows.keys(), prefix)
    if not hits and not folded:
        folded_hits = _picked(identifier, folded_rows, prefix)
        if len(folded_hits) == 1:
            where = folded_rows[folded_hits[0]].get("path") or "a wiki page"
            raise OwnedIdentityError("not_found", f"Memory '{folded_hits[0]}' was folded into {where} and is no "
                                     f"longer an atom: edit that line with write_wiki on {where}; "
                                     "manage_memory delete still removes it.")
    if len(hits) > 1:
        raise _ambiguous("memory", identifier, hits)
    if not hits:
        trashed = _picked(identifier, _trashed_memory_ids(owner), prefix)
        if len(trashed) == 1:
            raise OwnedIdentityError("trashed", f"Memory '{trashed[0]}' was deleted and is in the Trash. The user "
                                     "restores it from the Memory window's Trash; nothing was changed.")
        raise _not_found("memory", identifier, " (deleted, or folded and later removed)")
    memory_id = hits[0]
    if memory_id in live:
        revision = _stable_revision(json.dumps(live[memory_id], sort_keys=True, allow_nan=False))
    else:
        row = {k: folded_rows[memory_id].get(k) for k in ("id", "text", "page", "path", "anchor", "folded_at")}
        revision = FOLDED_MEMORY_REVISION + _stable_revision(json.dumps(row, sort_keys=True, allow_nan=False))
    return OwnedResource("memory", owner, thread, "memory", memory_id, revision)


def _changed(namespace, identifier, error=None):
    """Bound item differs (or is gone) at re-resolution."""
    noun = _NOUN.get(namespace, "record").capitalize()
    why = f" ({error})" if error else ""
    return OwnedIdentityError("changed", f"{noun} '{identifier}' changed or was removed since it was checked{why}; "
                              "look it up again before retrying.")


@dataclass(frozen=True)
class BoundOwnedOperation:
    operation: "ExactOperation"
    execution_input: str
    request_id: str
    owner: str
    thread_id: str
    resources: tuple[OwnedResource, ...]
    attachments: tuple[AttachmentResource, ...] = ()
    document_id: str = ""
    document_version: int | None = None
    document_digest: str = ""

    def __post_init__(self):
        from src.tools.runtime.authority import ExactOperation
        if (not isinstance(self.operation, ExactOperation) or not owner_known(self.owner) or not self.thread_id
                or any(not isinstance(v, str) for v in (self.execution_input, self.request_id, self.owner, self.thread_id, self.document_id, self.document_digest))
                or not isinstance(self.resources, tuple) or not self.resources
                or any(not isinstance(r, OwnedResource) or (r.owner, r.thread_id) != (self.owner, self.thread_id) for r in self.resources)
                or not isinstance(self.attachments, tuple) or any(not isinstance(a, AttachmentResource) for a in self.attachments)):
            raise ValueError("Malformed owned resource operation")
        namespace = OWNED_TOOL_NAMESPACES.get(self.operation.tool)
        if (any(r.namespace != namespace or r.collection != namespace or (r.record_id != "*" and not r.revision) for r in self.resources)
                or tuple(a.record for a in self.attachments) != tuple(r for r in self.resources if r.namespace == "attachments")):
            raise ValueError("Malformed owned resource identity")
        if self.document_id:
            if (type(self.document_version) is not int or self.document_version < 1
                    or not re.fullmatch(r"[0-9a-f]{64}", self.document_digest)
                    or not any(r.namespace == "documents" and r.record_id == self.document_id for r in self.resources)):
                raise ValueError("Malformed document binding")
        elif any(r.namespace == "documents" and r.record_id != "*" for r in self.resources):
            raise ValueError("Missing document binding")

    def to_dict(self):
        from src.tools.runtime.remote_resources import configuration_incarnation
        return {"request_id": self.request_id, "owner": self.owner, "thread_id": self.thread_id,
                "tool": self.operation.transport_tool,
                "execution_input_digest": configuration_incarnation(self.execution_input),
                "resources": [r.to_dict() for r in self.resources],
                "attachments": [a.to_dict() for a in self.attachments],
                "document_id": self.document_id, "document_version": self.document_version,
                "document_digest": self.document_digest}

    def validate(self):
        for resource in self.resources:
            if resource.record_id == "*":
                continue
            try:
                if resource.namespace == "attachments":
                    expected = next((a for a in self.attachments if a.record == resource), None)
                    current = _attachment(resource.record_id, self.owner, self.thread_id)
                    if expected is None or current != expected:
                        raise _changed("attachments", resource.record_id)
                    expected.file.validate()
                elif resource.namespace == "memory":
                    current = _memory_record(resource.record_id, self.owner, self.thread_id,
                                             folded=resource.revision.startswith(FOLDED_MEMORY_REVISION))
                    if current != resource:
                        raise _changed("memory", resource.record_id)
                elif _record(resource.namespace, self.owner, self.thread_id,
                             _row(resource.namespace, resource.record_id, self.owner)) != resource:
                    raise _changed(resource.namespace, resource.record_id)
            except OwnedIdentityError as error:
                if error.kind in {"changed", "unavailable"}:
                    raise
                raise _changed(resource.namespace, resource.record_id, error) from error


def _list_form(tool, action, args) -> bool:
    """list-form call (src/tools/list_forms.py); each item resolved owner-scoped by the tool."""
    from src.tools import list_forms
    from src.trust.capabilities import _ACTION_ALIASES
    action = str(action or "").replace("-", "_").strip().lower()
    action = (_ACTION_ALIASES.get(tool) or {}).get(action, action)
    return list_forms.form_for(tool, action, args or {}) is not None


def needs_owned_binding(operation):
    if operation.tool == "app_api":
        # Internal token can't bypass owner namespaces.
        from urllib.parse import unquote, urlsplit
        import posixpath
        args = _args(operation.input)
        path = args.get("path", "")
        if not isinstance(path, str):
            raise ResourceIdentityError("Malformed internal resource selector")
        for _ in range(4):
            decoded = unquote(path)
            if decoded == path:
                break
            path = decoded
        if "%" in path or "\\" in path:
            raise ResourceIdentityError("Unresolved internal resource selector")
        path = posixpath.normpath(urlsplit(path).path)
        private = {"document", "documents", "session", "sessions", "history", "chat", "chats",
                   "notes", "memory", "vault", "upload", "uploads", "attachments",
                   "shell", "model"}
        segments = path.strip("/").split("/")
        if len(segments) >= 2 and segments[0] == "api" and segments[1].casefold() in private:
            raise ResourceIdentityError("Owned records require a dedicated resource-bound tool")
        return False
    if operation.tool not in OWNED_TOOL_NAMESPACES:
        return False
    if operation.tool in {"extract_text", "inspect_media", "transcribe_media"}:
        return re.search(URI_SCHEME_RE + "attachment/", operation.input) is not None
    return True


def resolve_owned_operation(operation, *, owner, thread_id, request_id="", document_id=None):
    if not owner_known(owner) or not thread_id:
        raise ResourceIdentityError("Owned operations require an owner and invocation thread")
    if document_id is not None and (not isinstance(document_id, str) or not document_id.strip()):
        raise ResourceIdentityError("Malformed server document selector")
    namespace = OWNED_TOOL_NAMESPACES[operation.tool]
    args = _args(operation.input) if operation.tool not in {"create_document", "edit_document", "update_document", "suggest_document", "send_to_session", "create_session", "list_sessions", "search_chats", "read_chat", "manage_session", "manage_memory"} else {}
    execution_input = operation.input
    resources = []
    attachments = []
    doc_id = ""
    doc_version = None
    doc_digest = ""
    collection = lambda: OwnedResource(namespace, owner, thread_id, namespace, "*")
    if namespace == "documents":
        action = str(args.get("action") or "list").strip().lower()
        pair = (operation.tool == "manage_documents" and action == "diff"
                and _selector(args, ("a",)) and _selector(args, ("b",)))
        if operation.tool == "create_document" or (operation.tool == "manage_documents" and action in {
                "list", "search", "find", "tidy", "bulk_move", "import"}) or _list_form(operation.tool, action, args):
            resources.append(collection())
        elif pair:
            # two-document diff; both must be the owner's
            rows = [_row(namespace, _doc_selector(args, (key,)), owner) for key in ("a", "b")]
            resources.extend(_record(namespace, owner, thread_id, row) for row in rows)
            from src.tools.approvals import document_content_digest
            doc_id, doc_version = rows[0].id, rows[0].version_count
            doc_digest = document_content_digest(rows[0].current_content)
        else:
            identifier = _doc_selector(args, ("document_id", "id", "uid")) or document_id or ""
            if identifier in {"active", "current"}:
                if not document_id or document_id in {"active", "current", "latest"}:
                    raise OwnedIdentityError("not_found", f"No document is open in this chat, so '{identifier}' "
                                             "names nothing. Pass a document_id from manage_documents list.")
                identifier = document_id
            if not identifier and operation.tool == "manage_documents" and action != "delete":
                raise OwnedIdentityError("missing_arg", f"manage_documents {action} needs a document_id. "
                                         "Look it up with manage_documents list.")
            if not identifier or identifier == "latest":
                from core.database import SessionLocal, Document
                with SessionLocal() as db:
                    row = db.query(Document).filter(own_rows(Document.owner, owner), Document.is_active == True).order_by(Document.updated_at.desc(), Document.id).first()
                    identifier = row.id if row is not None else ""
            if not identifier:
                raise OwnedIdentityError("not_found", "You have no documents to work on yet; nothing was changed.")
            row = _row(namespace, identifier, owner)
            resources.append(_record(namespace, owner, thread_id, row))
            doc_id, doc_version = row.id, row.version_count
            from src.tools.approvals import document_content_digest
            doc_digest = document_content_digest(row.current_content)
            if operation.tool == "manage_documents":
                for key in ("id", "uid"):
                    args.pop(key, None)
                args["document_id"] = doc_id
                execution_input = json.dumps(args, sort_keys=True)
    elif namespace == "threads":
        if operation.tool in {"list_sessions", "search_chats", "read_chat", "create_session"}:
            resources.append(collection())
        else:
            if operation.tool == "send_to_session":
                identifier, _, message = operation.input.partition("\n")
                identifier = identifier.strip()
            else:
                if operation.input.lstrip().startswith("{"):
                    args = _args(operation.input)
                else:
                    lines = operation.input.strip().split("\n", 2)
                    args = {"action": lines[0], "session_id": lines[1] if len(lines) > 1 else ""}
                    if len(lines) > 2:
                        args["value"] = lines[2]
                if args.get("action") == "list":
                    resources.append(collection())
                identifier = _selector(args, ("session_id", "session", "id"))
            if not resources:
                identifier = thread_id if identifier.lower() == "current" else identifier
                row = _row(namespace, identifier, owner)
                resources.append(_record(namespace, owner, thread_id, row))
                if operation.tool == "send_to_session":
                    execution_input = row.id + "\n" + message
                else:
                    args.pop("id", None)
                    args.pop("session", None)
                    args["session_id"] = row.id
                    execution_input = json.dumps(args, sort_keys=True)
    elif namespace == "notes":
        action = str(args.get("action") or "").strip().lower().replace("-", "_")
        from src.vault import knowledge as vault_knowledge
        if operation.tool in WIKI_TOOLS:
            from src.tools import wiki_actions
            action = wiki_actions.resolve(operation.tool, args) or "map"
            vault_call = True
        else:
            vault_call = vault_knowledge.handles(action, args)
        if action in {"list", "search", "find", "add", "create", "new", "save",
                      "manual",
                      "bulk_tag", "bulk_move", "archive_old",
                      "retarget",
                      "tidy",
                      "okf_export", "okf_import", "attach", "rehome",
                      "canvas", "canvas_edit"} or _list_form(operation.tool, action, args):
            resources.append(collection())
        elif vault_call:
            args = vault_knowledge.page_args(owner or None, args, action)
            rel = vault_knowledge.target_path(owner or None, action, args) if action != "daily" else None
            found = vault_knowledge.locate(owner or None, {"path": rel}, required=False) if rel else None
            if found and found[0].lower() != rel.lower():
                found = None
            row_id = None
            if found:
                from src.vault import notes as vault_notes
                hit = vault_notes.get_note(found[1], owner)
                row_id = hit.id if hit is not None else None
            if row_id:
                row = _row(namespace, row_id, owner)
                resources.append(_record(namespace, owner, thread_id, row))
                if action == "write" and not vault_knowledge._named_by_path(args):
                    # Title kept so duplicate overwrite refused.
                    pass
                else:
                    named = vault_knowledge.bare_name(args)
                    for key in ("id", "note_id", "noteId", "page", "target"):
                        args.pop(key, None)
                    if action == "write":
                        args.pop("folder", None)
                        args.pop("title", None)
                    args["path"] = found[0]
                    if named:
                        args[vault_knowledge.NAMED_KEY] = named
                    execution_input = json.dumps(args, sort_keys=True)
            else:
                resources.append(collection())
        else:
            raise ResourceIdentityError("Page action is unresolved")
    elif namespace == "attachments":
        selector = args.get("path")
        match = re.fullmatch(URI_SCHEME_RE + r"attachment/([A-Za-z0-9_-]+(?:\.[A-Za-z0-9]+)?)", selector or "")
        if match is None:
            raise OwnedIdentityError("missing_arg", "path must be an attachment link (outis://attachment/<id>) "
                                     "as the chat shows it.")
        attachment = _attachment(match[1], owner, thread_id)
        resources.append(attachment.record)
        attachments.append(attachment)
    elif namespace == "memory":
        from src.agent.ai_interaction import _manage_memory_lines
        lines = _manage_memory_lines(operation.input)
        if not lines:
            raise ResourceIdentityError("Memory action is unresolved")
        action = lines[0].strip().lower()
        payload = _args(operation.input) if operation.input.lstrip().startswith("{") else {}
        if action in {"list", "search", "add", "dedupe", "fold", "sources"} or _list_form(operation.tool, action, payload):
            resources.append(collection())
        elif action in {"edit", "delete"} and len(lines) >= 2 and lines[1].strip():
            from src.memory.context import memory_ref_id
            resource = _memory_record(memory_ref_id(lines[1]), owner, thread_id, prefix=True,
                                      folded=action == "delete")
            resources.append(resource)
            lines[1] = resource.record_id
            execution_input = "\n".join(lines)
        elif action in {"edit", "delete"}:
            from src.agent.ai_interaction import memory_hint_text, missing_memory_id
            raise OwnedIdentityError("not_found", missing_memory_id(action, memory_hint_text(lines, payload), owner))
        else:  # never bound: an action the executor lacks names no record
            raise OwnedIdentityError("unknown_action", f"manage_memory has no action '{action}'. Use: list, add, "
                                     "edit, delete, search, dedupe, fold, sources.")
    bound = BoundOwnedOperation(operation, execution_input, request_id, owner, thread_id,
                                tuple(resources), tuple(attachments), doc_id, doc_version, doc_digest)
    bound.validate()
    return bound


def admit_owned_operation(authority, operation, *, document_id=None, approved=None, exact_admission=False):
    bound = (approved if approved is not None else resolve_owned_operation(operation, owner=authority.owner,
             thread_id=authority.session_id, request_id=authority.request_id, document_id=document_id))
    if (not isinstance(bound, BoundOwnedOperation) or bound.operation != operation
            or (bound.owner, bound.thread_id) != (authority.owner, authority.session_id)
            or (bound.request_id and bound.request_id != authority.request_id)):
        raise ResourceIdentityError("Owned operation approval binding changed")
    if not all(any(scope.permits(r) for scope in authority.owned_scopes) for r in bound.resources):
        if not (approved is not None and exact_admission and not authority.inherited and not authority.owned_scopes):
            raise ResourceIdentityError("Owned resource exceeds parent/request scope")
    bound.validate()
    return bound


_ACTIVE = ContextVar("owned_resource_operation", default=None)


def active_owned_operation():
    return _ACTIVE.get()


@contextmanager
def bind_owned_operation(operation):
    if operation is not None:
        if not isinstance(operation, BoundOwnedOperation):
            raise TypeError("Owned operation must be server-owned")
        operation.validate()
    token = _ACTIVE.set(operation)
    try:
        yield operation
    finally:
        _ACTIVE.reset(token)


def bound_attachment_path(owner, selector):
    operation = active_owned_operation()
    if operation is None:
        return None
    operation.validate()
    for attachment in operation.attachments:
        if (owner or "") == operation.owner and selector in (
                ATTACHMENT_URI_PREFIX + attachment.record.record_id,
                "odysseus://attachment/" + attachment.record.record_id):
            return attachment.file.path
    raise ResourceIdentityError("Attachment is not declared by this operation")
