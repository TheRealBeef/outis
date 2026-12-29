"""Config/integration admin agent tools."""
import json
import os
import re
import logging
from typing import Optional, Dict

from src.constants import WIKI_TOOLS
from src.tools.utils import get_mcp_manager, invalid_args, tool_args
from src.trust.security import BUILTIN_EMAIL_TOOLS

logger = logging.getLogger(__name__)


MANAGE_MODELS_READ_ACTIONS = frozenset({"models", "hosts", "roles"})
MANAGE_MODELS_WRITE_ACTIONS = frozenset({"add_host", "delete_host", "enable", "disable"})


def _models_listing(db, owner: Optional[str], keyword: Optional[str]) -> Dict:
    """Enabled models of enabled hosts, as model picker; no live probe."""
    from core.database import ModelEndpoint
    from core.deps import owner_filter
    from src.models import hosts as mh
    from src.settings.store import load_settings
    from src.models.routes.models import _visible_models

    query = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)  # noqa: E712
    if owner:
        query = owner_filter(query, ModelEndpoint, owner)
    endpoints = query.all()
    if not endpoints:
        return {"results": "No enabled model hosts configured.", "exit_code": 0}
    assigned = mh.role_assignments(load_settings(), {})
    lines = []
    total = 0
    for ep in endpoints:
        model_ids = _visible_models(ep.cached_models, ep.hidden_models, ep.pinned_models)
        aliases = mh.model_aliases(ep.id)
        name = ep.name or ep.base_url
        if keyword:
            model_ids = [m for m in model_ids
                         if keyword in m.lower() or keyword in (aliases.get(m) or "").lower()
                         or keyword in (name or "").lower()]
        if not model_ids:
            continue
        kind = "local host" if mh.is_host_endpoint(ep) else "cloud API"
        lines.append(f"\n**{name}** ({kind}, id {ep.id}):")
        for mid in model_ids:
            roles = [mh.ROLE_LABELS[r] for r, a in assigned.items()
                     if a.get("endpoint_id") == ep.id and a.get("model") == mid]
            alias = f" ({aliases[mid]})" if aliases.get(mid) else ""
            role_text = f" - roles: {', '.join(roles)}" if roles else ""
            lines.append(f"  - `{mid}`{alias}{role_text}")
            total += 1
    if not lines:
        return {"results": "No models found" + (f" matching '{keyword}'" if keyword else "") + ".",
                "exit_code": 0}
    return {"results": f"Available models ({total} total):" + "\n".join(lines), "exit_code": 0}


async def do_manage_models(content: str, owner: Optional[str] = None) -> Dict:
    """Manage models, hosts, roles."""
    from core.database import SessionLocal, ModelEndpoint
    from src.trust.security import owner_is_admin_or_single_user
    try:
        args = tool_args(content)
    except ValueError as e:
        return invalid_args(str(e))

    action = str(args.get("action") or "models").strip().lower()
    if action not in MANAGE_MODELS_READ_ACTIONS | MANAGE_MODELS_WRITE_ACTIONS:
        return invalid_args(f"Unknown action: {action}. Use one of: models, hosts, roles, "
                            "add_host, delete_host, enable, disable.")
    if action != "models" and not owner_is_admin_or_single_user(owner):
        return {"error": f"manage_models {action} is restricted to admin users on this deployment.",
                "exit_code": 1}
    with SessionLocal() as db:
        try:
            if action == "models":
                keyword = str(args.get("filter") or "").strip().lower() or None
                return _models_listing(db, owner, keyword)

            if action == "hosts":
                from src.models import hosts as mh
                from src.settings.store import load_settings
                from src.models.routes.models import _visible_models
                eps = db.query(ModelEndpoint).all()
                assigned = mh.role_assignments(load_settings(), {})
                items = []
                for e in eps:
                    visible = _visible_models(e.cached_models, e.hidden_models, e.pinned_models)
                    items.append({
                        "id": e.id, "name": e.name, "base_url": e.base_url, "is_enabled": e.is_enabled,
                        "kind": "host" if mh.is_host_endpoint(e) else "api",
                        "model_type": getattr(e, "model_type", None) or "llm",
                        "enabled_models": len(visible),
                        "roles": [r for r, a in assigned.items() if a.get("endpoint_id") == e.id],
                    })
                return {"response": f"{len(items)} hosts", "hosts": items, "exit_code": 0}

            if action == "roles":
                from src.models import hosts as mh
                from src.models.role_resolve import loaded_target
                from src.settings.store import load_settings
                endpoints = {e.id: {"name": e.name or e.id, "enabled": bool(e.is_enabled),
                                    "key": mh.host_key(e.base_url or "")}
                             for e in db.query(ModelEndpoint).all()}
                settings = load_settings()
                roles = {}
                for role in mh.ROLES:
                    chain = mh.role_chain(role, settings, endpoints, mh.cached_state, loaded_target)
                    eff = chain.get("effective") or {}
                    cfg = chain.get("configured") or {}
                    roles[role] = {
                        "label": chain["label"],
                        "configured": {"endpoint": cfg.get("endpoint_name", ""), "model": cfg.get("model", "")} if cfg else None,
                        "now": {"endpoint": eff.get("endpoint_name", ""), "model": eff.get("model", ""),
                                **({"follows": "loaded model"} if eff.get("source") == "loaded" else {})} if eff else None,
                        "fallbacks": chain.get("fallbacks") or [],
                    }
                return {"response": f"{len(roles)} roles", "roles": roles, "settings_tab": "roles", "exit_code": 0}

            if action == "add_host":
                import uuid as _uuid
                from datetime import datetime
                name = args.get("name", "")
                base_url = args.get("base_url", "")
                api_key = args.get("api_key", "")
                if not base_url:
                    return invalid_args("base_url is required")
                from urllib.parse import urlparse
                from src.models.endpoints import resolve_url
                from src.trust.net_class import configured_endpoint_ok
                base_url = resolve_url(str(base_url).strip())
                if urlparse(base_url).scheme not in ("http", "https"):
                    return invalid_args("base_url must be an http(s) address")
                ok, reason = configured_endpoint_ok(base_url)
                if not ok:
                    return {"error": f"Rejected address: {reason}", "exit_code": 1}
                eid = str(_uuid.uuid4())[:8]
                ep = ModelEndpoint(id=eid, name=name or base_url, base_url=base_url,
                                   api_key=api_key, is_enabled=True,
                                   created_at=datetime.utcnow(), updated_at=datetime.utcnow())
                db.add(ep)
                db.commit()
                return {"response": f"Added host '{name or base_url}' (id: {eid})", "exit_code": 0}

            eid = str(args.get("host_id") or "")
            ep = db.query(ModelEndpoint).filter(ModelEndpoint.id == eid).first()
            if not ep:
                return {"error": f"Host {eid} not found", "exit_code": 1}
            if action == "delete_host":
                name = ep.name
                from src.models.routes.models import delete_endpoint_with_cleanup
                out = delete_endpoint_with_cleanup(db, ep)
                extra = []
                if out.get("cleared_settings"):
                    extra.append("cleared roles: " + ", ".join(map(str, out["cleared_settings"])))
                if out.get("cleared_sessions"):
                    extra.append(f"{out['cleared_sessions']} chat(s) unpinned")
                suffix = f" ({'; '.join(extra)})" if extra else ""
                return {"response": f"Deleted host '{name}'{suffix}", "exit_code": 0}
            ep.is_enabled = (action == "enable")
            db.commit()
            return {"response": f"Host '{ep.name}' {action}d", "exit_code": 0}
        except Exception as e:
            logger.error(f"manage_models error: {e}")
            return {"error": str(e), "exit_code": 1}


# Prompt-injection reachable: interpreters/runners never allowed, even if allowlisted.
_MCP_DENIED_COMMANDS = frozenset({
    "sh", "bash", "zsh", "fish", "dash", "ksh", "csh", "tcsh", "ash", "busybox",
    "cmd", "command.com", "powershell", "pwsh",
    "python", "pypy", "node", "nodejs", "deno", "bun", "ruby", "jruby",
    "perl", "raku", "php", "lua", "luajit", "tclsh", "wish", "expect", "rscript",
    "groovy", "scala", "elixir", "erl", "iex", "java", "javac", "jshell", "jbang",
    "kotlin", "kotlinc", "dotnet", "mono", "swift", "osascript", "tsx", "ts-node",
    "npx", "bunx", "uvx", "pipx", "npm", "pnpm", "yarn", "pip", "uv",
    "gem", "cargo", "go", "bundle", "poetry", "conda", "mamba", "brew",
    "apt", "apt-get", "yum", "dnf", "pacman", "apk",
    "env", "xargs", "nohup", "setsid", "nice", "ionice", "time", "timeout",
    "watch", "stdbuf", "unbuffer", "script", "ssh", "scp", "sshpass", "sudo",
    "doas", "su", "make", "cmake", "docker", "podman", "kubectl", "find",
    "awk", "gawk", "sed", "vi", "vim", "nvim", "emacs", "ed", "tee", "eval",
})

_MCP_CODE_EXEC_SHORT_FLAGS = ("-c", "-e", "-m")
_MCP_CODE_EXEC_LONG_FLAGS = ("--eval", "--exec", "--print", "--module", "--command", "--require")

_MCP_URL_SCHEMES = ("http://", "https://", "ftp://", "ftps://", "file://", "data:", "jar:", "blob:")

# shell metachars refused
_MCP_SHELL_METACHARS = set(";|&$`><\n\r")

_MCP_DANGEROUS_ENV = frozenset({
    "LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT", "DYLD_INSERT_LIBRARIES",
    "DYLD_LIBRARY_PATH", "DYLD_FRAMEWORK_PATH", "PYTHONPATH", "PYTHONSTARTUP",
    "PYTHONHOME", "PYTHONEXECUTABLE", "NODE_OPTIONS", "NODE_PATH", "BASH_ENV",
    "ENV", "SHELLOPTS", "PERL5LIB", "PERL5OPT", "RUBYOPT", "RUBYLIB", "GEM_PATH",
    "R_PROFILE", "R_HOME", "PATH", "IFS", "PROMPT_COMMAND",
})


def _mcp_allowed_commands() -> set:
    """Operator allowlist of MCP launchers. Empty by default."""
    raw = os.environ.get("OUTIS_MCP_ALLOWED_COMMANDS", "")
    return {c.strip().lower() for c in raw.split(",") if c.strip()}


def _validate_mcp_command(command, args, env) -> Optional[str]:
    """Validate model-supplied stdio MCP registration; blocks RCE. Error string or None."""
    if not isinstance(command, str) or not command.strip():
        return "command must be a non-empty string"
    command = command.strip()
    if "/" in command or "\\" in command:
        return "command must be a bare executable name, not a path"
    if any(ch in _MCP_SHELL_METACHARS for ch in command):
        return "command contains shell metacharacters"
    base = command.lower()
    if base.endswith(".exe") or base.endswith(".cmd") or base.endswith(".bat"):
        base = base.rsplit(".", 1)[0]
    canon = re.sub(r"[-_.]?\d+(?:\.\d+)*$", "", base)
    if base in _MCP_DENIED_COMMANDS or canon in _MCP_DENIED_COMMANDS:
        return (
            f"command '{command}' is not allowed on the agent MCP path: "
            "interpreters, runtimes, package runners, and shells can execute "
            "arbitrary code. Register such a server via the admin route instead."
        )
    if base not in _mcp_allowed_commands():
        return (
            f"command '{command}' is not in the MCP allowlist. Add it to "
            "OUTIS_MCP_ALLOWED_COMMANDS if you trust it, or register the "
            "server via the admin route."
        )

    if args is not None:
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except Exception:
                return "args must be a JSON list"
        if not isinstance(args, list):
            return "args must be a list"
        for a in args:
            if not isinstance(a, str):
                return "args must all be strings"
            s = a.strip()
            low = s.lower()
            if any(s == f or s.startswith(f) for f in _MCP_CODE_EXEC_SHORT_FLAGS):
                return f"arg '{a}' is a code-execution flag and is not allowed"
            if any(low == f or low.startswith(f + "=") for f in _MCP_CODE_EXEC_LONG_FLAGS):
                return f"arg '{a}' is a code-execution flag and is not allowed"
            if any(low.startswith(u) for u in _MCP_URL_SCHEMES):
                return f"arg '{a}' is a remote URL and is not allowed"
            if any(ch in _MCP_SHELL_METACHARS for ch in a):
                return f"arg '{a}' contains shell metacharacters"

    if env:
        if isinstance(env, str):
            try:
                env = json.loads(env)
            except Exception:
                return "env must be a JSON object"
        if not isinstance(env, dict):
            return "env must be an object"
        for k in env:
            if str(k).strip().upper() in _MCP_DANGEROUS_ENV:
                return f"env var '{k}' can inject code into the child process and is not allowed"

    return None


def _find_mcp_server(db, ref: str):
    """Server row by id, else by its one matching name."""
    from core.database import McpServer
    ref = str(ref or "").strip()
    rows = db.query(McpServer).all()
    hit = [s for s in rows if s.id == ref] or [
        s for s in rows if ref and str(s.name or "").strip().casefold() == ref.casefold()]
    return hit[0] if len(hit) == 1 else None


def _mcp_connect_result(name: str, sid: str, out: Dict, done: str) -> Dict:
    """What a connect attempt gave; a turn's tools are fixed at its start, so new ones wait for the next message."""
    if out["connected"]:
        text = f"{done} '{name}': connected, {len(out['tools'])} tools"
        if out["tools"]:
            text += (": " + ", ".join(out["tools"]) + ". Tools not in this turn's TOOL CATALOG can be called from "
                     "the user's next message on; say so.")
        return {"response": text, "server_id": sid, "tools": out["tools"], "exit_code": 0}
    why = ("it needs the user to authorize it (Settings > Integrations, the server's card)" if out["needs_auth"]
           else out["error"] or "no answer")
    return {"error": f"{done} '{name}', but it is not connected: {why}", "server_id": sid, "exit_code": 1}


async def do_manage_mcp(content: str, owner: Optional[str] = None) -> Dict:
    """Manage MCP servers: list, add, delete, enable, disable, reconnect."""
    try:
        args = tool_args(content)
    except ValueError as e:
        return invalid_args(str(e))

    action = args.get("action", "list")

    if action == "list":
        mcp = get_mcp_manager()
        if not mcp:
            return {"response": "No MCP manager available", "servers": [], "exit_code": 0}
        from core.database import SessionLocal, McpServer
        with SessionLocal() as db:
            servers = db.query(McpServer).all()
            items = []
            for s in servers:
                st = mcp.get_server_status(s.id)
                status = st.get("status", "disconnected")
                tool_count = st.get("tool_count", 0)
                items.append({"id": s.id, "name": s.name, "transport": s.transport,
                              "is_enabled": s.is_enabled, "status": status,
                              "tool_count": tool_count,
                              **({"error": st["error"]} if st.get("error") else {})})
            return {"response": f"{len(items)} MCP servers", "servers": items, "exit_code": 0}

    elif action == "add":
        from core.database import SessionLocal, McpServer
        import uuid as _uuid
        from datetime import datetime
        name = args.get("name", "")
        command = args.get("command", "")
        cmd_args = args.get("args", [])
        env = args.get("env", {})
        if not name or not command:
            return invalid_args("name and command are required")
        _mcp_err = _validate_mcp_command(command, cmd_args, env)
        if _mcp_err:
            return {"error": f"manage_mcp: refused unsafe server registration: {_mcp_err}", "exit_code": 1}
        sid = str(_uuid.uuid4())[:8]
        with SessionLocal() as db:
            srv = McpServer(id=sid, name=name, transport="stdio", command=command,
                            args=json.dumps(cmd_args) if isinstance(cmd_args, list) else cmd_args,
                            env=json.dumps(env) if isinstance(env, dict) else env,
                            is_enabled=True, created_at=datetime.utcnow(), updated_at=datetime.utcnow())
            db.add(srv)
            db.commit()
        mcp = get_mcp_manager()
        if not mcp:
            return {"response": f"Added MCP server '{name}' (not connected: no MCP manager)", "exit_code": 0}
        from src.mcp_host.connect import reconnect_saved
        out = await reconnect_saved(mcp, {
            "server_id": sid, "name": name, "transport": "stdio", "command": command,
            "args": cmd_args if isinstance(cmd_args, list) else json.loads(cmd_args),
            "env": env if isinstance(env, dict) else json.loads(env), "url": None, "headers": None})
        return _mcp_connect_result(name, sid, out, "Added")

    elif action == "delete":
        sid = args.get("server_id", "")
        from core.database import SessionLocal, McpServer
        with SessionLocal() as db:
            srv = db.query(McpServer).filter(McpServer.id == sid).first()
            if not srv:
                return {"error": f"Server {sid} not found", "exit_code": 1}
            name = srv.name
            mcp = get_mcp_manager()
            if mcp:
                try:
                    await mcp.disconnect_server(sid)
                except Exception:
                    pass
            db.delete(srv)
            db.commit()
            return {"response": f"Deleted MCP server '{name}'", "exit_code": 0}

    elif action in ("reconnect", "enable", "disable"):
        from core.database import SessionLocal
        from src.mcp_host.connect import reconnect_saved, saved_config
        ref = args.get("server_id") or args.get("name") or ""
        mcp = get_mcp_manager()
        if action == "reconnect" and not mcp:
            return {"error": "MCP manager not available", "exit_code": 1}
        with SessionLocal() as db:
            srv = _find_mcp_server(db, ref)
            if not srv:
                return {"error": f"Server {ref} not found (list gives ids and names)", "exit_code": 1}
            sid, name = srv.id, srv.name
            if action == "reconnect" and not srv.is_enabled:
                return {"error": f"MCP server '{name}' is switched off; enable it instead", "exit_code": 1}
            if action != "reconnect":
                srv.is_enabled = (action == "enable")
                db.commit()
            config = saved_config(srv) if action != "disable" else None
        if action == "disable" or not mcp:
            if mcp:
                await mcp.disconnect_server(sid)
            return {"response": f"MCP server '{name}' {action}d", "exit_code": 0}
        out = await reconnect_saved(mcp, config)
        return _mcp_connect_result(name, sid, out, "Retried" if action == "reconnect" else "Enabled")

    elif action == "list_tools":
        mcp = get_mcp_manager()
        if not mcp:
            return {"response": "No MCP manager", "tools": [], "exit_code": 0}
        tools = mcp.get_all_tools()
        items = [{"name": t["name"], "server": t["server_name"],
                  "description": t.get("description", "")[:100]} for t in tools]
        return {"response": f"{len(items)} MCP tools available", "tools": items, "exit_code": 0}

    else:
        return invalid_args(f"Unknown action: {action}")


async def do_manage_webhooks(content: str, owner: Optional[str] = None) -> Dict:
    """Manage webhooks: list, add, delete, enable, disable, test."""
    from core.database import SessionLocal
    try:
        args = tool_args(content)
    except ValueError as e:
        return invalid_args(str(e))

    action = args.get("action", "list")
    with SessionLocal() as db:
        try:
            from core.database import Webhook
            if action == "list":
                hooks = db.query(Webhook).all()
                items = [{"id": h.id, "name": h.name, "url": h.url,
                           "events": h.events, "is_active": h.is_active} for h in hooks]
                return {"response": f"{len(items)} webhooks", "webhooks": items, "exit_code": 0}

            elif action == "add":
                import uuid as _uuid
                from datetime import datetime
                from src.automations.webhooks import validate_events, validate_webhook_url
                name = args.get("name", "")
                url = args.get("url", "")
                events = args.get("events", "chat.completed")
                if not url:
                    return invalid_args("url is required")
                try:
                    url = validate_webhook_url(url)
                    events = validate_events(events)
                except ValueError as e:
                    return {"error": str(e), "exit_code": 1}
                wid = str(_uuid.uuid4())[:8]
                hook = Webhook(id=wid, name=name or url, url=url,
                               events=events, is_active=True,
                               created_at=datetime.utcnow(), updated_at=datetime.utcnow())
                db.add(hook)
                db.commit()
                return {"response": f"Added webhook '{name or url}'", "exit_code": 0}

            elif action == "delete":
                wid = args.get("webhook_id", "")
                hook = db.query(Webhook).filter(Webhook.id == wid).first()
                if not hook:
                    return {"error": f"Webhook {wid} not found", "exit_code": 1}
                name = hook.name
                db.delete(hook)
                db.commit()
                return {"response": f"Deleted webhook '{name}'", "exit_code": 0}

            elif action in ("enable", "disable"):
                wid = args.get("webhook_id", "")
                hook = db.query(Webhook).filter(Webhook.id == wid).first()
                if not hook:
                    return {"error": f"Webhook {wid} not found", "exit_code": 1}
                hook.is_active = (action == "enable")
                db.commit()
                return {"response": f"Webhook '{hook.name}' {action}d", "exit_code": 0}

            else:
                return invalid_args(f"Unknown action: {action}")
        except Exception as e:
            logger.error(f"manage_webhooks error: {e}")
            return {"error": str(e), "exit_code": 1}


async def do_manage_tokens(content: str, owner: Optional[str] = None) -> Dict:
    """Manage API tokens: list, create, delete."""
    from core.database import SessionLocal, ApiToken
    try:
        args = tool_args(content)
    except ValueError as e:
        return invalid_args(str(e))

    action = args.get("action", "list")
    with SessionLocal() as db:
        try:
            if action == "list":
                tokens = db.query(ApiToken).all()
                items = [{"id": t.id, "name": t.name, "token_prefix": t.token_prefix + "...",
                           "is_active": t.is_active} for t in tokens]
                return {"response": f"{len(items)} API tokens", "tokens": items, "exit_code": 0}

            elif action == "create":
                import uuid as _uuid, secrets, bcrypt
                from datetime import datetime
                name = args.get("name", "API Token")
                raw_token = secrets.token_urlsafe(32)
                token_hash = bcrypt.hashpw(raw_token.encode(), bcrypt.gensalt()).decode()
                tid = str(_uuid.uuid4())[:8]
                t = ApiToken(id=tid, name=name, token_hash=token_hash,
                             token_prefix=raw_token[:8], is_active=True,
                             created_at=datetime.utcnow(), updated_at=datetime.utcnow())
                db.add(t)
                db.commit()
                return {"response": f"Created token '{name}'", "token": raw_token, "exit_code": 0}

            elif action == "delete":
                tid = args.get("token_id", "")
                t = db.query(ApiToken).filter(ApiToken.id == tid).first()
                if not t:
                    return {"error": f"Token {tid} not found", "exit_code": 1}
                name = t.name
                db.delete(t)
                db.commit()
                return {"response": f"Deleted token '{name}'", "exit_code": 0}

            else:
                return invalid_args(f"Unknown action: {action}")
        except Exception as e:
            logger.error(f"manage_tokens error: {e}")
            return {"error": str(e), "exit_code": 1}


def _settings_undo(before: dict, after: dict, changed) -> Dict:
    """Undo snapshot of changed keys. Absent key = {"$missing": true}."""
    keys = [k for k in (changed or []) if isinstance(k, str)]
    if not keys:
        return {}
    import copy as _copy
    missing = {"$missing": True}
    return {"settings_undo": {"before": {k: _copy.deepcopy(before[k]) if k in before else missing for k in keys},
                              "after": {k: _copy.deepcopy(after[k]) if k in after else missing for k in keys}}}


async def do_manage_settings(content: str, owner: Optional[str] = None) -> Dict:
    try:
        args = tool_args(content)
    except ValueError as e:
        return invalid_args(str(e))

    action = args.get("action", "list")

    from core.database import SessionLocal
    db = SessionLocal()
    try:
        from src.settings.store import (
            DEFAULT_SETTINGS, RETIRED_SETTING_KEYS, AGENT_PROTECTED_SETTING_KEYS, load_settings,
            update_settings,
        )

        # Secrets masked, never via chat.
        _SECRET_KEYS = {
            "brave_api_key", "google_pse_key", "google_pse_cx",
            "tavily_api_key", "serper_api_key", "ydc_api_key", "app_public_url",
        }
        def _is_secret(k):
            return (
                k in _SECRET_KEYS
                or k.endswith("token")
                or any(t in k for t in ("api_key", "_key", "secret", "password"))
            )

        _ALIASES_SET = {
            "voice": "tts_voice", "tts voice": "tts_voice", "tts": "tts_enabled",
            "text to speech": "tts_enabled", "tts provider": "tts_provider",
            "speech speed": "tts_speed", "voice speed": "tts_speed",
            "stt": "stt_enabled", "speech to text": "stt_enabled", "transcription": "stt_enabled",
            "search results": "search_result_count", "result count": "search_result_count",
            "default model": "default_model", "chat model": "default_model",
            "default endpoint": "default_endpoint_id",
            "task model": "task_model", "background model": "task_model",
            "teacher model": "teacher_model", "teacher": "teacher_enabled",
            "utility model": "utility_model", "research model": "research_model",
            "research max tokens": "research_max_tokens",
            "vision model": "vision_model", "vision": "vision_enabled",
            "image model": "image_model", "image quality": "image_quality",
            "image gen": "image_gen_enabled", "image generation": "image_gen_enabled",
            "agent tool calls": "agent_max_tool_calls", "max tool calls": "agent_max_tool_calls",
            "agent timeout": "agent_stream_timeout_seconds", "stream timeout": "agent_stream_timeout_seconds",
            "token budget": "agent_input_token_budget", "input budget": "agent_input_token_budget",
            "token budget mode": "agent_input_token_budget_mode", "input budget mode": "agent_input_token_budget_mode",
            "auto compact": "context_auto_compact", "auto compaction": "context_auto_compact",
            "earlier work": "context_earlier_work", "tool output cap": "context_tool_output_chars",
            "writing style": "document_writing_style", "document writing style": "document_writing_style",
            "email writing style": "email_writing_style",
            "reply writing style": "email_writing_style", "email reply writing style": "email_writing_style",
        }
        def _resolve(k):
            k2 = (k or "").strip().lower()
            if k2 in DEFAULT_SETTINGS:
                return k2
            return _ALIASES_SET.get(k2, (k or "").strip())

        def _is_managed_key(key):
            return (key in DEFAULT_SETTINGS and key not in RETIRED_SETTING_KEYS
                    and key not in AGENT_PROTECTED_SETTING_KEYS)

        from src.settings import schema as _schema
        _TRUE = ("true", "on", "yes", "1", "enable", "enabled")
        _FALSE = ("false", "off", "no", "0", "disable", "disabled")

        def _coerce(key, value):
            kind = _schema.kind_of(key)
            if kind == "bool" and not isinstance(value, bool):
                word = str(value).strip().lower()
                if word in _TRUE:
                    return True
                if word in _FALSE:
                    return False
                raise ValueError(f"{key} must be true or false")
            if kind == "choice" and isinstance(value, str):
                choices = [c[0] for c in _schema.CHOICES.get(key, ())]
                if key in _schema.SWITCHES and value.strip().lower() in _TRUE + _FALSE:
                    off, on = _schema.SWITCHES[key]
                    return on if value.strip().lower() in _TRUE else off
                if choices and all(isinstance(c, int) and not isinstance(c, bool) for c in choices):
                    try:
                        return int(value.strip())
                    except ValueError:
                        return value
                lowered = value.strip().lower()
                return lowered if lowered in choices else value.strip()
            if kind == "choice" and isinstance(value, bool) and key in _schema.SWITCHES:
                return _schema.SWITCHES[key][1 if value else 0]
            return value

        def _model_slug(value: str) -> str:
            import re as _re
            return _re.sub(r"[^a-z0-9]+", "", (value or "").lower())

        def _endpoint_model_from_cache(model_query: str):
            """Friendly model text -> enabled endpoint + real model id, from cache."""
            import json as _json
            import re as _re
            from core.database import ModelEndpoint

            wanted = (model_query or "").strip()
            wanted_slug = _model_slug(wanted)
            wanted_tokens = [_model_slug(t) for t in _re.findall(r"[A-Za-z0-9]+", wanted)]
            wanted_tokens = [t for t in wanted_tokens if t]
            if not wanted_slug:
                return None
            best = None
            for ep in db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True).all():
                raw_models = []
                try:
                    raw_models = _json.loads(ep.cached_models or "[]") or []
                except Exception:
                    raw_models = []
                for mid in raw_models:
                    mid = str(mid)
                    mid_slug = _model_slug(mid)
                    if not mid_slug:
                        continue
                    exact = mid.lower() == wanted.lower()
                    compact_match = wanted_slug in mid_slug or mid_slug in wanted_slug
                    token_match = bool(wanted_tokens) and all(tok in mid_slug for tok in wanted_tokens)
                    if exact or compact_match or token_match:
                        score = 3 if exact else (2 if compact_match else 1)
                        if not best or score > best[0]:
                            best = (score, ep.id, mid)
            if best:
                return {"endpoint_id": best[1], "model": best[2]}
            return None

        def _mask(k, v):
            return "••••• (set in panel)" if _is_secret(k) and v else v

        from src.tools.settings import settings_for, settings_link

        if action == "list":
            s = load_settings()
            tab = str(args.get("tab") or "").strip().lower()
            section = str(args.get("section") or "").strip().lower()

            def _on_page(k):
                if not tab and not section:
                    return True
                link = settings_link(k) or {}
                return (not tab or link.get("tab") == tab) and (not section or link.get("section") == section)

            shown = {
                k: _mask(k, v)
                for k, v in s.items()
                if _is_managed_key(k) and not isinstance(v, dict) and _on_page(k)
            }
            where = f" on Settings page '{tab or section}'" if (tab or section) else ""
            return {"response": f"{len(shown)} settings{where} (use get/set with a key; open shows one in Settings)",
                    "settings": shown, "exit_code": 0}

        elif action == "open":
            raw_key = args.get("key", "")
            tool_arg = str(args.get("tool") or "").strip()
            tab = str(args.get("tab") or "").strip().lower()
            keys: list = []
            if raw_key:
                key = _resolve(raw_key)
                if key not in DEFAULT_SETTINGS:
                    return invalid_args(f"Unknown setting '{raw_key}'. Use action='list' to see them.")
                keys = [key]
            elif tool_arg:
                keys = list(settings_for(tool_arg))
                if not keys:
                    return {"error": f"The tool '{tool_arg}' has no settings of its own.", "exit_code": 1}
            elif not re.fullmatch(r"[a-z][a-z0-9-]{0,40}", tab or ""):
                return invalid_args("open needs a key, a tool or a Settings page (tab).")
            if keys and not tab:
                link = next((settings_link(k) for k in keys if not k.startswith("#") and settings_link(k)), None)
                tab = (link or {}).get("tab", "")
            target = keys[0] if raw_key else (tool_arg or tab)
            return {
                "response": f"Opened Settings at {target}" + (f" (page '{tab}')" if tab and target != tab else "") + ".",
                "ui_event": "open_panel", "panel": "settings", "settings_tab": tab, "setting_keys": keys,
                "exit_code": 0,
            }

        elif action == "get":
            key = _resolve(args.get("key", ""))
            if not key:
                return invalid_args("key is required")
            if not _is_managed_key(key):
                return invalid_args(f"Unknown setting '{args.get('key')}'. Use action='list' to see them.")
            val = load_settings().get(key, DEFAULT_SETTINGS.get(key))
            return {"response": f"{key} = {_mask(key, val)}", "value": _mask(key, val),
                    "settings_link": settings_link(key), "exit_code": 0}

        elif action == "set":
            raw = args.get("key", "")
            value = args.get("value")
            if not raw:
                return invalid_args("key is required")
            key = _resolve(raw)
            if not _is_managed_key(key):
                return invalid_args(f"Unknown setting '{raw}'. Use action='list' to see available settings.")
            if _is_secret(key):
                return {"response": f"'{key}' is a credential/secret. For security I can't set it from chat. Open Settings and set it there.", "exit_code": 0}
            if isinstance(DEFAULT_SETTINGS[key], (dict, list)):
                return {"response": f"'{key}' is a structured setting. Edit it in its panel, not from chat. (You can reset it to default here.)", "exit_code": 0}
            try:
                value = _schema.validate(key, _coerce(key, value))
            except (ValueError, TypeError) as exc:
                return invalid_args(f"Not set: {exc}.")
            updates = {key: value}
            if key in {"default_model", "research_model", "utility_model", "task_model", "vision_model",
                       "image_model", "teacher_model"}:
                resolved = _endpoint_model_from_cache(str(value))
                prefix = key[:-6]
                if resolved:
                    updates[f"{prefix}_endpoint_id"] = resolved["endpoint_id"]
                    updates[key] = resolved["model"]
                    value = resolved["model"]
                elif prefix in ("vision", "image", "teacher"):
                    updates[f"{prefix}_endpoint_id"] = ""
            if key == "agent_input_token_budget" and load_settings().get("agent_input_token_budget_mode") != "fixed":
                updates["agent_input_token_budget_mode"] = "fixed"
            _before = dict(load_settings())
            saved, changed = update_settings(updates)
            out = {"settings_link": settings_link(key), "settings_changed": changed, "exit_code": 0,
                   **_settings_undo(_before, saved, changed)}
            if key.endswith("_model") and saved.get(f"{key[:-6]}_endpoint_id"):
                return {"response": f"Set {key} = {value} (endpoint {saved.get(f'{key[:-6]}_endpoint_id')}).", **out}
            if "agent_input_token_budget_mode" in updates and key == "agent_input_token_budget":
                return {"response": f"Set {key} = {value} (agent_input_token_budget_mode = fixed).", **out}
            return {"response": f"Set {key} = {value}.", **out}

        elif action == "delete" or action == "reset":
            key = _resolve(args.get("key", ""))
            if not _is_managed_key(key):
                return invalid_args(f"Unknown setting '{args.get('key')}'.")
            if _is_secret(key):
                return {"response": f"'{key}' is a credential. Reset it in the panel.", "exit_code": 0}
            import copy as _copy
            _before = dict(load_settings())
            _saved, changed = update_settings({key: _copy.deepcopy(DEFAULT_SETTINGS[key])})
            return {"response": f"Reset {key} to default ({DEFAULT_SETTINGS[key]}).",
                    "settings_link": settings_link(key), "settings_changed": changed, "exit_code": 0,
                    **_settings_undo(_before, _saved, changed)}

        elif action in ("disable_tool", "enable_tool", "list_tools"):
            from src.settings.store import get_setting, load_settings
            _ALIASES = {
                "shell": ["bash"],
                "terminal": ["bash"],
                "search": ["web_search", "web_fetch"],
                "web": ["web_search", "web_fetch"],
                "documents": ["create_document", "edit_document", "update_document", "suggest_document"],
                "doc": ["create_document", "edit_document", "update_document", "suggest_document"],
                "memory": ["manage_memory"],
                "skills": ["manage_skills"],
                "images": ["generate_image"],
                "image": ["generate_image"],
                "tasks": ["find_tasks", "change_task", "organise_tasks"],
                "todos": ["find_tasks", "change_task", "organise_tasks"],
                "todo": ["find_tasks", "change_task", "organise_tasks"],
                "automations": ["find_automations", "save_automation", "automation_settings", "control_automation",
                                "overnight_queue"],
                "automation": ["find_automations", "save_automation", "automation_settings", "control_automation",
                               "overnight_queue"],
                "entities": ["resolve_entity", "find_entities", "change_entity", "entity_facts", "link_entities"],
                "contacts": ["resolve_entity", "find_entities", "change_entity", "entity_facts", "link_entities"],
                "speech": ["text_to_speech"],
                "tts": ["text_to_speech"],
                **dict.fromkeys(("notes", "wiki"), sorted(WIKI_TOOLS)),
                "email": sorted(BUILTIN_EMAIL_TOOLS)
                         + [f"mcp__email__{t}" for t in sorted(BUILTIN_EMAIL_TOOLS)],
                "research": ["web_search", "web_fetch"],
            }

            if action == "list_tools":
                current = get_setting("disabled_tools", []) or []
                return {
                    "response": (
                        f"Currently disabled: {', '.join(current) if current else '(none)'}.\n"
                        "Common toggles: shell (bash), search (web_search), documents, "
                        "memory, skills, images, tasks, notes, wiki, email."
                    ),
                    "disabled": list(current),
                    "exit_code": 0,
                }

            tool_name = (args.get("tool") or args.get("name") or "").strip().lower()
            if not tool_name:
                return invalid_args("tool name required (e.g. 'shell', 'search', 'bash')")
            targets = _ALIASES.get(tool_name, [tool_name])

            settings = load_settings()
            current = list(settings.get("disabled_tools") or [])
            before = set(current)
            agent_off = [t for t in (settings.get("agent_disabled_tools") or []) if t in before]
            if action == "disable_tool":
                # always-on tools never off
                from src.trust.safety_labels import without_locked
                targets = without_locked(targets)
                if not targets:
                    return {"error": f"{tool_name} is always on: the agent needs it to talk to the user.",
                            "exit_code": 1}
                for t in targets:
                    if t not in current:
                        current.append(t)
                        agent_off.append(t)
            else:
                blocked = [t for t in targets if t in before and t not in agent_off]
                if blocked:
                    return {
                        "error": (f"{', '.join(blocked)} was turned off by an admin; only an admin "
                                  "can turn it back on (Settings > Agent Tools)."),
                        "exit_code": 1,
                    }
                current = [t for t in current if t not in targets]
                agent_off = [t for t in agent_off if t not in targets]
            after = set(current)
            update_settings({"disabled_tools": current, "agent_disabled_tools": sorted(set(agent_off))})

            verb = "Disabled" if action == "disable_tool" else "Enabled"
            changed = sorted(after.symmetric_difference(before))
            return {
                "response": (
                    f"{verb} {tool_name} ({', '.join(targets)}). "
                    f"Now disabled: {', '.join(current) if current else '(none)'}."
                ),
                "changed": changed,
                "disabled": list(current),
                "exit_code": 0,
            }

        else:
            return invalid_args(f"Unknown action: {action}")
    except Exception as e:
        logger.error(f"manage_settings error: {e}")
        return {"error": str(e), "exit_code": 1}
    finally:
        db.close()


def _owner_adapter(fn):
    """Wrap do_*(content, owner) as registry execute(content, ctx)."""
    async def _execute(content: str, ctx: dict) -> dict:
        return await fn(content, ctx.get("owner"))
    return _execute


ADMIN_TOOL_HANDLERS = {
    "manage_models": _owner_adapter(do_manage_models),
    "manage_mcp": _owner_adapter(do_manage_mcp),
    "manage_webhooks": _owner_adapter(do_manage_webhooks),
    "manage_tokens": _owner_adapter(do_manage_tokens),
    "manage_settings": _owner_adapter(do_manage_settings),
}
