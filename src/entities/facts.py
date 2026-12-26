"""Fact ids and fact remove / edit / move, alias remove (entity_facts, Entities window).

A fact id is ``f`` + the first hex chars of the sha1 of its text (case and spacing folded): stable while the
text stays, shown by ``get`` so the model addresses a fact exactly. Each change writes the entity page (one
vault write, so a vault-job Undo puts it back), a History row with the reason (``provenance.log_fact``) and
closes pending questions about the old fact as stale.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

from src.constants import ENTITY_FACT_ID_CHARS, ENTITY_FACTS_MAX, ENTITY_TEXT_MAX_CHARS
from src.entities import store as es


def _fold(text: Any) -> str:
    return " ".join(str(text or "").casefold().split())


def _text(fact: Any) -> str:
    return str(fact.get("text") or "") if isinstance(fact, dict) else str(fact or "")


def fact_id(fact: Any) -> str:
    return "f" + hashlib.sha1(_fold(_text(fact)).encode("utf-8")).hexdigest()[:ENTITY_FACT_ID_CHARS]


def with_ids(facts: Any) -> List[Dict[str, Any]]:
    """Facts with their ``id`` (read side: get, Entities window)."""
    return [dict(f, id=fact_id(f)) for f in facts or [] if isinstance(f, dict) and _text(f).strip()]


def listing(entity: Dict[str, Any]) -> str:
    facts = [f for f in entity.get("facts") or [] if _text(f).strip()]
    if not facts:
        return f"{entity.get('name') or 'it'} has no facts"
    return f"facts of {entity.get('name') or 'it'}: " + "; ".join(
        f"[fact={fact_id(f)}] {_text(f)[:100]}" for f in facts)


def find(entity: Dict[str, Any], ref: Any, *, index: Optional[int] = None) -> int:
    """Index of the fact ``ref`` names (its id, or its exact text); ``index`` given: that one, ``ref`` = the
    text the caller saw (else FactMismatch)."""
    facts = list(entity.get("facts") or [])
    if index is not None:
        if not 0 <= int(index) < len(facts):
            raise es.EntityError("fact not found")
        if ref is not None and _fold(_text(facts[int(index)])) != _fold(ref):
            raise es.FactMismatch("that fact changed; reload the entity and try again")
        return int(index)
    raw = " ".join(str(ref or "").split())
    if not raw:
        raise es.EntityError("fact is required: its id from get ([fact=...]) or its exact text")
    bare = raw.strip("[]").strip()
    if bare.lower().startswith("fact="):
        bare = bare[5:].strip()
    for i, f in enumerate(facts):
        if fact_id(f) == bare.lower():
            return i
    for i, f in enumerate(facts):
        if _fold(_text(f)) == _fold(raw):
            return i
    raise es.EntityError(f"fact not found: '{raw[:120]}'; {listing(entity)}")


def _write(owner: Any, entity_id: str, change, source: str) -> Dict[str, Any]:
    return es._edit(owner, entity_id, change, source=source)


def remove_fact(owner: Any, entity_id: str, ref: Any, *, index: Optional[int] = None, reason: str = "",
                source: str = "user") -> tuple[Dict[str, Any], Dict[str, Any]]:
    """Drop one fact -> (entity, removed fact)."""
    from src.entities import provenance
    box: Dict[str, Any] = {}

    def change(sess, row, entity, relations):
        facts = list(entity.get("facts") or [])
        gone = facts.pop(find(entity, ref, index=index))
        entity["facts"] = facts
        provenance.log_fact(sess, row.owner or "", row.id, "removed", _text(gone), reason=reason, fallback=source)
        provenance.sweep_fact_checks(sess, row.id, entity.get("name") or "", [_text(gone)])
        box["fact"] = gone
    return _write(owner, entity_id, change, source), box["fact"]


def edit_fact(owner: Any, entity_id: str, ref: Any, new: Any, *, index: Optional[int] = None, reason: str = "",
              source: str = "user") -> tuple[Dict[str, Any], Dict[str, Any]]:
    """Correct one fact's text in place -> (entity, old fact). Dated today; its place in the list kept."""
    from src.entities import provenance
    text = " ".join(str(new or "").split())[:ENTITY_TEXT_MAX_CHARS]
    if not text:
        raise es.EntityError("new is required: the corrected fact, one line")
    box: Dict[str, Any] = {}

    def change(sess, row, entity, relations):
        facts = list(entity.get("facts") or [])
        i = find(entity, ref, index=index)
        old = facts[i]
        if _fold(_text(old)) == _fold(text):
            raise es.EntityError("the new text is the same as the fact")
        twin = next((f for j, f in enumerate(facts) if j != i and _fold(_text(f)) == _fold(text)), None)
        if twin is not None:
            raise es.EntityError(f"{entity.get('name')} already states that as [fact={fact_id(twin)}]; "
                                 f"remove_fact [fact={fact_id(old)}] instead")
        fact = {k: v for k, v in (old if isinstance(old, dict) else {}).items() if k not in ("text", "at", "id")}
        facts[i] = {**fact, "text": text, "source": str(source or "user")[:80], "at": es._iso(es._now())}
        entity["facts"] = facts
        provenance.log_fact(sess, row.owner or "", row.id, "changed", _text(old), other=text, reason=reason,
                            fallback=source)
        provenance.sweep_fact_checks(sess, row.id, entity.get("name") or "", [_text(old)])
        box["fact"] = old
    return _write(owner, entity_id, change, source), box["fact"]


def set_date(owner: Any, entity_id: str, ref: Any, meta: Dict[str, Any], *, index: Optional[int] = None,
             reason: str = "", source: str = "user") -> tuple[Dict[str, Any], Dict[str, Any]]:
    """Set / clear one fact's structured date (date_facts.clean_meta; {} clears) -> (entity, fact). The entity_date
    trigger follows: a new date reschedules, a cleared one cancels."""
    from src.entities import provenance
    box: Dict[str, Any] = {}

    def change(sess, row, entity, relations):
        facts = list(entity.get("facts") or [])
        i = find(entity, ref, index=index)
        old = facts[i] if isinstance(facts[i], dict) else {"text": _text(facts[i])}
        fact = {k: v for k, v in old.items() if k not in ("date", "date_kind", "repeat", "id")}
        fact.update(meta)
        if {k: old.get(k) for k in ("date", "date_kind", "repeat")} == {k: fact.get(k) for k in ("date", "date_kind", "repeat")}:
            box["fact"] = old
            return False
        facts[i] = fact
        entity["facts"] = facts
        provenance.log_fact(sess, row.owner or "", row.id, "dated", _text(old),
                            other=" ".join(str(meta.get(k) or "") for k in ("date", "date_kind", "repeat")).strip()
                            or "no date", reason=reason, fallback=source)
        box["fact"] = fact
    return _write(owner, entity_id, change, source), box["fact"]


def resolve_entity(owner: Any, ref: Any) -> str:
    """Entity id from an id or a unique name (move_fact ``to``)."""
    raw = str(ref or "").strip().strip("[]").strip()
    if raw.lower().startswith("id="):
        raw = raw[3:].strip()
    if not raw:
        raise es.EntityError("to is required: the other entity's id or name")
    try:
        return es.get_entity(owner, raw)["id"]
    except es.EntityError:
        pass
    hits = es.find_by_name(owner, raw.removeprefix("[[").removesuffix("]]"))
    if len(hits) == 1:
        return hits[0]["id"]
    if hits:
        raise es.EntityError(f"several entities are named '{raw}': "
                             + "; ".join(f"{e['kind']} [id={e['id']}]" for e in hits[:8]) + "; pass the id as to")
    raise es.EntityError(f"no entity '{raw}' (search for its id). A fact about the user belongs on their own "
                         "page: move_fact with to=me (the user confirms on a card)")


def move_fact(owner: Any, entity_id: str, ref: Any, to: Any, *, reason: str = "",
              source: str = "user") -> Dict[str, Any]:
    """Move a misfiled fact to entity ``to`` (as-of date and source kept); the target already stating it: only
    removed here. -> {entity, target, fact, already}."""
    from src.entities import provenance
    src = es.get_entity(owner, entity_id)
    fact = dict(src["facts"][find(src, ref)])
    target_id = resolve_entity(owner, to)
    if target_id == src["id"]:
        raise es.EntityError("to is this same entity")
    similar = str(source or "user") not in es._HUMAN_FACT_SOURCES
    box: Dict[str, Any] = {"already": False}

    def add(sess, row, entity, relations):
        facts = list(entity.get("facts") or [])
        if es.fact_known(_text(fact), [f for f in facts if isinstance(f, dict)], similar=similar):
            box["already"] = True
            return False
        facts.append({k: v for k, v in fact.items() if k != "id"})
        entity["facts"] = facts[-ENTITY_FACTS_MAX:]
        provenance.log_fact(sess, row.owner or "", row.id, "moved_in", _text(fact), other=src["name"],
                            reason=reason, fallback=source)
    target = _write(owner, target_id, add, source)

    def drop(sess, row, entity, relations):
        facts = list(entity.get("facts") or [])
        i = find(entity, fact_id(fact))
        del facts[i]
        entity["facts"] = facts
        provenance.log_fact(sess, row.owner or "", row.id, "dropped" if box["already"] else "moved", _text(fact),
                            other=target["name"], reason=reason, fallback=source)
        provenance.sweep_fact_checks(sess, row.id, entity.get("name") or "", [_text(fact)])
    entity = _write(owner, src["id"], drop, source)
    return {"entity": entity, "target": target, "fact": fact, "already": box["already"]}


def user_page_target(owner: Any, to: Any) -> bool:
    """``to`` names the user's own page: ``me``, its title or its path ``Profile/<user>.md``."""
    from src.constants import ENTITY_FACT_USER_TARGET
    from src.vault import library
    raw = _fold(str(to or "").strip().strip("[]").strip())
    if not raw:
        return False
    rel = library.user_rel(owner)
    title = rel.rsplit("/", 1)[-1][:-3]
    return raw in {ENTITY_FACT_USER_TARGET, _fold(rel), _fold(rel[:-3]), _fold(title)}


def move_fact_to_user(owner: Any, entity_id: str, ref: Any, *, reason: str = "",
                      source: str = "user") -> Dict[str, Any]:
    """Move a fact to the user page's ``## Facts`` (only after the user's Yes on the approval card). The line
    keeps its source / date marker; the page keeps its trust level. -> {entity, path, title, fact, already}."""
    from src.constants import ENTITY_FACT_USER_HEADING
    from src.entities import provenance, vault_entities as ve
    from src.vault import editor as vault_editor, history as vault_history, library, store as vs
    from src.vault import trust as vault_trust
    src = es.get_entity(owner, entity_id)
    fact = dict(src["facts"][find(src, ref)])
    page = library.ensure_pages(owner).get(library.USER)
    if page is None:
        raise es.EntityError("the wiki is off; the user page lives there")
    path = vs.confine(vs.owner_root(owner or None), page["path"])
    data = path.read_bytes()
    _fm, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
    want = _fold(_text(fact))
    already = any(_fold(ve._AS_OF.sub("", ln.split("<!--")[0].lstrip("-*+ ").strip())) == want
                  for ln in body.splitlines() if ln.strip())
    title = page.get("title") or page["path"].rsplit("/", 1)[-1][:-3]
    if not already:
        level = vault_trust.level_of_path(owner or None, page["path"])
        level = None if level == vault_trust.UNKNOWN else level
        cur = vault_history.current()
        with vault_history.actor(cur.get("author") or "agent", session=cur.get("session"), job=cur.get("job"),
                                 reason="move fact", trust=level):
            vault_editor.save_page(owner or None, page["path"], base_hash=vs._hash(data), view=False,
                                   body=library.add_to_section(body, ve.fact_line(fact), ENTITY_FACT_USER_HEADING))

    def drop(sess, row, entity, relations):
        facts = list(entity.get("facts") or [])
        del facts[find(entity, fact_id(fact))]
        entity["facts"] = facts
        provenance.log_fact(sess, row.owner or "", row.id, "dropped" if already else "moved", _text(fact),
                            other=title, reason=reason, fallback=source)
        provenance.sweep_fact_checks(sess, row.id, entity.get("name") or "", [_text(fact)])
    entity = _write(owner, src["id"], drop, source)
    return {"entity": entity, "path": page["path"], "title": title, "fact": fact, "already": already}


def user_move_reason(owner: Any, content: Any) -> str:
    """Approval card text for ``entity_facts`` move_fact to the user page, or '' (not such a call)."""
    import json
    try:
        args = json.loads(content) if isinstance(content, str) else dict(content or {})
    except (TypeError, ValueError):
        return ""
    from src.entities.tool_args import entity_action
    if not isinstance(args, dict) or entity_action("entity_facts", args) != "move_fact":
        return ""
    to = args.get("to") or args.get("to_id") or args.get("to_name")
    if not user_page_target(owner, to):
        return ""
    from src.vault import library
    text = ""
    try:
        from src.tools.impl.entities import _pick_id
        entity = es.get_entity(owner, _pick_id(owner, args))
        ref = args.get("fact") if args.get("fact") not in (None, "") else args.get("fact_id")
        hit = entity["facts"][find(entity, ref)]
        text = f" \"{_text(hit)[:200]}\" from {entity.get('name')}"
    except Exception:
        pass
    return (f"Moves a fact{text} to your own page {library.user_rel(owner)}, which the assistant treats as "
            "your own words. Moved only on your Yes; Undo puts it back.")


def remove_alias(owner: Any, entity_id: str, alias: Any, *, source: str = "user") -> tuple[Dict[str, Any], str]:
    """Drop one alias (case and spacing folded) -> (entity, removed alias)."""
    current = es.get_entity(owner, entity_id)
    aliases = list(current.get("aliases") or [])
    want = _fold(alias)
    if not want:
        raise es.EntityError("alias is required")
    at = next((i for i, a in enumerate(aliases) if _fold(a) == want), None)
    if at is None:
        listed = ", ".join(aliases) if aliases else "none"
        raise es.EntityError(f"alias not found: '{str(alias)[:80]}'; aliases of {current['name']}: {listed}")
    hit = aliases.pop(at)
    entity = es.update_entity(owner, entity_id, {"aliases": aliases}, source=source)
    return entity, hit
