"""Agent loop drive helpers: collect a stream, parse events, stub settings/MCP/RAG."""

import asyncio
import json

import src.agent.loop as al
from src.trust.capabilities import ToolGateDecision


def _collect(gen):
    async def _run():
        return [c async for c in gen]
    return asyncio.run(_run())


def _types(chunks):
    out = []
    for c in chunks:
        if c.startswith("data: ") and not c.startswith("data: [DONE]"):
            try:
                out.append(json.loads(c[6:]))
            except Exception:
                pass
    return out


def _patch_common(monkeypatch):
    monkeypatch.setattr(al, "get_setting", lambda key, default=None: default, raising=False)
    from tests.helpers.settings_override import override as override_settings
    override_settings(monkeypatch)
    monkeypatch.setattr(al, "get_mcp_manager", lambda: None, raising=False)
    monkeypatch.setattr(al, "estimate_tokens", lambda *a, **k: 10, raising=False)
    import src.agent.context.compactor as context_compactor
    monkeypatch.setattr(context_compactor, "get_context_length", lambda *a, **k: 128_000)
    import src.models.context as model_context

    def _offline_context_probe(_endpoint_url, model):
        known = model_context._lookup_known(model)
        return (known, True) if known else (model_context.DEFAULT_CONTEXT, False)
    monkeypatch.setattr(model_context, "_query_context_length", _offline_context_probe)
    async def _unconfigured_direct_provider(*args, **kwargs):
        raise RuntimeError("No direct-provider completion configured in this fixture")
        yield
    monkeypatch.setattr(al, "stream_llm", _unconfigured_direct_provider)
    monkeypatch.setattr(al, "tool_result_should_arm_gate", lambda *a, **k: False, raising=False)
    monkeypatch.setattr(
        al.ToolRunSecurityContext,
        "decision_for",
        lambda self, *a, **k: ToolGateDecision(True),
        raising=False,
    )

    async def _fake_exec(block, *a, **k):
        return (block.tool_type, {"output": "ok", "exit_code": 0})
    monkeypatch.setattr(al, "execute_tool_block", _fake_exec, raising=False)
