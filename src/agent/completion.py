"""Presentation gate between agent execution and visible prose.

Answer deltas stream live; gate may release ``final_response`` (empty = retract streamed rounds).
Cancellation never emits success terminal.
"""
from __future__ import annotations

from contextlib import aclosing
from dataclasses import replace
from functools import wraps
from inspect import signature
import json
import re
from time import perf_counter

from src.agent.evidence import (
    CompletionDecision, CompletionStatus, EvidenceKind, EvidenceLedger, requirements_from_runtime_context,
    _execution_obligation, _unquoted_statements, _ARTIFACT_PATH,
)
from src.constants import LENGTH_CONTINUE_STAGE
from src.tools.runtime.effect_log import EffectLog
from src.tools.runtime.server_check import SERVER_CHECK_EVENT, SERVER_CHECK_METADATA
from src.tools.runtime.journal import ActionJournal, bind_journal, current_journal, register_child_journal


def _drop_round_deltas(events, round_num, answer, has_final):
    """Drop one round's held answer deltas; thinking stays."""
    if isinstance(round_num, bool) or not isinstance(round_num, int):
        return events, answer, has_final
    kept = [event for event in events
            if not ('delta' in event and event.get('thinking') is not True
                    and event.get('type') != 'final_response'
                    and event.get('round') == round_num)]
    if len(kept) == len(events):
        return events, answer, has_final
    rebuilt, final = '', False
    for event in kept:
        if event.get('type') == 'final_response':
            rebuilt, final = str(event.get('content') or ''), True
        elif 'delta' in event and event.get('thinking') is not True:
            if final:
                rebuilt, final = '', False
            rebuilt += str(event.get('delta') or '')
    return kept, rebuilt, final


def _live_round_retractions(events):
    """retract_round_text per live-streamed round; last = open one."""
    rounds: dict = {}
    for event in events:
        if event.get('type') == 'final_response' or event.get('thinking') is True or 'delta' not in event:
            continue
        key = event.get('round')
        rounds[key] = rounds.get(key, '') + str(event.get('delta') or '')
    rounds = {key: text for key, text in rounds.items() if text.strip()}
    last = list(rounds)[-1] if rounds else None
    retractions = []
    for key, text in rounds.items():
        retraction = {'type': 'retract_round_text', 'text': text}
        if key is not None:
            retraction['round'] = key
        if key == last:
            retraction['current'] = True
        retractions.append(retraction)
    return retractions


def _ledger(journal: ActionJournal, requirements) -> EvidenceLedger:
    """Single evidence view for decision and prose filter."""
    ledger = EvidenceLedger.from_tool_events(journal.evidence_events(), requirements)
    ledger.record_effects(journal.effect_entries(),
                          {action.action_id: index for index, action in enumerate(journal.actions, 1)},
                          journal.partial_reads())
    from src.tools.runtime.server_check import action_details
    ledger.action_details = action_details(journal.actions)
    return ledger


_TEST_CLAIM = re.compile(
    r'\b(?:(?:all\s+)?(?:tests?|checks?|verification|suite)\s+(?:have\s+|has\s+|now\s+|are\s+|is\s+)*(?:passed|passing|successful|green)|'
    r'(?:passed|passing)\s+(?:all\s+)?(?:the\s+)?tests?|\d+\s+passed)\b', re.I)
_TEST_STATUS_CLAIM = re.compile(
    r'\b(?:tests?|pytest|unittest|test suite|checks?|verification)\s*[:—-]?\s*'
    r'(?:all\s+|have\s+|has\s+|now\s+|are\s+|is\s+|ran\s+)*'
    r'(?:pass(?:ed|ing)?|succeeded|successful(?:ly)?|green)\b|'
    r'\b(?:zero|no|0)\s+(?:test\s+)?failures\b', re.I)
_EXECUTION_CLAIM = re.compile(
    r'\b(?:(?:I|we|I\'ve|we\'ve|and)\s+(?:have\s+)?(?:successfully\s+)?(?:ran|executed|tested|verified|created|updated|modified|wrote|saved|fixed|completed|sent|deleted|submitted|published|deployed|configured|uploaded)|'
    rf'(?:file|artifact|command|script|service|server|email|message|record|resource|{_ARTIFACT_PATH})\s+(?:was\s+|has\s+been\s+|is\s+)?(?:successfully\s+)?(?:created|updated|written|saved|executed|started|sent|deleted|submitted|published|deployed|configured)|'
    r'(?:successfully\s+)(?:ran|executed|created|updated|saved|completed|sent|deleted|submitted|published|deployed)|'
    r'(?:the\s+)?(?:remote\s+)?(?:operation|request|call|mutation|action)\s+(?:was\s+|has\s+)?(?:successfully\s+)?(?:completed|succeeded|finished))\b', re.I)
_UNATTESTED_TEST_METRIC = re.compile(
    r'\b\d+\s+(?:(?:unit|integration)\s+)?tests?\s+pass(?:ed|ing)?\b|'
    r'\b\d+\s+passed\b|\b\d+(?:\.\d+)?%\s+(?:test\s+)?coverage\b', re.I)
_UNBOUNDED_SUCCESS = re.compile(
    r'\b(?:everything|all\s+(?:bugs|issues))\s+(?:is\s+|are\s+|has\s+been\s+)?'
    r'(?:fixed|resolved|working)\b', re.I)
_MUTATION_CLAIM = re.compile(
    r'\b(?:created|updated|modified|wrote|written|saved|fixed|sent|deleted|submitted|published|deployed|configured|uploaded)\b', re.I)
_LOCAL_CHANGE_CLAIM = re.compile(
    r"\b(?:I|we|I've|we've|and)\s+(?:have\s+)?(?:successfully\s+)?"
    r"(?:changed|edited|renamed|removed|reset|added|paused|resumed|disabled|enabled)\b", re.I)
_TEST_IDENTITY = re.compile(r'\b(?:pytest|unittest)\b', re.I)
_TEST_SUBJECT = re.compile(r'\b(?:tests?|test suite|pytest|unittest|checks?|verification)\b', re.I)
_CLAIM_PATH = re.compile(_ARTIFACT_PATH)
_BARE_SUCCESS = re.compile(r'^\s*(?:done|completed|success|all done|all set|fixed)[.!]?\s*$', re.I)
_NON_REPORT_SCOPE = re.compile(
    r'^\s*(?:if|unless|suppose|imagine|hypothetically|for\s+(?:example|instance))\b|'
    r'\b(?:if|when|whenever|unless|until)\b|'
    r'\b(?:can|could|may|might|should|would|will|must)\b|'
    r'\b(?:says?|said|states?|stated|example)\b', re.I)


def _current_run_claims(statement: str, *, execution_required: bool) -> list[tuple[str, str]]:
    """Classify asserted execution: reports vs scoped clauses."""
    if _BARE_SUCCESS.fullmatch(statement):
        return [('terminal', statement)] if execution_required else []
    actions = list(_EXECUTION_CLAIM.finditer(statement))
    taken = {m.start() for m in actions}
    actions = sorted(actions + [m for m in _LOCAL_CHANGE_CLAIM.finditer(statement)
                                if m.start() not in taken], key=lambda m: m.start())
    leading = re.match(r'^\s*(?:successfully\s+)?(?:created|updated|modified|wrote|saved)\b'
                       r'(?!\s*(?::|-|by\b|on\b|at\b))', statement, re.I)
    if leading:
        actions.insert(0, leading)
    candidates = [('action', match) for match in actions]
    for kind, pattern in [('metric', _UNATTESTED_TEST_METRIC), ('metric', _UNBOUNDED_SUCCESS),
                          ('test', _TEST_CLAIM), ('test', _TEST_STATUS_CLAIM)]:
        candidates.extend((kind, match) for match in pattern.finditer(statement))
    claims = []
    for kind, match in candidates:
        if _NON_REPORT_SCOPE.search(statement[:match.start()]) or re.match(
                r'\s+(?:if|when|whenever|unless|until)\b', statement[match.end():], re.I):
            continue
        end = next((action.start() for action in actions if action.start() > match.start()), len(statement))
        scope = statement[match.start():end]
        if kind == 'action':
            if _MUTATION_CLAIM.search(match.group()) or _LOCAL_CHANGE_CLAIM.fullmatch(match.group()):
                kind = 'mutation'
            elif _TEST_SUBJECT.search(scope):
                kind = 'test'
            else:
                kind = 'execution'
        claims.append((kind, scope))
    return claims


_FAMILY_NOUNS = {
    "task": r"tasks?|to-?dos?|reminders?|lists?", "automation": r"automations?|schedules?|cron(?:jobs?|tabs?|s)?",
    "note": r"notes?", "checklist": r"checklists?", "memory": r"memor(?:y|ies)",
    "page": r"pages?|wiki|articles?",
    "document": r"documents?|docs?|comments?|repl(?:y|ies)|threads?",
    "event": r"events?|appointments?|meetings?|calendar",
    "contact": r"contacts?|entit(?:y|ies)|facts?|aliases?|people|persons?",
    "skill": r"skills?", "setting": r"settings?",
    "webhook": r"webhooks?", "session": r"sessions?|chats?|conversations?",
}
_AUTOMATION_QUALIFIER = re.compile(r"scheduled|automated", re.I)
_JOB_NOUN = re.compile(r"jobs?", re.I)
_JOB_QUALIFIER = re.compile(r"cron|scheduled|automated|recurring|background|periodic", re.I)
_FAMILY_PATTERNS = {family: re.compile(r"(?:" + nouns + r")\Z", re.I) for family, nouns in _FAMILY_NOUNS.items()}
_LOCAL_VERB = re.compile(
    r"\b(created|added|updated|modified|changed|edited|renamed|wrote|written|saved|"
    r"paused|resumed|configured|deleted|removed)\b", re.I)
_LOCAL_VERB_ACTION = {"created": "create", "added": "create", "deleted": "delete", "removed": "delete"}
# Delivery verbs claim external effects; local write never backs them.
_DELIVERY_VERB = re.compile(
    r"\b(?:pushed|emailed|e-mailed|mailed|notified|texted|messaged|posted|alerted|shared|sent|"
    r"forwarded|published|uploaded|called|delivered|submitted|deployed|pinged|synced|invited)\b", re.I)
_PHRASE_END = re.compile(
    r"[,.;:!?()\[\]\"“”]|\s(?:and|or|but|then|to(?!-)|for|with|in|into|on|at|from|by|about|so|that|"
    r"which|who|as|of|under|via|because|after|before|until)\b", re.I)
_PHRASE_WORDS = 6
_PRONOUN_OBJECTS = frozenset({"it", "them", "this", "that", "these", "those", "both", "one", "ones"})
_OBJECT_FILLER = frozenset({"the", "a", "an", "all", "of", "just", "also", "now", "successfully", "again"})


def _pronoun_or_empty_object(after_verb: str) -> bool:
    text = re.sub(r"(['‘’\"“”]).*?\1", " QUOTED ", after_verb)
    end = _PHRASE_END.search(text)
    words = [w.casefold() for w in re.findall(r"[A-Za-z][\w-]*", text[:end.start()] if end else text)]
    words = [w for w in words if w not in _OBJECT_FILLER]
    return not words or (len(words) == 1 and words[0] in _PRONOUN_OBJECTS)


def _object_family(after_verb: str) -> str | None:
    """Family of object phrase after verb, or None (pronoun/empty)."""
    text = re.sub(r"(['‘’\"“”]).*?\1", " ", after_verb)
    end = _PHRASE_END.search(text)
    words = re.findall(r"[A-Za-z][\w-]*", text[:end.start()] if end else text)[:_PHRASE_WORDS]
    found = None
    for index, word in enumerate(words):
        family = next((f for f, pattern in _FAMILY_PATTERNS.items() if pattern.fullmatch(word)), None)
        if family is None and _JOB_NOUN.fullmatch(word) and any(_JOB_QUALIFIER.fullmatch(w) for w in words[:index]):
            family = "automation"
        if family == "automation" and found == "automation":
            continue
        if family is None:
            if found is not None:
                break
            continue
        if found is not None and word[:1].isupper():
            break
        if family == "task" and any(_AUTOMATION_QUALIFIER.fullmatch(w) for w in words[:index]):
            family = "automation"
        found = family
    if found is None:
        named_as = re.match(r"\s*(?:[A-Z][\w'-]*\s+){1,3}as\s+(?:an?\s+|the\s+)?([A-Za-z][\w-]*)", text)
        if named_as:
            found = next((f for f, pattern in _FAMILY_PATTERNS.items() if pattern.fullmatch(named_as.group(1))), None)
    return found


_FAMILY_BACKERS = {"checklist": frozenset({"note", "task"}),
                   "note": frozenset({"note", "page"}),
                   "event": frozenset({"task"})}


def _local_mutation_supports(ledger: EvidenceLedger, scope: str) -> bool:
    """File-less change claim backed by same-kind successful in-app mutation.

    Delivery claim: never backed.
    """
    mutations = getattr(ledger, "local_mutations", None) or []
    verbs = list(_LOCAL_VERB.finditer(scope))
    if not mutations or not verbs or _DELIVERY_VERB.search(scope):
        return False

    def compatible(wanted, action):
        if wanted in {"create", "delete"}:
            return action == wanted
        return action != "delete"

    for verb in verbs:
        wanted = _LOCAL_VERB_ACTION.get(verb.group(1).lower(), "change")
        family = _object_family(scope[verb.end():])
        if family is not None:
            backers = _FAMILY_BACKERS.get(family, frozenset({family}))
            if not any(f in backers and compatible(wanted, a) for f, a in mutations):
                return False
        elif (len(mutations) != 1 or ledger.unverified_external_effects()
              or not compatible(wanted, mutations[0][1])
              or not _pronoun_or_empty_object(scope[verb.end():])):
            return False
    return True


def _readback_supports(ledger: EvidenceLedger, scope: str) -> bool:
    """Change claim backed by read-back-confirmed external change."""
    from src.tools.runtime.server_check import (
        _is_read_tool, _server_of, confirmed_changes, readback_tokens, token_in,
    )
    confirmed = confirmed_changes(ledger)
    verbs = list(_LOCAL_VERB.finditer(scope))
    if not confirmed or not verbs or _DELIVERY_VERB.search(scope):
        return False

    def named(tokens):
        return any(token_in(token, scope) for token in tokens)

    def superseded(detail, tokens):
        ordinal = detail.get("ordinal")
        wanted = {str(t).casefold() for t in tokens}
        return type(ordinal) is int and any(
            change.get("tool") == detail.get("tool") and type(change.get("ordinal")) is int
            and change["ordinal"] > ordinal
            and wanted & {str(t).casefold() for t in (*change["titles"], *change["ids"])}
            for change in confirmed)

    done = {c["action_id"] for c in confirmed}
    for action_id, detail in (getattr(ledger, "action_details", None) or {}).items():
        tool = str(detail.get("tool") or "")
        if action_id in done or not _server_of(tool) or _is_read_tool(tool):
            continue
        tokens = sum(readback_tokens(detail), [])
        if named(tokens) and not superseded(detail, tokens):
            return False

    def compatible(wanted, action):
        if wanted in {"create", "delete"}:
            return action == wanted
        return action != "delete"

    return all(
        any(compatible(_LOCAL_VERB_ACTION.get(verb.group(1).lower(), "change"), change["action"])
            and named((*change["titles"], *change["ids"])) for change in confirmed)
        for verb in verbs
    )


def _supported_prose(text: str, ledger: EvidenceLedger, decision: CompletionDecision) -> tuple[str, str]:
    """``(prose, reason)``. Prose unchanged; ``reason`` set for unbacked claims."""
    prose, flagged, _ = _supported_prose_detail(text, ledger, decision)
    return prose, flagged


def _supported_prose_detail(text: str, ledger: EvidenceLedger,
                            decision: CompletionDecision) -> tuple[str, str, list[dict[str, str]]]:
    """``(prose, reason, flagged rows)``. Nothing removed."""
    incomplete = decision.reason if not decision.can_complete and decision.status != CompletionStatus.AWAITING_USER else ''
    execution_required = _execution_obligation(ledger.requirements)
    from src.tools.runtime.server_check import unconfirmed_external_effects
    terminal_claims = execution_required or bool(unconfirmed_external_effects(ledger))
    removed = ''
    removed_rows: list[dict[str, str]] = []
    for statement, scoped in _unquoted_statements(text):
        why = ''
        claim = scope = ''
        for claim, scope in _current_run_claims(scoped, execution_required=terminal_claims):
            paths = tuple(match.group().rstrip('.') for match in _CLAIM_PATH.finditer(scope))
            if claim == 'metric':
                why = 'test counts, coverage or exhaustive correctness were not established by execution evidence'
            elif claim == 'test':
                identities = tuple(match.group().lower() for match in _TEST_IDENTITY.finditer(scope))
                if (decision.status not in {CompletionStatus.VERIFIED, CompletionStatus.UNVERIFIED}
                        or not ledger._supports_verifier_claim(identities, paths)):
                    why = 'no current passing executable verification supports the claim'
            elif claim == 'mutation':
                if not ledger._supports_artifact_claim(EvidenceKind.ARTIFACT_MUTATION, paths) and not (
                        not paths and (_local_mutation_supports(ledger, scope)
                                       or _readback_supports(ledger, scope))):
                    why = 'no matching artifact mutation supports the execution claim'
            elif claim == 'execution':
                # Generic assertion can't be tied to receipt.
                why = 'no matching operation supports the execution claim'
            elif claim == 'terminal' and decision.status not in {CompletionStatus.SATISFIED, CompletionStatus.VERIFIED}:
                why = incomplete or 'no successful execution supports completion'
            if why:
                break
        if why:
            removed = removed or why
            if statement.strip():
                removed_rows.append({'statement': statement.strip(), 'kind': claim, 'scope': scope, 'reason': why})
    return text, removed, removed_rows


def completion_with_notes(text: str, ledger: EvidenceLedger,
                          decision: CompletionDecision) -> tuple[str, str, list[dict]]:
    """``(answer, reason, notes)``; answer unchanged."""
    from src.tools.runtime.server_check import effect_notes
    prose, reason, notes, _legacy = _completion_parts(text, ledger, decision)
    return prose, reason, [*effect_notes(ledger), *notes]


def completion_answer(text: str, ledger: EvidenceLedger, decision: CompletionDecision) -> tuple[str, str]:
    """Prose plus server facts as plain text.

    Unbacked claim named in trailing "(unverified: ...)" line.
    """
    answer, reason = _completion_answer(text, ledger, decision)
    return _disclose(answer, ledger), reason


def _disclose(answer: str, ledger: EvidenceLedger) -> str:
    """Append server facts for unverified external effects."""
    disclosure = _disclosure(answer, ledger)
    return answer.rstrip() + disclosure if disclosure else answer


def _disclosure(answer: str, ledger: EvidenceLedger) -> str:
    """Full server-owned disclosure, independent of prose length."""
    summary = ' '.join(ledger.effect_disclosures())
    if not summary:
        return ''
    return ('\n\n' + summary) if answer.strip() else summary


def _completion_answer(text: str, ledger: EvidenceLedger, decision: CompletionDecision) -> tuple[str, str]:
    _prose, reason, _notes, legacy = _completion_parts(text, ledger, decision)
    return legacy, reason


def _completion_parts(text: str, ledger: EvidenceLedger,
                      decision: CompletionDecision) -> tuple[str, str, list[dict], str]:
    """``(prose, reason, notes, legacy_text)``. Upstream branches.

    ``legacy_text`` = prose with notices; ``notes`` = notices as Server check notes.
    """
    from src.tools.runtime.server_check import claims_note, incomplete_note, verification_note
    incomplete = decision.reason if not decision.can_complete and decision.status != CompletionStatus.AWAITING_USER else ''
    execution_required = _execution_obligation(ledger.requirements)
    prose, removed, removed_rows = _supported_prose_detail(text, ledger, decision)
    notes: list[dict] = []
    claims = claims_note(removed_rows, ledger, incomplete=incomplete) if removed else None
    if incomplete or (removed and execution_required and decision.status in {CompletionStatus.UNVERIFIED, CompletionStatus.AWAITING_USER}):
        reason = incomplete or removed
        missing = (' Missing artifacts: ' + ', '.join(decision.missing_artifacts) + '.'
                   if decision.missing_artifacts else '')
        notice = 'The task is incomplete: ' + reason.rstrip('.') + '.' + missing
        recorded = [path for path in ledger.requirements.required_artifacts
                    if ledger._supports_artifact_claim(EvidenceKind.ARTIFACT_MUTATION, (path,))]
        if removed and recorded:
            notice += ' Recorded artifact mutation: ' + ', '.join(recorded) + '.'
        note = incomplete_note(reason, decision.missing_artifacts, ledger)
        if removed and recorded:
            note['items'].append({'text': 'Recorded artifact mutation: ' + ', '.join(recorded)})
        notes.append(note)
        if claims:
            notes.append(claims)
        return prose, reason, notes, notice + ('\n\n' + prose if prose.strip() else '')
    if removed and not execution_required and decision.status != CompletionStatus.VERIFIED:
        notice = '(unverified: ' + removed.rstrip('.') + ')'
        if claims:
            notes.append(claims)
        return prose, removed, notes, (prose.rstrip() + '\n\n' + notice) if prose.strip() else notice
    if decision.can_complete and (ledger.requirements.required_artifacts or ledger.requirements.verifier_required or removed):
        facts = []
        if ledger.requirements.required_artifacts:
            facts.append('Output available: ' + ', '.join(ledger.requirements.required_artifacts) + '.')
        verified = decision.status == CompletionStatus.VERIFIED or ledger._supports_verifier_claim()
        if verified:
            facts.append('The latest executable verification passed.')
        elif any(e.kind == EvidenceKind.ARTIFACT_VALIDATION and e.authoritative and e.success for e in ledger.events):
            facts.append('Artifact readback verified. No passing executable test result was recorded.')
        else:
            facts.append('No passing executable test result was recorded.')
        summary = ' '.join(facts)
        if claims:
            notes.append(claims)
        notes.append(verification_note(facts, verified))
        return prose, removed, notes, (prose.rstrip() + '\n\n' + summary) if prose.strip() else summary
    if claims:
        notes.append(claims)
    return prose, removed, notes, prose


def _event(data: dict) -> str:
    from core.sse import format_sse
    return format_sse(data)


def _provider_failure_note(note: dict, error_chunk: str) -> dict:
    """Provider failure stated plainly with reason; offers Retry."""
    from src.models.llm_core import provider_failure_message, stream_error_user_reason
    from src.tools.runtime.server_check import _LABEL
    message = provider_failure_message(None, stream_error_user_reason(error_chunk))
    return {**note, 'label': _LABEL + 'Model error',
            'detail': message.rstrip('.') + '.', 'actions': ['retry']}


def with_completion_gate(func):
    call_signature = signature(func)

    @wraps(func)
    async def wrapped(*args, **kwargs):
        started = perf_counter()
        first_answer_at = None
        arguments = call_signature.bind(*args, **kwargs)
        arguments.apply_defaults()
        bound = arguments.arguments
        messages = bound.get('messages') or []
        instruction = next((m.get('content', '') for m in reversed(messages)
                            if m.get('role') == 'user' and isinstance(m.get('content'), str)), '')
        context = bound.get('client_runtime_context') or {}
        requirements = requirements_from_runtime_context(context, instruction=instruction)
        from src.tools.execution import vet_workspace
        trusted_workspace = vet_workspace(bound.get('workspace')) if bound.get('workspace') else ''
        requirements = replace(requirements, workspace_root=trusted_workspace or '')
        parent = current_journal()
        journal = ActionJournal(
            workspace=requirements.workspace_root, observed_artifacts=requirements.required_artifacts,
            parent_run_id=bound.get('_parent_run_id') or (parent.run_id if parent is not None else None))
        journal.effects = (parent.effects if parent is not None and parent.effects is not None
                           else EffectLog(journal.run_id, owner=str(bound.get('owner') or '')))
        register_child_journal(journal)
        answer_events: list[dict] = []
        metrics_events: list[dict] = []
        answer = ''
        has_final = False
        done = False
        awaiting = False
        exhausted = False
        provider_error: str | None = None
        last_finish = ''
        stalled_rounds = 0
        new_round = False
        with bind_journal(journal):
            async with aclosing(func(*args, **kwargs)) as stream:
                async for chunk in stream:
                    if chunk.strip() == 'data: [DONE]':
                        done = True
                        continue
                    try:
                        data = json.loads(chunk[6:]) if chunk.startswith('data: ') else None
                    except (ValueError, TypeError):
                        data = None
                    if not isinstance(data, dict):
                        if chunk.startswith('event: error'):
                            provider_error = provider_error or chunk
                            continue
                        yield chunk
                        continue
                    kind = data.get('type')
                    if kind == 'finish':
                        last_finish = str(data.get('reason') or '')
                        continue
                    if kind == 'reasoning_stall':
                        stalled_rounds = int(data.get('rounds') or 0)
                        continue
                    if kind == 'agent_step' and data.get('stage') != LENGTH_CONTINUE_STAGE:
                        new_round = True
                    if kind == 'completion_decision':
                        existing = data.get('data') or {}
                        awaiting |= existing.get('status') == 'awaiting_user'
                        exhausted |= existing.get('status') == 'exhausted'
                        continue
                    if kind in {'metrics', 'agent_terminal'}:
                        metrics_events.append(data)
                        declared = (data.get('data') or {}).get('completion_requirements')
                        awaiting |= bool((data.get('data') or {}).get('missing_workspace'))
                        if isinstance(declared, dict):
                            requirements = requirements_from_runtime_context({'completion_requirements': declared})
                            requirements = replace(requirements, workspace_root=trusted_workspace or '')
                            journal.observed_artifacts = tuple(dict.fromkeys(
                                (*journal.observed_artifacts, *requirements.required_artifacts)))
                        continue
                    if kind == 'ask_user':
                        awaiting = True
                        payload = data.get('data') or {}
                        if isinstance(payload.get('question'), str):
                            current = _ledger(journal, requirements)
                            question, why, _ = completion_with_notes(payload['question'], current,
                                                                     current.evaluate(awaiting_user=True))
                            if why:
                                data = {**data, 'data': {**payload, 'question': question}}
                                chunk = _event(data)
                    if kind == 'retract_round_text' and not data.get('pending'):
                        answer_events, answer, has_final = _drop_round_deltas(
                            answer_events, data.get('round'), answer, has_final)
                    if kind == 'final_response':
                        if first_answer_at is None:
                            first_answer_at = perf_counter()
                        answer = str(data.get('content') or '')
                        has_final = True
                        answer_events.append(data)
                        yield chunk
                        continue
                    if 'delta' in data or isinstance(data.get('thinking'), str):
                        if first_answer_at is None:
                            first_answer_at = perf_counter()
                        if isinstance(data.get('thinking'), str):
                            companion = {'delta': data['thinking'], 'thinking': True}
                            answer_events.append(companion)
                            yield _event(companion)
                            data = {key: value for key, value in data.items() if key != 'thinking'}
                            if 'delta' not in data:
                                continue
                            chunk = _event(data)
                        if data.get('thinking') is not True and 'delta' in data:
                            if has_final:
                                answer = ''
                                has_final = False
                            if new_round and str(data.get('delta') or '').strip():
                                new_round = False
                                if answer.strip() and not answer.endswith('\n\n'):
                                    # Rounds joined by a blank line, never run together
                                    answer += '\n\n'
                                    answer_events.append({'delta': '\n\n', 'round_sep': True})
                            answer += str(data.get('delta') or '')
                        answer_events.append(data)
                        yield chunk
                        continue
                    yield chunk
            if provider_error and not answer_events and not metrics_events:
                yield provider_error
                return
            presentation_replaced = False
            shown_stays = False
            live_events = None
            if not provider_error and not has_final and requirements.required_artifacts:
                terminal_texts = next((event.get('data', {}).get('round_texts')
                                       for event in reversed(metrics_events)
                                       if isinstance(event.get('data', {}).get('round_texts'), list)
                                       and all(isinstance(text, str) for text in event['data']['round_texts'])), None)
                if terminal_texts is not None:
                    terminal_answer = '\n\n'.join(text for text in terminal_texts if text.strip())
                    if not terminal_answer or any(text.strip() not in answer for text in terminal_texts):
                        presentation_replaced = True
                        answer = terminal_answer
                        live_events = answer_events
                        answer_events = [event for event in answer_events if event.get('thinking') is True]
            ledger = _ledger(journal, requirements)
            decision = ledger.evaluate(exhausted=exhausted, awaiting_user=awaiting)
            if provider_error:
                decision = replace(decision, status=CompletionStatus.FAILED,
                                   can_complete=False, reason='Model request failed')
            presentation_decision = ledger.evaluate(awaiting_user=awaiting) if exhausted and not provider_error else decision
            filtered_answer, reason, server_notes = completion_with_notes(answer, ledger, presentation_decision)
            if provider_error:
                server_notes = [_provider_failure_note(note, provider_error) if note.get('kind') == 'incomplete'
                                else note for note in server_notes]
            if last_finish == 'length' and answer.strip() and not provider_error:
                from src.tools.runtime.server_check import cutoff_note
                server_notes = [*server_notes, cutoff_note()]
            if stalled_rounds and not provider_error:
                from src.tools.runtime.server_check import stalled_note
                server_notes = [*server_notes, stalled_note(stalled_rounds)]
            safe_answer = filtered_answer
            # Never replay unsupported success claim.
            draft = ''.join(str(e.get('delta') or e.get('content') or '')
                            + (e['thinking'] if isinstance(e.get('thinking'), str) else '')
                            for e in answer_events)
            _, unsafe_draft = completion_answer(draft, ledger, presentation_decision)
            if not answer.strip() and unsafe_draft:
                reason = reason or unsafe_draft
            if reason and _execution_obligation(requirements) and decision.can_complete and decision.status == CompletionStatus.UNVERIFIED:
                decision = CompletionDecision(CompletionStatus.UNVERIFIED, False, reason,
                                              decision.evidence_ids, decision.missing_artifacts)
            released_at = perf_counter()
            if not provider_error:
                yield _event({'type': 'completion_decision', 'data': decision.to_dict()})
            replaced_answer = bool(presentation_replaced or safe_answer != answer
                                   or (provider_error and (reason or unsafe_draft)))
            if provider_error and any([(e.get('data') or {}).pop('shown_stays', False) for e in metrics_events]):
                replaced_answer = False
                shown_stays = True
            if replaced_answer:
                replacement = {'type': 'final_response', 'content': safe_answer}
                last_final = next((e for e in reversed(answer_events) if e.get('type') == 'final_response'), {})
                if has_final and last_final.get('failed') is True:
                    replacement['failed'] = True
                elif provider_error and not has_final and safe_answer.strip():
                    replacement['cut_off'] = True
                yield _event(replacement)
                if not safe_answer.strip():
                    for retraction in _live_round_retractions(
                            live_events if live_events is not None else answer_events):
                        yield _event(retraction)
            if server_notes and not (provider_error and metrics_events):
                yield _event({'type': SERVER_CHECK_EVENT, 'notes': server_notes})
            if provider_error:
                yield _event({'type': 'completion_decision', 'data': decision.to_dict()})
            for event in metrics_events:
                metadata = event.setdefault('data', {})
                metadata.update(completion_decision=decision.to_dict(), evidence_events=ledger.to_list(),
                                action_receipts=journal.to_list(), completion_requirements=requirements.to_dict(),
                                run_id=journal.run_id, parent_run_id=journal.parent_run_id)
                if ledger.effects:
                    metadata['effect_assessments'] = [entry['assessment'].to_dict() for entry in ledger.effects]
                metadata['completion_gate'] = {
                    'buffer_seconds': 0,
                    'first_visible_answer_seconds': (first_answer_at if first_answer_at is not None else released_at) - started,
                    'additional_provider_calls': 0,
                    'answer_replaced': replaced_answer,
                }
                if replaced_answer:
                    if not provider_error:
                        metadata['round_texts'] = [safe_answer]
                if replaced_answer or reason or unsafe_draft:
                    metadata['completion_gate_reason'] = reason or unsafe_draft or 'receipt_summary'
                if server_notes:
                    metadata[SERVER_CHECK_METADATA] = server_notes
                if provider_error and not shown_stays and isinstance(metadata.get('round_texts'), list):
                    # Same filter on reload; rejected claim can't reappear.
                    metadata['round_texts'] = [
                        _supported_prose(text, ledger, presentation_decision)[0] if isinstance(text, str) else text
                        for text in metadata['round_texts']]
                yield _event(event)
            if provider_error:
                yield provider_error
                return
            if done:
                yield 'data: [DONE]\n\n'

    return wrapped
