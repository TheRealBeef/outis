"""A Tidy marks an item as looked at only once its planned change is settled."""
import asyncio
import types

from tests.organise._harvest_helpers import db, settings  # noqa: F401

from src.data import housekeeping_runs as hr
from src.organise import cards, cluster, core, perspectives as op


def test_a_planned_change_cut_off_by_the_time_limit_is_applied_next_run(db, monkeypatch):
    items = [{"id": f"wiki:{i}", "hash": f"h{i}", "title": f"P{i}", "path": f"A/P{i}.md", "folder": "A", "area": "wiki",
              "trust": "user", "updated": 0} for i in range(2)]
    group = types.SimpleNamespace(id="c1", name="c", cards=[c["id"] for c in items])
    planned, applied, late = [], [], [True]

    async def nothing(*_a, **_k):
        return {}

    async def no_ops(*_a, **_k):
        return []

    async def plan(*_a, **_k):
        planned.append(1)
        return [{"op": "rewrite", "targets": ["wiki:0"], "args": {}, "trust": "trusted", "base_hash": {}}], []

    async def execute(ctx, change, *_a, **_k):
        if late[0]:
            ctx.budget.started -= 100
            return await ctx.wi_call()("rewrite", [{"role": "user", "content": "x"}], 10)
        applied.append(change["targets"])
        return core._Done()

    monkeypatch.setattr(cards, "refresh_outdated", nothing)
    monkeypatch.setattr(cards, "cards", lambda *_a, **_k: [dict(c) for c in items])
    monkeypatch.setattr(cluster, "cluster_cards", lambda _c: types.SimpleNamespace(clusters=[group]))
    monkeypatch.setattr(cluster, "duplicate_candidates", lambda _r: [])
    for name, fake in (("_global", nothing), ("_local", plan), ("_boundary", no_ops), ("_execute", execute),
                       ("_folders_text", lambda *_a: ""), ("_write_indexes", lambda *_a: 0)):
        monkeypatch.setattr(core, name, fake)

    def tidy():
        return asyncio.run(core._run("wiki", "alice", None, None, hr.new_record("organise"), model_call=nothing,
                                     synth_call=nothing, embedder=None, preset_manager=None, progress=None, now=None,
                                     seed=1, budget=op.Budget(None, seconds=50), review=False))

    assert tidy()["skipped"] == 1
    late[0] = False
    assert tidy()["applied"] == 1 and applied == [["wiki:0"]]
    assert len(planned) == 1
    assert tidy()["resting"] == 1
