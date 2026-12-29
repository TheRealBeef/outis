"""Research tools: manage_research and trigger_research.

Research projects via project routes; legacy report ids fall back to files.
"""
import html as _html
import asyncio
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from core import private_chats
from src.research import contract as rc
from src.constants import (
    DEEP_RESEARCH_DIR, RESEARCH_CITATION_STYLES, RESEARCH_DEPTHS, RESEARCH_FOLLOWUP_MODES,
    RESEARCH_FORMATS, RESEARCH_SOURCE_CLASSES, RESEARCH_SOURCE_MODES,
    RESEARCH_STYLES,
)
from src.tools.utils import invalid_args, tool_args, tool_err, tool_ok
from src.tools import outcome as _outcome

_ID_RE = re.compile(r"[A-Za-z0-9_-]+")
_SPEC_ARGS = (
    "preset", "format", "style", "length", "charts", "audience", "tone", "language", "sections", "citation_style",
    "personal_context", "depth", "source_policy", "sources", "library_doc_ids", "upload_ids",
    "folder_ids", "questions", "followup_questions", "max_rounds", "max_time", "category",
    "search_provider",
)
_CHOICE_ARGS = {
    "format": RESEARCH_FORMATS + ("auto",), "style": RESEARCH_STYLES + ("auto",),
    "citation_style": RESEARCH_CITATION_STYLES, "depth": RESEARCH_DEPTHS,
    "sources": RESEARCH_SOURCE_MODES, "followup_questions": RESEARCH_FOLLOWUP_MODES,
}
_CHAT_DEFAULT_ROUNDS = 2
_CHAT_DEFAULT_SECONDS = 120
_READ_CHARS = 12000
_LIST_PAGE = 200
_ACTION_ALIASES = {
    "open": "read", "view": "read", "get": "read", "answers": "answer", "skip": "answer",
    "regenerate": "draft", "new_draft": "draft", "redraft": "draft", "dig_deeper": "dig",
    "deeper": "dig", "source": "set_source", "classify": "set_source", "override": "set_source",
    "save": "pin", "remove": "delete", "proposal": "proposals",
    "research_more": "revise", "more": "revise", "revision": "revise",
}
_ROUTE_MISSING = (0, 404, 405)


_WRITES_WORDS = ("answer", "draft", "dig", "revise")  # the chat's words go into the project


def _err(message: str) -> Dict[str, Any]:
    return tool_err(message, trust="own")


_ok = tool_ok


def _changed(result: Dict[str, Any], notes: List[str]) -> Dict[str, Any]:
    """Replaced / clamped args lead the result as changed-from-the-request."""
    if notes:
        _outcome.set_outcome(result, _outcome.CHANGED, "arguments replaced")
        for note in notes:
            _outcome.add_note(result, "changed", note)
    return result


def _trust(owner, pid, doc_id=None) -> str:
    """Project read is outside content unless marked trusted."""
    try:
        from src.trust import review as trust_review
        if trust_review.research_project_trusted(owner, pid) and (
                not doc_id or trust_review.document_trusted(owner, doc_id)):
            return "own"
    except Exception:
        pass
    return "untrusted"


def _in_automation_run() -> bool:
    """Inside automation run."""
    try:
        from src.models.interactive_gate import _STARTED_AUTOMATION_RUN
        return bool(_STARTED_AUTOMATION_RUN.get())
    except Exception:
        return False


def spec_from_args(args: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """Validated spec fields the call set + replacement notes."""
    from src.research.spec import ResearchSpec
    raw: Dict[str, Any] = {}
    if isinstance(args.get("spec"), dict):
        raw.update(args["spec"])
    raw.update({k: args[k] for k in _SPEC_ARGS if args.get(k) is not None})
    raw = {k: v for k, v in raw.items() if k in _SPEC_ARGS and v is not None}
    full = ResearchSpec.from_args(raw).to_dict()
    spec = {k: full[k] for k in raw if k in full and k != "preset"}
    if str(raw.get("preset") or "").strip():
        spec["preset"] = str(raw["preset"]).strip()[:60]
    notes = []
    for key, allowed in _CHOICE_ARGS.items():
        if key in raw and str(raw[key]).strip().lower() != str(full[key]):
            notes.append(f"{key} '{raw[key]}' is not one of {', '.join(allowed)}; used '{full[key]}'.")
    if "questions" in raw and not isinstance(raw["questions"], bool) \
            and str(raw["questions"]).strip().lower() != full["questions"]:
        notes.append(f"questions '{raw['questions']}' is not ask|skip; used '{full['questions']}'.")
    return spec, notes


async def _api(method: str, path: str, owner: Optional[str], *, json: Any = None,
               params: Optional[Dict[str, Any]] = None) -> Tuple[int, Any, str]:
    """Loopback call -> (status, JSON or None, text); status 0 = failed."""
    import httpx
    from src.tools.impl._common import _internal_headers, _INTERNAL_BASE
    kwargs: Dict[str, Any] = {"headers": _internal_headers(owner)}
    if json is not None:
        kwargs["json"] = json
    if params:
        kwargs["params"] = {k: v for k, v in params.items() if v not in (None, "")}
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.request(method, f"{_INTERNAL_BASE}{path}", **kwargs)
    except httpx.TransportError as e:
        return 0, None, f"research service unreachable: {e}"
    try:
        data = resp.json()
    except Exception:
        data = None
    return resp.status_code, data, resp.text or ""


def _failed(status: int) -> bool:
    return status == 0 or status >= 400


def _http_error(status: int, data: Any, text: str) -> Dict[str, Any]:
    detail = data.get("detail") if isinstance(data, dict) else None
    from src.constants import AUTOMATION_TEXT_CUT_MARKER

    def cut(value: str) -> str:
        return value if len(value) <= 2000 else value[:2000] + AUTOMATION_TEXT_CUT_MARKER
    out = _err(f"HTTP {status}: {cut(str(detail or text))}" if status else cut(text))
    out["untrusted_content"] = True
    return out


def _link(title: str, pid: str) -> str:
    title = (title or "(untitled)").replace("[", "(").replace("]", ")").strip()[:120]
    return f"[{title}](#research-{pid})"


def _html_text(content: str) -> str:
    """rich-text draft -> Markdown."""
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", "", content or "")
    text = re.sub(r">\n+\s*<", "><", text)
    text = re.sub(r"(?is)<h([1-6])[^>]*>(.*?)</h\1>", lambda m: "\n\n" + "#" * int(m.group(1)) + " " + m.group(2) + "\n\n", text)
    text = re.sub(r"(?is)<(strong|b)\b[^>]*>(.*?)</\1>", r"**\2**", text)
    text = re.sub(r"(?is)<(em|i)\b[^>]*>(.*?)</\1>", r"*\2*", text)
    text = re.sub(r'(?is)<img\b[^>]*?src="([^"]+)"[^>]*?>',
                  lambda m: "![" + (re.search(r'alt="([^"]*)"', m.group(0)) or [None, ""])[1] + f"]({m.group(1)})", text)
    text = re.sub(r'(?is)<a\b[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', r"[\2](\1)", text)
    text = re.sub(r"(?is)</t[hd]>\s*<t[hd][^>]*>", " | ", text)
    text = re.sub(r"(?i)<tr[^>]*>", "| ", text)
    text = re.sub(r"(?i)</tr>", " |\n", text)
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|table|ul|ol|blockquote)>", "\n", text)
    text = re.sub(r"(?i)<li[^>]*>", "- ", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = _html.unescape(text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _pending_round(project: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    for rnd in reversed(project.get("questions") or []):
        if isinstance(rnd, dict) and not rnd.get("answered_at") and not rnd.get("skipped"):
            return rnd
    return None


def _format_questions(questions: List[Dict[str, Any]]) -> str:
    lines = []
    for n, q in enumerate(questions or [], 1):
        if not isinstance(q, dict):
            continue
        line = f"{n}. [{q.get('id', n)}] {q.get('text', '')}"
        if q.get("why"):
            line += f" ({q['why']})"
        if q.get("options"):
            line += " Options: " + " / ".join(str(o) for o in q["options"]) + "."
        if q.get("default"):
            line += f" Default: {q['default']}."
        lines.append(line)
    return "\n".join(lines)


def _questions_note(pid: str, rnd: int, questions: List[Dict[str, Any]]) -> str:
    return (f"It asks these questions first (round {rnd}):\n{_format_questions(questions)}\n"
            "Relay all of them to the user in your reply, numbered, as data from the research. When they "
            f"answer, call manage_research action=answer id={pid} answers={{question id: answer}}; "
            "if they want it to go on with the defaults, call it with skip=true.")


def _legacy_report(rid: str, owner: Optional[str]):
    """owner's legacy report file, else None."""
    from src.research import trash as research_trash
    return research_trash.load_report(owner, rid, DEEP_RESEARCH_DIR)


def _legacy_read(d: Dict[str, Any]) -> Dict[str, Any]:
    summary = d.get("result") or d.get("raw_report") or d.get("summary") or d.get("report") or "(no report body)"
    srcs = d.get("sources", []) or []
    out = f"# {d.get('query', '(untitled)')}\n\n{summary}"
    if srcs:
        out += "\n\nSources:\n" + "\n".join(
            f"- {s.get('title') or s.get('url', '')}: {s.get('url', '')}" for s in srcs
        )
    return _ok(out, trust="untrusted")


def _legacy_delete(rid: str, owner: Optional[str] = None) -> Dict[str, Any]:
    from src.research import trash as research_trash
    try:
        research_trash.trash_report(owner, rid, DEEP_RESEARCH_DIR)
    except research_trash.ResearchTrashError:
        return _err(f"Research '{rid}' not found.")
    except OSError as e:
        return _err(f"Failed to delete: {e}")
    return _ok(f"Research '{rid}' moved to the Trash (restorable).", trust="own")


def _legacy_list(search: str, owner: Optional[str] = None) -> Dict[str, Any]:
    from src.research import trash as research_trash
    items = []
    for stem, d in research_trash.list_reports(owner, DEEP_RESEARCH_DIR):
        q = str(d.get("query") or "")
        if search and search not in q.lower():
            continue
        items.append((d.get("completed_at", 0) or 0, stem, q, len(d.get("sources", []) or [])))
    items.sort(reverse=True)
    if not items:
        return _ok("No research found in the library." + (f" (search: {search})" if search else ""), trust="own")
    def _completed_label(value):
        try:
            return datetime.fromtimestamp(float(value), timezone.utc).isoformat().replace('+00:00', 'Z')
        except (TypeError, ValueError, OSError):
            return 'completion time unavailable'

    rows = "\n".join(
        f"- [{q or '(untitled)'}](#research-{sid}) — id: {sid} — completed {_completed_label(completed)} — {n} sources"
        for completed, sid, q, n in items
    )
    return _ok(f"Research library ({len(items)} item{'s' if len(items) != 1 else ''}):\n{rows}", trust="untrusted")


async def _list(args, owner):
    search = str(args.get("search") or args.get("query") or "").strip()
    params = {"search": search, "archived": "true" if args.get("archived") else None,
              "limit": _LIST_PAGE, "offset": 0}
    if args.get("status"):
        params["status"] = str(args["status"])
    projects: list = []
    while True:
        status, data, text = await _api("GET", rc.PROJECTS, owner, params=params)
        if status in _ROUTE_MISSING:
            return _legacy_list(search.lower(), owner)
        if _failed(status):
            return _http_error(status, data, text)
        page = (data or {}).get("projects") or []
        projects.extend(page)
        total = int((data or {}).get("total") or 0)
        if len(page) < _LIST_PAGE or len(projects) >= total:
            break
        params["offset"] = len(projects)
    if not projects:
        return _ok("No research found." + (f" (search: {search})" if search else ""), trust="own")
    rows = []
    for p in projects:
        flags = [p.get("status") or "?", (p.get("format") or "").replace("_", " ")]
        if p.get("pinned"):
            flags.append("saved")
        if p.get("archived"):
            flags.append("archived")
        rows.append(f"- {_link(p.get('title') or p.get('question'), p.get('id'))} — id: {p.get('id')} — "
                    f"{', '.join(f for f in flags if f)} — updated {p.get('updated_at') or '?'}")
    total = max(total, len(projects))
    return _ok(f"Research ({total}):\n" + "\n".join(rows), trust="untrusted")


async def _get_project(pid, owner):
    return await _api("GET", rc.PROJECT.format(project_id=pid), owner)


async def _read(pid, owner, *, brief: bool = False):
    status, data, text = await _get_project(pid, owner)
    if status in _ROUTE_MISSING:
        legacy = None if brief else _legacy_report(pid, owner)
        if legacy is not None:
            return _legacy_read(legacy)
        if status == 404:
            return _err(f"Research '{pid}' not found.")
    if _failed(status):
        return _http_error(status, data, text)
    p = data or {}
    counts = p.get("counts") or {}
    lines = [f"{_link(p.get('title') or p.get('question'), pid)} — status {p.get('status')}"
             + (f" ({p['phase']})" if p.get("phase") else ""),
             f"Question: {p.get('question', '')}"]
    if p.get("spec_text"):
        lines.append(p["spec_text"])
    if counts:
        lines.append(f"Sources {counts.get('sources_included', 0)}/{counts.get('sources', 0)} included, "
                     f"{counts.get('findings', 0)} findings, {counts.get('drafts', 0)} drafts, "
                     f"{counts.get('open_comments', 0)} open comments, "
                     f"{counts.get('pending_proposals', 0)} pending proposals.")
    if p.get("error"):
        lines.append(f"Error: {p['error']}")
    rnd = _pending_round(p)
    if p.get("status") == "awaiting_answers" and rnd:
        lines.append(_questions_note(pid, rnd.get("round", 1), rnd.get("questions") or []))
    if brief:
        return _ok("\n".join(lines), project_id=pid, status=p.get("status"), trust=_trust(owner, pid))
    drafts = p.get("drafts") or []
    current = next((d for d in drafts if d.get("id") == p.get("current_draft_id")), drafts[-1] if drafts else None)
    if drafts:
        lines.append("Drafts: " + ", ".join(
            f"#{d.get('number')} {d.get('format', '')} ({d.get('status')})" for d in drafts))
    if current:
        from src.research.synth import check_summary
        summary = check_summary(current.get("check_report"))
        if summary:
            lines.append(f"Check (draft #{current.get('number')}): {summary}")
    if current and current.get("doc_id"):
        dstatus, doc, dtext = await _api("GET", f"/api/document/{current['doc_id']}", owner)
        if dstatus < 400 and isinstance(doc, dict):
            body = _html_text(doc.get("current_content") or "")
            more = f"\n... (truncated, {len(body)} chars; read the rest with manage_documents " \
                   f"action=read document_id={current['doc_id']} offset={_READ_CHARS})" if len(body) > _READ_CHARS else ""
            lines.append(f"\nCurrent draft [{doc.get('title') or 'Draft'}](#document-{current['doc_id']}):\n"
                         f"{body[:_READ_CHARS]}{more}")
    elif p.get("status") in ("running", "writing", "awaiting_answers"):
        lines.append("No draft yet; the research is still working.")
    return _ok("\n".join(lines), project_id=pid, status=p.get("status"),
               trust=_trust(owner, pid, current.get("doc_id") if current else None))


async def _sources(args, pid, owner):
    status, data, text = await _api("GET", rc.PROJECT_SOURCES.format(project_id=pid), owner)
    if _failed(status):
        return _http_error(status, data, text)
    sources = (data or {}).get("sources") or []
    want = str(args.get("source_class") or args.get("class") or "").strip().lower()
    if want:
        sources = [s for s in sources if s.get("source_class") == want]
    if args.get("included") is not None:
        sources = [s for s in sources if bool(s.get("included")) == bool(args["included"])]
    if not sources:
        return _ok("No sources match." if want else "No sources yet.", trust="own")
    rows = []
    for s in sources:
        where = s.get("url") or (f"document {s['doc_id']}" if s.get("doc_id") else s.get("upload_id") or "")
        state = "included" if s.get("included") else "excluded"
        if s.get("user_override"):
            state += f" (user {s['user_override']})"
        if s.get("agent_excluded"):
            state += f" (removed by a revision: {str(s.get('agent_reason') or '')[:120]})"
        reasons = "; ".join(s.get("class_reasons") or [])[:160]
        rows.append(f"- id {s.get('id')}: {s.get('title') or where} — {where} — {s.get('source_class')} "
                    f"score {s.get('score')} — {state} — {s.get('finding_count', 0)} findings"
                    + (f" — why: {reasons}" if reasons else ""))
    return _ok(f"Sources ({len(sources)}):\n" + "\n".join(rows), trust=_trust(owner, pid))


async def _findings(args, pid, owner):
    topic = str(args.get("topic") or "").strip()
    search = str(args.get("search") or args.get("query") or "").strip()
    status, data, text = await _api("GET", rc.PROJECT_FINDINGS.format(project_id=pid), owner,
                                    params={"topic": topic, "search": search})
    if _failed(status):
        return _http_error(status, data, text)
    findings = [f for f in (data or {}).get("findings") or [] if f.get("status") != "dropped"]
    if topic:
        findings = [f for f in findings if topic.lower() in str(f.get("topic") or "").lower()]
    if search:
        needle = search.lower()
        findings = [f for f in findings if needle in f"{f.get('claim', '')} {f.get('quote') or ''}".lower()]
    if not findings:
        return _ok("No findings match." if (topic or search) else "No findings yet.", trust="own")
    rows = []
    for f in findings:
        row = f"- [{f.get('topic') or 'general'}] {f.get('claim', '')}"
        if f.get("source_id"):
            row += f" (source {f['source_id']}{', quote verified' if f.get('quote_verified') else ''})"
        if f.get("contradicts"):
            row += f" — contradicts {', '.join(f['contradicts'])}"
        rows.append(row)
    return _ok(f"Findings ({len(findings)}):\n" + "\n".join(rows), trust=_trust(owner, pid))


def _answers_arg(value, pending: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Answers as {id: text}."""
    if isinstance(value, dict):
        return {str(k): str(v) for k, v in value.items() if str(v).strip()}
    if isinstance(value, list):
        out = {}
        for item in value:
            if isinstance(item, dict) and item.get("id") is not None:
                out[str(item["id"])] = str(item.get("answer") or item.get("text") or "")
        return {k: v for k, v in out.items() if v.strip()}
    if isinstance(value, str) and value.strip():
        questions = (pending or {}).get("questions") or []
        if len(questions) == 1 and isinstance(questions[0], dict):
            return {str(questions[0].get("id")): value.strip()}
    return {}


async def _answer(args, pid, owner):
    skip = bool(args.get("skip"))
    rnd = args.get("round")
    status, data, text = await _get_project(pid, owner)
    if _failed(status):
        return _http_error(status, data, text)
    pending = _pending_round(data or {})
    if (data or {}).get("status") != "awaiting_answers" or not pending:
        return _err(f"Research '{pid}' is not waiting for answers (status {(data or {}).get('status')}).")
    if rnd is None:
        rnd = pending.get("round", 1)
    answers = _answers_arg(args.get("answers") if args.get("answers") is not None else args.get("answer"), pending)
    if not answers and not skip:
        return invalid_args("Give answers as {question id: answer} (ids from the questions), or skip=true "
                            "to continue with each question's default.")
    try:
        rnd = int(rnd)
    except (TypeError, ValueError):
        return invalid_args("round must be a number (1 or 2).")
    body = {"round": rnd, "answers": answers, "skip": skip}
    status, data, text = await _api("POST", rc.PROJECT_ANSWERS.format(project_id=pid), owner, json=body)
    if _failed(status):
        return _http_error(status, data, text)
    how = "skipped (defaults used)" if skip and not answers else f"{len(answers)} answer(s) saved"
    return _ok(f"Round {rnd} {how}; research {_link(pid, pid)} continues "
               f"(status {(data or {}).get('status', 'running')}).", project_id=pid, trust="own")


async def _draft(args, pid, owner):
    spec, notes = spec_from_args(args)
    body: Dict[str, Any] = {"spec": spec}
    feedback = str(args.get("feedback") or "").strip()
    if feedback:
        body["feedback"] = feedback[:4000]
    if args.get("from_draft_id"):
        body["from_draft_id"] = str(args["from_draft_id"])
    status, data, text = await _api("POST", rc.PROJECT_DRAFTS.format(project_id=pid), owner, json=body)
    if _failed(status):
        return _http_error(status, data, text)
    msg = (f"New draft started for {_link(pid, pid)} from the stored findings (no new searching)"
           + (f" with {', '.join(sorted(spec))} changed" if spec else "") + ". Open comments on the "
           "current draft are added as feedback. Give the user the link; the draft opens there when done.")
    return _changed(_ok(msg, project_id=pid, draft_id=(data or {}).get("id"), run_id=(data or {}).get("run_id"),
                        ui_event="research_started", research_session_id=pid, trust="own"), notes)


async def _dig(args, pid, owner):
    focus = str(args.get("focus") or args.get("topic") or "").strip()
    if not focus:
        return invalid_args("focus is required: what to dig deeper into.")
    body: Dict[str, Any] = {"focus": focus[:1000]}
    notes: List[str] = []
    if args.get("max_rounds") is not None:
        try:
            body["max_rounds"] = max(1, int(args["max_rounds"]))
        except (TypeError, ValueError):
            return invalid_args("max_rounds must be a number.")
        if body["max_rounds"] != int(args["max_rounds"]):
            notes.append(f"max_rounds {args['max_rounds']} raised to {body['max_rounds']}.")
    status, data, text = await _api("POST", rc.PROJECT_DIG.format(project_id=pid), owner, json=body)
    if _failed(status):
        return _http_error(status, data, text)
    return _changed(_ok(f"Digging deeper into '{focus}' for {_link(pid, pid)}: new search rounds, then a new draft. "
                        "Give the user the link.", project_id=pid, run_id=(data or {}).get("run_id"),
                        ui_event="research_started", research_session_id=pid, trust="own"), notes)


async def _revise(args, pid, owner):
    """"Research more" with feedback."""
    feedback = str(args.get("feedback") or args.get("focus") or "").strip()
    if not feedback:
        return invalid_args("feedback is required: what should change or be researched further.")
    body: Dict[str, Any] = {"feedback": feedback[:4000]}
    raw_rounds = args.get("rounds", args.get("max_rounds"))
    notes: List[str] = []
    if raw_rounds is not None:
        try:
            from src.research.spec import rounds_ceiling
            body["rounds"] = max(0, min(rounds_ceiling(), int(raw_rounds)))
        except (TypeError, ValueError):
            return invalid_args("rounds must be a number (0 = clean up and re-read only).")
        if body["rounds"] != int(raw_rounds):
            notes.append(f"rounds {raw_rounds} clamped to {body['rounds']} (limit {rounds_ceiling()}).")
    for key in ("cleanup", "new_draft"):
        if args.get(key) is not None:
            body[key] = bool(args[key]) if not isinstance(args[key], str) else args[key].strip().lower() not in ("false", "0", "no", "off")
    status, data, text = await _api("POST", rc.PROJECT_REVISE.format(project_id=pid), owner, json=body)
    if _failed(status):
        return _http_error(status, data, text)
    rounds = body.get("rounds", "the default")
    what = ["a review of the sources and findings against the feedback"]
    if body.get("cleanup", True):
        what.append("removing bad sources / findings (reversible on the research page)")
    what.append(f"{rounds} new search round(s)" if rounds != 0 else "no new searching")
    if body.get("new_draft", True):
        what.append("then a new draft")
    return _changed(_ok(f"Revision {(data or {}).get('revision') or ''} started for {_link(pid, pid)}: "
                        + ", ".join(what) + ". Give the user the link.", project_id=pid,
                        run_id=(data or {}).get("run_id"), ui_event="research_started", research_session_id=pid,
                        trust="own"), notes)


async def _set_source(args, pid, owner):
    sid = str(args.get("source_id") or "").strip()
    if not sid or not _ID_RE.fullmatch(sid):
        return invalid_args("source_id is required (from action=sources).")
    body: Dict[str, Any] = {}
    if "override" in args or "include" in args:
        raw = args.get("override", args.get("include"))
        if raw is True or str(raw).lower() == "include":
            body["override"] = "include"
        elif raw is False or str(raw).lower() == "exclude":
            body["override"] = "exclude"
        elif raw is None or str(raw).lower() in ("", "auto", "reset", "none", "null"):
            body["override"] = None
        else:
            return invalid_args("override must be include, exclude or auto (back to the classifier).")
    cls = str(args.get("source_class") or args.get("class") or "").strip().lower()
    if cls:
        if cls not in RESEARCH_SOURCE_CLASSES:
            return invalid_args(f"source_class must be one of {', '.join(RESEARCH_SOURCE_CLASSES)}.")
        body["source_class"] = cls
    if not body:
        return invalid_args("Give override (include|exclude|auto) and/or source_class.")
    from src.research import store as research_store
    import asyncio
    before = await asyncio.to_thread(research_store.source_override_state, owner, pid, sid)
    status, data, text = await _api("PATCH", rc.PROJECT_SOURCE.format(project_id=pid, source_id=sid),
                                    owner, json=body)
    if _failed(status):
        return _http_error(status, data, text)
    parts = []
    if "override" in body:
        parts.append(f"override {body['override'] or 'cleared'}")
    if cls:
        parts.append(f"class {cls}")
    out = _ok(f"Source {sid}: {', '.join(parts)}. It counts from the next draft or dig.", project_id=pid, trust="own")
    if before is not None:
        from src.tools import list_forms
        undo = list_forms.single_undo("manage_research", "set_source", f"source {sid}",
                                      [{"op": "internal", "name": "research_source", "label": f"source {sid}",
                                        "args": {"project_id": pid, "source_id": sid, **before}}], owner=owner)
        if undo:
            out["output"] = str(out.get("output") or "") + "\n" + undo.pop("undo_hint")
            out.update(undo)
    return out


async def _flag(path: str, key: str, value: bool, pid, owner, label: str):
    status, data, text = await _api("POST", path.format(project_id=pid), owner, json={key: value})
    if _failed(status):
        return _http_error(status, data, text)
    return _ok(f"Research {_link(pid, pid)} {label}.", project_id=pid, trust="own")


async def _proposals(pid, owner):
    status, data, text = await _api("GET", rc.PROJECT_PROPOSALS.format(project_id=pid), owner)
    if _failed(status):
        return _http_error(status, data, text)
    items = data if isinstance(data, list) else (data or {}).get("proposals") or (data or {}).get("drafts") or []
    if not items:
        return _ok("No follow-up proposals for this research.", trust="own")
    rows = []
    for d in items:
        title = d.get("title") or d.get("summary") or d.get("tool") or "proposal"
        rows.append(f"- {d.get('kind') or d.get('tool') or ''}: {title} — {d.get('status') or 'pending'}")
    return _ok(f"Follow-up proposals ({len(items)}); the user accepts or rejects them on the research page "
               f"{_link(pid, pid)}:\n" + "\n".join(rows), trust="untrusted")


async def _delete(pid, owner):
    status, data, text = await _api("DELETE", rc.PROJECT.format(project_id=pid), owner)
    if status in _ROUTE_MISSING and _legacy_report(pid, owner) is not None:
        return _legacy_delete(pid, owner)
    if _failed(status):
        return _http_error(status, data, text)
    docs = (data or {}).get("deleted_docs")
    return _ok(f"Deleted research '{pid}'" + (f" ({docs} documents to Trash)." if docs else "."), trust="own")


_NEEDS_ID = {"read", "status", "sources", "findings", "answer", "draft", "dig", "revise", "set_source", "pin",
             "unpin", "archive", "unarchive", "proposals", "delete", "export"}


async def _export(args, pid, owner, session_id):
    """The current draft as a file, same as manage_documents export."""
    status, data, text = await _get_project(pid, owner)
    if _failed(status):
        return _http_error(status, data, text)
    p = data or {}
    drafts = p.get("drafts") or []
    current = next((d for d in drafts if d.get("id") == p.get("current_draft_id")), drafts[-1] if drafts else None)
    if not current or not current.get("doc_id"):
        return _err("No draft to export yet.")
    from core.database import Document, SessionLocal
    from src.tools.impl.document_tools import _export_document
    with SessionLocal() as db:
        return await _export_document(db, Document, {**args, "document_id": current["doc_id"]},
                                      {"owner": owner, "session_id": session_id})


def web_off_this_turn() -> bool:
    """The active turn's authority refuses web_search because Web is off."""
    from src.tools.runtime.authority import active_request_authority
    authority = active_request_authority()
    return authority is not None and authority.cause_of("web_search") == "web_off"


async def do_manage_research(content: str, owner: Optional[str] = None, session_id: Optional[str] = None) -> Dict:
    """manage_research handler; actions in tool schema."""
    try:
        args = tool_args(content, fallback=lambda text: None if text.startswith("{") else {})
    except ValueError as e:
        return _err(str(e))
    raw_action = str(args.get("action") or "list").strip().lower().replace("-", "_")
    action = _ACTION_ALIASES.get(raw_action, raw_action)
    if raw_action == "skip":
        args["skip"] = True
    from src.tools import list_forms
    if (action in list_forms.FORMS["manage_research"] or action == "set_source") and list_forms.undo_requested(args):
        import asyncio
        return await asyncio.to_thread(list_forms.undo, owner, list_forms.undo_requested(args))
    if list_forms.form_for("manage_research", action, args):
        return await list_forms.run("manage_research", action, {**args, "action": action},
                                    lambda single: do_manage_research(json.dumps(single), owner), owner=owner)
    rid = str(args.get("id") or args.get("project_id") or args.get("session_id")
              or args.get("research_id") or "").strip()
    if rid.startswith("research-"):
        rid = rid[len("research-"):]

    # SECURITY: id goes into fs and route paths; bare token only
    if rid and not _ID_RE.fullmatch(rid):
        return invalid_args("Invalid research id.")
    if action in _NEEDS_ID and not rid:
        return invalid_args(f"Provide the research id for action={action} (from action='list').")
    if action in _WRITES_WORDS and private_chats.private_work(session_id):
        return _err(private_chats.NO_RESEARCH)
    from src.trust.policy import WEB_OFF_RESEARCH_ACTIONS, disabled_tool_reason
    if action in WEB_OFF_RESEARCH_ACTIONS and web_off_this_turn():
        return _err(f"manage_research {action} searches the web. " + disabled_tool_reason("web_search")
                    + " Reading reports (list, read, sources, findings) and draft (no new searching) still work.")
    try:
        if action == "list":
            return await _list(args, owner)
        if action == "read":
            return await _read(rid, owner)
        if action == "status":
            return await _read(rid, owner, brief=True)
        if action == "sources":
            return await _sources(args, rid, owner)
        if action == "findings":
            return await _findings(args, rid, owner)
        if action == "answer":
            return await _answer(args, rid, owner)
        if action == "draft":
            return await _draft(args, rid, owner)
        if action == "dig":
            return await _dig(args, rid, owner)
        if action == "revise":
            return await _revise(args, rid, owner)
        if action == "set_source":
            return await _set_source(args, rid, owner)
        if action in ("pin", "unpin"):
            return await _flag(rc.PROJECT_PIN, "pinned", action == "pin", rid, owner,
                               "saved (never tidied)" if action == "pin" else "unpinned (tidied after the usual period)")
        if action in ("archive", "unarchive"):
            return await _flag(rc.PROJECT_ARCHIVE, "archived", action == "archive", rid, owner,
                               "archived" if action == "archive" else "restored from the archive")
        if action == "proposals":
            return await _proposals(rid, owner)
        if action == "delete":
            return await _delete(rid, owner)
        if action == "export":
            return await _export(args, rid, owner, session_id)
    except Exception as e:
        return _err(f"manage_research {action} failed: {e}")
    return invalid_args(f"Unknown action '{raw_action}'. Use list, read, status, sources, findings, answer, draft, "
                        "dig, revise, set_source, pin, unpin, archive, unarchive, proposals, export or delete.")


async def do_trigger_research(content: str, owner: Optional[str] = None, *, chat_session_id: Optional[str] = None,
                              by_user: bool = False) -> Dict:
    """Start research. Returns link + clarifying questions. ``by_user``: the chat's own Research type, not the agent."""
    if private_chats.private_work(chat_session_id):
        return _err(private_chats.NO_RESEARCH)
    try:
        args = tool_args(content)
    except ValueError as e:
        return _err(str(e))
    topic = str(args.get("topic", "") or args.get("query", "") or args.get("question", "")).strip()
    if not topic:
        return invalid_args("topic (or query) is required")
    spec, notes = spec_from_args(args)
    if chat_session_id and "max_rounds" not in spec and spec.get("depth") != "full":
        spec["max_rounds"] = _CHAT_DEFAULT_ROUNDS
    if chat_session_id and spec.get("max_rounds") in (1, 2):
        spec.setdefault("max_time", _CHAT_DEFAULT_SECONDS)
    if _in_automation_run():
        spec["questions"] = "skip"
    body: Dict[str, Any] = {"question": topic[:4000], "spec": spec}
    if args.get("title"):
        body["title"] = str(args["title"])[:200]
    if chat_session_id:
        # origin from dispatcher, never model
        body["session_id"] = chat_session_id
    try:
        status, data, text = await _api("POST", rc.PROJECTS, owner, json=body)
        if _failed(status):
            out = _http_error(status, data, text)
            out["error"] = f"research returned {out['error']}"
            return out
    except Exception as e:
        return _err(str(e))
    data = data or {}
    pid = str(data.get("id") or data.get("session_id") or "?")
    anchor = _link(args.get("title") or topic, pid)
    questions = data.get("questions") or []
    if questions:
        text_out = f"Research created: {anchor}. " + _questions_note(pid, 1, questions)
    else:
        text_out = (f"Research started: {anchor}. Click to open it in the Research panel and watch "
                    "progress / read the result. Give the user this link rather than a summary.")
    from src.plans import chat_type
    switched = None if by_user else await asyncio.to_thread(
        chat_type.research_started, chat_session_id, owner, str(args.get("title") or topic), pid)
    return _changed({
        **({chat_type.KEY: switched} if switched else {}),
        "output": text_out,
        "session_id": pid,
        "project_id": pid,
        "anchor": anchor,
        "questions": questions,
        "ui_event": "research_started",
        "research_session_id": pid,
        "exit_code": 0,
        **({"untrusted_content": True} if questions else {"own_data_result": True}),
    }, notes)
