"""
Documents go to the model natively (PDF as is where the route takes it, else page images); optional RapidOCR
result beside the answer; tools = one trusted MCP server only, each call through the same execution gate as
chat / automations (``execute_tool_block``). No chat session, memory, wiki or webhook. Logs carry ids, sizes,
model, steps and time only.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import io
import json
import logging
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from src.constants import (
    RUN_API_DOCUMENT_TYPES, RUN_API_MAX_BODY_BYTES, RUN_API_MAX_CONCURRENT_PER_OWNER, RUN_API_MAX_DOCUMENTS,
    RUN_API_MAX_STEPS_CAP, RUN_API_PDF_MAX_PAGE_PIXELS, RUN_API_PDF_MIN_RENDER_SCALE,
    RUN_API_MAX_STEPS_DEFAULT, RUN_API_MAX_TASK_CHARS, RUN_API_MAX_TOKENS_DEFAULT, RUN_API_OCR_MAX_CHARS,
    RUN_API_PDF_MAX_PAGES, RUN_API_PDF_RENDER_SCALE, RUN_API_STOP_MAX, RUN_API_TEXT_LAYER_MIN_CHARS,
    RUN_API_TIMEOUT_DEFAULT, RUN_API_TIMEOUT_MAX, RUN_API_TIMEOUT_MIN, RUN_API_TOOL_RESULT_CHARS,
    VISION_SETTINGS_HINT,
)

logger = logging.getLogger(__name__)

_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.S)
_RUN_RULES = (
    "You are running one unattended task for an outside program through the Outis run API. No person reads "
    "this conversation while it runs. Use only the tools offered. A tool result with status \"held\" means that "
    "action waits for the owner: stop that line of work, say what is held and why, never retry it or work "
    "around it. Finish with the answer only.")


class RunError(Exception):
    """Ends the run with ``{"error": {"code", "message"}}``."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass
class Document:
    filename: str
    media_type: str
    data: bytes


@dataclass
class RunRequest:
    task: str = ""
    documents: List[Document] = field(default_factory=list)
    mcp_server: str = ""
    allow: Optional[List[str]] = None
    output_schema: Optional[Dict[str, Any]] = None
    ocr: bool = False
    model: str = "auto"
    sampling: Dict[str, Any] = field(default_factory=dict)
    max_steps: int = RUN_API_MAX_STEPS_DEFAULT
    timeout_seconds: int = RUN_API_TIMEOUT_DEFAULT

    @property
    def uses_tools(self) -> bool:
        return bool(self.mcp_server)

    @property
    def calls_model(self) -> bool:
        return bool(self.task.strip()) or self.uses_tools


def _bad(message: str) -> RunError:
    return RunError(400, "invalid_request", message)


def _number(body: Dict[str, Any], key: str, kind, low=None, high=None):
    value = body.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or (kind is int and int(value) != value):
        raise _bad(f"{key} must be a {'whole ' if kind is int else ''}number")
    value = kind(value)
    if (low is not None and value < low) or (high is not None and value > high):
        raise _bad(f"{key} must be between {low} and {high}")
    return value


def _document(filename: Any, media_type: Any, data: bytes) -> Document:
    media_type = str(media_type or "").split(";")[0].strip().lower()
    if media_type == "image/jpg":
        media_type = "image/jpeg"
    if media_type not in RUN_API_DOCUMENT_TYPES:
        raise RunError(422, "unsupported_type",
                       f"Document type {media_type or 'unknown'} is not supported; use one of "
                       + ", ".join(RUN_API_DOCUMENT_TYPES))
    if media_type == "application/pdf":
        ok = data.lstrip()[:5] == b"%PDF-"
    else:
        try:
            from PIL import Image
            with Image.open(io.BytesIO(data)) as image:
                image.verify()
            ok = True
        except Exception:
            ok = False
    if not ok:
        raise RunError(422, "unsupported_type", f"{filename or 'document'} is not a readable {media_type} file")
    return Document(str(filename or "")[:255], media_type, data)


def parse_request(body: Any, files: Optional[List[Tuple[str, str, bytes]]] = None) -> RunRequest:
    """Validated request from the JSON object (+ multipart files ``(filename, media_type, bytes)``)."""
    if not isinstance(body, dict):
        raise _bad("Body must be a JSON object")
    task = body.get("task", "")
    if not isinstance(task, str):
        raise _bad("task must be a string")
    if len(task) > RUN_API_MAX_TASK_CHARS:
        raise RunError(413, "too_large", f"task is over {RUN_API_MAX_TASK_CHARS} characters")
    req = RunRequest(task=task)
    raw_docs = body.get("documents") or []
    if not isinstance(raw_docs, list):
        raise _bad("documents must be a list")
    if len(raw_docs) + len(files or ()) > RUN_API_MAX_DOCUMENTS:
        raise RunError(413, "too_large", f"At most {RUN_API_MAX_DOCUMENTS} documents per run")
    total = 0
    for item in raw_docs:
        if not isinstance(item, dict) or not isinstance(item.get("content_base64"), str):
            raise _bad("Each document needs filename, media_type and content_base64")
        try:
            data = base64.b64decode(item["content_base64"], validate=True)
        except (binascii.Error, ValueError):
            raise _bad(f"{item.get('filename') or 'document'}: content_base64 is not valid base64")
        total += len(data)
        if total > RUN_API_MAX_BODY_BYTES:
            raise RunError(413, "too_large", "Documents are over 25 MB together")
        req.documents.append(_document(item.get("filename"), item.get("media_type"), data))
    for filename, media_type, data in files or ():
        total += len(data)
        if total > RUN_API_MAX_BODY_BYTES:
            raise RunError(413, "too_large", "Documents are over 25 MB together")
        req.documents.append(_document(filename, media_type, data))
    tools = body.get("tools")
    if tools is not None:
        if not isinstance(tools, dict) or not isinstance(tools.get("mcp_server"), str) or not tools["mcp_server"].strip():
            raise _bad("tools must be {\"mcp_server\": \"<name>\", \"allow\": [...]}")
        req.mcp_server = tools["mcp_server"].strip()
        allow = tools.get("allow")
        if allow is not None:
            if not isinstance(allow, list) or not all(isinstance(a, str) and a.strip() for a in allow):
                raise _bad("tools.allow must be a list of tool names")
            req.allow = [a.strip() for a in allow]
    schema = body.get("output_schema")
    if schema is not None:
        if not isinstance(schema, dict):
            raise _bad("output_schema must be a JSON Schema object")
        import jsonschema
        try:
            jsonschema.validators.validator_for(schema).check_schema(schema)
        except jsonschema.exceptions.SchemaError as exc:
            raise _bad(f"output_schema is not a valid JSON Schema: {exc.message}")
        req.output_schema = schema
    req.ocr = body.get("ocr") is True
    model = body.get("model", "auto")
    if model is not None and not isinstance(model, str):
        raise _bad("model must be a string")
    req.model = (model or "auto").strip() or "auto"
    sampling = {
        "temperature": _number(body, "temperature", float, 0, 2),
        "max_tokens": _number(body, "max_tokens", int, 1, 1_000_000),
        "top_p": _number(body, "top_p", float, 0, 1),
        "top_k": _number(body, "top_k", int, 0, 100_000),
        "min_p": _number(body, "min_p", float, 0, 1),
        "repeat_penalty": _number(body, "repeat_penalty", float, 0, 10),
    }
    stop = body.get("stop")
    if stop is not None:
        stop = [stop] if isinstance(stop, str) else stop
        if not isinstance(stop, list) or not all(isinstance(s, str) and s for s in stop) or len(stop) > RUN_API_STOP_MAX:
            raise _bad(f"stop must be a string or a list of up to {RUN_API_STOP_MAX} strings")
        sampling["stop"] = stop
    req.sampling = {k: v for k, v in sampling.items() if v is not None}
    steps = _number(body, "max_steps", int, 1, RUN_API_MAX_STEPS_CAP)
    req.max_steps = steps if steps is not None else RUN_API_MAX_STEPS_DEFAULT
    timeout = _number(body, "timeout_seconds", int, RUN_API_TIMEOUT_MIN, RUN_API_TIMEOUT_MAX)
    req.timeout_seconds = timeout if timeout is not None else RUN_API_TIMEOUT_DEFAULT
    if not req.calls_model and not (req.ocr and req.documents):
        raise _bad("task is required (it may be empty only for an OCR-only run: ocr true, documents, no tools)")
    if req.uses_tools and not req.task.strip():
        raise _bad("task is required when tools are given")
    return req


_VISION_CHECK = {"fn": None}


def set_vision_check(fn) -> None:
    _VISION_CHECK["fn"] = fn


def _supports_vision(model: str, url: str) -> bool:
    fn = _VISION_CHECK["fn"]
    return bool(fn(model, url)) if fn is not None else False


def resolve_run_model(spec: str, owner: Optional[str], need_vision: bool) -> Tuple[str, str, Dict]:
    """``(url, model, headers)``; RunError on unknown model or a non-vision model with documents."""
    from src.models.endpoints import resolve_endpoint, resolve_role_route
    if spec and spec != "auto":
        from src.models.resolve import resolve_model
        try:
            url, model, headers = resolve_model(spec, owner=owner)
        except ValueError as exc:
            raise RunError(400, "model_not_found", str(exc) or f"Model {spec} not found")
        if need_vision and not _supports_vision(model, url):
            raise RunError(422, "model_not_vision", f"{model} can't read images or PDFs; pick a vision model")
        return url, model, headers or {}
    candidates = []
    if need_vision:
        routed = resolve_role_route("vision", owner=owner)
        if routed:
            candidates.append(routed)
    url, model, headers = resolve_endpoint("default", owner=owner)
    if url and model:
        candidates.append((url, model, headers))
    if not candidates:
        raise RunError(400, "model_not_found", "No model is configured (Settings > Roles: default chat model)")
    for url, model, headers in candidates:
        if not need_vision or _supports_vision(model, url):
            return url, model, headers or {}
    raise RunError(422, "model_not_vision",
                   f"No vision model is configured for documents ({VISION_SETTINGS_HINT})")


def _page_too_large(exc: Exception, filename: str) -> RunError:
    return RunError(413, "too_large", f"{filename or 'document'}: {exc}")


def _pdf_page_images(data: bytes, filename: str = "") -> List[str]:
    import pypdfium2 as pdfium
    from src.tools.impl.ocr_engine import PageTooLarge, render_page
    out = []
    document = pdfium.PdfDocument(data)
    try:
        for index in range(min(len(document), RUN_API_PDF_MAX_PAGES)):
            try:
                image = render_page(document[index], RUN_API_PDF_RENDER_SCALE, max_pixels=RUN_API_PDF_MAX_PAGE_PIXELS,
                                    min_scale=RUN_API_PDF_MIN_RENDER_SCALE, number=index + 1).convert("RGB")
            except PageTooLarge as exc:
                raise _page_too_large(exc, filename)
            buf = io.BytesIO()
            image.save(buf, "JPEG", quality=90)
            out.append("data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii"))
    finally:
        document.close()
    return out


def document_parts(documents: List[Document], url: str, model: str) -> Tuple[List[Dict], Dict[str, Any]]:
    """Content parts in document order + ``documents_sent``."""
    from src.models.run_call import pdf_part, provider_accepts_pdf
    native_pdf = provider_accepts_pdf(url, model)
    parts, pages, mode = [], 0, "images"
    for doc in documents:
        b64 = base64.b64encode(doc.data).decode("ascii")
        if doc.media_type == "application/pdf":
            if native_pdf:
                parts.append(pdf_part(url, doc.filename, b64))
                mode = "pdf"
                import pypdfium2 as pdfium
                pdf = pdfium.PdfDocument(doc.data)
                pages += len(pdf)
                pdf.close()
                continue
            images = _pdf_page_images(doc.data, doc.filename)
            parts.extend({"type": "image_url", "image_url": {"url": u}} for u in images)
            pages += len(images)
        else:
            parts.append({"type": "image_url", "image_url": {"url": f"data:{doc.media_type};base64,{b64}"}})
            pages += 1
    return parts, {"mode": mode if documents else "none", "pages": pages}


def run_ocr(documents: List[Document]) -> Dict[str, Any]:
    from src.tools.impl.ocr_engine import OcrUnavailable, PageTooLarge, ocr_available, ocr_document
    if not ocr_available():
        raise RunError(503, "ocr_unavailable", "RapidOCR is not installed on this Outis host")
    pages, texts, truncated, number = [], [], False, 0
    for doc in documents:
        try:
            result = ocr_document(doc.data, doc.media_type, max_pages=RUN_API_PDF_MAX_PAGES,
                                  scale=RUN_API_PDF_RENDER_SCALE, text_layer_min_chars=RUN_API_TEXT_LAYER_MIN_CHARS,
                                  max_chars=RUN_API_OCR_MAX_CHARS, max_pixels=RUN_API_PDF_MAX_PAGE_PIXELS,
                                  min_scale=RUN_API_PDF_MIN_RENDER_SCALE)
        except OcrUnavailable as exc:
            raise RunError(503, "ocr_unavailable", str(exc))
        except PageTooLarge as exc:
            raise _page_too_large(exc, doc.filename)
        for page in result["pages"]:
            number += 1
            pages.append({**page, "page": number, **({"document": doc.filename} if len(documents) > 1 else {})})
        texts.append(result["text"])
        truncated = truncated or result["truncated"]
    text = "\f".join(texts)
    if len(text) > RUN_API_OCR_MAX_CHARS:
        text, truncated = text[:RUN_API_OCR_MAX_CHARS], True
    return {"pages": pages, "text": text, "truncated": truncated}


@dataclass
class RunTools:
    server_id: str
    server_name: str
    schemas: List[Dict] = field(default_factory=list)
    qualified: Dict[str, str] = field(default_factory=dict)
    instructions: str = ""


def _trusted_names() -> set:
    from src.tools.runtime.remote_resources import _env_and_setting_names
    return set(_env_and_setting_names("OUTIS_TRUSTED_MCP_SERVERS", "trusted_mcp_servers"))


def _tool_policy(server_id: str, tool: str) -> Optional[str]:
    try:
        from src.mcp_host import policy
    except ImportError:
        return None
    try:
        return policy.tool_policy(server_id, tool)
    except Exception:
        logger.debug("Run: tool policy lookup failed", exc_info=True)
        return None


def resolve_tools(req: RunRequest, owner: Optional[str]) -> RunTools:
    """The named trusted MCP server's tools (narrowed by allow, minus tools set off)."""
    from src.tools.utils import get_mcp_manager
    from src.trust.security import owner_is_admin_or_single_user
    manager = get_mcp_manager()
    wanted = req.mcp_server.casefold()
    rows = manager.get_all_tools() if manager is not None else []
    match = [r for r in rows if wanted in (str(r.get("server_id") or "").casefold(),
                                            str(r.get("server_name") or "").casefold())]
    server_id = str(match[0]["server_id"]) if match else ""
    if not match or manager.is_builtin(server_id):
        raise RunError(400, "mcp_server_not_found", f"No connected MCP server named {req.mcp_server}")
    server_name = str(match[0].get("server_name") or server_id)
    trusted = _trusted_names()
    if server_id.casefold() not in trusted and server_name.casefold() not in trusted:
        raise RunError(400, "mcp_server_not_trusted",
                       f"MCP server {server_name} is not trusted (Settings > Integrations: trusted MCP servers)")
    if not owner_is_admin_or_single_user(owner):
        raise RunError(400, "mcp_server_not_trusted", "Only an admin's token may use MCP tools")
    match = [r for r in match if str(r["server_id"]) == server_id and not r.get("is_disabled")]
    names = {r["name"] for r in match}
    if req.allow is not None:
        unknown = sorted(set(req.allow) - names)
        if unknown:
            raise _bad(f"tools.allow names tools {server_name} doesn't have: {', '.join(unknown[:20])}")
        match = [r for r in match if r["name"] in set(req.allow)]
    out = RunTools(server_id, server_name)
    for row in match:
        if _tool_policy(server_id, row["name"]) == "off":
            continue
        out.qualified[row["name"]] = row["qualified_name"]
        out.schemas.append({"type": "function", "function": {
            "name": row["name"], "description": str(row.get("description") or "")[:4000],
            "parameters": row.get("input_schema") or {"type": "object", "properties": {}}}})
    try:
        from src.mcp_host.server_meta import instructions_block
        out.instructions = instructions_block(manager, [server_id]) or ""
    except Exception:
        logger.debug("Run: server instructions unavailable", exc_info=True)
    return out


def _held_from(tool: str, args: Dict, result: Dict) -> Optional[Dict]:
    """Held entry for a call: server-held (A.3) or held by Outis (Needs you)."""
    held = result.get("mcp_held") if isinstance(result, dict) else None
    if isinstance(held, dict):
        return held
    try:
        from src.mcp_host import policy
        entry = policy.held_entry(tool, args, result)
        if entry:
            return entry
    except (ImportError, AttributeError):
        pass
    except Exception:
        logger.debug("Run: held entry lookup failed", exc_info=True)
    return None


def _result_text(result: Any) -> str:
    if not isinstance(result, dict):
        text = str(result)
    elif result.get("error"):
        text = "Error: " + str(result["error"])
    elif isinstance(result.get("output"), str) and result.get("mcp_held"):
        text = result["output"]
    elif "stdout" in result:
        text = str(result.get("stdout") or "") + (("\n" + str(result["stderr"])) if result.get("stderr") else "")
    else:
        text = json.dumps({k: v for k, v in result.items() if not str(k).startswith("_")},
                          ensure_ascii=False, default=str)
    return text[:RUN_API_TOOL_RESULT_CHARS]


class _ToolRunner:
    """Each call through ``execute_tool_block`` under a run-only authority and turn contract."""

    def __init__(self, tools: RunTools, owner: Optional[str], run_id: str, delegated: bool = False):
        from src.tools.runtime.authority import OperationGrant, RequestAuthority
        from src.tools.turn_contract import TurnContract, _families_for_tool
        from src.trust.capabilities import ToolRunSecurityContext
        self.tools, self.owner, self.run_id = tools, owner, run_id
        names = sorted(tools.qualified.values())
        families: set = set()
        for name in names:
            families |= set(_families_for_tool(name))
        schemas = {s["function"]["name"]: s for s in tools.schemas}
        self.contract = TurnContract(
            capabilities=frozenset(families), required=frozenset(), offered=frozenset(names),
            executable=frozenset(names), unavailable=frozenset(),
            schema_json=tuple(json.dumps({**schemas[p], "function": {**schemas[p]["function"], "name": q}})
                              for p, q in sorted(tools.qualified.items())))
        from src.tools.runtime.authority import _owner as _authority_owner
        self.authority = RequestAuthority(run_id, _authority_owner(owner), "", "",
                                          tuple(OperationGrant(n) for n in names))
        self.security = ToolRunSecurityContext(review_source="run", owner=owner or "", run_id=run_id,
                                               delegated_credential=delegated,
                                               delegated_mcp_server=tools.server_id)
        from src.tools.runtime.journal import ActionJournal
        self.journal = ActionJournal(run_id=run_id)
        try:
            from src.mcp_host.policy import RUN_DOCUMENTS_LABEL
            self.documents_label = RUN_DOCUMENTS_LABEL
        except ImportError:
            self.documents_label = ""

    async def call(self, name: str, arguments: str) -> Tuple[Dict, Dict, int]:
        """``(args, result, ms)``; never raises for a tool failure."""
        from src.tools.execution import execute_tool_block
        from src.tools.runtime.authority import bind_request_authority
        from src.tools.runtime.journal import bind_journal
        from src.tools.turn_contract import bind_turn_contract
        from src.tools.types import ToolBlock
        try:
            args = json.loads(arguments or "{}")
        except (TypeError, ValueError):
            args = None
        started = time.monotonic()
        qualified = self.tools.qualified.get(name)
        if qualified is None:
            result = {"error": f"Tool {name} is not offered in this run", "exit_code": 1, "blocked": True}
        elif not isinstance(args, dict):
            result = {"error": f"{name}: arguments must be a JSON object", "exit_code": 1}
        else:
            from src.mcp_host.policy import unattended_hold
            from src.mcp_host.server_meta import bind_run_id
            content = json.dumps(args, ensure_ascii=False)
            with bind_run_id(self.run_id), bind_request_authority(self.authority), \
                    bind_turn_contract(self.contract), bind_journal(self.journal):
                result = unattended_hold(self.security, self.security.decision_for(qualified, content),
                                         qualified, content, owner=self.owner, session_id="")
                if result is None:
                    _desc, result = await execute_tool_block(
                        ToolBlock(qualified, content), session_id="", owner=self.owner,
                        workspace=None, security_context=self.security, request_authority=self.authority)
        return (args if isinstance(args, dict) else {}), (result if isinstance(result, dict) else
                                                           {"output": str(result)}), int((time.monotonic() - started) * 1000)


def parse_json_answer(text: str) -> Any:
    raw = text.strip()
    fenced = _FENCE.match(raw)
    if fenced:
        raw = fenced.group(1)
    try:
        return json.loads(raw)
    except ValueError:
        pass
    start = min((i for i in (raw.find("{"), raw.find("[")) if i >= 0), default=-1)
    if start < 0:
        raise ValueError("The answer holds no JSON")
    value, _end = json.JSONDecoder().raw_decode(raw[start:])
    return value


def schema_error(value: Any, schema: Dict) -> str:
    import jsonschema
    validator = jsonschema.validators.validator_for(schema)(schema)
    errors = sorted(validator.iter_errors(value), key=lambda e: list(e.absolute_path))
    if not errors:
        return ""
    first = errors[0]
    where = "/".join(str(p) for p in first.absolute_path) or "(root)"
    return f"{where}: {first.message}"[:1000]


def _system_prompt(req: RunRequest, tools: Optional[RunTools]) -> str:
    parts = [_RUN_RULES]
    if tools and tools.instructions:
        parts.append(tools.instructions)
    if req.output_schema is not None:
        parts.append("Reply with one JSON value matching this JSON Schema, and nothing else:\n"
                     + json.dumps(req.output_schema, ensure_ascii=False))
    return "\n\n".join(parts)


_BUSY: Dict[str, int] = {}
_BUSY_LOCK = threading.Lock()


class _OwnerSlot:
    def __init__(self, owner: Optional[str]):
        key = str(owner or "")
        with _BUSY_LOCK:
            if _BUSY.get(key, 0) >= RUN_API_MAX_CONCURRENT_PER_OWNER:
                raise RunError(429, "busy", f"At most {RUN_API_MAX_CONCURRENT_PER_OWNER} runs at a time; "
                                            "retry when one has finished")
            _BUSY[key] = _BUSY.get(key, 0) + 1
        self.key: Optional[str] = key
        self.pending = 0
        self.ended = False
        self._lock = threading.Lock()

    async def thread(self, fn, *args):
        """Like ``asyncio.to_thread``; the slot stays taken until the thread is done, not just awaited."""
        import contextvars
        with self._lock:
            self.pending += 1
        future = _pool().submit(contextvars.copy_context().run, fn, *args)
        future.add_done_callback(self._done)
        return await asyncio.wrap_future(future)

    def _done(self, _future) -> None:
        with self._lock:
            self.pending -= 1
        self._release()

    def end(self) -> None:
        with self._lock:
            self.ended = True
        self._release()

    def _release(self) -> None:
        with self._lock:
            if not self.ended or self.pending or self.key is None:
                return
            key, self.key = self.key, None
        with _BUSY_LOCK:
            left = _BUSY.get(key, 1) - 1
            if left > 0:
                _BUSY[key] = left
            else:
                _BUSY.pop(key, None)


_POOL: Dict[str, Any] = {}


def _pool():
    """Own executor: its futures finish even when the awaiting run timed out (callbacks free the slot)."""
    with _BUSY_LOCK:
        if "pool" not in _POOL:
            from concurrent.futures import ThreadPoolExecutor
            _POOL["pool"] = ThreadPoolExecutor(thread_name_prefix="run-api")
        return _POOL["pool"]


async def execute(req: RunRequest, owner: Optional[str], run_id: Optional[str] = None, *,
                  delegated: bool = False) -> Dict[str, Any]:
    """Run ``req``; RunError on any failure the spec names (timeout = 504 llm_timeout, over the per-owner
    limit = 429 busy). ``delegated`` = an API-token request. ``run_id`` is the one id: response, held
    entries, journal, MCP ``outis_run_id``."""
    from src.mcp_host.server_meta import bind_run_id
    run_id = run_id or uuid.uuid4().hex
    started = time.monotonic()
    slot = _OwnerSlot(owner)
    try:
        with bind_run_id(run_id):
            async with asyncio.timeout(req.timeout_seconds):
                out = await _execute(req, owner, run_id, delegated, slot)
    except TimeoutError:
        logger.info("Run %s: timed out after %ss", run_id, req.timeout_seconds)
        raise RunError(504, "llm_timeout", f"The run took longer than {req.timeout_seconds} s")
    finally:
        slot.end()
    out["duration_ms"] = int((time.monotonic() - started) * 1000)
    out["run_id"] = run_id
    logger.info("Run %s: done model=%s steps=%s tool_calls=%s held=%s finish=%s documents=%s bytes=%s %sms",
                run_id, out.get("model"), out.get("steps"), len(out.get("tool_calls") or ()),
                len(out.get("held") or ()), out.get("finish_reason"), len(req.documents),
                sum(len(d.data) for d in req.documents), out["duration_ms"])
    return out


async def _execute(req: RunRequest, owner: Optional[str], run_id: str, delegated: bool = False,
                   slot: Optional[_OwnerSlot] = None) -> Dict[str, Any]:
    import httpx
    from src.models.run_call import RunBackendError, run_completion
    out: Dict[str, Any] = {"result": None, "documents_sent": {"mode": "none", "pages": 0}, "steps": 0,
                           "tool_calls": [], "held": [], "finish_reason": "stop", "model": None,
                           "usage": {"prompt_tokens": 0, "completion_tokens": 0}, "ignored_params": []}
    offload = slot.thread if slot is not None else asyncio.to_thread
    if req.ocr:
        out["ocr"] = await offload(run_ocr, req.documents)
    if not req.calls_model:
        return out
    url, model, headers = await offload(resolve_run_model, req.model, owner, bool(req.documents))
    out["model"] = model
    tools = resolve_tools(req, owner) if req.uses_tools else None
    runner = _ToolRunner(tools, owner, run_id, delegated) if tools and tools.schemas else None
    if runner is not None and req.documents and runner.documents_label:
        runner.security.note_chat_outside(runner.documents_label)
    parts, out["documents_sent"] = (await offload(document_parts, req.documents, url, model)
                                    if req.documents else ([], out["documents_sent"]))
    user_content: Any = req.task if not parts else [{"type": "text", "text": req.task}, *parts]
    messages: List[Dict[str, Any]] = [{"role": "system", "content": _system_prompt(req, tools)},
                                      {"role": "user", "content": user_content}]
    sampling = {"max_tokens": RUN_API_MAX_TOKENS_DEFAULT, **req.sampling}
    ignored: set = set()
    held_seen: set = set()

    def add_held(entry: Dict[str, Any]) -> None:
        key = ("id", entry.get("id")) if entry.get("id") else (
            ("approval", entry.get("approval_id")) if entry.get("approval_id") else None)
        if key is not None:
            if key in held_seen:
                return
            held_seen.add(key)
        out["held"].append(entry)

    async def ask(offer_tools: bool):
        try:
            reply, dropped = await run_completion(
                url, model, messages, headers=headers, sampling=sampling,
                tools=(runner.tools.schemas if runner is not None and offer_tools else None),
                timeout=req.timeout_seconds)
        except httpx.TimeoutException:
            raise TimeoutError
        except RunBackendError as exc:
            raise RunError(502, "llm_backend_error", exc.message)
        out["steps"] += 1
        ignored.update(k for k in dropped if k in req.sampling)
        for key in ("prompt_tokens", "completion_tokens"):
            out["usage"][key] += reply.usage.get(key, 0)
        if reply.model:
            out["model"] = reply.model
        return reply

    text, finish = "", "max_steps"
    for _step in range(req.max_steps):
        reply = await ask(True)
        if reply.tool_calls and runner is not None:
            messages.append({"role": "assistant", "content": reply.text or None, "tool_calls": [
                {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
                for c in reply.tool_calls]})
            for call in reply.tool_calls:
                args, result, ms = await runner.call(call["name"], call["arguments"])
                ok = not result.get("error") and result.get("exit_code") in (None, 0) and not result.get("blocked")
                out["tool_calls"].append({"tool": call["name"], "args": args, "ok": ok, "ms": ms})
                entry = _held_from(call["name"], args, result)
                if entry:
                    add_held(entry)
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": _result_text(result)})
            text = reply.text
            continue
        text, finish = reply.text, ("length" if reply.finish_reason == "length" else "stop")
        break
    try:
        from src.mcp_host import held as _held_store
        for entry in _held_store.entries_for_run(run_id) or ():
            add_held(entry)
    except (ImportError, AttributeError):
        pass
    out["held"] = [{**e, "tool": str(e.get("tool") or "").split("__", 2)[-1]} for e in out["held"]]
    out["finish_reason"] = finish
    if req.output_schema is not None and finish != "max_steps":
        error = _validation_error(text, req.output_schema)
        if error:
            messages.extend([{"role": "assistant", "content": text},
                             {"role": "user", "content": f"That answer does not match the JSON Schema: {error}\n"
                                                         "Reply again with only the corrected JSON."}])
            reply = await ask(False)
            text = reply.text
            out["finish_reason"] = "length" if reply.finish_reason == "length" else "stop"
            error = _validation_error(text, req.output_schema)
            if error:
                raise RunError(422, "output_invalid", f"The answer does not match output_schema: {error}")
        out["result"] = parse_json_answer(text)
    else:
        out["text"] = text
    out["ignored_params"] = [k for k in ("temperature", "top_p", "top_k", "min_p", "repeat_penalty", "stop",
                                         "max_tokens") if k in ignored]
    return out


def _validation_error(text: str, schema: Dict) -> str:
    try:
        value = parse_json_answer(text)
    except ValueError as exc:
        return str(exc) or "The answer is not JSON"
    return schema_error(value, schema)
