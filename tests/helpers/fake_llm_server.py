"""Scripted OpenAI-compatible model server (stdlib) for browser, review and eval runs.

    server = FakeLLMServer(Script().tool("find_tasks", {"action": "list"}).text("Done."),
                           flavour="ninfer").start() ... add an endpoint at server.url, model
                           server.models[0] ... server.stop()

``internal=True`` (the default) adds ``internal_defaults()``: the app's own side calls (action reviewer,
goal check, chat / project naming, Organise steps, Lookout) get a benign answer, so a scenario scripts only
the main agent. Markers come from the ``src`` prompt constants (``INTERNAL``), so a reworded prompt keeps
matching.

Flavours (GET routes): ``openai``, ``llamacpp`` (+ ``/props``, ``/slots``, ``/health``, ``timings`` in the
last chunk), ``ninfer`` (NInfer-all: models ``owned_by: ninfer`` with ``status``, ``modalities``,
``architecture``, ``meta``; ``/props`` ``total_slots`` = lanes; ``/slots`` kept-chat cells; ``/health``; ``:
keep-alive`` comment before the first chunk; ``loading`` seconds of 503 ``model_loading`` (Retry-After 2) on
every route; a scripted 429 error as ``server_overloaded`` with Retry-After 1; ``vision`` model ids; a
``malformed_call`` step = NInfer's reserved ``malformed_tool_call``). ``prefill_tps`` / ``decode_tps`` add
model-like delays; ``slots`` caps concurrent generations (NInfer: lanes).

Run standalone: ``python -m tests.helpers.fake_llm_server --flavour ninfer
--reply "Hello"`` (prints the base URL; ``--steps file.json`` for a list of
``{"text"}`` / ``{"tool", "args"}`` / ``{"tools": [...]}`` / ``{"error"}``).

Limits: one fixed model list per server; no embeddings, images or audio.
"""

from __future__ import annotations

import argparse
import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Iterable

from tests.helpers.fake_llm import Call, Script, Text, Tools, Error, as_step

FLAVOURS = ("openai", "llamacpp", "ninfer")
DEFAULT_MODEL = "fake-model"
DEFAULT_CONTEXT = 32768
NINFER_MALFORMED_TOOL = "malformed_tool_call"

# ── app-internal side calls ───────────────────────────────────────────────

APPROVE_REVIEW = '<result>{"risk":"low","authorization":"explicitly_yes","correct":true}</result>'
GOAL_MET = '<result>{"verdict":"met","reason":"The results show the goal is done."}</result>'
CHAT_TITLE = "Test chat"
PROJECT_TITLE = "Test project"
ORGANISE_NO_OPS = '{"findings":[],"ops":[]}'
LOOKOUT_QUIET = '{"view":"Fine so far.","notes":"","suggestions":[]}'
MEMORY_NONE = '{"memories":[],"entities":[],"timeline":[]}'


def _marker(prompt: str, size: int = 60) -> str:
    """Stable head of a prompt template: up to its first ``{placeholder}``."""
    return str(prompt).split("{", 1)[0][:size]


def internal_markers() -> dict[str, tuple[str, str]]:
    """``INTERNAL`` table: name -> (system-prompt marker, default answer), from the src constants."""
    from src.agent.goal_check import GOAL_CHECK_SYSTEM_PROMPT
    from src.chat.request import CHAT_TITLE_SYSTEM_PROMPT
    from src.lookout.convo import SYSTEM_HEAD as LOOKOUT_SYSTEM_HEAD
    from src.organise.perspectives import _CONTRACT as ORGANISE_CONTRACT
    from src.projects.naming import _PROMPT as PROJECT_NAME_PROMPT
    from src.trust.approvals.reviewer import REVIEW_SYSTEM_PROMPT
    from src.memory.extractor import _combined_prompt
    return {
        "action_reviewer": (_marker(REVIEW_SYSTEM_PROMPT), APPROVE_REVIEW),
        "goal_check": (_marker(GOAL_CHECK_SYSTEM_PROMPT), GOAL_MET),
        "chat_title": (_marker(CHAT_TITLE_SYSTEM_PROMPT), CHAT_TITLE),
        "project_naming": (_marker(PROJECT_NAME_PROMPT), PROJECT_TITLE),
        "organise_step": (_marker(ORGANISE_CONTRACT), ORGANISE_NO_OPS),
        "lookout": (_marker(LOOKOUT_SYSTEM_HEAD), LOOKOUT_QUIET),
        "memory_extract": (_marker(_combined_prompt()), MEMORY_NONE),
    }


class _Internal(dict):
    """Lazy ``INTERNAL``: src imports only when first read."""

    def _load(self):
        if not dict.__len__(self):
            self.update(internal_markers())

    def __getitem__(self, key):
        self._load()
        return dict.__getitem__(self, key)

    def __iter__(self):
        self._load()
        return dict.__iter__(self)

    def __len__(self):
        self._load()
        return dict.__len__(self)

    def items(self):
        self._load()
        return dict.items(self)


INTERNAL = _Internal()


def internal_defaults(script: Script | None = None, *, skip: Iterable[str] = ()) -> Script:
    """Rules on ``script``: approve reviews, goal met, titles, Organise no-ops, quiet Lookout."""
    script = script if script is not None else Script()
    for name, (marker, answer) in INTERNAL.items():
        if name not in skip:
            script.when(system=marker, user=lookout_review if name == "lookout" else None).text(answer)
    return script


def lookout_review(text: str) -> bool:
    """Latest user text is a Lookout chat / mid-turn review request (not a pane look or a question)."""
    return "REQUEST: chat review" in text or "REQUEST: mid-turn review" in text


def malformed_call(what: str = "invalid JSON in the arguments of read_file", text: str = "") -> Tools:
    """NInfer-all step: an unreadable call arrives as ``malformed_tool_call`` whose arguments say why."""
    return Tools([(NINFER_MALFORMED_TOOL, {"error": what})], text=text)


def steps_from_json(items: Iterable[dict]) -> list:
    """Steps from ``{"text"}`` / ``{"tool","args"}`` / ``{"tools":[{"tool","args"}]}`` / ``{"error","status"}``."""
    out = []
    for item in items or []:
        item = dict(item)
        if item.get("tools") is not None or item.get("tool"):
            calls = item.get("tools") or [{"tool": item["tool"], "args": item.get("args") or {}}]
            out.append(Tools([(str(c.get("tool") or c.get("name") or ""), c.get("args") or {}) for c in calls],
                             text=str(item.get("text") or "")))
        elif item.get("error") is not None:
            out.append(Error(str(item["error"]), int(item.get("status") or 500)))
        else:
            out.append(Text(str(item.get("text") if item.get("text") is not None else "Done.")))
    return out


# ── wire ──────────────────────────────────────────────────────────────────

def _payloads(frames: Iterable[str]) -> list[tuple[str | None, Any]]:
    out = []
    for frame in frames:
        event = None
        for line in str(frame).splitlines():
            if line.startswith("event: "):
                event = line[7:].strip()
            elif line.startswith("data: "):
                body = line[6:].strip()
                if body == "[DONE]":
                    continue
                try:
                    out.append((event, json.loads(body)))
                except ValueError:
                    out.append((event, body))
    return out


def _approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class FakeLLMServer:
    """Scripted model server; ``requests`` = raw request bodies, ``script.calls`` = Calls."""

    def __init__(self, script: Script | None = None, *, models: Iterable[str] = (DEFAULT_MODEL,),
                 flavour: str = "openai", prefill_tps: float = 0.0, decode_tps: float = 0.0,
                 slots: int = 4, context: int = DEFAULT_CONTEXT, internal: bool = True,
                 utility: Script | None = None, host: str = "127.0.0.1", port: int = 0,
                 props: dict | None = None, loading: float = 0.0, vision: Iterable[str] = (),
                 sleeping: Iterable[str] = (), no_structured: Iterable[str] = ()):
        if flavour not in FLAVOURS:
            raise ValueError(f"flavour must be one of {FLAVOURS}")
        self.script = script if script is not None else Script()
        if internal:
            internal_defaults(self.script)
            if utility is not None:
                internal_defaults(utility)
        self.utility = utility
        self.models = [str(m) for m in models] or [DEFAULT_MODEL]
        self.flavour, self.context = flavour, int(context)
        self.props = dict(props or {})
        self.prefill_tps, self.decode_tps = float(prefill_tps or 0), float(decode_tps or 0)
        self.loading_until = time.monotonic() + float(loading or 0)
        self.vision = set(vision)
        self.sleeping = set(sleeping)
        self.no_structured = set(no_structured)
        self.slots = max(1, int(slots))
        self._gate = threading.BoundedSemaphore(self.slots)
        self.busy = 0
        self.requests: list[dict] = []
        self.lock = threading.Lock()
        self._addr = (host, port)
        self._server: ThreadingHTTPServer | None = None

    @property
    def root(self) -> str:
        if self._server is None:
            raise RuntimeError("fake model server is not running")
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    @property
    def url(self) -> str:
        """OpenAI base URL."""
        return self.root + "/v1"

    def start(self) -> "FakeLLMServer":
        self._server = ThreadingHTTPServer(self._addr, _handler(self))
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def __enter__(self):
        return self.start() if self._server is None else self

    def __exit__(self, *exc):
        self.stop()

    def prompts(self) -> list[str]:
        """User messages of every recorded request."""
        with self.lock:
            reqs = list(self.requests)
        return [str(m.get("content") or "") for r in reqs for m in r.get("messages") or [] if m.get("role") == "user"]

    def model_list(self) -> dict:
        data = []
        for mid in self.models:
            item = {"id": mid, "object": "model", "owned_by": self.flavour if self.flavour != "openai" else "fake"}
            if self.flavour == "ninfer":
                sees = mid in self.vision
                item.update(max_model_len=self.context, context_window=self.context, context_length=self.context,
                            modalities={"vision": sees},
                            architecture={"input_modalities": ["text", "image", "video"] if sees else ["text"],
                                          "output_modalities": ["text"]},
                            status={"value": "sleeping" if mid in self.sleeping else "loaded"},
                            meta={"n_ctx": self.context, "n_ctx_train": self.context})
            else:
                item["context_length"] = self.context
            data.append(item)
        return {"object": "list", "data": data}

    def slot_list(self) -> list:
        if self.flavour == "ninfer":
            return [{"id": i, "is_processing": i < self.busy, "retained": i >= self.busy, "session_digest": "",
                     "n_ctx": self.context, "n_prompt_tokens": 0} for i in range(self.slots + 2)]
        return [{"id": i, "is_processing": i < self.busy, "n_ctx": self.context} for i in range(self.slots)]

    def loading(self) -> bool:
        return self.flavour == "ninfer" and time.monotonic() < self.loading_until

    def get(self, path: str):
        path = path.split("?", 1)[0].rstrip("/") or "/"
        if self.loading():
            return 503, {"error": {"message": "The model is still loading. Retry shortly.",
                                   "type": "service_unavailable", "code": "model_loading"}}
        if path in ("/v1/models", "/models"):
            return 200, self.model_list()
        if self.flavour in ("llamacpp", "ninfer"):
            if path == "/health":
                return 200, {"status": "ok"}
            if path == "/slots":
                return 200, self.slot_list()
        if self.flavour == "llamacpp" and path == "/props":
            return 200, {"default_generation_settings": {"n_ctx": self.context}, "total_slots": self.slots,
                         "model_path": f"/models/{self.models[0]}.gguf", **self.props}
        if self.flavour == "ninfer" and path == "/props":
            return 200, {"default_generation_settings": {"n_ctx": self.context}, "total_slots": self.slots,
                         "model_alias": self.models[0], "model_path": f"models/{self.models[0]}.ninfer",
                         "modalities": {"vision": self.models[0] in self.vision, "audio": False},
                         "is_sleeping": self.models[0] in self.sleeping, **self.props}
        if self.flavour == "ninfer" and path == "/v1/load":
            with self.lock:
                busy = self.busy
            return 200, {"object": "ninfer.load", "model": self.models[0],
                         "capacity": {"max_concurrency": self.slots, "max_context": self.context,
                                      "kv_capacity_tokens": self.context * self.slots},
                         "requests": {"admitted": busy, "running": busy, "waiting": 0}}
        return 404, {"error": {"message": f"no route {path}"}}

    def answer(self, body: dict) -> tuple[Call, list]:
        kwargs = {k: v for k, v in body.items() if k != "messages"}
        call = Call(list(body.get("messages") or []), kwargs, [(self.url, body.get("model"), None)],
                    url=self.url, model=str(body.get("model") or ""))
        script = self.script if (body.get("stream") or self.utility is None) else self.utility
        return call, _payloads(script.answer(call))

    def timings(self, prompt_n: int, predicted_n: int) -> dict:
        return {"prompt_n": prompt_n, "predicted_n": predicted_n,
                "prompt_per_second": self.prefill_tps or 1000.0,
                "predicted_per_second": self.decode_tps or 100.0}


def _chunk(model: str, delta: dict, finish: str | None = None, **extra) -> dict:
    return {"id": "fake-" + uuid.uuid4().hex[:8], "object": "chat.completion.chunk", "created": int(time.time()),
            "model": model, "choices": [{"index": 0, "delta": delta, "finish_reason": finish}], **extra}


def _wire(server: FakeLLMServer, model: str, payloads: list) -> tuple[list[dict], dict | None]:
    """(OpenAI stream chunks, error body or None)."""
    chunks, finish, usage = [], "stop", None
    for event, data in payloads:
        if event == "error":
            return [], data if isinstance(data, dict) else {"error": str(data)}
        if not isinstance(data, dict):
            continue
        if data.get("type") == "tool_calls":
            for i, call in enumerate(data.get("calls") or []):
                chunks.append(_chunk(model, {"role": "assistant", "tool_calls": [{
                    "index": i, "id": call.get("id") or f"call_{i}", "type": "function",
                    "function": {"name": call.get("name"), "arguments": call.get("arguments") or "{}"}}]}))
            finish = "tool_calls"
        elif data.get("type") == "usage":
            usage = data.get("data")
        elif data.get("type") == "finish":
            finish = str(data.get("reason") or finish)
        elif "delta" in data:
            key = "reasoning_content" if data.get("thinking") else "content"
            chunks.append(_chunk(model, {"role": "assistant", key: str(data["delta"])}))
    last = _chunk(model, {}, finish)
    if usage:
        last["usage"] = usage
    chunks.append(last)
    return chunks, None


def _message(chunks: list[dict]) -> dict:
    msg: dict = {"role": "assistant", "content": ""}
    reasoning = ""
    for c in chunks:
        d = c["choices"][0]["delta"]
        msg["content"] += d.get("content") or ""
        reasoning += d.get("reasoning_content") or ""
        for tc in d.get("tool_calls") or []:
            msg.setdefault("tool_calls", []).append({k: tc[k] for k in ("id", "type", "function")})
    if reasoning:
        msg["reasoning_content"] = reasoning
    return msg


def _handler(server: FakeLLMServer):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def _json(self, status, obj, retry_after=None):
            raw = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            if retry_after is not None:
                self.send_header("Retry-After", str(retry_after))
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):  # noqa: N802
            self._json(*server.get(self.path), retry_after=2 if server.loading() else None)

        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                body = {}
            if server.loading():
                self._json(503, server.get("/health")[1], retry_after=2)
                return
            if not self.path.split("?", 1)[0].rstrip("/").endswith("/chat/completions"):
                self._json(404, {"error": {"message": f"no route {self.path}"}})
                return
            with server.lock:
                server.requests.append(body)
            fmt = body.get("response_format")
            if fmt and str(body.get("model") or "") in server.no_structured:
                self._json(400, {"error": {"message": "structured output is off", "type": "invalid_request_error",
                                           "code": "response_format_not_supported"}})
                return
            with server._gate:
                with server.lock:
                    server.busy += 1
                try:
                    self._complete(body)
                finally:
                    with server.lock:
                        server.busy -= 1

        def _complete(self, body):
            model = str(body.get("model") or server.models[0])
            call, payloads = server.answer(body)
            chunks, error = _wire(server, model, payloads)
            if error is not None:
                status = int(error.get("status") or 500)
                if server.flavour == "ninfer" and status == 429:
                    self._json(429, {"error": {"message": str(error.get("error") or "server overloaded"),
                                               "type": "rate_limit_error", "code": "server_overloaded"}},
                               retry_after=1)
                    return
                self._json(status, {"error": {"message": str(error.get("error") or "model error"), "code": status}})
                return
            prompt_n = _approx_tokens(json.dumps(call.messages))
            text = "".join((c["choices"][0]["delta"].get("content") or "") for c in chunks)
            predicted_n = _approx_tokens(text) if text else 1
            if server.prefill_tps:
                time.sleep(prompt_n / server.prefill_tps)
            if server.flavour == "llamacpp":
                chunks[-1]["timings"] = server.timings(prompt_n, predicted_n)
            if not body.get("stream"):
                if server.decode_tps:
                    time.sleep(predicted_n / server.decode_tps)
                out = {"id": "fake", "object": "chat.completion", "created": int(time.time()), "model": model,
                       "choices": [{"index": 0, "message": _message(chunks),
                                    "finish_reason": chunks[-1]["choices"][0]["finish_reason"]}],
                       "usage": chunks[-1].get("usage") or {"prompt_tokens": prompt_n, "completion_tokens": predicted_n,
                                                            "total_tokens": prompt_n + predicted_n}}
                if "timings" in chunks[-1]:
                    out["timings"] = chunks[-1]["timings"]
                self._json(200, out)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            per_chunk = (predicted_n / max(1, len(chunks)) / server.decode_tps) if server.decode_tps else 0
            try:
                if server.flavour == "ninfer":
                    self.wfile.write(b": keep-alive\n\n")
                for chunk in chunks:
                    if per_chunk:
                        time.sleep(per_chunk)
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                    self.wfile.flush()
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass

    return Handler


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Scripted OpenAI-compatible fake model server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--flavour", choices=FLAVOURS, default="openai")
    parser.add_argument("--model", action="append", help="model id (repeat for more)")
    parser.add_argument("--reply", default="Done.", help="answer when the steps run out")
    parser.add_argument("--steps", help="JSON file: list of steps")
    parser.add_argument("--prefill-tps", type=float, default=0.0)
    parser.add_argument("--decode-tps", type=float, default=0.0)
    parser.add_argument("--slots", type=int, default=4)
    parser.add_argument("--no-internal", action="store_true", help="no default answers for app side calls")
    args = parser.parse_args(argv)
    steps = []
    if args.steps:
        with open(args.steps, encoding="utf-8") as fh:
            steps = steps_from_json(json.load(fh))
    server = FakeLLMServer(Script(*steps, default=as_step(args.reply)), models=args.model or [DEFAULT_MODEL],
                           flavour=args.flavour, prefill_tps=args.prefill_tps, decode_tps=args.decode_tps,
                           slots=args.slots, internal=not args.no_internal, host=args.host, port=args.port).start()
    print(server.url, flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
