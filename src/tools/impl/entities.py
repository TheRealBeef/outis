"""Entity tools: ``resolve_entity``, ``find_entities``, ``change_entity``, ``entity_facts``, ``link_entities``.

Shown text marked by provenance; agent writes record run taint.
"""
import asyncio
from typing import Dict, Optional

from src.constants import ENTITY_EMAIL_HISTORY_TIMEOUT_S
from src.tools.utils import invalid_args, tool_args, tool_ok

_CARD_KEYS = ("name", "kind", "aliases", "summary", "context_words", "emails", "phones",
              "address", "birthday", "org", "title", "notes", "status", "fields")


def _untrusted(output: str) -> Dict:
    return tool_ok(output, trust="untrusted")


def _own(output: str) -> Dict:
    """App-made text over the owner's records (confirmations, ids, empty results)."""
    return tool_ok(output, trust="own")


_UNKNOWN_SOURCES = frozenset({"agent", "system", "restored"})


def _agent_source() -> str:
    """Agent write source; no bound run fails closed."""
    from src.constants import ENTITY_AGENT_OUTSIDE_SOURCE, ENTITY_CLEAN_SOURCE_PREFIX
    try:
        from src.vault import trust as vault_trust
        if vault_trust.run_taint() is False:
            return ENTITY_CLEAN_SOURCE_PREFIX + "agent"
    except Exception:
        pass
    return ENTITY_AGENT_OUTSIDE_SOURCE


def _shown(output: str, entities: list, *, relations: bool = False) -> Dict:
    """Provenance of shown entity text. Fails closed (untrusted)."""
    try:
        from src.entities.context import _arms_gate, trusted_source
        shown = [dict(e, _shown_relations=(e.get("relations") or []) if relations else []) for e in entities]
        if not _arms_gate(shown):
            return _own(output)
        sources = []
        for e in shown:
            sources += [e.get("origin"), e.get("text_source") or e.get("origin")]
            sources += [f.get("source") for f in (e.get("facts") or []) if isinstance(f, dict)]
            for rel in e["_shown_relations"]:
                sources += [rel.get("source"), rel.get("other_origin"), rel.get("other_text_source")]
        outside = any(not trusted_source(src) and str(src or "") not in _UNKNOWN_SOURCES for src in sources)
    except Exception:
        outside = True
    if outside:
        return _untrusted(output)
    return tool_ok(output, trust="neutral")


def _birthday_text(raw: str) -> str:
    """Birthday, plus age when year known."""
    from src.data.bulk_tidy import parse_month_day
    md = parse_month_day(str(raw))
    if not md or not md[2]:
        return str(raw)
    from core.timefmt import user_today
    today = user_today()
    month, day, year = md
    age = today.year - year - ((today.month, today.day) < (month, day))
    return f"{raw} (age {age})" if age >= 0 else str(raw)


def _line(e: dict, *, detail: bool = False) -> str:
    from src.entities import vault_entities as ve
    bits = [e["kind"]]
    if e.get("summary"):
        bits.append(e["summary"])
    elif e.get("title") or e.get("org"):
        bits.append(" at ".join(x for x in (e.get("title"), e.get("org")) if x))
    if e.get("status") == "new":
        bits.append("new, not reviewed")
    head = f"- {e['name']} ({'; '.join(bits)})"
    if e.get("emails"):
        head += " <" + ", ".join(e["emails"]) + ">"
    head += f"  [id={e['id']}]"
    page = str(e.get("page_path") or "")
    if page and page.rsplit("/", 1)[-1].removesuffix(".md").casefold() != str(e.get("name") or "").casefold():
        head += f"  [page={page}]"
    lines = [head]
    if e.get("phones"):
        lines.append("  Phone: " + ", ".join(e["phones"]))
    if e.get("address"):
        lines.append("  Address: " + e["address"])
    for key, value in (e.get("fields") or {}).items():
        lines.append(f"  {key}: " + (", ".join(value) if isinstance(value, list) else str(value)))
    if detail:
        if e.get("birthday"):
            lines.append("  Birthday: " + _birthday_text(e["birthday"]))
        if e.get("summary") and (e.get("title") or e.get("org")):
            lines.append("  Role: " + " at ".join(x for x in (e.get("title"), e.get("org")) if x))
        if e.get("aliases"):
            lines.append("  Also called: " + ", ".join(e["aliases"]))
        if e.get("context_words"):
            lines.append("  Context: " + ", ".join(e["context_words"]))
        from src.entities.facts import fact_id
        for fact in e.get("facts") or []:
            if isinstance(fact, dict) and fact.get("text"):
                day = ve.as_of(fact.get("at"))
                lines.append("  Fact: " + str(fact["text"]) + (f" (as of {day})" if day else "")
                             + f"  [fact={fact_id(fact)}]")
        if e.get("notes"):
            lines.append("  Notes: " + e["notes"])
        for rel in e.get("relations") or []:
            arrow = "->" if rel["direction"] == "out" else "<-"
            from src.entities.provenance import dates_text
            when = dates_text(rel.get("since"), rel.get("until"))
            when = f" {when}" + ("" if rel.get("current", True) else " (ended)") if when else ""
            lines.append(f"  {rel['type']} {arrow} {rel['other_name']} ({rel['other_kind']}){when}  [relation={rel['id']}]")
        prov = e.get("provenance") or {}
        doubt = [f"{f}" for f, p in (prov.get("fields") or {}).items() if not p.get("confirmed")]
        doubt += [f"{f} {v}" for f, vals in (prov.get("values") or {}).items() for v, p in vals.items()
                  if not p.get("confirmed")]
        names = {r["id"]: f"{r['type']} {r['other_name']}" for r in e.get("relations") or []}
        doubt += [names[i] for i, p in (prov.get("relations") or {}).items() if not p.get("confirmed") and i in names]
        if doubt:
            lines.append("  Unconfirmed (from extraction / assistant; ask before relying): " + "; ".join(doubt))
        for ln in e.get("links") or []:
            lines.append(f"  Linked {ln['target_type']}: {ln['target_id']}  [link={ln['id']}]")
    return "\n".join(lines)


async def do_resolve_entity(content: str, owner: Optional[str] = None) -> Dict:
    """Which entity a name means."""
    import httpx
    from src.entities import resolve as entity_resolve
    from src.tools.impl._common import _INTERNAL_BASE, _internal_headers
    try:
        args = tool_args(content)
    except ValueError as e:
        return invalid_args(str(e))
    name = str(args.get("name") or "").strip()
    if not name:
        return invalid_args("name is required")
    context = str(args.get("context") or "")
    kind = str(args.get("kind") or "").strip().lower() or None
    try:
        result = await asyncio.to_thread(entity_resolve.resolve, owner, name, context, kind=kind)
    except Exception as e:
        return {"error": f"Entity lookup failed: {e}", "exit_code": 1}
    if result["status"] == "winner":
        lines = [f"'{name}' is:", _line(result["winner"], detail=True)]
        others = [c["entity"] for c in result["candidates"][1:4]]
        if others:
            lines.append("Less likely:")
            lines += [_line(o) for o in others]
        return _shown("\n".join(lines), [result["winner"]] + others, relations=True)
    if result["status"] == "ambiguous":
        lines = [f"'{name}' could be several entities; ask the user which one:"]
        shown = [c["entity"] for c in result["candidates"][:6]]
        lines += [_line(e) for e in shown]
        return _shown("\n".join(lines), shown)
    history_note = ""
    if kind in (None, "person"):
        found = []
        try:
            async with httpx.AsyncClient(timeout=ENTITY_EMAIL_HISTORY_TIMEOUT_S) as client:
                resp = await client.get(f"{_INTERNAL_BASE}/api/email/resolve-contact", params={"name": name},
                                        headers=_internal_headers(owner))
            if resp.status_code == 200:
                for c in (resp.json().get("contacts") or [])[:10]:
                    email = (c.get("email") or "").strip().lower()
                    if email:
                        found.append(f"- {c.get('name') or email} <{email}> (email history, not saved)")
            else:
                history_note = f" (email history unavailable: HTTP {resp.status_code})"
        except Exception as e:
            history_note = f" (email history unavailable: {type(e).__name__}: {str(e)[:120]})"
        if found:
            return _untrusted("\n".join([f"No saved entity named '{name}'. From email history:"] + found))
    text = f"No entity found matching '{name}'.{history_note}"
    return tool_ok(text, trust="neutral") if history_note else _own(text)


def _card_from_args(args: dict) -> dict:
    data = {k: args[k] for k in _CARD_KEYS if k in args}
    if "email" in args and "emails" not in args:
        email = str(args.get("email") or "").strip()
        data["emails"] = [email] if email else []
    if "phone" in args and "phones" not in args:
        phone = str(args.get("phone") or "").strip()
        data["phones"] = [phone] if phone else []
    return data


def _by_page(owner, name: str, path: str) -> list:
    """Entities whose page is ``path`` or file name ``name``."""
    from pathlib import PurePosixPath
    from src.entities import store as entity_store
    from src.constants import VAULT_ENTITIES_FOLDER
    want_path = path.replace("\\", "/").strip("/")
    if want_path and not want_path.lower().endswith(".md"):
        want_path += ".md"
    if want_path and "/" not in want_path:
        want_path = f"{VAULT_ENTITIES_FOLDER}/{want_path}"
    stem = " ".join(name.split()).casefold()
    out = []
    for e in entity_store.list_entities(owner):
        page = str(e.get("page_path") or "")
        if (want_path and page.casefold() == want_path.casefold()) or \
                (stem and " ".join(PurePosixPath(page).stem.split()).casefold() == stem):
            out.append(e)
    return out


def _pick_id(owner, args: dict, key: str = "id", name_key: str = "name") -> str:
    from src.entities import store as entity_store
    from src.vault.knowledge import _link_parts
    entity_id = str(args.get(key) or args.get("uid") or "").strip() if key == "id" else str(args.get(key) or "").strip()
    entity_id = entity_id.strip("[]").strip()
    if entity_id.lower().startswith("id="):
        entity_id = entity_id[3:].strip()
    if "/" in entity_id:  # its page's path sent as the id
        page = _by_page(owner, "", _link_parts(entity_id)[0])
        return page[0]["id"] if len(page) == 1 else entity_id
    if entity_id:
        return entity_id
    name = _link_parts(args.get(name_key))[0]
    path = _link_parts(args.get("path") or args.get("page"))[0] if key == "id" else ""
    if name or path:
        matches = entity_store.find_by_name(owner, name) if name and not path else []
        if not matches:
            matches = _by_page(owner, name, path)
        if len(matches) == 1:
            return matches[0]["id"]
        if len(matches) > 1:
            listed = "; ".join(f"{e['kind']}{', new, not reviewed' if e.get('status') == 'new' else ''} "
                               f"at {e.get('page_path') or '?'} [id={e['id']}]" for e in matches[:8])
            raise entity_store.EntityError(f"several entities are named '{name or path}': {listed}; pass id")
    raise entity_store.EntityError(f"{key} is required (find_entities {{\"query\": ...}} finds it, or pass path=Entities/<file>.md)")


def _name_clash(owner, entity: dict) -> str:
    """Note when page name collides."""
    from src.vault import ambiguity as vault_ambiguity
    clash = vault_ambiguity.entity_name_warning(owner, entity)
    return f" Note: {clash}" if clash else ""


_FACT_ACTIONS = ("remove_fact", "edit_fact", "move_fact", "remove_alias")


def _date_given(args: dict) -> bool:
    """The call names a fact date (``date`` "" clears)."""
    return any(args.get(k) is not None for k in ("date", "date_kind", "repeat"))


def _fact_action(owner, action: str, args: dict) -> Dict:
    """remove_fact / edit_fact / move_fact / remove_alias."""
    from src.entities import facts as ef
    entity_id = _pick_id(owner, args)
    ref = args.get("fact") if args.get("fact") not in (None, "") else args.get("fact_id")
    reason = " ".join(str(args.get("reason") or "").split())
    src = _agent_source()
    if action == "remove_alias":
        entity, alias = ef.remove_alias(owner, entity_id, args.get("alias"), source=src)
        left = ", ".join(entity.get("aliases") or []) or "none"
        return _shown(f"Removed alias '{alias}' from {entity['name']} (aliases now: {left}).", [entity])
    if action == "remove_fact":
        entity, gone = ef.remove_fact(owner, entity_id, ref, reason=reason, source=src)
        return _shown(f"Removed from {entity['name']}: {gone.get('text')}",
                      [dict(entity, facts=list(entity.get("facts") or []) + [gone])])
    if action == "edit_fact" and _date_given(args) and not (args.get("new") or args.get("text")):
        from src.entities.date_facts import clean_meta
        try:
            meta = clean_meta(args.get("date"), args.get("date_kind"), args.get("repeat"))
        except ValueError as exc:
            return invalid_args(str(exc))
        entity, fact = ef.set_date(owner, entity_id, ref, meta, reason=reason, source=src)
        when = " ".join(str(meta.get(k)) for k in ("date", "date_kind", "repeat") if meta.get(k)) or "no date"
        return _shown(f"Date of fact on {entity['name']}: {when}  [fact={ef.fact_id(fact)}]", [entity])
    if action == "edit_fact":
        text = args.get("new") or args.get("text")
        entity, old = ef.edit_fact(owner, entity_id, ref, text, reason=reason, source=src)
        if _date_given(args):
            from src.entities.date_facts import clean_meta
            try:
                meta = clean_meta(args.get("date"), args.get("date_kind"), args.get("repeat"))
            except ValueError as exc:
                return invalid_args(str(exc))
            entity, _ = ef.set_date(owner, entity_id, ef.fact_id({"text": text}), meta, reason=reason, source=src)
        new = next((f for f in entity.get("facts") or [] if ef._fold(f.get("text")) == ef._fold(text)), {})
        return _shown(f"Corrected on {entity['name']}: {old.get('text')} -> {new.get('text') or ''}"
                      + (f"  [fact={ef.fact_id(new)}]" if new else ""),
                      [dict(entity, facts=list(entity.get("facts") or []) + [old])])
    to = args.get("to") or args.get("to_id") or args.get("to_name")
    if ef.user_page_target(owner, to):
        out = ef.move_fact_to_user(owner, entity_id, ref, reason=reason, source=src)
        text, ent = out["fact"].get("text"), out["entity"]
        msg = (f"Your page {out['path']} already states it; removed from {ent['name']} only: {text}"
               if out["already"] else f"Moved from {ent['name']} to your page {out['path']}: {text}")
        return _shown(msg, [dict(ent, facts=list(ent.get("facts") or []) + [out["fact"]])])
    out = ef.move_fact(owner, entity_id, ref, to, reason=reason, source=src)
    text, ent, target = out["fact"].get("text"), out["entity"], out["target"]
    msg = (f"{target['name']} already states it; removed from {ent['name']} only: {text}" if out["already"]
           else f"Moved from {ent['name']} to {target['name']}: {text}  [fact={ef.fact_id(out['fact'])}]")
    return _shown(msg, [dict(ent, facts=list(ent.get("facts") or []) + [out["fact"]]), target])


def _meter_lines(owner, entity_id) -> str:
    """"  Meter ..." lines of an entity (get)."""
    if not entity_id:
        return ""
    from src.entities import meters
    try:
        rows = meters.list_meters(owner, entity_id)
    except Exception:
        return ""
    return "".join("\n  " + meters.line(m) for m in rows)


def _meter_action(owner, args: dict) -> Dict:
    """Action ``meter``: reading / new meter / rule / serviced in one call."""
    from src.entities import meters
    entity_id = _pick_id(owner, args)
    spec = args.get("meter")
    if isinstance(spec, str):
        spec = {"name": spec}
    if not isinstance(spec, dict) or not str(spec.get("name") or "").strip():
        return invalid_args("meter needs {name, value?, unit?, every?, margin?, serviced?}")
    if spec.get("serviced") is not None and not isinstance(spec.get("serviced"), bool):
        return invalid_args("meter.serviced must be true or false")
    try:
        found = meters.find(owner, entity_id, spec["name"])
        made = found is None
        if made:
            every = spec.get("every") or None
            m = meters.create_meter(owner, entity_id, name=spec["name"], unit=spec.get("unit") or "",
                                    value=spec.get("value"), every=every, margin=spec.get("margin"),
                                    source="agent", note=spec.get("note") or "")
        else:
            m = found
            rule = {k: (spec[k] or None) if k == "every" else spec[k]
                    for k in ("unit", "every", "margin") if spec.get(k) is not None}
            if rule:
                m = meters.update_meter(owner, m["id"], **rule)
            if spec.get("value") is not None and not spec.get("serviced"):
                m = meters.record(owner, m["id"], spec["value"], source="agent", note=spec.get("note") or "")
        if spec.get("serviced"):
            m = meters.serviced(owner, m["id"], value=spec.get("value"), source="agent", note=spec.get("note") or "")
    except meters.MeterError as exc:
        return invalid_args(str(exc))
    return _own(("Added " if made else "Saved ") + meters.line(m))


def _tool(action: str) -> str:
    from src.entities.tool_args import tool_of
    return tool_of(action) or "change_entity"


def _undoable(owner, action: str, args: dict) -> Dict:
    """One call's page writes as a vault job -> Undo (chat card, Activity, undo=<run id>)."""
    from src.data import bulk_tidy
    from src.tools import list_forms
    run_id = bulk_tidy._new_run_id()
    with bulk_tidy._vault_run(run_id, f"entity {action}"):
        out = _run(owner, action, args)
    if list_forms.ok(out):
        label = " ".join(str(out.get("output") or "").split())[:120]
        undo = list_forms.single_undo(_tool(action), action, label, [], owner=owner, run_id=run_id,
                                      vault_job=True)
        if undo:
            out["output"] += "\n" + undo.pop("undo_hint")
            out.update(undo)
    return out


def _run(owner, action: str, args: dict) -> Dict:
    from src.entities import store as es
    if action in ("list", "search", "find"):
        query = str(args.get("query") or args.get("name") or args.get("email") or "").strip()
        rows = es.list_entities(owner, kind=args.get("kind") or None, status=args.get("status") or None,
                                q=query or None)
        if not rows:
            return _own("No entities.")
        try:
            limit = max(0, int(args.get("limit") or 0))
        except (TypeError, ValueError):
            limit = 0
        shown = rows[:limit] if limit else rows
        head = (f"Showing {len(shown)} of {len(rows)} entities (limit=0 lists all):" if len(shown) < len(rows)
                else f"{len(rows)} entities:")
        lines = [head] + [_line(e) for e in shown]
        return _shown("\n".join(lines), shown)

    if action in ("get", "view"):
        entity = es.get_entity(owner, _pick_id(owner, args), with_graph=True)
        from src.vault import uses as knowledge_uses
        knowledge_uses.on_entity_read((entity or {}).get("id"))
        text = _line(entity, detail=True)
        text += _meter_lines(owner, (entity or {}).get("id"))
        from src.vault import library
        from src.entities.context import trusted_source
        rules = library.entity_rules(entity or {}, trusted=trusted_source((entity or {}).get("text_source")
                                                                         or (entity or {}).get("origin")))
        if rules:
            text += ("\n  Rules for " + str((entity or {}).get("name") or "it")
                     + " (the user's; follow them while working on it):\n" + "\n".join("  " + r for r in rules))
        return _shown(text, [entity], relations=True)

    if action == "add":
        data = _card_from_args(args)
        name = str(data.get("name") or "").strip()
        emails = es._clean_list(data.get("emails"))
        phones = es._clean_list(data.get("phones"))
        if not name and emails:
            data["name"] = emails[0].split("@")[0]
        if not str(data.get("name") or "").strip():
            return invalid_args("name is required for add")
        from src.constants import ENTITY_KINDS
        kind = str(data.get("kind") or "person").strip().lower()
        if kind not in ENTITY_KINDS:
            return invalid_args(f"kind {kind}: entity kinds are {'|'.join(ENTITY_KINDS)}; a general thing, work or "
                                "topic is a wiki page (write_wiki); a project has its page in its "
                                "wiki folder <Category>/<Project>/ (manage_project); an event goes in the calendar.")
        # saved email/phone wins
        same = es.find_person_by_card(owner, emails, phones)
        if same is not None:
            return _shown(f"Already saved: {same['name']}  [id={same['id']}]", [same])
        entity = es.create_entity(owner, data, origin=_agent_source())
        from src.entities.extraction import is_feature_name
        note = ("\nNote: '" + entity["name"] + "' is also the name of an Outis feature; entities are the "
                "user's own people and organisations. If this is about the app, "
                "delete it (change_entity action=delete).") if is_feature_name(entity["name"]) else ""
        return _shown(f"Added {entity['kind']} {entity['name']}  [id={entity['id']}]"
                      + _name_clash(owner, entity) + note, [entity])

    if action in ("update", "edit"):
        entity_id = _pick_id(owner, args)
        data = _card_from_args(args)
        if "status" in data:
            data["status"] = str(data.get("status") or "").strip().lower()
            if data["status"] == "archived":
                return invalid_args("To archive an entity use change_entity {\"action\": \"archive\", \"id\": ...}.")
        if not data:
            return invalid_args("Provide the fields to change (name, emails, phones, address, summary, ...)")
        entity = es.update_entity(owner, entity_id, data, source=_agent_source())
        return _shown(f"Updated {entity['name']}  [id={entity['id']}]"
                      + (_name_clash(owner, entity) if "name" in data else ""), [entity])

    if action == "archive":
        entity = es.archive_entity(owner, _pick_id(owner, args))
        return _shown(f"Archived {entity['name']} (restorable from the Entities panel).", [entity])

    if action == "delete":
        entity_id = _pick_id(owner, args)
        gone = es.get_entity(owner, entity_id)
        es.delete_entity(owner, entity_id)
        return _shown(f"Moved {gone['name']} to Trash (restorable from Trash).", [gone])

    if action == "add_fact":
        meta = None
        if _date_given(args):
            from src.entities.date_facts import clean_meta
            try:
                meta = clean_meta(args.get("date"), args.get("date_kind"), args.get("repeat"))
            except ValueError as exc:
                return invalid_args(str(exc))
        entity = es.add_fact(owner, _pick_id(owner, args), str(args.get("fact") or args.get("text") or ""),
                             source=_agent_source(), date_meta=meta)
        return _shown(f"Fact saved on {entity['name']}.", [entity])

    if action == "meter":
        return _meter_action(owner, args)

    if action == "add_alias":
        entity = es.add_alias(owner, _pick_id(owner, args), str(args.get("alias") or ""), source=_agent_source())
        return _shown(f"{entity['name']} is also called: {', '.join(entity['aliases'])}.", [entity])

    if action in _FACT_ACTIONS:
        return _fact_action(owner, action, args)

    if action == "link":
        entity_id = _pick_id(owner, args)
        ln = es.link(owner, entity_id, args.get("target_type"), args.get("target_id"), args.get("note") or "")
        out = _own(f"Linked {ln['target_type']} {ln['target_id']}  [link={ln['id']}]")
        if ln.get("created"):
            from src.tools import list_forms
            label = f"{ln['target_type']} {ln['target_id']}"
            undo = list_forms.single_undo("link_entities", "link", label,
                                          [{"op": "internal", "name": "entity_link", "label": label,
                                            "args": {"link_id": ln["id"]}}], owner=owner)
            if undo:
                out["output"] += "\n" + undo.pop("undo_hint")
                out.update(undo)
        return out

    if action == "unlink":
        gone = es.unlink(owner, str(args.get("link_id") or ""))
        out = _own("Link removed.")
        from src.tools import list_forms
        label = f"{gone['target_type']} {gone['target_id']}"
        undo = list_forms.single_undo("link_entities", "unlink", label,
                                      [{"op": "internal", "name": "entity_unlink", "label": label,
                                        "args": {k: gone[k] for k in ("entity_id", "target_type", "target_id",
                                                                      "note")}}], owner=owner)
        if undo:
            out["output"] += "\n" + undo.pop("undo_hint")
            out.update(undo)
        return out

    if action == "relate":
        from_id = _pick_id(owner, args)
        to_id = _pick_id(owner, args, key="to_id", name_key="to_name") if not args.get("to_id") else str(args["to_id"])
        dates = {k: str(args.get(k) or "") for k in ("since", "until") if k in args}
        rel = es.relate(owner, from_id, to_id, args.get("relation") or args.get("type") or "related_to",
                        args.get("note") or "", source=_agent_source(), **dates)
        from src.entities.provenance import dates_text
        when = dates_text(rel.get("since"), rel.get("until"))
        return _own(f"Related: {rel['type']}{' ' + when if when else ''}  [relation={rel['id']}]")

    if action == "unrelate":
        es.unrelate(owner, str(args.get("relation_id") or ""))
        return _own("Relation removed.")

    if action == "to_wiki":
        from src.data import bulk_tidy
        from src.tools import list_forms
        run_id = bulk_tidy._new_run_id()
        with bulk_tidy._vault_run(run_id, "entity to wiki page"):
            moved = es.move_to_wiki(owner, _pick_id(owner, args), folder=args.get("folder") or None,
                                    source=_agent_source())
        out = _own(f"Now a wiki page: {moved['path']}")
        undo = list_forms.single_undo("change_entity", "to_wiki", moved["path"], [], owner=owner,
                                      run_id=run_id, vault_job=True)
        if undo:
            out["output"] += "\n" + undo.pop("undo_hint")
            out.update(undo)
        return out

    if action == "merge":
        keep = _pick_id(owner, args)
        drop = str(args.get("merge_id") or args.get("other_id") or "").strip()
        if not drop:
            return invalid_args("merge_id (the entity to fold into this one) is required")
        from src.data import bulk_tidy
        from src.tools import list_forms
        dropped = es.get_entity(owner, drop) or {}
        run_id, snap = bulk_tidy._new_run_id(), {}
        with bulk_tidy._vault_run(run_id, "entity merge"):
            entity = es.merge(owner, keep, drop, undo_out=snap)
        out = _shown(f"Merged {dropped.get('name') or drop} into {entity['name']}  [id={entity['id']}]", [entity])
        label = f"{dropped.get('name') or drop} into {entity['name']}"
        undo = list_forms.single_undo("change_entity", "merge", label,
                                      [{"op": "internal", "name": "entity_merge", "label": label, "args": snap}],
                                      owner=owner, run_id=run_id, vault_job=True)
        if undo:
            out["output"] += "\n" + undo.pop("undo_hint")
            out.update(undo)
        return out

    if action == "duplicates":
        from src.data import bulk_tidy
        return {"output": bulk_tidy.render_duplicates(bulk_tidy.entity_duplicates(owner, args)), "exit_code": 0}

    if action == "upcoming":
        from src.data import bulk_tidy
        return {"output": bulk_tidy.render_upcoming(bulk_tidy.upcoming_dates(owner, args), args.get("days")),
                "exit_code": 0}

    return invalid_args(f"Unknown entity action '{action}'.")


async def _extract(owner: Optional[str], args: Dict) -> Dict:
    """Start the wiki entity harvest over ``paths`` / ``path`` / ``folder``."""
    from src.data import housekeeping_runs
    from src.organise import harvest
    paths = args.get("paths") if isinstance(args.get("paths"), list) else []
    if isinstance(args.get("path"), str) and args["path"].strip():
        paths = [*paths, args["path"]]
    paths = [str(p) for p in paths if isinstance(p, str) and p.strip()]
    folder = str(args.get("folder") or "").strip()
    try:
        ids = await asyncio.to_thread(harvest.wiki_ids, owner, paths=paths, folder=folder)
        out = await housekeeping_runs.start(owner, "organise_harvest", {"paths": paths, "folder": folder})
    except (harvest.HarvestError, housekeeping_runs.RunError) as e:
        return {"error": str(e), "exit_code": 1}
    return {"output": (f"Harvest started in the background over {len(ids)} wiki page(s) (run {out['run_id']}): "
                       "people / orgs become entities with their facts, each page gets the entity links. Pages "
                       "harvested before and unchanged are skipped. Progress and Undo (per change or the whole "
                       f"run): Running > Activity, \"{out['automation_name']}\"."), "exit_code": 0}


_EXAMPLES = {
    "list": '{"kind": "vehicle"}', "search": '{"query": "Anna"}', "get": '{"id": "e12ab"}',
    "duplicates": '{"action": "duplicates"}', "upcoming": '{"action": "upcoming", "days": 30}',
    "questions": '{"action": "questions"}',
    "add": '{"name": "Anna Berg", "kind": "person"}', "update": '{"id": "e12ab", "summary": "..."}',
    "delete": '{"action": "delete", "id": "e12ab"}', "archive": '{"action": "archive", "id": "e12ab"}',
    "merge": '{"action": "merge", "id": "e12ab", "merge_id": "e98cd"}',
    "to_wiki": '{"action": "to_wiki", "id": "e12ab"}', "extract": '{"action": "extract", "paths": ["Trips/Rome"]}',
    "add_fact": '{"id": "e12ab", "fact": "..."}',
    "edit_fact": '{"id": "e12ab", "fact": "<fact id>", "new": "...", "reason": "..."}',
    "remove_fact": '{"action": "remove_fact", "id": "e12ab", "fact": "<fact id>", "reason": "..."}',
    "move_fact": '{"id": "e12ab", "fact": "<fact id>", "to": "e98cd", "reason": "..."}',
    "add_alias": '{"id": "e12ab", "alias": "Annie"}',
    "remove_alias": '{"action": "remove_alias", "id": "e12ab", "alias": "Annie"}',
    "meter": '{"id": "e12ab", "meter": {"name": "odometer", "value": 48210}}',
    "relate": '{"id": "e12ab", "to_id": "e98cd", "relation": "works_at"}',
    "unrelate": '{"action": "unrelate", "relation_id": "..."}',
    "link": '{"id": "e12ab", "target_type": "task", "target_id": "..."}',
    "unlink": '{"action": "unlink", "link_id": "..."}',
}
_NEED_ACTION = {
    "change_entity": "change_entity needs a new entity's name (add), an id with the fields to change (update), "
                     "or an action: delete, archive, merge, to_wiki, extract",
    "entity_facts": "entity_facts needs an id (or name / path) and fact, alias or meter; removals take an action "
                    "(remove_fact, remove_alias)",
    "link_entities": "link_entities needs to_id + relation (relate) or target_type + target_id (link); removals take "
                     "an action (unrelate with relation_id, unlink with link_id)",
}


_OWN_ALIASES = {"find_entities": {"email"}}


def _wrong_tool(tool: str, action: str, args: dict) -> str:
    """Teaching text when the call belongs to a sibling tool ("" = it is this tool's)."""
    from src.constants import ENTITY_TOOL_ACTIONS
    from src.entities.tool_args import tool_of
    from src.tools.schemas import function_schema
    if action:
        owner_tool = tool_of(action)
        if owner_tool is None:
            return (f"Unknown action '{action}' for {tool}; nothing ran. Its actions: "
                    f"{', '.join(ENTITY_TOOL_ACTIONS[tool])}.")
        if owner_tool != tool:
            return (f"{action} is done by {owner_tool}, not {tool}; nothing ran. Call {owner_tool} "
                    f"{_EXAMPLES[action]}.")
    own = set(((function_schema(tool) or {}).get("parameters") or {}).get("properties") or {})
    own |= _OWN_ALIASES.get(tool, set())
    for key in args:
        if key in own:
            continue
        for sibling in ENTITY_TOOL_ACTIONS:
            props = ((function_schema(sibling) or {}).get("parameters") or {}).get("properties") or {}
            if sibling != tool and key in props:
                example = _EXAMPLES[ENTITY_TOOL_ACTIONS[sibling][0 if sibling != "find_entities" else 1]]
                return (f"{key} is a field of {sibling}, not {tool}; nothing ran. Call {sibling}, e.g. "
                        f"{sibling} {example}.")
    return ""


async def do_entity_tool(tool: str, content: str, owner: Optional[str] = None) -> Dict:
    """find_entities / change_entity / entity_facts / link_entities over one engine (``_run``)."""
    from src.entities.store import EntityError
    from src.entities.tool_args import entity_action
    try:
        args = tool_args(content)
    except ValueError as e:
        return invalid_args(str(e))
    action = entity_action(tool, args)
    wrong = _wrong_tool(tool, action, args)
    if wrong:
        return invalid_args(wrong)
    if not action:
        return invalid_args(_NEED_ACTION.get(tool, f"{tool} needs an action") + "; nothing ran.")
    if action == "extract":
        return await _extract(owner, args)
    if action == "questions":
        from src.entities import questions as entity_questions
        return {"output": await asyncio.to_thread(entity_questions.agent_listing, owner), "exit_code": 0}
    from src.tools import list_forms
    if tool != "find_entities" and list_forms.undo_requested(args):
        return await asyncio.to_thread(list_forms.undo, owner, list_forms.undo_requested(args))
    if list_forms.form_for(tool, action, args):
        async def one(single):
            try:
                return await asyncio.to_thread(_run, owner, action, single)
            except EntityError as e:
                return {"error": str(e), "exit_code": 1}
        return await list_forms.run(tool, action, args, one, owner=owner)
    try:
        if action == "duplicates":
            from src.data import bulk_tidy
            pairs, note = await bulk_tidy.entity_duplicates_judged(owner, args)
            return {"output": bulk_tidy.render_duplicates(pairs, note), "exit_code": 0}
        if action in _FACT_ACTIONS or action == "unrelate":
            return await asyncio.to_thread(_undoable, owner, action, args)
        return await asyncio.to_thread(_run, owner, action, args)
    except EntityError as e:
        return {"error": str(e), "exit_code": 1}
    except Exception as e:
        return {"error": f"Entities error: {e}", "exit_code": 1}
