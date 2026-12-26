"""The block look part catalogue as the look editor and saved looks use it.

Thin layer over ``looks`` (the blocks' modular look vocabulary): ``catalogue`` (+ ``kind_key`` per slot:
motion parts are named by ``effect``, the rest by ``kind``), ``check`` (resolver errors), ``surprise``
(``random_look``: the guard limits apply on resolve) and ``variations`` (same mix with another seed, or one slot
swapped for another part of its catalogue) for the editor's variations strip.
"""
from __future__ import annotations

import copy
import random
from typing import Any, Dict, List, Optional


def _L():
    from src.gallery.visuals import looks as L
    return L


def _kind_key(slot: str) -> str:
    return "effect" if slot == "motion" else "kind"


def catalogue() -> Dict[str, Any]:
    cat = copy.deepcopy(_L().part_catalogue())
    for slot, spec in (cat.get("slots") or {}).items():
        spec.setdefault("kind_key", _kind_key(slot))
    return cat


def slot_names() -> List[str]:
    return list((_L().part_catalogue().get("slots") or {}))


def check(parts: Any) -> List[str]:
    """Errors naming valid slots / kinds / params (the resolver's own messages, prefixed parts.)."""
    if not isinstance(parts, dict):
        return ["parts: an object {base, slot: part, ...}"]
    errs: List[str] = []
    _L().resolve_look(copy.deepcopy(parts), errs)
    return [("parts" + e[4:]) if e.startswith("look") else "parts: " + e for e in errs]


def surprise(seed: Optional[int] = None, base: Optional[str] = None, checks: Any = None) -> Dict[str, Any]:
    """A random mix inside the catalogue's ranges; the design checks switched on keep it readable when it renders
    (``checks`` = the editor's switches: kept in the mix, and passed to ``random_look`` when it takes them)."""
    import inspect
    seed = random.randrange(1, 1_000_000_000) if seed is None else int(seed)
    fn = _L().random_look
    if checks is not None and "checks" in inspect.signature(fn).parameters:
        mix = fn(seed, base, checks=checks)
    else:
        mix = fn(seed, base)
    if checks is not None:
        mix["checks"] = checks
    return mix


def _random_part(rng: random.Random, slot: str, spec: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    kinds = list(spec.get("parts") or {})
    if not kinds:
        return None
    return {spec.get("kind_key") or _kind_key(slot): rng.choice(kinds)}


def variations(parts: Dict[str, Any], count: int = 6, seed: int = 0) -> List[Dict[str, Any]]:
    """[{parts, changed}]: every other one a new seed (same mix, other random details), the rest one slot
    swapped (a new part kind; a list slot gains or loses one; a per-role slot changes one role)."""
    cat = catalogue()
    slots = {s: v for s, v in cat["slots"].items() if v.get("parts")}
    rng = random.Random(seed)
    out: List[Dict[str, Any]] = []
    tries = 0
    while len(out) < count and tries < count * 6:
        tries += 1
        p = copy.deepcopy(parts or {})
        if len(out) % 2 == 0:
            p["seed"] = rng.randint(1, 1_000_000)
            label = f"Seed {p['seed']}"
        else:
            slot = rng.choice(list(slots))
            spec = slots[slot]
            part = _random_part(rng, slot, spec)
            if part is None:
                continue
            name = spec["parts"][next(iter(part.values()))].get("label") or next(iter(part.values()))
            roles = [r for r in (spec.get("roles") or []) if r != "default"]
            if spec.get("multi") and not roles:
                cur = list(p.get(slot) or [])
                if cur and (len(cur) >= (spec.get("max") or 3) or rng.random() < 0.35):
                    gone = cur.pop(rng.randrange(len(cur)))
                    label = f"{spec['label']}: without {gone.get('kind')}"
                else:
                    cur.append(part)
                    label = f"{spec['label']}: + {name}"
                p[slot] = cur
            elif roles:
                role = rng.choice(roles[:2])
                cur = dict(p.get(slot) or {})
                if spec.get("multi"):
                    cur[role] = [part]
                else:
                    cur[role] = {**(cur.get(role) or {}), **part}
                p[slot] = cur
                label = f"{spec['label']} ({role}): {name}"
            else:
                p[slot] = part
                label = f"{spec['label']}: {name}"
        if p != parts and all(p != o["parts"] for o in out) and not check(p):
            out.append({"parts": p, "changed": label})
    return out
