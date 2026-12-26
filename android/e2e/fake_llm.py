#!/usr/bin/env python3
"""A tiny OpenAI-compatible model server for the Android end-to-end tests.

Replies are fixed and chosen by the last user message, so the UI tests can
check what they see:

  hello    a short markdown answer with a code block and a table
  think    reasoning_content first, then the answer
  tool     a read-only tool call (find_tasks today), then an answer
  approve  a write tool call (change_task add) that manual approval holds
  slow     an answer streamed over about 8 seconds
  other    a one-line echo

Matching is on the whole message (trimmed, lower case), so the long prompts
of side calls (titles, memory extraction, reviewers) never match a keyword.
Side calls get a short plain answer.

Every request is logged to stdout as one JSON line.

It also plays the NInfer control endpoint
(ninfer model settings): GET/POST
/control/profile and POST /control/fit on the same port, so the seed can give the fake host a control port
and the app's Model settings screen has a server to read. The profile lives in memory; a fit always "fits".

  python fake_llm.py --port 7078
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# A name in src/models/profiles.py supports_user_thinking_toggle: a model without the thinking switch always
# runs with thinking "off", and the server then keeps its reasoning_content private (no thinking deltas), so
# the "think" scenario would show no Thinking block.
MODEL_ID = "fake-e2e-kimi-k3"

HELLO_REPLY = (
    "Hello from the **fake model**.\n\n"
    "Here is some code:\n\n"
    "```python\n"
    "def greet(name):\n"
    "    return f\"Hello, {name}!\"\n"
    "```\n\n"
    "And a table:\n\n"
    "| Fruit | Colour |\n"
    "|-------|--------|\n"
    "| Apple | Red    |\n"
    "| Lime  | Green  |\n"
)
THINK_REASONING = "The user asked me to think. I consider the question step by step. Two plus two is four."
THINK_REPLY = "After thinking: the answer is 4."
TOOL_REPLY = "Tool finished: I listed your tasks."
APPROVE_REPLY = "Approved action finished: the task E2E approved task was created."
SLOW_WORDS = [f"word{i}" for i in range(1, 41)]
SLOW_DELAY = 0.2
DEFAULT_REPLY = "Fake model reply."
KEYWORDS = ("hello", "think", "tool", "approve", "slow")

_LOCK = threading.Lock()


def log(entry: dict) -> None:
    with _LOCK:
        sys.stdout.write(json.dumps(entry, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
    return ""


def tool_names(body: dict) -> list[str]:
    out = []
    for t in body.get("tools") or []:
        fn = (t or {}).get("function") or {}
        if fn.get("name"):
            out.append(fn["name"])
    return out


def keyword(body: dict) -> str:
    """The scenario keyword of the last user message, '' when none."""
    for m in reversed(body.get("messages") or []):
        if m.get("role") == "user":
            words = text_of(m.get("content")).strip().lower().rstrip(".!?").split()
            if words and len(words) == 1:
                return words[0]
            for line in reversed(text_of(m.get("content")).strip().lower().splitlines()):
                word = line.strip().rstrip(".!?")
                if word in KEYWORDS:
                    return word
            return ""
    return ""


def after_tool(body: dict) -> bool:
    msgs = body.get("messages") or []
    return bool(msgs) and msgs[-1].get("role") == "tool"


def last_tool_called(body: dict) -> str:
    for m in reversed(body.get("messages") or []):
        if m.get("role") == "assistant" and m.get("tool_calls"):
            return ((m["tool_calls"][-1] or {}).get("function") or {}).get("name") or ""
    return ""


def system_text(body: dict) -> str:
    return "\n".join(text_of(m.get("content")) for m in body.get("messages") or [] if m.get("role") == "system")


def plan(body: dict) -> dict:
    """What to answer: {'reasoning','text','tool','slow'}."""
    kw = keyword(body)
    names = tool_names(body)
    if not body.get("stream") and not names:
        if "title" in system_text(body).lower()[:4000]:
            return {"text": f"E2E {kw or 'chat'}"}
        return {"text": DEFAULT_REPLY}
    if after_tool(body):
        if kw in ("tool", "approve") and last_tool_called(body) == "request_tools" and "find_tasks" in names:
            return {"tool": pick_tool(names, write=(kw == "approve"))}
        return {"text": APPROVE_REPLY if kw == "approve" else TOOL_REPLY}
    if kw == "hello":
        return {"text": HELLO_REPLY}
    if kw == "think":
        return {"reasoning": THINK_REASONING, "text": THINK_REPLY}
    if kw in ("tool", "approve"):
        tool = pick_tool(names, write=(kw == "approve"))
        if tool:
            return {"tool": tool}
        return {"text": f"No tool offered for '{kw}'. Offered: {', '.join(names[:40]) or 'none'}."}
    if kw == "slow":
        return {"slow": True}
    return {"text": DEFAULT_REPLY}


def pick_tool(names: list[str], write: bool):
    if write and "change_task" in names:
        return ("change_task", {"action": "add", "title": "E2E approved task", "list": "inbox"})
    if not write and "find_tasks" in names:
        return ("find_tasks", {"action": "today"})
    if "request_tools" in names:
        return ("request_tools", {"tools": ["find_tasks", "change_task"], "reason": "list the user's tasks"})
    return None


def chunk(cid: str, delta: dict, finish=None) -> bytes:
    payload = {
        "id": cid, "object": "chat.completion.chunk", "created": int(time.time()), "model": MODEL_ID,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }
    return f"data: {json.dumps(payload)}\n\n".encode()


# ── fake NInfer control endpoint ───
PROFILE_LOCK = threading.Lock()
PROFILE = {"max_context": 131072, "concurrency": 2, "vision": False, "vision_max_tokens": 4096,
           "device_state_slots": 0, "kv_dtype": "rk4v4-e8", "prefill_chunk": 2048, "draft_tokens": 3,
           "default_max_tokens": 32768, "thinking_budget": 0}
KV_DTYPES = ["rk4v4-e8", "rk2v4-e8", "int8", "bf16"]
NATIVE_CONTEXT = 262144
LIMITS = {"max_context": (4096, NATIVE_CONTEXT, 64), "concurrency": (1, 8, 1), "vision_max_tokens": (1024, 32768, 1024),
          "device_state_slots": (0, 16, 1), "prefill_chunk": (128, 8192, 128), "draft_tokens": (1, 5, 1),
          "default_max_tokens": (256, 262144, 1), "thinking_budget": (0, 262144, 1)}
AVAILABLE_MIB = 20760


def _needs(p: dict) -> int:
    """A made-up VRAM plan: grows with context x lanes and vision (the app shows the server's estimate)."""
    return 12000 + p["max_context"] * p["concurrency"] // 64 + (900 if p["vision"] else 0)


def _plan(p: dict, source: str) -> dict:
    needs = _needs(p)
    out = {"source": source, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "profile": dict(p), "fits": needs <= AVAILABLE_MIB,
           "needs_mib": needs, "available_mib": AVAILABLE_MIB, "reservation_mib": needs,
           "available_after_weights_mib": AVAILABLE_MIB, "kv_tokens": p["max_context"] * p["concurrency"],
           "text_kv_mib": p["max_context"] * p["concurrency"] // 64}
    if out["fits"]:
        out["slack_mib"] = AVAILABLE_MIB - needs
        out["free_after_start_mib"] = AVAILABLE_MIB - needs
    else:
        out["short_mib"] = needs - AVAILABLE_MIB
    return out


HISTORY = [_plan(PROFILE, "start")]


def _check(changes: dict) -> str:
    for k, v in changes.items():
        if k == "model":
            if v != MODEL_ID:
                return f"model: {v!r} is not in the catalogue"
            continue
        if k not in PROFILE:
            return f"{k}: not a profile setting"
        if k == "vision":
            if not isinstance(v, bool):
                return f"{k}: must be true or false"
        elif k == "kv_dtype":
            if v not in KV_DTYPES:
                return f"{k}: one of {', '.join(KV_DTYPES)}"
        else:
            lo, hi, step = LIMITS[k]
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi or (v - lo) % step:
                return f"{k}: {lo}..{hi}, multiple of {step}"
    return ""


def control_get() -> dict:
    with PROFILE_LOCK:
        return {"profile": dict(PROFILE), "running_profile": dict(PROFILE), "pending": False, "running": True,
                "runtime": "active", "model": {"id": MODEL_ID, "native_context": NATIVE_CONTEXT},
                "kv_dtypes": KV_DTYPES, "memory": HISTORY[0], "history": list(HISTORY)}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _json(self, code: int, obj) -> None:
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0].rstrip("/")
        log({"t": time.time(), "method": "GET", "path": self.path})
        if path in ("/v1/models", "/models"):
            self._json(200, {"object": "list", "data": [
                {"id": MODEL_ID, "object": "model", "owned_by": "e2e", "created": 0}]})
        elif path in ("/health", "", "/v1"):
            self._json(200, {"ok": True})
        elif path == "/control/profile":
            self._json(200, control_get())
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        path = self.path.split("?")[0].rstrip("/")
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            self._json(400, {"error": "bad json"})
            return
        if path in ("/control/profile", "/control/fit"):
            log({"t": time.time(), "method": "POST", "path": self.path, "body": body})
            bad = _check(body) if isinstance(body, dict) else "send an object"
            if bad:
                self._json(400, {"error": bad})
                return
            with PROFILE_LOCK:
                if path == "/control/fit":
                    plan_ = _plan({**PROFILE, **body}, "fit")
                    HISTORY.insert(0, plan_)
                    self._json(200, {k: v for k, v in plan_.items() if k not in ("source", "at", "profile")})
                    return
                changed = any(PROFILE.get(k) != v for k, v in body.items())
                PROFILE.update(body)
                if changed:
                    HISTORY.insert(0, _plan(PROFILE, "start"))
                del HISTORY[50:]
                self._json(200, {"profile": dict(PROFILE), "restarting": changed, "running": True})
            return
        if path not in ("/v1/chat/completions", "/chat/completions"):
            log({"t": time.time(), "method": "POST", "path": self.path, "status": 404})
            self._json(404, {"error": "not found"})
            return
        p = plan(body)
        msgs = body.get("messages") or []
        log({
            "t": time.time(), "method": "POST", "path": self.path, "stream": bool(body.get("stream")),
            "n_messages": len(msgs), "roles": [m.get("role") for m in msgs][-6:],
            "last_user": next((text_of(m.get("content"))[-200:] for m in reversed(msgs) if m.get("role") == "user"), ""),
            "keyword": keyword(body),
            "system_head": system_text(body)[:160] if not body.get("stream") else "", "tools": tool_names(body)[:60], "n_tools": len(body.get("tools") or []),
            "answer": {k: (v if k != "tool" else [v[0], v[1]]) for k, v in p.items() if k != "text"} | (
                {"text": p["text"][:80]} if "text" in p else {}),
        })
        if body.get("stream"):
            self._stream(p)
        else:
            self._plain(p)

    def _plain(self, p: dict) -> None:
        msg: dict = {"role": "assistant", "content": ""}
        finish = "stop"
        if "tool" in p:
            name, args = p["tool"]
            msg["tool_calls"] = [{"id": "call_" + uuid.uuid4().hex[:12], "type": "function",
                                  "function": {"name": name, "arguments": json.dumps(args)}}]
            msg["content"] = None
            finish = "tool_calls"
        elif p.get("slow"):
            msg["content"] = " ".join(SLOW_WORDS)
        else:
            msg["content"] = p.get("text", "")
            if p.get("reasoning"):
                msg["reasoning_content"] = p["reasoning"]
        self._json(200, {
            "id": "chatcmpl-" + uuid.uuid4().hex[:12], "object": "chat.completion", "created": int(time.time()),
            "model": MODEL_ID, "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
        })

    def _stream(self, p: dict) -> None:
        cid = "chatcmpl-" + uuid.uuid4().hex[:12]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        w = self.wfile
        try:
            w.write(chunk(cid, {"role": "assistant", "content": ""}))
            finish = "stop"
            if "tool" in p:
                name, args = p["tool"]
                w.write(chunk(cid, {"tool_calls": [{"index": 0, "id": "call_" + uuid.uuid4().hex[:12],
                                                     "type": "function",
                                                     "function": {"name": name, "arguments": ""}}]}))
                w.write(chunk(cid, {"tool_calls": [{"index": 0, "function": {"arguments": json.dumps(args)}}]}))
                finish = "tool_calls"
            elif p.get("slow"):
                for i, word in enumerate(SLOW_WORDS):
                    w.write(chunk(cid, {"content": (" " if i else "") + word}))
                    w.flush()
                    time.sleep(SLOW_DELAY)
            else:
                if p.get("reasoning"):
                    for part in split(p["reasoning"]):
                        w.write(chunk(cid, {"reasoning_content": part}))
                        w.flush()
                        time.sleep(0.03)
                for part in split(p.get("text", "")):
                    w.write(chunk(cid, {"content": part}))
                    w.flush()
                    time.sleep(0.02)
            w.write(chunk(cid, {}, finish))
            usage = {"id": cid, "object": "chat.completion.chunk", "created": int(time.time()), "model": MODEL_ID,
                     "choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}}
            w.write(f"data: {json.dumps(usage)}\n\n".encode())
            w.write(b"data: [DONE]\n\n")
            w.flush()
        except (BrokenPipeError, ConnectionResetError):
            log({"t": time.time(), "event": "client closed stream"})


def split(text: str, size: int = 12) -> list[str]:
    return [text[i:i + size] for i in range(0, len(text), size)] or [""]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=7078)
    a = ap.parse_args()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    log({"t": time.time(), "event": "listening", "url": f"http://{a.host}:{a.port}/v1"})
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
