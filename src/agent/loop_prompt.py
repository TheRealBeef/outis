"""Agent loop system prompt assembly: base-prompt cache, skill index, _build_system_prompt."""

import logging
from src.documents import email_draft
from typing import Any, Dict, List, Optional, Set
from src.settings.store import get_setting
from src.constants import ACCEPTANCE_DRAFT_RULE, SURFACE_NATIVE, TURN_CONTEXT_LABEL
from src.constants import PLAN_TOOLS
from src.models.ninfer_wire import TURN_CONTEXT_KEY
from src.trust.prompt_security import untrusted_context_message
from src.trust.capabilities import OPEN_DOCUMENT_OUTSIDE_LABEL
from src.tools.impl.document_tools import set_active_document, set_active_model
from src.settings.read import setting
from src.agent.loop_common import (
    _TURN_RULES_PREFIX, _extract_last_user_message, _has_datetime_context_message,
    _is_harness_context_message, _is_plain_user_message, _mark_user_request_start,
    _pin_automation_run_context, _safe_runtime_value, _turn_row_index,
)
from src.agent.loop_tool_surface import (
    _QWEN38_TOOL_ROUTER_PROMPT, _QWEN38_WORKSPACE_TOOL_ROUTER_PROMPT, _filter_raw_browser_mcp_schemas,
    _is_qwen38_tool_router, _with_raw_browser_mcp_hidden,
)
from src.agent.loop_email import _compact_email_draft_context, _has_recent_email_tool_context
from src.agent.loop_requests import (
    _is_native_artifact_workspace_turn, _local_computer_rules, _looks_like_local_computer_request,
    _native_artifact_workspace_rules, _native_media_workspace_rules, _tui_host_bridge_is_usable,
    _tui_local_tool_constrained_turn, _workspace_coding_rules,
)
from src.agent.loop_evidence_requests import _native_local_media_inputs
from src.agent.loop_context import (
    _backend_runtime_context_message, _chat_folder_context_message, _client_runtime_context_message,
    _minimal_recent_notes_tool_context_message, _project_context_messages, _workspace_agents_context_message,
    continued_turn, unchanged_late_rows,
)
from src.agent.context.said_once import Piece, shorten
from src.agent.loop_prompt_text import (
    TOOL_SECTIONS, _ADMIN_TOOLS, _AGENT_PREAMBLE, _AGENT_RULES, _API_AGENT_RULES,
    _BACKEND_LOCAL_COMPUTER_TOOLS, _DOMAIN_TOOL_MAP, _domain_rules_for_tools,
)

logger = logging.getLogger("src.agent.loop")


def get_builtin_overrides() -> dict:
    """User overrides for built-in tool descriptions (TOOL_SECTIONS), from settings.json."""
    try:
        from src.settings.store import get_setting
        ov = get_setting("builtin_tool_overrides", {})
        return ov if isinstance(ov, dict) else {}
    except Exception as e:
        logger.warning("Failed to load builtin tool overrides, using defaults", exc_info=e)
        return {}


def _section_text(name: str, default: str) -> str:
    """Effective TOOL_SECTIONS text: user override, else default."""
    ov = get_builtin_overrides()
    val = ov.get(name)
    return val if isinstance(val, str) and val.strip() else default


_API_AGENT_RULES_WITH_MANUAL = ""

_AGENT_PREAMBLE_WITH_MANUAL = """\
## Tool syntax
Call a tool with a fenced code block tagged with its name; it runs and you see the output. You have the tools below, \
any under "## Tools for this turn" and those of the TOOL CATALOG."""

_TURN_TOOLS_HEADING = "## Tools for this turn"
# Short forms while the context still holds the whole text (src/agent/context/said_once.py)
_TURN_TOOLS_AGAIN = "Tools added in this chat: unchanged, as listed before."
_OFFER_HEAD = "TOOL CATALOG: Offered now:"
_OFFER_AGAIN = "TOOL CATALOG: offered and granted as listed before."
_SKILLS_AGAIN = "[Skills and how-tos for this turn: unchanged, as listed before]"
_DATE_AGAIN = "\nTomorrow's date and the date rules: as before."
_TURN_LOOP_PRIMITIVES = frozenset({"ask_user"}) | PLAN_TOOLS

_MANUAL_GAP_RULES = {
    "documents": "- `update_document` only for a genuine full rewrite; otherwise `edit_document`.",
    "files": "- File tools are for disk files, document tools for editor documents.",
    "settings": ("- `app_api` only for safe UI/API actions with no named tool; never for shell, package "
                 "installs, engine rebuilds or auth/admin paths."),
    "contacts": ("- `resolve_entity` falls back to sent email history for people with no saved entry; "
                 "the entity tools take the `id` from `find_entities`."),
}
_YOUTUBE_GAP_RULE = ("- YouTube comments, transcripts, metadata or channel uploads: `youtube_tool`, not "
                     "scraping the page.")


def _manual_gap_rules(names: set) -> list:
    """Text-mode rule lines the operating manual does not already state."""
    lines = []
    if "youtube_tool" in names:
        lines.append(_YOUTUBE_GAP_RULE)
    for domain, domain_tools in _DOMAIN_TOOL_MAP.items():
        if domain in _MANUAL_GAP_RULES and names & domain_tools:
            lines.append(_MANUAL_GAP_RULES[domain])
    return lines


def _tool_section_parts(included: set):
    """(full blocks, one-liners) of compact text tool sections for ``included``."""
    from src.tools import detail as _tool_detail
    _full_sections = _tool_detail.full_descriptions_on()
    full_blocks, one_liners = [], []
    said: dict = {}  # long text two tools share: whole at the first, named at the next
    for name, _default_section in TOOL_SECTIONS.items():
        if name not in included:
            continue
        section = _section_text(name, _default_section)
        if section == _default_section and not _full_sections and name not in _tool_detail.ALWAYS_FULL:
            section = _tool_detail.compact_section(section)
        elif section == _default_section:
            tail = _tool_detail.missing_args(name, section)
            for text in filter(None, (tail, ACCEPTANCE_DRAFT_RULE if ACCEPTANCE_DRAFT_RULE in section else "")):
                first = said.setdefault(text, name)
                if first != name and text == tail:
                    tail = f"Also, same as `{first}`: " + ", ".join(_tool_detail.missing_names(name, section)) + "."
                elif first != name:
                    section = section.replace(text, f"drafting rule: see `{first}`")
            section += (" " if section.startswith("- ") else "\n") + tail if tail else ""
        if section.startswith("```") or section.startswith("-"):
            if section.startswith("- "):
                one_liners.append(section)
            else:
                full_blocks.append(section)
    return full_blocks, one_liners


def _routed_tool_names(relevant_tools, needs_admin: bool) -> set:
    """Tool names a routed (RAG) turn offers in text prompt."""
    names = set(relevant_tools) | set(_TURN_LOOP_PRIMITIVES)
    if needs_admin:
        names |= _ADMIN_TOOLS
    return names


def _textual_core_tools(tool_names) -> set:
    """Routed tools kept in system message (always-on core); rest go to turn-rules message.

    Model-selection turn: core = the base offer every turn starts with, so grants never change
    the system message (prompt cache); granted tools ride in the turn-rules message.
    """
    from src.tools.turn_contract import active_turn_contract
    contract = active_turn_contract()
    if contract is not None and contract.selection_mode == "model":
        from src.constants import MODEL_SELECTION_BASE_TOOLS, MODEL_SELECTION_CORE_EXEC_TOOLS
        core = set(MODEL_SELECTION_BASE_TOOLS) | set(MODEL_SELECTION_CORE_EXEC_TOOLS)
    else:
        from src.tools.index import ALWAYS_AVAILABLE
        core = set(ALWAYS_AVAILABLE)
    return set(tool_names) & (core | set(_TURN_LOOP_PRIMITIVES))


def _turn_tools_block(tool_names, disabled_tools, *, owner=None, compact: bool = False) -> str:
    """This turn's routed non-core tools as late-message section ("" when none), with the manual's sections about them."""
    disabled = set(disabled_tools or ())
    if not setting("image_gen_enabled"):
        disabled.add("generate_image")
    included = set(tool_names) - disabled
    core = _textual_core_tools(included)
    extras = included - core
    if not extras:
        return ""
    full_blocks, one_liners = _tool_section_parts(extras)
    core_gap = set(_manual_gap_rules(core))
    gap = [line for line in _manual_gap_rules(included) if line not in core_gap]
    body = full_blocks + (["\n".join(one_liners)] if one_liners else [])
    if gap:
        body.append("\n".join(gap))
    from src.agent.prompt.system_prompt import late_sections
    manual = late_sections(included, owner=owner, compact=compact)
    if manual:
        body.append(manual)
    if not body:
        return ""
    return _TURN_TOOLS_HEADING + "\n" + "\n\n".join(body)


def _assemble_prompt(tool_names: set, disabled_tools: set = None, compact: bool = False,
                     manual: bool = False) -> str:
    """System prompt with only given tools; ``manual`` = manual precedes."""
    disabled = disabled_tools or set()
    included = tool_names - disabled

    if compact:
        if manual:
            return _API_AGENT_RULES_WITH_MANUAL
        artifact_surface = {
            "inspect_media", "extract_text", "transcribe_media", "web_fetch", "read_file",
            "write_file", "ls", "python",
        }
        if (
            "write_file" in included
            and included & {"inspect_media", "extract_text", "transcribe_media", "web_fetch"}
            and included <= artifact_surface
        ):
            return (
                "You are an AI assistant creating a workspace artifact. Only the "
                "current turn's tool schemas are available; call tools instead of "
                "writing tool syntax in chat. Use observations as evidence, "
                "create and verify every requested output, recover from errors, and "
                "finish only when complete or blocked."
            )
        parts = [
            "You are an AI assistant. Use only the native tool schemas provided for this turn; "
            "do not write tool syntax in chat. Tool availability is turn-local.",
            _API_AGENT_RULES,
        ]
        parts.extend(_domain_rules_for_tools(included))
        return "\n\n".join(parts)

    parts = [_AGENT_PREAMBLE_WITH_MANUAL if manual else _AGENT_PREAMBLE]
    full_blocks, one_liners = _tool_section_parts(included)

    if full_blocks:
        parts.append("\n\n".join(full_blocks))

    if one_liners:
        parts.append("## Additional tools\n" + "\n".join(one_liners))

    if manual:
        gap = _manual_gap_rules(included)
        if gap:
            parts.append("## Tool rules\n" + "\n".join(gap))
        return "\n\n".join(parts)
    parts.append(_AGENT_RULES)
    parts.extend(_domain_rules_for_tools(included))
    return "\n\n".join(parts)


AGENT_SYSTEM_PROMPT = _assemble_prompt(set(TOOL_SECTIONS.keys()))


_cached_base_prompt = None
_cached_base_prompt_key = None
_BASE_PROMPT_LRU_SIZE = 8


def _build_system_prompt(
    messages: List[Dict],
    model: str,
    active_document,
    mcp_mgr,
    disabled_tools: Optional[Set[str]] = None,
    needs_admin: bool = False,
    relevant_tools: Optional[Set[str]] = None,
    mcp_disabled_map: Optional[Dict[str, set]] = None,
    compact: bool = False,
    owner: Optional[str] = None,
    suppress_local_context: bool = False,
    suppress_skills: bool = False,
    active_email: Optional[Dict[str, str]] = None,
    workspace: Optional[str] = None,
    client_runtime_context: Optional[Dict[str, Any]] = None,
    preserve_conversation: bool = False,
    compact_manual: bool = False,
) -> List[Dict]:
    """Agent system prompt + MCP/document context; merges consecutive system msgs."""
    global _cached_base_prompt, _cached_base_prompt_key
    if _is_qwen38_tool_router(model):
        latest = _extract_last_user_message(messages)
        _tui_workspace_prompt = bool(
            _tui_local_tool_constrained_turn(
                latest,
                workspace=workspace,
                client_runtime_context=client_runtime_context,
            )
        )
        conversation = [{"role": "user", "content": latest}]
        if preserve_conversation:
            conversation = []
            for message in messages:
                if message.get("role") == "system" and message.get("_agent_injected"):
                    original = message.get("_agent_base_message")
                    if message.get("_agent_injected") == "merged_prompt" and isinstance(original, dict):
                        conversation.append(dict(original))
                    continue
                conversation.append(dict(message))
        return [
            {
                "role": "system",
                "content": (
                    _QWEN38_WORKSPACE_TOOL_ROUTER_PROMPT
                    if _tui_workspace_prompt
                    else _QWEN38_TOOL_ROUTER_PROMPT
                ),
                "_agent_injected": "prompt",
            },
        ] + conversation, []

    if suppress_local_context:
        active_document = None

    _rule_msgs = [m for m in messages or () if m.get("role") == "system" and m.get("_turn_rule")]
    if _rule_msgs:
        messages = [m for m in messages if not (m.get("role") == "system" and m.get("_turn_rule"))]

    runtime_messages = []
    if not suppress_local_context:
        backend_context = _backend_runtime_context_message()
        if backend_context:
            runtime_messages.append(backend_context)
        client_context = _client_runtime_context_message(client_runtime_context)
        if client_context:
            runtime_messages.append(client_context)
        try:
            from src.chat.folders import current_home as _current_home
            _home = _current_home()
        except Exception:
            _home = None
        agents_context = _workspace_agents_context_message(_home.path if _home is not None else workspace)
        if agents_context:
            runtime_messages.append(agents_context)
        project_context = _project_context_messages(workspace)
        if project_context:
            runtime_messages.extend(project_context)
        else:
            folder_context = _chat_folder_context_message(workspace)
            if folder_context:
                runtime_messages.append(folder_context)
    if runtime_messages:
        for _rt in runtime_messages:
            _rt["_placement"] = "late"
        messages = list(messages or []) + runtime_messages
    messages = unchanged_late_rows(list(messages or []))

    # TUI-activated skill: body stays untrusted context, declared toolsets join schema.
    active_skill_names = []
    if isinstance(client_runtime_context, dict):
        raw_active = client_runtime_context.get("active_skills")
        if isinstance(raw_active, (list, tuple, set)):
            active_skill_names = [
                _safe_runtime_value(name, limit=120)
                for name in raw_active
                if _safe_runtime_value(name, limit=120)
            ]
    if active_skill_names and relevant_tools is not None:
        try:
            from src.skills.store import SkillsManager
            from src.constants import DATA_DIR
            active_lookup = set(active_skill_names)
            for skill in SkillsManager(DATA_DIR).load(owner=owner):
                if skill.get("name") in active_lookup:
                    relevant_tools.add("manage_skills")
                    relevant_tools.update(skill.get("requires_toolsets") or [])
        except Exception:
            logger.debug("active skill toolset expansion skipped", exc_info=True)

    _rt_key = frozenset(relevant_tools) if relevant_tools else None
    try:
        import hashlib as _hl, json as _json
        from src.tools.detail import full_descriptions_on as _full_desc_on
        _ov_sig = _hl.sha256(_json.dumps(get_builtin_overrides() or {}, sort_keys=True).encode()).hexdigest()
        _ov_sig += ":full" if _full_desc_on() else ""
    except Exception:
        _ov_sig = ""
    _op_text = "" if suppress_local_context else _render_operating_prompt(
        owner, native_tools=bool(compact), compact=compact_manual,
        late=None if compact or relevant_tools is None else False)
    _op_sig = "" if suppress_local_context else _operating_prompt_signature(_op_text)
    _turn_tools_text = ""
    _disabled_key = frozenset(disabled_tools or [])
    if relevant_tools is not None:
        _routed = _routed_tool_names(relevant_tools, needs_admin)
        _key_names = _routed
        if _op_text and not compact:
            _key_names = _textual_core_tools(_routed)
            _turn_tools_text = _turn_tools_block(_routed, disabled_tools, owner=owner, compact=compact_manual)
        _key_disabled = set(disabled_tools or ())
        if not setting("image_gen_enabled"):
            _key_disabled.add("generate_image")
        _rt_key = frozenset((set(_key_names) - _key_disabled) & set(TOOL_SECTIONS))
        _disabled_key = None
    cache_key = (_disabled_key, bool(mcp_mgr), needs_admin if _disabled_key is not None else None, _rt_key, compact, _ov_sig, owner, suppress_local_context, suppress_skills, _op_sig)
    _lru = _cached_base_prompt if isinstance(_cached_base_prompt, dict) else None
    if _lru is not None and cache_key in _lru and not active_document:
        agent_prompt = _lru.pop(cache_key)
        _lru[cache_key] = agent_prompt
        # Skill index user-editable: never system role, never cached.
        _skill_index_block = _build_skill_index_block(
            disabled_tools, owner=owner,
            suppress_local_context=suppress_local_context,
            suppress_skills=suppress_skills,
        )
    else:
        agent_prompt, _skill_index_block = _build_base_prompt(
            disabled_tools,
            mcp_mgr,
            needs_admin,
            relevant_tools,
            mcp_disabled_map=mcp_disabled_map,
            compact=compact,
            owner=owner,
            suppress_local_context=suppress_local_context,
            suppress_skills=suppress_skills,
            operating_prompt=_op_text,
        )
        if not active_document:
            if not isinstance(_cached_base_prompt, dict):
                _cached_base_prompt = {}
            _cached_base_prompt.pop(cache_key, None)
            _cached_base_prompt[cache_key] = agent_prompt
            while len(_cached_base_prompt) > _BASE_PROMPT_LRU_SIZE:
                _cached_base_prompt.pop(next(iter(_cached_base_prompt)))
            _cached_base_prompt_key = cache_key

    _effective_mcp_disabled_map = _with_raw_browser_mcp_hidden(mcp_mgr, mcp_disabled_map)
    mcp_schemas = []
    if mcp_mgr:
        mcp_schemas = _filter_raw_browser_mcp_schemas(
            mcp_mgr.get_all_openai_schemas(_effective_mcp_disabled_map),
        )

    set_active_model(model)

    _datetime_message = None
    _turn_rules: list = [str(m.get("content") or "") for m in _rule_msgs] \
        + ([_turn_tools_text] if _turn_tools_text else [])
    try:
        if not _has_datetime_context_message(messages):
            from src.settings.user_time import current_datetime_context_message
            _datetime_message = current_datetime_context_message()
    except Exception as e:
        logger.warning("Failed to build datetime context message", exc_info=e)

    _doc_message = None
    # Matched skills: untrusted user-role message, never system role.
    _skills_message = None
    _email_style_message = None
    _recent_email_context_message = None
    _integ_message = None
    _mcp_desc_message = None
    _active_doc_is_email_doc = False
    if active_document:
        set_active_document(active_document.id)
        _doc_raw = active_document.current_content or ""
        _document_writing_style = (setting("document_writing_style") or "").strip()
        _doc_title_l = (active_document.title or "").strip().lower()
        _is_email_doc = email_draft.is_email_draft(_doc_raw, _doc_title_l, active_document.language)
        _active_doc_is_email_doc = _is_email_doc
        if _is_email_doc:
            _email_prompt_doc = _compact_email_draft_context(_doc_raw)
            doc_ctx = (
                f'ACTIVE EMAIL DRAFT (open in editor — the user is looking at this right now)\n'
                f'Title: "{active_document.title}"\n'
                f'```\n{_email_prompt_doc}\n```\n\n'
                f'This is the current email compose window, not a normal document library item. If the user says "write", "draft", "reply", "make it say", or "write the email" without naming another target, edit THIS email draft.\n\n'
                f'When the user asks you to write, reply to, or improve this email:\n'
                f'1. Use `update_document` to update this email draft — keep all header lines (To, Subject, In-Reply-To, References, X-Source-UID, X-Source-Folder, X-Attachments) and the `---` separator EXACTLY as they are.\n'
                f'2. Replace ONLY the new reply text above `---------- Previous message ----------`. You may omit the quoted history from your tool output; the app preserves everything from that separator downward automatically.\n'
                f'3. Write the reply body above the quoted original. Use the saved email writing style when present.\n'
                f'4. Identity is critical: write as the logged-in user / mailbox owner only. NEVER sign as the recipient, original sender, quoted sender, spouse, assistant, company, or any third party. If adding a signature, use only the name/signature implied by the saved email writing style.\n'
                f'5. Mechanical style is critical: never use em dash/en dash; use --. Never use curly apostrophes. For English emails, use Hi/Hiya from the saved style rather than Hey unless the user explicitly asks for Hey.\n'
                f'6. Do NOT use create_document — the email is already open, you must update it.\n'
                f'7. Do NOT call read_email/list_emails for this turn. The open email draft above is the source of truth, and the quoted history excerpt is enough context for a reply.\n'
                f'8. After a successful tool call, answer with a brief confirmation only. Do not paste the full email back into chat unless the user asks.\n\n'
                f'Do NOT ask the user to paste or share the email — you already have it above.'
            )
        else:
            _is_form_backed = False
            try:
                from src.documents.pdf_form_doc import find_source_upload_id
                _is_form_backed = bool(find_source_upload_id(active_document.current_content or ""))
            except Exception as e:
                logger.warning("Failed to detect if document is form-backed, assuming plain", exc_info=e)

            if _is_form_backed:
                doc_ctx = (
                    f'ACTIVE PDF FORM (open in editor — the user is looking at this right now)\n'
                    f'Title: "{active_document.title}"\n'
                    f'```\n{active_document.current_content}\n```\n\n'
                    f'The ENTIRE form is in the markdown above. Every field, on every '
                    f'page, is a bullet line you can see now.\n\n'
                    f'DO NOT try to "read the file", "open the PDF", or call '
                    f'filesystem / read_file / mcp__filesystem__read_file / any '
                    f'file-reading tool. The form IS the document above. Just edit it.\n\n'
                    f'DO NOT ask the user to upload, share, or re-attach. The form is '
                    f'already loaded.\n\n'
                    f'TO EDIT: call `edit_document` with FIND/REPLACE matching whole '
                    f'bullet lines. The trailing HTML comment '
                    f'`<!-- field=NAME type=TYPE -->` is the ground truth anchor — '
                    f'match it to pick the correct bullet.\n\n'
                    f'RULES:\n'
                    f'1. FIND the WHOLE bullet line including the trailing comment. '
                    f'REPLACE keeps the bullet structure and the comment exactly; '
                    f'only the value text after the label changes.\n'
                    f'2. Text bullets — `- **label:** value <!--field=NAME-->` — '
                    f'replace `value`.\n'
                    f'3. Choice bullets — `- **label** [opt1 / opt2 / opt3]: value <!--field=NAME-->` — '
                    f'replace `value` with one of the listed options verbatim.\n'
                    f'4. Checkbox bullets — `- [ ] **label** <!--field=NAME-->` — '
                    f'toggle `[ ]` ↔ `[x]`.\n'
                    f'5. NEVER invent values. If the user gives no value, ASK. Never '
                    f'write fake names, addresses, emails, or "NaN"/"N/A"/"TBD".\n'
                    f'6. NEVER edit the front-matter `<!-- pdf_form_source ... -->` '
                    f'or the `## Page N` section headers.\n'
                    f'7. NEVER touch signature fields (type=signature) — the user '
                    f'signs those by clicking on the rendered PDF.\n'
                    f'8. Bulk requests are scoped by field type. "All included" means '
                    f'every choice field with that option. Do NOT touch text fields.\n'
                    f'9. The user has an Export button — do NOT try to export.'
                )
            else:
                _doc_raw = active_document.current_content or ""
                _doc_numbered = "\n".join(
                    f"{_i}\t{_ln}" for _i, _ln in enumerate(_doc_raw.split("\n"), 1)
                )
                doc_ctx = (
                    f'ACTIVE DOCUMENT (open in the editor — the user is looking at it right now)\n'
                    f'Title: "{active_document.title}" | Language: {active_document.language or "text"}\n'
                    f'Below is the full text. Each line is prefixed with its line number and a TAB, '
                    f'purely so you can locate references like "[Doc edit: L25]" — the number and tab '
                    f'are NOT part of the document.\n'
                    f'```\n{_doc_numbered}\n```\n'
                    f'You ALREADY HAVE this document — it is right above. Do NOT ask the user to paste '
                    f'it, and do NOT use read_file, bash, cat, or any tool to fetch it: it lives in the '
                    f'editor, NOT on disk, so those attempts will fail. Every request is about THIS '
                    f'document unless the user clearly says otherwise.\n'
                    f'A "[Doc edit: L25]" prefix means the user is pointing at that line — use the '
                    f'numbers above to find the text they mean.\n'
                    f'To edit: use edit_document with <<<FIND>>>...<<<REPLACE>>>...<<<END>>>. The FIND '
                    f'text must match the document EXACTLY and must NOT include the leading line-number '
                    f'or tab (those are reference-only). To rewrite entirely: update_document.'
                )
                if _document_writing_style:
                    doc_ctx += (
                        "\n\nDOCUMENT WRITING STYLE — use only for normal prose writing/revision in this "
                        "document, not for code/data/JSON and not for email-specific greetings or signatures:\n"
                        f"{_document_writing_style}"
                    )
                else:
                    doc_ctx += (
                        "\n\nStyle safety: if the user asks to write/rewrite this document \"in my style\" "
                        "or \"as my style\", do NOT infer that style from memories, identity, public persona, "
                        "creator/channel references, or biographical facts. There is no saved document writing "
                        "style. Ask the user for a style sample or a document writing style description before "
                        "rewriting for style. You may still make ordinary requested edits that do not depend on "
                        "knowing the user's personal style."
                    )
        # Trusted open document is own data; untrusted/unknown armed (fail closed).
        _doc_own = False
        if not _is_email_doc and owner:
            try:
                from src.trust import review as _trust_review
                _doc_own = _trust_review.document_trusted(owner, active_document.id)
            except Exception:
                _doc_own = False
        _doc_message = untrusted_context_message(
            "active email draft" if _is_email_doc else "active editor document",
            doc_ctx,
            arm_tool_gate=not _doc_own,
        )
        if not _doc_own and not _is_email_doc:
            # Untrusted open document still arms turn.
            _doc_message["metadata"]["sources"] = [OPEN_DOCUMENT_OUTSIDE_LABEL]
        _doc_message["_protected"] = True

        _last_user_msg = str(_extract_last_user_message(messages) or "").lower()
        _suggest_keywords = ["suggest", "review", "improve", "feedback", "critique", "proofread", "check my", "look over"]
        if any(kw in _last_user_msg for kw in _suggest_keywords):
            _doc_message["content"] += (
                "\n\nTrusted instruction for this turn: the user appears to want "
                "suggestions for the active editor document. Use suggest_document "
                "with <<<FIND>>>...<<<SUGGEST>>>...<<<REASON>>>...<<<END>>> blocks."
            )
    else:
        set_active_document(None)

    _email_message = None
    if active_email and active_email.get("uid") and not _active_doc_is_email_doc:
        _em_uid = active_email.get("uid", "")
        _em_folder = active_email.get("folder", "INBOX")
        _em_account = active_email.get("account", "")
        _em_subject = active_email.get("subject", "") or "(no subject)"
        _em_from = active_email.get("from", "") or "(unknown sender)"
        _em_preview = (active_email.get("body_preview", "") or "").strip()
        _preview_block = f"\nBody preview:\n```\n{_em_preview[:1800]}\n```" if _em_preview else ""
        _acct_arg = f" {_em_account}" if _em_account else ""
        email_ctx = (
            f"ACTIVE EMAIL OPEN (the user has this email open in a reader window right now)\n"
            f"UID: {_em_uid}\n"
            f"Folder: {_em_folder}\n"
            f"Account: {_em_account or '(default)'}\n"
            f"From: {_em_from}\n"
            f"Subject: {_em_subject}{_preview_block}\n\n"
            f"CRITICAL DEFAULT — every request about email this turn refers to "
            f"THIS email unless the user names a DIFFERENT specific recipient "
            f"(a name, an email address, or another thread). Examples that "
            f"ALL mean reply-to-the-open-email:\n"
            f"  • 'reply' / 'reply to this' / 'respond'\n"
            f"  • 'write email saying X' / 'send email saying X' / 'draft something'\n"
            f"  • 'tell them X' / 'say hi' / 'thanks' / 'ack' / 'lmk'\n"
            f"  • 'summarize it' / 'what does it say' / 'tldr'\n"
            f"  • 'forward this' / 'forward to <addr>'\n"
            f"DO NOT ASK THE USER 'who do you want to send this to?' — the "
            f"answer is ALWAYS the sender of the open email (above) unless they "
            f"named someone else. Asking that is the wrong move every time.\n\n"
            f"RULES for the open email:\n"
            f"1. DRAFT a reply (default for any 'write/reply/tell them' "
            f"request without a different recipient): call `draft_email_reply` "
            f"with `uid=\"{_em_uid}\"`, `folder=\"{_em_folder}\"`, "
            f"`account=\"{_em_account}\"` when present, and `body` set to "
            f"the reply text you wrote. This opens the proper reply doc with To/Subject/"
            f"In-Reply-To pre-filled by the backend. The user will see and edit "
            f"it before sending. DO NOT `create_document` a markdown file with "
            f"hand-written `To:` / `Subject:` / `In-Reply-To:` headers — that "
            f"is wrong every time.\n"
            f"2. SEND a reply immediately (skip the draft): call "
            f"`reply_to_email` with the UID above. Only do this when the user "
            f"explicitly says 'send' / 'send the reply' / 'reply and send'.\n"
            f"3. READ the full body (the preview above may be truncated): "
            f"call `read_email` with the UID/folder/account above.\n"
            f"4. SUMMARIZE / answer questions about it: read it first, then "
            f"answer in chat. Don't create a document for a summary unless "
            f"the user explicitly asks for one.\n"
            f"5. Never ask the user to paste the email or 'share it with you' "
            f"— you already have its identity above and can read the full body.\n"
            f"6. The ONLY time you ask 'who to send to?' is when the user "
            f"explicitly says 'send a NEW email to someone else' or names a "
            f"recipient you can't identify. A bare 'send email saying X' = the "
            f"open email's sender.\n"
        )
        _email_message = untrusted_context_message(
            "active email reader",
            email_ctx,
        )
        _email_message["_protected"] = True

    _inject_style = False
    _EMAIL_TOOL_HINTS = {
        "list_email_accounts", "send_email", "reply_to_email", "draft_email", "draft_email_reply", "list_emails", "read_email",
        "download_attachment", "manage_email",
        "scan_email_unsubscribes", "scan_spam", "unsubscribe_email",
        "resolve_entity", "ui_control",
        "mcp__email__list_email_accounts",
        "mcp__email__send_email", "mcp__email__reply_to_email", "mcp__email__draft_email", "mcp__email__draft_email_reply",
        "mcp__email__list_emails", "mcp__email__read_email", "mcp__email__download_attachment",
        "mcp__email__manage_email",
        "mcp__email__scan_email_unsubscribes", "mcp__email__scan_spam", "mcp__email__unsubscribe_email",
    }
    _last_user_text = str(_extract_last_user_message(messages) or "").lower()
    if any(term in _last_user_text for term in ("writing style", "reply style")):
        _inject_style = True
    elif active_document and active_document.language == "email":
        _inject_style = True
    elif relevant_tools and (_EMAIL_TOOL_HINTS & set(relevant_tools)):
        _inject_style = any(tok in _last_user_text for tok in ("email", "mail", "reply", "send", "inbox"))
    if _inject_style and not suppress_local_context:
        try:
            from src.settings.store import load_settings as _load_settings
            _settings = _load_settings()
            _style_account_id = ""
            if active_document is not None:
                _style_account_id = str(getattr(active_document, "source_email_account_id", "") or "").strip()
            if not _style_account_id and active_email:
                _style_account_id = str(active_email.get("account") or active_email.get("account_id") or "").strip()
            _by_account = _settings.get("email_writing_styles_by_account") or {}
            _style = ""
            if _style_account_id and isinstance(_by_account, dict):
                _style = str(_by_account.get(_style_account_id) or "").strip()
            if not _style:
                _style = (_settings.get("email_writing_style", "") or "").strip()
            _general_style = (_settings.get("document_writing_style", "") or "").strip()
            if _style or _general_style:
                _turn_rules.append(
                    "Hard identity rule: write as the user/mailbox owner only. Do not sign as, speak as, "
                    "or imply you are the recipient, original sender, quoted sender, spouse, assistant, "
                    "company, or any other third party. If a signature is needed, use only the name/signature "
                    "from the saved writing style. Never copy a name from the quoted thread into the sign-off.\n"
                    "Mechanical style rules: never use em dash/en dash; use --. Never use curly apostrophes. "
                    "For English emails, default to Hi [Name] or Hiya from the saved style rather than Hey. "
                    "If the saved style specifies Best/newline/name, use that sign-off when a sign-off is natural."
                )
                # User style text untrusted; wrapped against injection.
                _email_style_message = untrusted_context_message(
                    "email writing style",
                    "GENERAL WRITING STYLE — APPLY TO PROSE:\n"
                    + (_general_style or "(none configured)")
                    + "\n\nEMAIL CONVENTIONS — APPLY ONLY TO EMAIL DRAFTS/SENDS:\n"
                    + (_style or "(none configured)"),
                )
        except Exception:
            pass

    if workspace and not suppress_local_context:
        _host_bridge_for_prompt = bool(
            isinstance(client_runtime_context, dict)
            and _tui_host_bridge_is_usable(client_runtime_context)
        )
        _native_surface = bool(isinstance(client_runtime_context, dict)
                               and client_runtime_context.get("surface") == SURFACE_NATIVE)
        if _is_native_artifact_workspace_turn(messages, client_runtime_context):
            _workspace_rules = _native_artifact_workspace_rules(workspace)
        elif _native_surface and _native_local_media_inputs(
                _extract_last_user_message(messages), client_runtime_context):
            _workspace_rules = _native_media_workspace_rules(workspace)
        else:
            _workspace_rules = _workspace_coding_rules(workspace, host_bridge=_host_bridge_for_prompt)
        if _native_surface:
            _turn_rules.append(_workspace_rules.strip())
        else:
            agent_prompt += _workspace_rules
    elif (
        relevant_tools
        and not suppress_local_context
        and (set(relevant_tools) & _BACKEND_LOCAL_COMPUTER_TOOLS)
        and _looks_like_local_computer_request(_extract_last_user_message(messages))
    ):
        _turn_rules.append(_local_computer_rules().strip())

    if relevant_tools and not suppress_local_context and (_EMAIL_TOOL_HINTS & set(relevant_tools)):
        if _has_recent_email_tool_context(messages):
            _recent_email_context_message = _minimal_recent_notes_tool_context_message(messages)
        _email_format_rule = (
            '\n\nEMAIL DOCUMENT FORMAT: If no email draft is already open and you need to create an email draft, use create_document with language="email". '
            'The content format is:\n'
            'To: recipient@example.com\n'
            'Subject: Re: Original subject\n'
            'In-Reply-To: <original-message-id>\n'
            'References: <original-message-id>\n'
            '---\n'
            'Body text here...\n\n'
            'The user can then edit and click Send or Draft in the editor. If an email draft is already open, '
            'that open draft is the target: use update_document/edit_document on it instead of creating another document.'
        )
        _turn_rules.append(_email_format_rule.strip())

    if not suppress_local_context and not suppress_skills:
        try:
            last_user = _extract_last_user_message(messages)
            _skills_on = True
            _prefs = {}
            try:
                from src.settings.routes.prefs import _load_for_user as _load_prefs
                _prefs = _load_prefs(owner) or {}
                _skills_on = bool(_prefs.get("skills_enabled", True))
            except Exception:
                pass
            if (last_user or active_skill_names) and _skills_on:
                from src.skills.store import SkillsManager
                from src.constants import DATA_DIR
                sm = SkillsManager(DATA_DIR)
                all_skills = sm.load(owner=owner)
                if active_skill_names:
                    active_lookup = set(active_skill_names)
                    relevant_skills = [
                        skill for skill in all_skills
                        if skill.get("name") in active_lookup
                    ]
                else:
                    relevant_skills = None
                from src.skills.injection import selection_limits as _skill_limits
                _skill_min_conf, _skill_max_injected = _skill_limits(_prefs)
                _howto_matched: list = []
                if relevant_skills is None:
                    from src.skills.injection import select as _skill_select
                    _skill_toolsets = relevant_tools
                    try:
                        from src.tools.turn_contract import active_turn_contract as _atc
                        _sel_contract = _atc()
                        if _sel_contract is not None and _sel_contract.selection_mode == "model":
                            _skill_toolsets = set(_sel_contract.executable)
                    except Exception:
                        pass
                    _howto_matched = _skill_select(
                        sm, last_user, all_skills, _prefs,
                        available_toolsets=_skill_toolsets,
                    )
                    relevant_skills = []
                else:
                    def _active_skill_is_eligible(skill):
                        if skill.get("source") == "builtin" and not skill.get("owner"):
                            return True
                        if not _prefs.get("auto_approve_skills", True):
                            return skill.get("status") == "published"
                        import importlib as _il
                        _skills_mod = _il.import_module("src.skills.store")
                        _ob_audit = getattr(_skills_mod, "offered_before_audit", None)
                        if _ob_audit is not None and _ob_audit(skill) and str(skill.get("audit_verdict") or "").lower() not in ("needs_work", "fail"):
                            return True
                        try:
                            confidence = float(skill.get("confidence") or 0)
                        except (TypeError, ValueError):
                            confidence = 0.0
                        return (
                            skill.get("status") == "published"
                            and str(skill.get("audit_verdict") or "").lower() == "pass"
                            and confidence >= _skill_min_conf
                        )
                    relevant_skills = [
                        skill for skill in relevant_skills if _active_skill_is_eligible(skill)
                    ][:max(0, _skill_max_injected or len(relevant_skills))]
                # Block text from src/skills/injection.py / howto.py.
                from src.skills.injection import relevant_lines as _skill_relevant_lines
                from src.skills.howto import lines as _howto_lines
                _shown_skills = list(relevant_skills or []) + list(_howto_matched)
                _skill_index_block = _relevant_skill_index(_skill_index_block, last_user, all_skills,
                                                           _shown_skills)
                if _shown_skills:
                    # Activated bodies = injection (a use); how-to lines = shown only. SQLite write off the
                    # event loop (prompt assembly runs on it)
                    from functools import partial as _partial
                    from src.vault.uses import on_skills_soon
                    from src.tools.runtime.authority import active_request_authority as _active_auth
                    _auth = _active_auth()
                    _record_skills_soon = _partial(
                        on_skills_soon, owner=owner or getattr(_auth, "owner", None),
                        session=getattr(_auth, "session_id", None), turn=getattr(_auth, "request_id", None))
                    from src.vault.uses import tokens as _tokens
                    if relevant_skills:
                        _record_skills_soon([_sk.get('name', '') for _sk in relevant_skills], "injection",
                                            costs={_sk.get('name', ''): _tokens("\n".join(_skill_relevant_lines(
                                                [_sk], activated=bool(active_skill_names)))) for _sk in relevant_skills})
                    if _howto_matched:
                        _record_skills_soon([_sk.get('name', '') for _sk in _howto_matched], "howto",
                                            costs={_sk.get('name', ''): _tokens("\n".join(_howto_lines([_sk])))
                                                   for _sk in _howto_matched})
                lines = (_skill_relevant_lines(relevant_skills, activated=bool(active_skill_names))
                         + _howto_lines(_howto_matched))
                # SECURITY: skill block user-editable; never system role, wrapped untrusted. Only outside
                # bodies arm outside-content gate; how-to lines carry no body.
                if _shown_skills or _skill_index_block:
                    from src.skills.injection import skills_message as _skills_msg
                    _skills_message = _skills_msg(_skill_index_block, relevant_skills, lines,
                                                  matched=_howto_matched)
                else:
                    _skills_message = None
        except Exception as _sk_err:
            logger.debug(f"skill injection failed (non-fatal): {_sk_err}")

    if not suppress_local_context:
        try:
            from src.integrations.store import get_integrations_prompt
            _integ_prompt = get_integrations_prompt(owner)
            if _integ_prompt:
                _integ_message = untrusted_context_message(
                    "integrations",
                    _integ_prompt,
                    arm_tool_gate=False,
                )
        except Exception as _integ_err:
            logger.debug(f"Integration prompt injection skipped: {_integ_err}")

    _should_inject_mcp_desc = bool(mcp_mgr) and (
        relevant_tools is None
        or any(str(tool or "").startswith("mcp__") for tool in relevant_tools)
    )
    if _should_inject_mcp_desc:
        try:
            _mcp_desc = mcp_mgr.get_tool_descriptions_for_prompt(
                _effective_mcp_disabled_map,
                allowed_names=relevant_tools,
            )
            if _mcp_desc:
                _mcp_desc_message = untrusted_context_message(
                    "MCP tools",
                    _mcp_desc,
                )
        except Exception as _mcp_err:
            logger.debug(f"MCP description injection skipped: {_mcp_err}")

    _mcp_instructions = ""
    if mcp_mgr and not suppress_local_context:
        try:
            from src.mcp_host.server_meta import instructions_for_turn
            _mcp_instructions = instructions_for_turn(mcp_mgr, mcp_schemas, relevant_tools)
        except Exception as _mcp_instr_err:
            logger.debug(f"MCP server instructions skipped: {_mcp_instr_err}")
    agent_msg = {
        "role": "system",
        "content": agent_prompt + ("\n\n" + _mcp_instructions if _mcp_instructions else ""),
        "_agent_injected": "prompt",
    }
    from src.agent.context.compactor import is_compaction_summary
    insert_idx = 0  # before a compaction summary: every fixed part stays ahead of what a compaction changes
    for i, msg in enumerate(messages):
        if msg.get("role") == "system" and not is_compaction_summary(msg):
            insert_idx = i + 1
        else:
            break

    messages = messages[:insert_idx] + [agent_msg] + messages[insert_idx:]

    merged = []
    for msg in messages:
        if (msg.get("_agent_injected") == "prompt"
            and merged and merged[-1].get("role") == "system"
            and not merged[-1].get("_protected")
            and not merged[-1].get("_agent_injected")):
            base_message = dict(merged[-1])
            merged[-1] = {
                "role": "system",
                "content": base_message.get("content", "") + "\n\n" + msg["content"],
                "_agent_injected": "merged_prompt",
                "_agent_base_message": base_message,
            }
        elif (msg.get("role") == "system"
            and not msg.get("_protected")
            and not msg.get("_agent_injected")
            and merged and merged[-1].get("role") == "system"
            and not merged[-1].get("_protected")
            and not merged[-1].get("_agent_injected")
            and not _replayed_part(msg) and not _replayed_part(merged[-1])):
            joined = {
                "role": "system",
                "content": merged[-1]["content"] + "\n\n" + msg["content"],
            }
            _md = {**(merged[-1].get("metadata") or {}), **(msg.get("metadata") or {})}
            if (merged[-1].get("metadata") or {}).get("trusted") is False:
                _md["trusted"] = False
            if _md:
                joined["metadata"] = _md
            merged[-1] = joined
        else:
            merged.append(msg)

    _late_at = None
    if any(m.get("_placement") == "late" for m in merged):
        _late = [m for m in merged if m.get("_placement") == "late"]
        _rest = [m for m in merged if m.get("_placement") != "late"]
        _direct = [
            i for i, m in enumerate(_rest)
            if m.get("role") == "user" and not m.get("_harness_control")
            and (m.get("metadata") or {}).get("trusted") is not False
            and not (m.get("metadata") or {}).get(TURN_CONTEXT_KEY)
            and not _is_harness_context_message(m)
        ]
        _at = _turn_row_index(_rest, _direct[-1] if _direct else None)
        if _at is not None:
            merged = _rest[:_at] + _late + _rest[_at:]
            _late_at = _at

    last_user_idx = len(merged) - 1
    for i in range(len(merged) - 1, -1, -1):
        if merged[i].get("role") == "user":
            last_user_idx = i
            break
    last_user_idx = _turn_row_index(merged, last_user_idx)
    _inject_at = last_user_idx
    for injected in (
        _doc_message,
        _email_message,
        _email_style_message,
        _recent_email_context_message,
        _integ_message,
        _mcp_desc_message,
        _skills_message,
        _datetime_message,
    ):
        if injected:
            injected["_agent_injected"] = "context"
    from src.mcp_host.chat_servers import NOTE_AGAIN, NOTE_HEAD
    _rules_message = ({"role": "user", "content": _TURN_RULES_PREFIX + "\n" + "\n\n".join(_turn_rules),
                       "_agent_injected": "context"} if _turn_rules else None)
    if _rules_message:
        _rules_message = shorten(_rules_message, merged, [
            Piece(_t, _OFFER_AGAIN, _OFFER_HEAD) for _t in _turn_rules if _t.startswith(_OFFER_HEAD)] + [
            Piece(_t, NOTE_AGAIN, NOTE_HEAD) for _t in _turn_rules if _t.startswith(NOTE_HEAD)] + (
            [Piece(_turn_tools_text, _TURN_TOOLS_AGAIN, _TURN_TOOLS_HEADING + "\n")] if _turn_tools_text else []))
    if _skills_message:
        _whole = _skills_message["content"]
        _skills_message = shorten(_skills_message, merged, [
            Piece(_whole, _SKILLS_AGAIN, f"Source: {_skills_message['metadata']['source']}\n")])
    if continued_turn(merged):
        if _datetime_message:
            _rest = _datetime_message["content"].partition("\nTomorrow is ")
            _datetime_message = shorten(_datetime_message, merged, [Piece("".join(_rest[1:]), _DATE_AGAIN)])
        merged = [shorten(m, merged[:i]) if "wakeup" in (m.get("metadata") or {}) and not _replayed_part(m) else m
                  for i, m in enumerate(merged)]
    _grants_message = _grant_announcement_message(merged)
    if _doc_message:
        merged.insert(last_user_idx, _doc_message)
        last_user_idx += 1
    if _email_message:
        merged.insert(last_user_idx, _email_message)
        last_user_idx += 1
    if _email_style_message:
        merged.insert(last_user_idx, _email_style_message)
        last_user_idx += 1
    if _recent_email_context_message:
        merged.insert(last_user_idx, _recent_email_context_message)
        last_user_idx += 1
    if _integ_message:
        merged.insert(last_user_idx, _integ_message)
        last_user_idx += 1
    if _mcp_desc_message:
        merged.insert(last_user_idx, _mcp_desc_message)
        last_user_idx += 1
    if _skills_message:
        merged.insert(last_user_idx, _skills_message)
        last_user_idx += 1
    if _rules_message:
        merged.insert(last_user_idx, _rules_message)
        last_user_idx += 1
    if _grants_message:
        merged.insert(last_user_idx, _grants_message)
        last_user_idx += 1
    if _datetime_message:
        merged.insert(last_user_idx, _datetime_message)
        last_user_idx += 1
    _block_at = _late_at if _late_at is not None else (_inject_at if last_user_idx > _inject_at else None)
    if _block_at is not None and 0 <= _block_at <= last_user_idx:
        merged.insert(_block_at, _turn_context_label(merged[:_block_at]))
        last_user_idx += 1
    _mark_user_request_start(merged, last_user_idx)

    return _pin_automation_run_context(merged), mcp_schemas


def _turn_context_label(before) -> dict:
    """First row of a turn's late context: "[Outis context for turn N ...]". N = one past the last labelled turn in
    ``before`` (replayed late context, metadata ``TURN_CONTEXT_KEY``), else one past the user turns there."""
    numbers = [m["metadata"][TURN_CONTEXT_KEY] for m in before if isinstance(m, dict)
               and isinstance(m.get("metadata"), dict) and type(m["metadata"].get(TURN_CONTEXT_KEY)) is int]
    n = (max(numbers) if numbers else sum(1 for m in before if _is_plain_user_message(m))) + 1
    return {"role": "user", "content": TURN_CONTEXT_LABEL.format(n=n), "_agent_injected": "context",
            "_protected": True, "metadata": {TURN_CONTEXT_KEY: n}}


def _replayed_part(message) -> bool:
    """Row of an earlier turn replayed as sent (NInfer wire / trail)."""
    from src.agent.stopped_turn import TRAIL_MARK
    meta = message.get("metadata") if isinstance(message, dict) else None
    return isinstance(meta, dict) and bool(meta.get(TRAIL_MARK))


def _grant_announcement_message(messages) -> Optional[dict]:
    """Late "You can now use X: <schema>" for offered tools outside the fixed tools[] whose announcement this
    context lacks (earlier turn's grant, turn-start grant): compact schemas, full only for a tool requested
    this run. Never raises."""
    try:
        from src.tools.request import announced, announcement
        from src.tools.turn_contract import active_turn_contract
        contract = active_turn_contract()
        if contract is None or contract.array is None:
            return None
        from src.tools import detail as tool_detail
        names = [n for n in contract.unfolded() if not announced(n, messages)]
        full = tool_detail.full_names()
        text = "\n".join(t for t in (
            announcement(contract, [n for n in names if n in full]),
            announcement(contract, [n for n in names if n not in full], compact=True)) if t)
        return {"role": "user", "content": text, "_agent_injected": "context"} if text else None
    except Exception:
        logger.debug("grant announcement skipped", exc_info=True)
        return None


def _render_operating_prompt(owner: Optional[str] = None, native_tools: bool = True,
                             compact: bool = False, late: Optional[bool] = None) -> str:
    """Rendered operating prompt, "" when off or on error."""
    try:
        from src.agent.prompt.system_prompt import render_operating_prompt
        return render_operating_prompt("chat", compact=compact, owner=owner, native_tools=native_tools, late=late)
    except Exception:
        logger.warning("operating prompt skipped", exc_info=True)
        return ""


def _operating_prompt_signature(text: Optional[str] = None) -> str:
    """Operating prompt hash for base-prompt cache key."""
    import hashlib as _hl
    if text is None:
        text = _render_operating_prompt()
    return _hl.sha256(text.encode("utf-8")).hexdigest()


def _record_turn_skills(names, via: str, owner) -> None:
    """Record used skills; never breaks prompt assembly."""
    try:
        from src.skills.store import record_used_in_turn
        record_used_in_turn(names, via, owner=owner)
    except Exception:
        logger.debug("skills used in turn not recorded", exc_info=True)


def _build_base_prompt(
    disabled_tools,
    mcp_mgr,
    needs_admin,
    relevant_tools=None,
    mcp_disabled_map=None,
    compact: bool = False,
    owner: Optional[str] = None,
    suppress_local_context: bool = False,
    suppress_skills: bool = False,
    operating_prompt: Optional[str] = None,
):
    """Agent prompt with only relevant tools; else full prompt."""
    from src.tools.index import ALWAYS_AVAILABLE

    disabled = set(disabled_tools or [])
    if not setting("image_gen_enabled"):
        disabled.add("generate_image")

    _operating_prompt = ""
    if not suppress_local_context:
        _operating_prompt = (
            operating_prompt if operating_prompt is not None
            else _render_operating_prompt(owner, native_tools=bool(compact))
        )
    _manual = bool(_operating_prompt)

    if relevant_tools is not None:
        tool_names = _routed_tool_names(relevant_tools, needs_admin)
        if _manual and not compact:
            tool_names = _textual_core_tools(tool_names)
        agent_prompt = _assemble_prompt(tool_names, disabled, compact=compact, manual=_manual)
    else:
        agent_prompt = AGENT_SYSTEM_PROMPT
        if not needs_admin:
            mgmt_tools = set(TOOL_SECTIONS.keys()) - set(ALWAYS_AVAILABLE) - {
                "generate_image", "suggest_document",
                "chat_with_model", "manage_models",
            }
            agent_prompt = _assemble_prompt(
                set(TOOL_SECTIONS.keys()) - mgmt_tools, disabled, compact=compact, manual=_manual
            )
        elif compact or _manual:
            agent_prompt = _assemble_prompt(set(TOOL_SECTIONS.keys()), disabled, compact=compact,
                                            manual=_manual)

    if _operating_prompt:
        agent_prompt = _operating_prompt + ("\n\n" + agent_prompt if agent_prompt else "")

    # Level-0 skill index, one line per skill. SECURITY: user-editable; caller wraps as untrusted.
    return agent_prompt, _build_skill_index_block(
        disabled_tools, owner=owner,
        suppress_local_context=suppress_local_context,
        suppress_skills=suppress_skills,
    )


class _SkillIndexText(str):
    """Whole index text plus its rows, so a turn can show only the matching ones in full."""
    rows: list = []
    model_selection: bool = False


def _relevant_skill_index(block: str, query: str, all_skills: list, shown: list) -> str:
    """Index with full lines only for skills the request matches (how-to scoring: words + meaning, never keyword
    rules), names for the rest; skills ``shown`` this turn left out."""
    rows = getattr(block, "rows", None)
    if not rows:
        return block
    from src.constants import SKILL_INDEX_FULL_MAX
    from src.skills.injection import index_lines
    full: set = set()
    if str(query or "").strip():
        listed = {r.get("name") for r in rows}
        pool = [sk for sk in all_skills or () if sk.get("name") in listed]
        try:
            from src.skills import howto
            full = {h["skill"]["name"] for h in howto.score(query, pool)[:SKILL_INDEX_FULL_MAX]}
        except Exception:
            logger.debug("skill index match skipped", exc_info=True)
    lines = index_lines(rows, model_selection=bool(getattr(block, "model_selection", False)), full=full,
                        skip=[sk.get("name") for sk in shown or () if sk.get("name")])
    return ("\n\n" + "\n".join(lines)) if lines else ""


def _build_skill_index_block(disabled_tools, *, owner: Optional[str] = None,
                             suppress_local_context: bool = False,
                             suppress_skills: bool = False) -> str:
    """Level-0 skill index lines ("" when none)."""
    disabled = set(disabled_tools or [])
    if not setting("image_gen_enabled"):
        disabled.add("generate_image")
    skill_index_block = ""
    if not suppress_local_context and not suppress_skills:
        try:
            from src.skills.store import SkillsManager
            from src.constants import DATA_DIR
            _sm = SkillsManager(DATA_DIR)
            active_tools = list(set(TOOL_SECTIONS.keys()) - set(disabled or []) - {"manage_project"})
            _idx_model = False
            try:
                from src.tools.turn_contract import active_turn_contract as _atc_idx
                _c_idx = _atc_idx()
                if _c_idx is not None and _c_idx.selection_mode == "model":
                    active_tools = sorted(_c_idx.executable)
                    _idx_model = True
                elif _c_idx is not None and "manage_project" in _c_idx.executable:
                    active_tools.append("manage_project")
            except Exception:
                pass
            try:
                from src.skills.quick_check import schedule as _skill_quick_check
                _skill_quick_check(_sm, owner)
            except Exception:
                pass
            skill_idx = _sm.index_for(owner=owner, active_toolsets=active_tools)
            if skill_idx:
                _record_turn_skills([s.get("name") for s in skill_idx], "index", owner)
                # Shared with skills editor (src/skills/injection.py).
                from src.skills.injection import index_lines as _skill_index_lines
                lines = _skill_index_lines(skill_idx, model_selection=_idx_model)
                skill_index_block = _SkillIndexText("\n\n" + "\n".join(lines))
                skill_index_block.rows, skill_index_block.model_selection = skill_idx, _idx_model
        except Exception as _e:
            # Never fail prompt assembly.
            logger.debug(f"Skill-index injection skipped: {_e}")

    return skill_index_block
