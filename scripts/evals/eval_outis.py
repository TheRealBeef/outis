#!/usr/bin/env python3
"""Scripted multi-turn agent evals against live Outis.

--fake-model: scripted server, no model host. --baseline: exit 1 only on regression.

"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.evals.eval_outis_tool_use import (  # noqa: E402
    _is_infra_failure_error,
    _sse_events,
    _tool_approval_from_event,
)

SCENARIO_DIR = REPO_ROOT / "scripts" / "evals" / "scenarios"
BASELINE_FORMAT = "outis-eval-baseline/1"
RESULT_FORMAT = "outis-eval-result/1"
TAG_PREFIX = "OUTIS-EVAL-"
EFFECTS = ("read", "local", "synced")
SCENARIO_KEYS = {"id", "title", "persona", "mode", "effects", "setup", "turns", "after", "cleanup",
                 "live_only", "fake_only", "notes"}
TURN_KEYS = {"message", "expect", "fake", "fake_utility", "approval", "persona", "mode"}
EXPECT_KEYS = {"tools_any", "tools_all", "tools_none", "sequence", "args", "response_any",
               "response_all", "response_none", "approval", "tool_ok", "no_errors", "capture",
               "max_tool_calls"}
STEP_KEYS = {"method", "path", "json", "form", "params", "expect_status", "save", "body_contains",
             "body_excludes", "trash_wiki_matching", "delete_wiki_folder", "fake_utility"}
APPROVAL_CHOICES = ("stop", "approve", "deny")
_VAR_RE = re.compile(r"\{([a-z][a-z0-9_]*)\}")
_EMAIL_PREFIX = "mcp__email__"


def load_scenarios(paths: Iterable[Path]) -> List[Dict[str, Any]]:
    """Scenarios of given files, each with file's ``area``."""
    out: List[Dict[str, Any]] = []
    for path in paths:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        area = str(data.get("area") or Path(path).stem)
        for sc in data.get("scenarios") or []:
            out.append({**sc, "area": area, "_file": str(path)})
    return out


def scenario_files(directory: Path = SCENARIO_DIR) -> List[Path]:
    return sorted(Path(directory).glob("*.json"))


def known_tool_names() -> set:
    """Agent tool names, bare email names too."""
    from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
    names = set()
    for schema in FUNCTION_TOOL_SCHEMAS:
        fn = schema.get("function") if isinstance(schema, dict) else None
        if isinstance(fn, dict) and fn.get("name"):
            names.add(str(fn["name"]))
    return names


def _expect_tools(expect: Dict[str, Any]) -> List[str]:
    names = []
    for key in ("tools_any", "tools_all", "tools_none", "sequence"):
        names.extend(str(n) for n in expect.get(key) or [])
    names.extend(str(a.get("tool")) for a in expect.get("args") or [] if isinstance(a, dict))
    names.extend(str(c.get("tool")) for c in expect.get("capture") or [] if isinstance(c, dict) and c.get("tool"))
    return names


def validate_scenarios(scenarios: List[Dict[str, Any]], tools: Optional[set] = None) -> List[str]:
    """Scenario set problems: unknown keys/tools, duplicate ids, bad values."""
    problems: List[str] = []
    seen: Dict[str, str] = {}
    for sc in scenarios:
        sid = str(sc.get("id") or "")
        where = f"{sc.get('_file', '?')}:{sid or '<no id>'}"
        if not re.match(r"^[a-z][a-z0-9_]+$", sid):
            problems.append(f"{where}: id must be lower_snake_case")
        if sid in seen:
            problems.append(f"{where}: duplicate id (also in {seen[sid]})")
        seen[sid] = str(sc.get("_file"))
        extra = set(sc) - SCENARIO_KEYS - {"area", "_file"}
        if extra:
            problems.append(f"{where}: unknown keys {sorted(extra)}")
        if sc.get("effects", "read") not in EFFECTS:
            problems.append(f"{where}: effects must be one of {EFFECTS}")
        turns = sc.get("turns") or []
        if not turns:
            problems.append(f"{where}: no turns")
        for i, turn in enumerate(turns):
            tw = f"{where} turn {i + 1}"
            if not str(turn.get("message") or "").strip():
                problems.append(f"{tw}: empty message")
            extra = set(turn) - TURN_KEYS
            if extra:
                problems.append(f"{tw}: unknown keys {sorted(extra)}")
            if turn.get("approval", "stop") not in APPROVAL_CHOICES:
                problems.append(f"{tw}: approval must be one of {APPROVAL_CHOICES}")
            expect = turn.get("expect") or {}
            extra = set(expect) - EXPECT_KEYS
            if extra:
                problems.append(f"{tw}: unknown expect keys {sorted(extra)}")
            if tools is not None:
                for name in _expect_tools(expect) + [
                        str(r.get("tool")) for r in _fake_calls(turn.get("fake") or [])]:
                    if _bare(name) not in tools:
                        problems.append(f"{tw}: unknown tool {name!r}")
            if not sc.get("live_only") and turn.get("fake") is None:
                problems.append(f"{tw}: no fake script (add one, or mark the scenario live_only)")
        for key in ("setup", "after", "cleanup"):
            for j, step in enumerate(sc.get(key) or []):
                extra = set(step) - STEP_KEYS
                if extra:
                    problems.append(f"{where} {key}[{j}]: unknown keys {sorted(extra)}")
    return problems


def _fake_calls(replies: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    calls = []
    for reply in replies:
        if reply.get("tool"):
            calls.append(reply)
        calls.extend(reply.get("tools") or [])
    return calls


def render(value: Any, ctx: Dict[str, Any]) -> Any:
    """Fill ``{name}`` from ``ctx``; missing name raises KeyError."""
    if isinstance(value, str):
        def _sub(m):
            if m.group(1) not in ctx:
                raise KeyError(m.group(1))
            return str(ctx[m.group(1)])
        return _VAR_RE.sub(_sub, value)
    if isinstance(value, list):
        return [render(v, ctx) for v in value]
    if isinstance(value, dict):
        return {k: render(v, ctx) for k, v in value.items()}
    return value


def _dig(obj: Any, dotted: str) -> Any:
    for part in [p for p in dotted.split(".") if p]:
        if isinstance(obj, list):
            try:
                obj = obj[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(obj, dict):
            obj = obj.get(part)
        else:
            return None
    return obj


def _bare(name: Any) -> str:
    name = str(name or "")
    return name[len(_EMAIL_PREFIX):] if name.startswith(_EMAIL_PREFIX) else name


def _args(command: Any) -> Dict[str, Any]:
    if isinstance(command, dict):
        return command
    try:
        parsed = json.loads(command) if isinstance(command, str) else None
    except (TypeError, ValueError):
        parsed = None
    return parsed if isinstance(parsed, dict) else {}


@dataclass
class TurnResult:
    events: List[Dict[str, Any]] = field(default_factory=list)
    calls: List[Dict[str, Any]] = field(default_factory=list)
    response: str = ""
    approvals: List[Dict[str, Any]] = field(default_factory=list)
    errors: List[Dict[str, Any]] = field(default_factory=list)
    elapsed: float = 0.0

    @property
    def tools(self) -> List[str]:
        return [c["tool"] for c in self.calls]

    def brief(self) -> Dict[str, Any]:
        return {"tools": self.tools, "calls": [
            {"tool": c["tool"], "args": c["args"], "ok": c["ok"], "output": c["output"][:300]}
            for c in self.calls], "response": self.response[:1500],
            "approvals": [{"tool": a.get("tool"), "approval_id": a.get("approval_id")} for a in self.approvals],
            "errors": self.errors, "elapsed_seconds": round(self.elapsed, 3)}


def collect(events: List[Dict[str, Any]]) -> TurnResult:
    """Tool calls, approvals, errors, answer text of one turn's events."""
    result = TurnResult(events=list(events))
    text: List[str] = []
    pending_starts: List[Dict[str, Any]] = []
    for event in events:
        kind = event.get("type")
        if kind == "tool_start" and not event.get("context_only"):
            pending_starts.append(event)
        elif kind == "tool_output" and not event.get("context_only"):
            name = _bare(event.get("tool"))
            for i, start in enumerate(pending_starts):
                if _bare(start.get("tool")) == name:
                    pending_starts.pop(i)
                    break
            output = str(event.get("output") or "")
            approval = _tool_approval_from_event(event)
            ok = (event.get("exit_code") in (0, None) and not event.get("blocked") and approval is None
                  and not output.lstrip().lower().startswith("error"))
            result.calls.append({"tool": name, "args": _args(event.get("command")),
                                 "output": output, "ok": ok, "approval": approval is not None})
        elif kind == "error":
            result.errors.append({k: event.get(k) for k in ("error", "message", "status", "detail") if k in event})
        elif kind == "final_response" and isinstance(event.get("content"), str):
            text[:] = [event["content"]]
            continue
        if isinstance(event.get("delta"), str):
            text.append(event["delta"])
        approval = _tool_approval_from_event(event)
        if approval and approval.get("approval_id") not in {a.get("approval_id") for a in result.approvals}:
            result.approvals.append(approval)
    for start in pending_starts:
        result.calls.append({"tool": _bare(start.get("tool")), "args": _args(start.get("command")),
                             "output": "", "ok": False, "approval": True})
    result.response = "".join(text).strip()
    return result


def _matches(actual: Any, wanted: Any) -> bool:
    """Arg match: list = any of, dict = subset, string case-insensitive."""
    if isinstance(wanted, list):
        return any(_matches(actual, w) for w in wanted)
    if isinstance(wanted, dict):
        return isinstance(actual, dict) and all(_matches(actual.get(k), v) for k, v in wanted.items())
    if isinstance(wanted, str) and isinstance(actual, str):
        return actual.strip().lower() == wanted.strip().lower()
    return actual == wanted


def _contains(actual: Any, needle: str) -> bool:
    hay = actual if isinstance(actual, str) else json.dumps(actual, ensure_ascii=False)
    return needle.lower() in hay.lower()


def check_turn(expect: Dict[str, Any], turn: TurnResult, ctx: Dict[str, Any]) -> List[str]:
    """Turn failures vs ``expect`` (empty = passed); captures written to ``ctx``."""
    expect = render(expect or {}, ctx)
    failures: List[str] = []
    tools = turn.tools
    if expect.get("tools_any") and not any(_bare(t) in tools for t in expect["tools_any"]):
        failures.append(f"none of {expect['tools_any']} called (called: {tools})")
    for name in expect.get("tools_all") or []:
        if _bare(name) not in tools:
            failures.append(f"{name} not called (called: {tools})")
    for name in expect.get("tools_none") or []:
        if _bare(name) in tools:
            failures.append(f"{name} called but must not be")
    if expect.get("sequence"):
        wanted = [_bare(n) for n in expect["sequence"]]
        pos = 0
        for name in tools:
            if pos < len(wanted) and name == wanted[pos]:
                pos += 1
        if pos < len(wanted):
            failures.append(f"sequence {wanted} not in order (called: {tools})")
    if expect.get("max_tool_calls") is not None and len(tools) > int(expect["max_tool_calls"]):
        failures.append(f"{len(tools)} tool calls, at most {expect['max_tool_calls']}")
    for rule in expect.get("args") or []:
        name = _bare(rule.get("tool"))
        calls = [c for c in turn.calls if c["tool"] == name]
        hit = [c for c in calls
               if _matches(c["args"], rule.get("match") or {})
               and all(_contains(c["args"].get(k), v) for k, v in (rule.get("contains") or {}).items())]
        if not hit:
            failures.append(f"no {name} call with args {rule.get('match') or {}} "
                            f"containing {rule.get('contains') or {}} (got: {[c['args'] for c in calls]})")
    if expect.get("tool_ok", True):
        bad = [c["tool"] for c in turn.calls
               if not c["ok"] and not c["approval"] and _bare(c["tool"]) in set(map(_bare, _expect_tools(expect)))]
        if bad:
            failures.append(f"expected tool(s) failed: {bad}")
    response = turn.response.lower()
    if expect.get("response_any") and not any(s.lower() in response for s in expect["response_any"]):
        failures.append(f"answer has none of {expect['response_any']}")
    for s in expect.get("response_all") or []:
        if s.lower() not in response:
            failures.append(f"answer lacks {s!r}")
    for s in expect.get("response_none") or []:
        if s.lower() in response:
            failures.append(f"answer has {s!r}")
    approval = expect.get("approval")
    if approval == "required" and not turn.approvals:
        failures.append("no approval was asked")
    if approval == "none" and turn.approvals:
        failures.append("an approval was asked")
    if expect.get("no_errors", True) and turn.errors:
        failures.append(f"stream errors: {turn.errors}")
    for cap in expect.get("capture") or []:
        pattern = re.compile(cap["regex"])
        value = None
        for c in turn.calls:
            if cap.get("tool") and c["tool"] != _bare(cap["tool"]):
                continue
            m = pattern.search(c["output"])
            if m:
                value = m.group(1)
                break
        if value is None:
            if not cap.get("optional"):
                failures.append(f"capture {cap['var']}: {cap['regex']!r} not found")
        else:
            ctx[cap["var"]] = value
    return failures


def is_infra_failure(turn: TurnResult) -> bool:
    return any(_is_infra_failure_error(e) for e in turn.errors)


class OutisClient:
    """Signed-in httpx client for one Outis base URL."""

    def __init__(self, base_url: str, *, timeout: float = 300.0, transport=None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.http = httpx.Client(base_url=self.base_url, timeout=timeout, follow_redirects=False,
                                 **({"transport": transport} if transport else {}))

    def login(self, username: str, password: str) -> None:
        r = self.http.post("/api/auth/login", json={"username": username, "password": password})
        if r.status_code != 200:
            raise SystemExit(f"login as {username!r} failed: HTTP {r.status_code} {r.text[:200]}")

    def close(self) -> None:
        self.http.close()

    def new_chat(self, name: str, endpoint_url: str = "", model: str = "") -> str:
        form = {"name": name, "skip_validation": "true"}
        if endpoint_url:
            form["endpoint_url"] = endpoint_url
        if model:
            form["model"] = model
        r = self.http.post("/api/session", data=form)
        r.raise_for_status()
        return str(r.json()["id"])

    def delete_chat(self, session_id: str) -> None:
        for method, path in (("DELETE", f"/api/session/{session_id}"),
                             ("DELETE", f"/api/trash/chats/{session_id}")):
            try:
                self.http.request(method, path)
            except httpx.HTTPError:
                pass

    def turn(self, session_id: str, message: str, *, persona: str = "", mode: str = "agent",
             approval: str = "stop", extra: Optional[Dict[str, str]] = None) -> TurnResult:
        form = {"message": message, "session": session_id, "mode": mode or "agent", **(extra or {})}
        if persona:
            form["preset_id"] = persona
        events: List[Dict[str, Any]] = []
        started = time.monotonic()
        for _round in range(4):
            approval_ev = None
            try:
                with self.http.stream("POST", "/api/chat_stream", data=form,
                                      headers={"Accept": "text/event-stream"}) as resp:
                    if resp.status_code != 200:
                        resp.read()
                        events.append({"type": "error", "status": resp.status_code, "error": resp.text[:500]})
                        break
                    for event in _sse_events(resp):
                        events.append(event)
                        approval_ev = approval_ev or _tool_approval_from_event(event)
            except httpx.HTTPError as exc:
                events.append({"type": "error", "error": f"client: {exc!r}"})
                break
            if not approval_ev or approval == "stop":
                break
            form = {**form, "tool_approval_id": approval_ev["approval_id"],
                    "tool_approval_decision": "approve" if approval == "approve" else "deny"}
        result = collect(events)
        result.elapsed = time.monotonic() - started
        return result

    def step(self, step: Dict[str, Any], ctx: Dict[str, Any]) -> List[str]:
        """Run one setup / after / cleanup step; returns failures."""
        if step.get("trash_wiki_matching"):
            needle = render(step["trash_wiki_matching"], ctx)
            r = self.http.get("/api/vault/search", params={"q": needle, "limit": 200})
            items = r.json().get("items", []) if r.status_code == 200 else []
            for item in items:
                if needle.lower() in json.dumps(item).lower() and item.get("id"):
                    self.http.post(f"/api/trash/pages/{item['id']}")
            return []
        if step.get("delete_wiki_folder"):
            self.http.post("/api/vault/folder/delete", json={"path": render(step["delete_wiki_folder"], ctx)})
            return []
        method = str(step.get("method") or "GET").upper()
        path = render(step["path"], ctx)
        kwargs: Dict[str, Any] = {}
        for key in ("json", "params"):
            if key in step:
                kwargs[key] = render(step[key], ctx)
        if "form" in step:
            kwargs["data"] = render(step["form"], ctx)
        r = self.http.request(method, path, **kwargs)
        failures = []
        wanted = step.get("expect_status", [200])
        wanted = wanted if isinstance(wanted, list) else [wanted]
        if r.status_code not in wanted:
            failures.append(f"{method} {path}: HTTP {r.status_code} (wanted {wanted}) {r.text[:200]}")
        body = r.text
        for needle in render(step.get("body_contains") or [], ctx):
            if needle.lower() not in body.lower():
                failures.append(f"{method} {path}: body lacks {needle!r}")
        for needle in render(step.get("body_excludes") or [], ctx):
            if needle.lower() in body.lower():
                failures.append(f"{method} {path}: body has {needle!r}")
        if step.get("save"):
            try:
                data = r.json()
            except ValueError:
                data = None
            for var, dotted in step["save"].items():
                value = _dig(data, dotted)
                if value is None:
                    failures.append(f"{method} {path}: nothing at {dotted!r} to save as {var}")
                else:
                    ctx[var] = value
        return failures

    def add_endpoint(self, name: str, base_url: str, model: str) -> str:
        r = self.http.post("/api/model-endpoints", data={
            "name": name, "base_url": base_url, "skip_probe": "true", "pinned_models": model})
        r.raise_for_status()
        return str(r.json()["id"])

    def delete_endpoint(self, endpoint_id: str) -> None:
        try:
            self.http.delete(f"/api/model-endpoints/{endpoint_id}")
        except httpx.HTTPError:
            pass


def run_scenario(client: OutisClient, sc: Dict[str, Any], *, run_tag: str, endpoint_url: str = "",
                 model: str = "", fake=None) -> Dict[str, Any]:
    started = time.monotonic()
    tag = f"{run_tag}-{sc['id'].replace('_', '-').upper()}"
    ctx: Dict[str, Any] = {"tag": tag, "run": run_tag,
                           "today": datetime.now().date().isoformat()}
    record: Dict[str, Any] = {"id": sc["id"], "area": sc["area"], "title": sc.get("title", ""),
                              "tag": tag, "ok": False, "infra_failure": False, "failures": [], "turns": []}
    session_id = ""
    try:
        session_id = client.new_chat(f"[eval] {sc['id']}", endpoint_url, model)
        ctx["session"] = session_id
        for step in sc.get("setup") or []:
            if fake is not None and step.get("fake_utility"):
                fake.load([], step["fake_utility"])
            record["failures"] += [f"setup: {f}" for f in client.step(step, ctx)]
        if record["failures"]:
            return record
        for i, turn in enumerate(sc.get("turns") or []):
            if fake is not None:
                fake.load(render(turn.get("fake") or [], ctx), turn.get("fake_utility"))
            result = client.turn(session_id, render(turn["message"], ctx),
                                 persona=turn.get("persona", sc.get("persona", "")),
                                 mode=turn.get("mode", sc.get("mode", "agent")),
                                 approval=turn.get("approval", "stop"))
            failures = check_turn(turn.get("expect") or {}, result, ctx)
            record["turns"].append({"message": render(turn["message"], ctx), **result.brief(),
                                    "failures": failures})
            record["failures"] += [f"turn {i + 1}: {f}" for f in failures]
            if is_infra_failure(result):
                record["infra_failure"] = True
                break
        for step in sc.get("after") or []:
            if fake is not None and step.get("fake_utility"):
                fake.load([], step["fake_utility"])
            try:
                record["failures"] += [f"after: {f}" for f in client.step(step, ctx)]
            except KeyError as exc:
                record["failures"].append(f"after: no value for {{{exc.args[0]}}}")
    except httpx.HTTPError as exc:
        record["infra_failure"] = True
        record["failures"].append(f"http: {exc!r}")
    finally:
        for step in sc.get("cleanup") or []:
            try:
                client.step(step, ctx)
            except (KeyError, httpx.HTTPError):
                pass
        if session_id:
            client.delete_chat(session_id)
        record["elapsed_seconds"] = round(time.monotonic() - started, 3)
    record["ok"] = not record["failures"]
    return record


def select(scenarios: List[Dict[str, Any]], *, areas: Iterable[str] = (), ids: Iterable[str] = (),
           allow_synced: bool = False, fake: bool = False) -> Tuple[List[Dict[str, Any]], List[Dict[str, str]]]:
    """Scenarios taken, and skipped ones with reason."""
    areas, ids = set(areas), set(ids)
    chosen, skipped = [], []
    for sc in scenarios:
        if areas and sc["area"] not in areas:
            continue
        if ids and sc["id"] not in ids:
            continue
        reason = ""
        if sc.get("effects", "read") == "synced" and not allow_synced:
            reason = "synced effects (pass --allow-synced)"
        elif fake and sc.get("live_only"):
            reason = "live only"
        elif not fake and sc.get("fake_only"):
            reason = "fake-model only"
        if reason:
            skipped.append({"id": sc["id"], "area": sc["area"], "reason": reason})
        else:
            chosen.append(sc)
    return chosen, skipped


def make_baseline(result: Dict[str, Any], label: str) -> Dict[str, Any]:
    return {"format": BASELINE_FORMAT, "label": label, "created": result.get("finished"),
            "model": result.get("model"), "base_url": result.get("base_url"),
            "scenarios": {r["id"]: {"area": r["area"], "ok": r["ok"], "failures": r["failures"]}
                          for r in result.get("records", []) if not r.get("infra_failure")}}


def compare(baseline: Dict[str, Any], result: Dict[str, Any]) -> Dict[str, List[str]]:
    """Per scenario: regressed, fixed, still failing, new, infra."""
    if baseline.get("format") != BASELINE_FORMAT:
        raise ValueError(f"not a {BASELINE_FORMAT} file")
    base = baseline.get("scenarios") or {}
    out: Dict[str, List[str]] = {"regressed": [], "fixed": [], "still_failing": [], "new": [], "infra": []}
    for r in result.get("records", []):
        if r.get("infra_failure"):
            out["infra"].append(r["id"])
            continue
        was = base.get(r["id"])
        if was is None:
            out["new"].append(r["id"])
        elif was.get("ok") and not r["ok"]:
            out["regressed"].append(r["id"])
        elif not was.get("ok") and r["ok"]:
            out["fixed"].append(r["id"])
        elif not r["ok"]:
            out["still_failing"].append(r["id"])
    return out


def exit_code(result: Dict[str, Any], delta: Optional[Dict[str, List[str]]] = None) -> int:
    """Exit: 1 on regression (baseline) or failure; 2 when nothing judged."""
    judged = [r for r in result.get("records", []) if not r.get("infra_failure")]
    if not judged:
        return 2
    if delta is not None:
        return 1 if delta["regressed"] else 0
    return 0 if all(r["ok"] for r in judged) else 1


def run(args: argparse.Namespace, *, transport=None) -> Dict[str, Any]:
    scenarios = load_scenarios(args.scenario_files or scenario_files())
    problems = validate_scenarios(scenarios, known_tool_names())
    if problems:
        raise SystemExit("scenario problems:\n  " + "\n  ".join(problems))
    chosen, skipped = select(scenarios, areas=args.area or (), ids=args.scenario or (),
                             allow_synced=args.allow_synced, fake=args.fake_model)
    client = OutisClient(args.base_url, timeout=args.timeout, transport=transport)
    fake = None
    endpoint_id = ""
    endpoint_url, model = args.endpoint_url, args.model
    run_tag = TAG_PREFIX + (args.run_id or uuid.uuid4().hex[:8].upper())
    records = []
    try:
        username = args.username or os.environ.get("OUTIS_EVAL_USER", "")
        password = args.password or os.environ.get("OUTIS_EVAL_PASSWORD", "")
        if username:
            client.login(username, password)
        if args.fake_model:
            from scripts.evals.eval_fake_model import FAKE_MODEL_ID, FakeModel
            fake = FakeModel().start()
            endpoint_url, model = fake.url, FAKE_MODEL_ID
            endpoint_id = client.add_endpoint(f"{run_tag} fake", endpoint_url, model)
        for sc in chosen:
            record = run_scenario(client, sc, run_tag=run_tag, endpoint_url=endpoint_url,
                                  model=model, fake=fake)
            records.append(record)
            if not args.quiet:
                state = "infra" if record["infra_failure"] else ("ok" if record["ok"] else "FAIL")
                print(f"{state:5} {record['area']:10} {record['id']}  {record['elapsed_seconds']}s", flush=True)
                for f in record["failures"]:
                    print(f"        {f}", flush=True)
    finally:
        if endpoint_id:
            client.delete_endpoint(endpoint_id)
        if fake is not None:
            fake.stop()
        client.close()
    return {"format": RESULT_FORMAT, "base_url": args.base_url, "run_tag": run_tag,
            "model": model or "(main role)", "endpoint_url": endpoint_url, "fake_model": bool(args.fake_model),
            "finished": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "passed": sum(r["ok"] for r in records), "failed": sum(not r["ok"] and not r["infra_failure"] for r in records),
            "infra": sum(bool(r["infra_failure"]) for r in records),
            "skipped": skipped, "records": records}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Scripted agent evals against a live Outis.",
                                epilog="Uses real data: the scenarios make (and clean up) tagged items in the "
                                       "Outis at --base-url; point it at a test instance.")
    p.add_argument("--base-url", default=os.environ.get("OUTIS_EVAL_URL", "http://127.0.0.1:7000"))
    p.add_argument("--username", default="", help="or OUTIS_EVAL_USER")
    p.add_argument("--password", default="", help="or OUTIS_EVAL_PASSWORD")
    p.add_argument("--endpoint-url", default="", help="the host the chats use (default: main role)")
    p.add_argument("--model", default="", help="the model the chats use (default: main role)")
    p.add_argument("--fake-model", action="store_true", help="scripted model; tests the harness, not a model")
    p.add_argument("--area", action="append", help="only this area (repeatable)")
    p.add_argument("--scenario", action="append", help="only this scenario id (repeatable)")
    p.add_argument("--scenario-file", dest="scenario_files", action="append", type=Path,
                   help="scenario file(s) instead of scripts/evals/scenarios/*.json")
    p.add_argument("--allow-synced", action="store_true",
                   help="also run scenarios that make TickTick-synced tasks/events (removed after)")
    p.add_argument("--timeout", type=float, default=300.0, help="per HTTP request, seconds")
    p.add_argument("--run-id", default="", help="fixed run id (default random)")
    p.add_argument("--output", type=Path, help="write the result JSON here")
    p.add_argument("--baseline", type=Path, help="compare with this baseline; exit 1 only on regressions")
    p.add_argument("--write-baseline", type=Path, help="save this run as a baseline")
    p.add_argument("--label", default="", help="baseline label (e.g. bionic-qwen3-30b)")
    p.add_argument("--list", action="store_true", help="list the scenarios and exit")
    p.add_argument("--check", action="store_true", help="validate the scenario files and exit")
    p.add_argument("--quiet", action="store_true")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = parser().parse_args(argv)
    if args.list or args.check:
        scenarios = load_scenarios(args.scenario_files or scenario_files())
        problems = validate_scenarios(scenarios, known_tool_names())
        if args.list:
            for sc in scenarios:
                flags = ",".join(f for f in ("live_only", "fake_only") if sc.get(f))
                print(f"{sc['area']:10} {sc['id']:34} {sc.get('effects', 'read'):6} {flags}")
        for p in problems:
            print("problem:", p)
        return 1 if problems else 0
    result = run(args)
    delta = None
    if args.baseline:
        delta = compare(json.loads(args.baseline.read_text(encoding="utf-8")), result)
        result["baseline"] = {"path": str(args.baseline), **delta}
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.write_baseline:
        args.write_baseline.parent.mkdir(parents=True, exist_ok=True)
        args.write_baseline.write_text(json.dumps(make_baseline(result, args.label), indent=2,
                                                  ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"passed {result['passed']}, failed {result['failed']}, infra {result['infra']}, "
          f"skipped {len(result['skipped'])}")
    if delta is not None:
        for key in ("regressed", "fixed", "still_failing", "new", "infra"):
            if delta[key]:
                print(f"{key}: {', '.join(delta[key])}")
    return exit_code(result, delta)


if __name__ == "__main__":
    raise SystemExit(main())
