import asyncio
import json
import logging
from src.settings.read import setting
from src.tools.utils import invalid_args, tool_args

logger = logging.getLogger(__name__)


def _lenient(content, fallback, text_key=None) -> dict:
    """Args dict; bad JSON / non-object -> ``fallback``."""
    try:
        return tool_args(content, text_key=text_key)
    except ValueError:
        return fallback

class AskUserTool:
    async def execute(self, content, ctx):
        """One question card (src/questions/ask.py); blocking ends the turn."""
        from src.questions import ask
        parsed = _lenient(content, {}, text_key="question")
        return await asyncio.to_thread(ask.ask_user, parsed if isinstance(parsed, dict) else {}, ctx or {})


def _text_items(value):
    items = value if isinstance(value, list) else ([value] if value else [])
    return [x for x in items if str(x or "").strip()]


class ProposePlanTool:
    async def execute(self, content, ctx):
        """Store plan, return ``plan_card``; ENDS turn. Runs only once approved."""
        parsed = _lenient(content, {})
        if parsed.get("not_needed") is True or str(parsed.get("not_needed")).lower() == "true":
            logger.info("Tool executed: propose_plan (not needed)")
            from src.agent.loop import PLAN_FIRST_SMALL_CHANGES
            return "propose_plan: not needed", {
                "plan_not_needed": True,
                "output": (f"No plan needed: go ahead and do the request now. This covers {PLAN_FIRST_SMALL_CHANGES} "
                           "changes (planning tools and calls that failed don't count); if the work grows past "
                           "that, the next change is held: then call propose_plan with the rest."),
                "exit_code": 0,
            }
        from src.plans import store as plans_store
        from src.automations.notebook_jobs import in_job
        if _text_items(parsed.get("questions")) and not in_job():
            return "propose_plan: ask first", {
                "error": "Ask the open questions with ask_user first (the turn ends; plan after the "
                         "answers), then call propose_plan without `questions`.",
                "exit_code": 1, "ask_first": True,
            }
        persona = None
        if str(parsed.get("persona") or "").strip():
            from src.agent.personas import handoff as persona_handoff
            if persona_handoff.auto_switch_mode() != "off":
                from src.data.owner_data import _preset_manager
                try:
                    persona = persona_handoff.plan_persona(parsed.get("persona"), _preset_manager(),
                                                           (ctx or {}).get("owner"))
                except ValueError as exc:
                    return "propose_plan: invalid", {
                        "error": f"{exc} Omit `persona` to keep yours.", "exit_code": 1}
        from src.plans import brief as plan_brief
        owner, session_id = (ctx or {}).get("owner"), (ctx or {}).get("session_id")
        state = ""
        try:
            if await asyncio.to_thread(plan_brief.wanted, parsed, session_id):
                card, state = await asyncio.to_thread(plan_brief.propose, owner, session_id, parsed, persona=persona)
                from src.projects import guided
                await asyncio.to_thread(guided.close_scoping, session_id)
            else:
                card = plans_store.create(
                    owner, session_id, title=parsed.get("title") or "", goal=parsed.get("goal") or "",
                    steps=parsed.get("steps"), risks=parsed.get("risks"), persona=persona,
                )
        except plan_brief.BriefError as exc:
            return "propose_plan: not saved", {"error": str(exc), "exit_code": 1,
                                               **({"ask_first": True} if exc.ask_first else {})}
        except plans_store.PlanError as exc:
            return "propose_plan: invalid", {
                "error": f"{exc} propose_plan needs `title` and `steps` ([{{text, tools?}}]); optional "
                         "`goal`, `risks`.",
                "exit_code": 1,
            }
        points = []
        for key, origin in (("acceptance", "request"), ("proposed_acceptance", "proposed")):
            accept = _text_items(parsed.get(key))
            if not accept or not card.get("id"):
                continue
            from src.plans import acceptance
            try:
                card, new = acceptance.add((ctx or {}).get("owner"), (ctx or {}).get("session_id"), accept,
                                            origin=origin, plan_id=card["id"])
                points += new
            except acceptance.AcceptanceError as exc:
                logger.info("propose_plan: acceptance points not saved: %s", exc)
        steps = card["steps"]
        if state:
            logger.info("Tool executed: propose_plan (%s, waits for Start)", state)
            return f"propose_plan: {card['title'][:80]}", plan_brief.tool_result(card, state)
        result = {
            "plan_card": card,
            "output": (f"Plan proposed: {card['title']} ({len(steps)} steps), kept with this chat. Waiting "
                       "for the user to approve, edit or drop it; nothing in it has been done."
                       + (f" Carried out by {card['persona']['name']} once approved." if card.get("persona") else "")
                       + (f" Acceptance point ids, in the order you sent them: {', '.join(points)}." if points else "")),
            "exit_code": 0,
        }
        logger.info("Tool executed: propose_plan (%d steps)", len(steps))
        return f"propose_plan: {card['title'][:80]}", result


class SuggestPersonaTool:
    async def execute(self, content, ctx):
        """Suggest / switch persona (auto: from the next round, handoff.take_over); max one per turn."""
        parsed = _lenient(content, {}, text_key="persona")
        ctx = ctx or {}
        session_id = ctx.get("session_id")
        if not session_id:
            return "suggest_persona: no chat", {"error": "Persona switching needs a chat.", "exit_code": 1}
        from core.models import get_session_manager_instance
        from src.data.owner_data import _preset_manager
        from src.agent.personas import handoff as persona_handoff
        sm = get_session_manager_instance()
        try:
            sess = sm.get_session(session_id) if sm else None
        except Exception:
            sess = None
        if sess is None:
            return "suggest_persona: no chat", {"error": "This chat is not saved.", "exit_code": 1}
        result = persona_handoff.handle_suggestion(
            sm, sess, ctx.get("owner"), _preset_manager(), parsed.get("persona") or "",
            parsed.get("reason") or "")
        event = result.pop("ui_event", None)
        if event:
            result["persona_event"] = event
        logger.info("Tool executed: suggest_persona (%s)", parsed.get("persona"))
        return f"suggest_persona: {str(parsed.get('persona') or '')[:40]}", result


class AskLookoutTool:
    async def execute(self, content, ctx):
        """Ask read-only Lookout about chat; answer untrusted."""
        parsed = _lenient(content, {"question": str(content or "").strip()}, text_key="question")
        question = str(parsed.get("question") or "").strip()
        focus = str(parsed.get("focus") or "").strip()
        ctx = ctx or {}
        from src.lookout import core as lookout
        if lookout.in_lookout():
            return "ask_lookout: refused", {"error": "Lookout can't ask itself.", "exit_code": 1}
        asker_tools = _asker_view(ctx.get("session_id"))
        if _truthy(parsed.get("escalate")):
            return await _ask_teacher(question, focus, ctx, asker_tools=asker_tools)
        session_id = ctx.get("session_id")
        if not session_id:
            return "ask_lookout: no chat", {"error": "Lookout needs a chat to look at.", "exit_code": 1}
        sm = lookout._MANAGERS.get("session")
        if sm is None:
            from core.models import get_session_manager_instance
            sm = get_session_manager_instance()
        try:
            sess = sm.get_session(session_id) if sm else None
        except Exception:
            sess = None
        if sess is None:
            return "ask_lookout: no chat", {"error": "This chat is not saved.", "exit_code": 1}
        owner = ctx.get("owner")
        sess_owner = getattr(sess, "owner", None)
        if owner and sess_owner and str(sess_owner) != str(owner):
            return "ask_lookout: refused", {"error": "Not your chat.", "exit_code": 1}
        out = await lookout.ask(
            sess, owner or sess_owner, question, focus=focus, asker="agent",
            memory_manager=lookout._MANAGERS.get("memory"), skills_manager=lookout._MANAGERS.get("skills"),
            preset_manager=lookout._MANAGERS.get("preset"), asker_tools=asker_tools)
        desc = f"ask_lookout: {question[:80]}"
        if not out.get("ok"):
            logger.info("Tool executed: ask_lookout (no answer: %s)", out.get("error"))
            error = out.get("error") or "Lookout could not answer."
            if setting("teacher_model"):
                error += " To ask the larger Teacher model instead, call ask_lookout again with escalate=true."
            return desc, {"error": error, "exit_code": 1}
        logger.info("Tool executed: ask_lookout (%d lookups)", out.get("calls") or 0)
        result = {"output": lookout.framed_answer(out), "exit_code": 0}
        if not _lookout_input_outside(out, session_id):
            result["own_data_result"] = True
        return desc, result


def _asker_view(session_id):
    """The turn's offered tools, for Lookout / Teacher."""
    tools = []
    try:
        from src.tools.turn_contract import active_turn_contract
        contract = active_turn_contract()
        if contract is not None:
            tools = sorted(contract.offered - {"ask_lookout"})
    except Exception:
        logger.debug("ask_lookout: no turn contract", exc_info=True)
    return tools


def _lookout_input_outside(out, session_id) -> bool:
    """Lookout/Teacher answer outside only if input was. Fails closed."""
    try:
        from src.trust import taint
        from src.vault import trust as vault_trust
        if out.get("outside_input", True) or vault_trust.run_taint() is not False:
            return True
        return bool(session_id) and taint.is_tainted(session_id)
    except Exception:
        return True


def _truthy(value) -> bool:
    return value is True or str(value or "").strip().lower() in {"true", "1", "yes"}


async def _ask_teacher(question, focus, ctx, *, asker_tools=None):
    """Teacher guidance plus proposed skill for manage_skills."""
    desc = f"ask_lookout (teacher): {question[:80]}"
    if not question:
        return desc, invalid_args("Ask the Teacher a question.")
    from src.tools.impl.model_interaction_tools import escalate_to_teacher
    out = await escalate_to_teacher(question, focus, owner=(ctx or {}).get("owner"),
                                    asker_tools=asker_tools)
    if out.get("error"):
        logger.info("Tool executed: ask_lookout escalate (no answer: %s)", out["error"])
        return desc, {"error": out["error"], "exit_code": 1, "untrusted_content": True}
    # Untrusted block, like Lookout.
    from src.trust.prompt_security import HEADER_TEACHER, guarded_block
    text = f"Teacher ({out.get('model')}) guidance:\n{out.get('response') or ''}"
    skill = out.get("skill")
    if isinstance(skill, dict) and skill.get("name"):
        text += ("\n\nThe teacher proposed a reusable skill. If it fits, save it with manage_skills "
                 "action add (it is saved as a draft for review): "
                 f"{json.dumps(skill, ensure_ascii=False)[:4000]}")
    logger.info("Tool executed: ask_lookout escalate")
    result = {"output": guarded_block(text, header=HEADER_TEACHER), "exit_code": 0, "teacher": True,
              "model": out.get("model")}
    if _lookout_input_outside({"outside_input": False}, (ctx or {}).get("session_id")):
        result["untrusted_content"] = True
    else:
        result["own_data_result"] = True
    return desc, result


class SetDeliveryTool:
    async def execute(self, content, ctx):
        """Set running automation's delivery; last call wins."""
        from src.automations.scheduler import set_run_delivery
        result = set_run_delivery(_lenient(content, {}))
        mode = (result.get("delivery") or {}).get("mode")
        return (f"set_delivery: {mode}" if mode else "set_delivery: invalid"), result


class SendUserTool:
    async def execute(self, content, ctx):
        """Message to the user's Messages: automation run (src/automations/messages.py) or chat."""
        from src.automations import messages
        result = messages.record(_lenient(content, {}), ctx)
        return ("send_user: sent" if not result.get("error") else "send_user: refused"), result
