"""Register the feature callbacks core runs (core/hooks.py). Called by the app initializer and tests/conftest.py."""
from __future__ import annotations

from core import device_sessions, hooks
from src.agent import autonomy, subagents
from src.agent.prompt import manifest
from src.chat import received, session_image_cleanup
from src.chat.context_messages import context_messages
from src.entities import store as entity_store
from src.integrations.ticktick import sync as ticktick_sync
from src.memory import context as memory_context
from src.notify import feed as notification_feed, web_push
from src.settings import store as settings_store
from src.settings import user_time
from src.tools import approvals
from src.trust import taint as trust_taint
from src.trust.keyvault import bound_values
from src.vault import open_items_links
from src.tools import index as tool_index
from src.settings.read import setting


def _keep_session_images(session_id, db):
    session_image_cleanup.preserve_session_images(session_id, db=db)


def _note_prompt_texts(session_id, db):
    """Prompt texts the chat's manifests name; purged after the delete commits."""
    part_hashes = manifest.session_part_hashes(db, session_id)
    return (lambda: manifest.purge_unreferenced(part_hashes)) if part_hashes else None


def _note_wire_media(session_id, db):
    """Image bytes the chat's saved turns name; removed after the delete commits unless another chat's turn names
    them (src/models/wire_media.py)."""
    from src.models import wire_media
    digests = wire_media.session_digests(db, session_id)
    return (lambda: wire_media.purge_unreferenced(digests)) if digests else None


def _drop_chat_spills(session_id):
    """The chat's server-only spill folder (src/tools/output_spill.py)."""
    from src.tools.output_spill import drop_chat_spills
    drop_chat_spills(session_id)


def _forget_chat_request(session_id):
    """The chat's last agent request kept for a compaction fork (src/models/ninfer_wire.py)."""
    from src.models import ninfer_wire
    ninfer_wire.forget_session(session_id)


def _keep_private_message(session_id, role, content, metadata=None):
    from src.chat.request import _append_incognito_message
    _append_incognito_message(session_id, role, content, metadata)


def _forget_private_messages(session_id):
    from src.chat import steer
    from src.chat.request import forget_incognito_messages
    from src.mcp_host import held
    from src.sandbox import bg_jobs
    forget_incognito_messages(session_id)
    steer.purge(session_id)
    held.forget_private(session_id)
    bg_jobs.forget_private(session_id)


def _mcp_switch_refusal(session_id, tool, _content) -> str:
    from src.mcp_host import chat_servers
    return chat_servers.refused(session_id, tool)


def _start_gate_refusal(session_id, tool, content):
    """Changes wait for the user's Start; a helper stays inside its part (src/plans/start_gate.py)."""
    from src.plans import start_gate
    return start_gate.refusal(session_id, tool, content)


def _stop_background_work(session_id):
    autonomy.forget_session(session_id)


def _purge_chat_work(session_id):
    """Purge: the chat's work ends (goal, cards, plans dropped, drafts, jobs; src/data/lifecycle.py)."""
    from src.data import lifecycle
    lifecycle.on_purge(session_id)


def _park_chat(session_id, owner=None):
    from src.data import lifecycle
    lifecycle.park(session_id, owner)


def _unpark_chat(session_id, owner=None):
    from src.data import lifecycle
    lifecycle.unpark(session_id, owner)


def _drop_tool_approvals(session_id):
    approvals.tool_approval_store.drop_session(session_id)


def _tool_index_readiness():
    status = tool_index.get_tool_index_status()
    status["prewarm_enabled"] = tool_index.tool_index_prewarm_enabled()
    return status


def _app_public_url():
    return setting("app_public_url")


def _drop_push_subscriptions(device_ids):
    web_push.drop_devices(device_ids)


def _scrub_bound_values(text):
    return bound_values.scrub_live(text)


def _document_version_turn(connection):
    return trust_taint.run_turn(connection)[1]


def _entity_graph_pairs(owner):
    return entity_store.graph_pairs(owner)


def _ticktick_tasks_changed(owner):
    ticktick_sync.on_tasks_changed(owner)


def _ticktick_owns_tasks(owner):
    return ticktick_sync.owns_tasks(owner)


def _ticktick_tick():
    ticktick_sync.on_tasks_tick()


def _open_items_tasks_changed(owner):
    open_items_links.on_tasks_changed(owner)


def _open_items_tick():
    open_items_links.tick()


def _timeline_tasks_changed(owner):
    from src.timeline import task_links
    task_links.on_tasks_changed(owner)


def _timeline_tasks_tick():
    from src.timeline import task_links
    task_links.tick()


def _forge_issues_tasks_changed(owner):
    from src.integrations import forge_issues_sync
    forge_issues_sync.on_tasks_changed(owner)


def _forge_issues_tick():
    from src.integrations import forge_issues_sync
    forge_issues_sync.tick()


def _forge_watch_tick():
    from src.integrations import forge_watch
    forge_watch.tick()


def _memory_writer(entry):
    source = str((entry or {}).get("source") or "").strip().lower()
    return source in memory_context.USER_ONLY_SOURCES, memory_context.source_words(entry)


def _list_form_undo_call(owner, tool, args):
    """Inverse call of a list-form undo step (src/data/bulk_tidy.py); returns the coroutine."""
    import json
    from src.agent.ai_interaction import do_manage_memory
    from src.tools.impl.research import do_manage_research
    from src.tools.impl.system import run_automation_action
    from src.tools.impl.todos import run_task_action
    fn = {"change_task": run_task_action, "organise_tasks": run_task_action,
          "control_automation": run_automation_action, "manage_research": do_manage_research, "manage_memory": do_manage_memory}.get(str(tool))
    if fn is None:
        raise ValueError(f"no undo call for {tool}")
    return fn(json.dumps(dict(args)), owner=owner)


def _fire_automation_event(event, owner, data=None):
    from src.automations.event_bus import fire_event
    return fire_event(event, owner, data=data)


def _automation_reported_keys():
    """Reported keys of the running no-repeats automation (web_fetch feed marks)."""
    from src.automations import reported
    return reported.current_keys()


def _live_publish(owner, area, ids=None, what=None, phone=True):
    from src.app import live_events
    live_events.publish(owner, area, ids, what, phone=phone)


def _live_on_commit(session, owner, area, ids, what):
    from src.app import live_events
    live_events.add_on_commit(session, owner, area, ids, what)


def _live_chat_run(session_id, running):
    from src.app import live_events
    live_events.chat_run(session_id, running)


def _status_changed(owner, **kw):
    from src.app import status
    status.changed(owner, **kw)


def _status_job_wait(kind, rid, owner, reason, **kw):
    """A job record that waits for the user from the start (``waiting_you`` + ``reason``)."""
    from src.app import status
    status.job_state(status.job_start(kind, rid, owner, **kw), "waiting_you", reason)


def _app_pause_lifted():
    """The last hold lifted: held continuations and queued chats start (automations next tick)."""
    from src.agent import chat_queue, wakeups
    from src.items import answer_queue
    wakeups.kick()
    chat_queue.kick()
    answer_queue.kick()


def _agent_busy_sessions():
    from src.agent import runs as agent_runs
    return agent_runs.busy_sessions()


def _status_job_start_wait(kind, rid, owner, reason, **kw):
    """A job record that waits (``waiting`` + ``reason``, e.g. other chats) from the start; returns its key."""
    from src.app import status
    key = status.job_start(kind, rid, owner, **kw)
    status.job_state(key, "waiting", reason)
    return key


def _status_job_end(key, state="done"):
    from src.app import status
    status.job_end(key, state)


def _status_job_get(key):
    from src.app import status
    return status.job_get(key)


def _status_note_preparing(session_id, on):
    from src.app import status
    status.note_preparing(session_id, on)


def _status_chat_turn(session_id, owner, **kw):
    from src.app import status
    return status.chat_turn(session_id, owner, **kw)


def _status_for_chat(session_id, owner, **kw):
    from src.app import status
    return status.for_chat(session_id, owner, **kw)


def _status_queue_records(items, **kw):
    from src.app import status
    return status.queue_records(items, **kw)


def _status_waiting_map(owner, sessions=None):
    from src.app import status
    return status.waiting_map(owner, sessions)


def _status_turn_brief(session_id, waiting=""):
    from src.app import status
    return status.turn_brief(session_id, waiting)


def _chat_run_active(session_id) -> bool:
    from src.agent import runs as agent_runs
    return bool(agent_runs.is_active(session_id))


def _notify_waiting(session_id, owner, title, body, item_id) -> None:
    """A card waits on the user (src/vault/rewrites.py)."""
    from src.agent import autonomy
    autonomy.notify(session_id, owner, title, body, source="waiting_for_you", kind="wiki_rewrite", item_id=item_id)


def _notify_spawn(source, title, body="", **kw) -> None:
    """Lower features send a notice (e.g. TickTick sync)."""
    from src.notify import notifications
    notifications.spawn(source, title, body, **kw)


def _notify_settle(owner, ref) -> None:
    from src.notify import notifications
    notifications.settle(owner or None, ref)


def _bump_vault_generation(_owner, area, _ids, _whats):
    if area == "wiki":
        from src.vault import store as vault_store
        vault_store.bump()


def _review_view_counts(owner) -> dict:
    from src.entities import provenance
    return {"entities_unconfirmed": provenance.unconfirmed_count(owner)}


def _kv_cache_wait(owner, holder) -> bool:
    from src.agent import live_status
    return live_status.cache_wait(owner, holder)


def _kv_cache_wait_clear() -> None:
    from src.agent import turn_status
    turn_status.clear("cache_wait")


def _kv_current_session():
    from src.agent import turn_status
    return turn_status.current_session()


def _turn_status_note(state, label, detail="") -> None:
    from src.agent import turn_status
    turn_status.note(state, label, detail)


def _turn_status_clear(state) -> None:
    from src.agent import turn_status
    turn_status.clear(state)


def _live_output_shown() -> bool:
    from src.agent import live_status
    return live_status.shows_output()


def _vault_graph_edges(owner, rows):
    from src.entities import graph as entity_graph
    return entity_graph.vault_graph_edges(owner, rows)


def _kv_probe_slots(url, model=None):
    from src.automations.run_gate import probe_slots
    return probe_slots(url, model)


def _one_line(text, limit=120):
    first = " ".join(str(text or "").split()).split(". ", 1)[0]
    return first if len(first) <= limit else first[:limit - 1] + "…"


def _schema_args(params):
    props = (params or {}).get("properties") or {}
    return {str(k): ([str(v) for v in p["enum"]] if isinstance(p, dict) and isinstance(p.get("enum"), list) else None)
            for k, p in props.items()}


def _rule_check_catalog():
    """{tool: {desc, args}}: built-in schemas, then enabled MCP tools (``mcp__<server>__<tool>``)."""
    from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
    out = {}
    for schema in FUNCTION_TOOL_SCHEMAS:
        fn = schema.get("function") if isinstance(schema, dict) else None
        if isinstance(fn, dict) and fn.get("name"):
            out[str(fn["name"])] = {"desc": _one_line(fn.get("description")), "args": _schema_args(fn.get("parameters"))}
    try:
        from src.tools import execution, utils
        manager = utils.get_mcp_manager()
        tools = manager.get_all_tools(execution._mcp_disabled_map()) if manager is not None else []
    except Exception:
        tools = []
    for t in tools:
        if t.get("is_disabled"):
            continue
        name = str(t.get("qualified_name") or "")
        name = name[len("mcp__email__"):] if name.startswith("mcp__email__") else name
        if name and name not in out:
            out[name] = {"desc": _one_line(t.get("description")), "args": _schema_args(t.get("input_schema"))}
    return out


def _rule_check_families():
    from src.tools.turn_contract import FAMILY_TOOLS
    return FAMILY_TOOLS


def _rule_check_project(session_id, owner):
    from src.projects import store as projects
    return (projects.project_of_session(session_id, owner) or {}).get("id")


def _session_endpoint_auth(sess):
    """Auth headers of a session's endpoint, resolved at call time (core -> chat)."""
    from src.chat.request import endpoint_auth_headers
    return endpoint_auth_headers(sess)


def _reviewer_turn_home():
    """turn's folder for the approval reviewer prompt (trust -> chat via hook)."""
    from src.chat import folders
    home = folders.current_home(create=False)
    if home is None:
        return None
    project = folders._project_label(home.key.split(":", 1)[1]) if home.key.startswith("project:") else None
    from src.workspace.files import default_root_path
    from src.sandbox.remote_shell import sandbox_path
    return {"display": home.display(), "project": project, "path": home.path, "root": default_root_path(),
            "sandbox": sandbox_path(home.path)}


def _chat_evidence_rows(owner, session_id):
    """A chat's evidence ledger records, newest first, for memory provenance (memory sits below agent)."""
    from src.agent import chat_evidence
    return chat_evidence.for_chat(owner, str(session_id or ""))


def _video_timeline_markers(owner, session_id, vid=None):
    """A chat's video timeline markers for a scene's ``markers: "video"`` (gallery -> video); a str = why there are
    none."""
    from src import constants as C
    from src.video import markers as MK, store
    try:
        scope = store.scope_for(owner, session_id=session_id)
    except store.ScopeError as exc:
        return str(exc)
    vids = [v["id"] for v in store.list_videos(scope)]
    pick = store.clean_id(vid) if vid else (vids[0] if vids else C.VIDEO_DEFAULT_ID)
    cur = store.read(scope, pick)
    if not cur or not cur.get("spec"):
        return f"no video timeline {pick!r} in this chat (edit_video makes one)"
    spec = cur["spec"]
    return sorted(list(spec.get("markers") or []) + MK._sfx_markers(spec.get("tracks") or []), key=lambda m: m["t"])


def _visual_apply_placement(scene, placement, notes=None):
    """A recipe visual's stored layout over its compiled scene (gallery -> storyboard)."""
    from src.storyboard.placement import apply
    return apply(scene, placement, notes)


def _visual_svg_poster(path):
    """Made poster of an SVG visual, else queued (vault grid: vault -> gallery)."""
    from src.gallery import svg_posters
    return svg_posters.lookup(path)


def _visual_svg_poster_made(path):
    """An SVG visual was just saved: its poster now (vault -> gallery)."""
    from src.gallery import svg_posters
    return svg_posters.made(path)


def _gallery_row_trashed(img):
    """A visual-tool Gallery row to the Trash: route memory "undone" (vault -> gallery)."""
    from src.gallery.visuals.route_stats import undone_from_spec
    from src.vault import gallery as vault_gallery
    undone_from_spec(vault_gallery.read_spec(img))


def _reschedule_owner_automations(owner, zone) -> None:
    """owner's device zone changed -> their wall-clock automations move with it."""
    from src.automations.scheduler import recompute_owner_next_runs
    recompute_owner_next_runs(owner, zone)


def register_core_hooks() -> None:
    from src.app import live_events
    live_events.install()
    from src.automations import versions as automation_versions
    automation_versions.install()
    hooks.register("automations.versions_tool", automation_versions.tool_action)
    if _bump_vault_generation not in live_events._LISTENERS:
        live_events.on_publish(_bump_vault_generation)
        from src.vault import store as vault_store
        vault_store.track_generation()
    from src.projects import events as project_events
    if project_events.on_wiki_change not in live_events._LISTENERS:
        live_events.on_publish(project_events.on_wiki_change)
    from src.trust import review as trust_review
    if trust_review.on_live_change not in live_events._LISTENERS:
        live_events.on_publish(trust_review.on_live_change)
    trust_review.track_gallery_writes()
    from src.notify import needs_you_cache
    if needs_you_cache.on_ping not in live_events._LISTENERS:
        live_events.on_publish(needs_you_cache.on_ping)
    hooks.register("live.publish", _live_publish)
    hooks.register("chat.evidence_rows", _chat_evidence_rows)
    hooks.register("video.timeline_markers", _video_timeline_markers)
    hooks.register("visual.apply_placement", _visual_apply_placement)
    hooks.register("visual.svg_poster", _visual_svg_poster)  # Grid poster, never drawn
    hooks.register("visual.svg_poster_made", _visual_svg_poster_made)
    hooks.register("gallery.row_trashed", _gallery_row_trashed)
    from src.app import status as app_status
    hooks.register("needs_you.waiting_jobs", app_status.waiting_jobs)
    hooks.register("kv.cache_wait", _kv_cache_wait)
    hooks.register("kv.cache_wait_clear", _kv_cache_wait_clear)
    hooks.register("kv.current_session", _kv_current_session)
    hooks.register("turn_status.note", _turn_status_note)
    hooks.register("turn_status.clear", _turn_status_clear)
    hooks.register("live.output_shown", _live_output_shown)
    hooks.register("kv.probe_slots", _kv_probe_slots)
    hooks.register("review.view_counts", _review_view_counts)
    hooks.register("automations.fire_event", _fire_automation_event)
    hooks.register("automations.reported_keys", _automation_reported_keys)
    hooks.register("live.on_commit", _live_on_commit)
    hooks.register("vault.graph_edges", _vault_graph_edges)
    hooks.register("notify.waiting", _notify_waiting)
    hooks.register("notify.settle", _notify_settle)
    hooks.register("notify.spawn", _notify_spawn)
    hooks.register("live.chat_run", _live_chat_run)
    hooks.register("status.changed", _status_changed)
    hooks.register("app_pause.lifted", _app_pause_lifted)
    hooks.register("session.endpoint_auth", _session_endpoint_auth)  # Auth never stored
    hooks.register("reviewer.turn_home", _reviewer_turn_home)
    hooks.register("agent.run_origin", autonomy.run_origin)
    hooks.register("message.saving", subagents.settle_taken)
    hooks.register("messages.removing", subagents.give_back)
    hooks.register("messages.removing", received.removing)
    hooks.register("messages.restoring", subagents.taken_again)
    hooks.register("agent.busy_sessions", _agent_busy_sessions)
    hooks.register("status.job_wait", _status_job_wait)
    hooks.register("status.job_end", _status_job_end)
    hooks.register("status.job_start_wait", _status_job_start_wait)
    hooks.register("status.job_get", _status_job_get)
    hooks.register("status.note_preparing", _status_note_preparing)
    hooks.register("status.chat_turn", _status_chat_turn)
    hooks.register("status.for_chat", _status_for_chat)
    hooks.register("status.queue_records", _status_queue_records)
    hooks.register("status.waiting_map", _status_waiting_map)
    hooks.register("status.turn_brief", _status_turn_brief)
    hooks.register("chat.run_active", _chat_run_active)
    hooks.register("list_forms.undo_call", _list_form_undo_call)
    hooks.register("memory.writer", _memory_writer)
    hooks.register("context_messages", context_messages)
    hooks.register("rule_checks.catalog", _rule_check_catalog)
    hooks.register("rule_checks.families", _rule_check_families)
    hooks.register("rule_checks.project", _rule_check_project)
    from src.skills import history as skill_history
    from src.vault.uses import TURN_MARKS_HOOK
    hooks.register(TURN_MARKS_HOOK, skill_history.signals_since)
    hooks.register("readiness.tool_index", _tool_index_readiness)
    hooks.register("time.user_zone", user_time.user_timezone)
    hooks.register("time.zone_changed", _reschedule_owner_automations)
    hooks.register("app_public_url", _app_public_url)
    hooks.register("log.scrub_bound", _scrub_bound_values)
    hooks.register("document_version.turn", _document_version_turn)
    device_sessions.on_revoke(_drop_push_subscriptions)
    # ending: no transaction open, may write on own connections; deleting: writes on the given db only, a second
    # connection would wait for its lock
    hooks.register("session.ending", _purge_chat_work)
    hooks.register("session.ending", _stop_background_work)
    hooks.register("session.archived", _park_chat)
    hooks.register("session.unarchived", _unpark_chat)
    from src.data import lifecycle_reads
    lifecycle_reads.install()
    hooks.register("session.deleting", _keep_session_images)
    hooks.register("session.deleting", _note_prompt_texts)
    hooks.register("session.deleting", _note_wire_media)
    hooks.register("session.deleted", _drop_tool_approvals)
    hooks.register("session.deleted", _forget_chat_request)
    hooks.register("private.message", _keep_private_message)
    hooks.register("private.forgotten", _forget_private_messages)
    hooks.register("session.deleted", _drop_chat_spills)
    from core import activity_log
    hooks.register("session.deleted", activity_log.forget_session)
    hooks.register("session.deleted", notification_feed.forget_chat)
    hooks.register("vault.graph_pairs", _entity_graph_pairs)
    hooks.register("tool.refusal", _start_gate_refusal)
    hooks.register("tool.refusal", _mcp_switch_refusal)
    hooks.register("tasks.changed", _ticktick_tasks_changed)
    hooks.register("tasks.synced", _ticktick_owns_tasks)
    hooks.register("tasks.tick", _ticktick_tick)
    hooks.register("tasks.changed", _open_items_tasks_changed)
    hooks.register("tasks.tick", _open_items_tick)
    hooks.register("tasks.changed", _timeline_tasks_changed)
    hooks.register("tasks.tick", _timeline_tasks_tick)
    hooks.register("tasks.changed", _forge_issues_tasks_changed)
    hooks.register("tasks.tick", _forge_issues_tick)
    hooks.register("tasks.tick", _forge_watch_tick)
