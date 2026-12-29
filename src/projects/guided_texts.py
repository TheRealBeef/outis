"""How-tos of guided runs, for the agent: one block per phase (``manage_review guide``, the run's first turn)."""
from __future__ import annotations

from typing import Dict

from src import constants as C

ASK, PLAN, WORK = "ask", "plan", "work"

_HELPER_AREAS = (" An area with only a few rows is quicker done yourself, or several of them by one helper; never two "
                 "helpers on the same page.")
_CLAIM = " Only then claim the goal (update_goal claim_met + evidence)."
_ROUND_END = " Then end the turn: the answers wake you."
_PLAN_END = " The server checks it and shows the user Now | Proposed. End the turn; the user presses Start."

_STRUCTURE = {
    ASK: ("Before the plan (reading only):\n"
          "- Read: find_wiki overview, organise_wiki lint, find_wiki map folder=..., the pages you can't place and those "
          "that look split, repeated or stale (content counts, not only place). Rules: Manual/Wiki structure. Large "
          "wiki: helpers (delegate_task, read-only now) read whole areas for you and report.\n"
          "- Then one question round, required: one ask_user card, one entry in `questions` per thing you don't "
          "understand: a page or folder whose subject, owner or purpose is unclear (about {kind page | folder, path}, "
          "excerpt = a short quote); a name, term or abbreviation you can't place (about {kind term, label}); areas "
          "that overlap (work and personal, per client or project); what to do with Knowledge/ and top-level pages; "
          "pages that look outdated whose fate is the user's call; {?unconfirmed?} claims a move would build on "
          "(overview counts them: inferred, never confirmed); a page in a folder whose subject it doesn't share (ask "
          "whose it is). `options` only when the answer is the user's preference." + _ROUND_END),
    PLAN: ("The plan: propose_plan with one step per area and proposal = {\n"
           "- moves [{from, to}]: folders or pages; every page that moves needs a destination\n"
           "- merges [{pages, into, also?, why}]: pages on one subject written as one page organised by subject, or "
           "split by subtopic over into + also (they may be new)\n"
           "- compacts [{pages, into, why}]: worth keeping but not at hand: key facts, steps, ideas and open tasks "
           "under a heading of into\n"
           "- removes [{pages, why}]: to Trash, nothing in them is worth keeping\n"
           "- rewrites [{page, why}]: rewritten whole in place: same facts, clearer\n"
           "- new_folders (one MOC each, <Area>/<Area> MOC.md), keep, why}\n"
           "Unused (overview) is a hint, never by itself a reason to compact or remove: long-term knowledge "
           "(reference, history, decisions, people, how-tos) stays. Refused: missing sources, collisions, fixed folders, "
           "a page leaving two ways. It is a draft of the general shape, not the final word." + _PLAN_END +
           " A change request wakes you: revise with propose_plan."),
    WORK: ("After Start:\n"
           "- Work the plan's steps. Independent areas go to helpers side by side (delegate_task plan_step, part = the "
           "area's folders: the helper gets those rows of the table and can change only those)." + _HELPER_AREAS + "\n"
           "- Tools: organise_wiki bulk_move / move (links and note attachments follow), write_wiki consolidate / "
           "rewrite (refused when the new text drops a fact, link, number or open task), compact, delete, MOC create / "
           "fix, retarget pairs, rehome (files beside their notes; dry_run first). Each change can be undone in "
           "Activity. Internal folders (Memory, Entities, Profile, Plans, Skills, Manual, Templates, Daily, Research, "
           "Notes) never move and take no moved pages.\n"
           "- Learned something that changes the proposal: propose_plan proposal=; a new Start is needed only when it adds "
           "removals or compactions.\n"
           "- Finish: overview and lint again, fix what is left." + _CLAIM),
}

_TIMELINE = ("\n- Timelines: check each item's Timeline (manage_timeline list) for missing dated events, goals met or "
             "missed and deadlines gone stale; what you add or change stays unconfirmed until the user confirms it in "
             "the walk.")
_BATCH = ("\n- Several items on one card: manage_review walk go=ask paths=[refs] (at most "
          + str(C.REVIEW_QUESTIONS_MAX) + " questions; each names its item). Group what is answered quickly (same kind, "
          "same decision, yes / no; short or simple items); long pages and complex or high-impact ones (merges, "
          "deletions, moves, restructures) on their own card or in small groups. Answers come back per question with its "
          "item: fix and mark each answered item; a skipped question leaves its item pending, asked again when the walk "
          "reaches it.")
_WALK = ("- Walk the {items} with the user: manage_review walk go=start (the current one shows beside the chat). Its stored "
         "checks ARE its questions, on one card beside it: no ask_user for them; more doubts: manage_review checks. End "
         "the turn while they answer; the answers wake you.\n")

_REVIEW = {
    ASK: ("Before the plan (reading only):\n"
          "- Read: manage_review pack (slice pages + related pages outside it), then find_wiki search / read / graph. "
          "Large slice: helpers (delegate_task, read-only now) for parts of it or for one search direction (all about "
          "a subject outside the slice).\n"
          "- Store each page's checks (manage_review checks): first its {?unconfirmed?} claims (inferred, never "
          "confirmed; never build on one), then claims you doubt, contradictions between pages, gaps, and placement "
          "doubts (a page filed under a subject it doesn't belong to).\n"
          "- Then one question round, required: one ask_user card (`questions`) about what you don't understand: "
          "unclear pages, names, overlapping areas, and doubts that shape the plan (about {kind, path / label}, excerpt "
          "= a short quote; `options` only for a preference)." + _ROUND_END),
    PLAN: ("The plan: propose_plan with steps per section and slice = {topic, goal, must (what the area must contain), "
           "must_not [{what, where}] (what goes elsewhere), now, should (one line per folder of the target layout: "
           "'Path/: what it holds'), gaps (questions)} plus the changes the user approves: moves [{from, to}], merges "
           "[{pages, into, also?, why}] (one subject's pages as one page, or split over into + also), compacts, removes, "
           "rewrites, new_folders. Paths are real wiki paths only; how and why go in why." + _PLAN_END +
           " A change request wakes you: revise with propose_plan."),
    WORK: ("After Start:\n" + _WALK.format(items="slice pages") +
           "- From each answer: manage_review confirm / correct, write_wiki edit / append, then manage_review mark (moves "
           "on). A correct lists pages that repeat or build on the old claim: judge each (it may still be true there), "
           "manage_review ripple for the user to batch-confirm.\n"
           "- Beside the walk, you or helpers (delegate_task part = their pages / folders) do the plan's changes: "
           "manage_review move_section, organise_wiki move, write_wiki merge; decide where duplicated info belongs, fill "
           "gaps from the answers, fix links and the MOC, rehome paths=. consolidate / rewrite refuse a text that drops a "
           "fact." + _HELPER_AREAS + "\n"
           "- manage_review mark each slice page: every week | month | year | never, todo, or state needs_more + note. "
           "Pages outside the slice are touched only, never marked." + _BATCH + _TIMELINE +
           "\n- Finish: manage_review close expects=[the slice's must] (saved on the area's MOC), then report." + _CLAIM),
}

_LIST_ITEMS = {
    "memories": ("Items are memory atoms (mem:<id>) and rule / preference lines (line:<page>#<hash>). Fix with "
                 "manage_memory (edit / fold / delete) or write_wiki edit on the line's page."),
    "entities": ("Items are entity pages. Fix with entity_facts (add_fact / edit_fact / remove_fact / move_fact "
                 "(misfiled) / add_alias / remove_alias), change_entity (update) or link_entities (relate); a gap the user "
                 "can't fill now goes in mark todo." + _TIMELINE),
    "rules": ("Items are rule / preference lines (line:<page>#<hash>) on the Rules page and project pages. Ask whether "
              "each still holds, is a rule (must) or a preference (default), and is scoped right; fix with write_wiki "
              "edit on its page; never drop a rule without the user's yes."),
    "skills": ("Items are skills (skill:<name>). Read each with the user: still needed, steps right, pitfalls missing; "
               "fix with manage_skills; one that duplicates another: ask, then merge or bin."),
}
_ALONE = {
    "projects": ("Items are projects (project:<id>). The user goes through them alone, one at a time, and edits the card "
                 "on the page; each project's questions are already on it. You are woken by their answers. Carry each "
                 "answer into that project (manage_project with its id: update_card, update_main, log; change_task for a "
                 "next step) and only what the answer says; last progress is set only when the user says there was some. "
                 "Then end the turn: no plan, no helpers, no Start, no questions of your own unless an answer can't be "
                 "carried out as it stands. Never move the walk or mark a project: the user's Next does that."),
}


def _list_texts(lst: str) -> Dict[str, str]:
    items = _LIST_ITEMS.get(lst, "")
    return {
        ASK: ("Before the plan (reading only):\n- " + items + "\n"
              "- Read: manage_review pack (the items, their review state) and what they refer to; a long list: helpers "
              "(delegate_task, read-only now) for parts of it.\n"
              "- Store each item's checks (manage_review checks pages=[{path: <item ref>, checks}]): doubts, contradictions, gaps such as "
              "missing facts, wrong kind or scope.\n"
              "- Then one question round, required: one ask_user card about what shapes the plan." + _ROUND_END),
        PLAN: ("The plan: propose_plan with slice {topic, goal, must, now, should, gaps}. End the turn; the user presses "
               "Start. A change request wakes you: revise with propose_plan."),
        WORK: ("After Start:\n- " + items + "\n" + _WALK.format(items="items") +
               "- From each answer: fix with the item's own tools, then manage_review mark path=<item ref> (moves on)."
               + _BATCH + "\n- Finish: manage_review close, then report." + _CLAIM),
    }


def text(kind: str, block: str) -> str:
    """Block ``ask`` | ``plan`` | ``work`` of a project kind."""
    from src.projects import review_lists
    if kind == C.PROJECT_KIND_WIKI_STRUCTURE:
        return _STRUCTURE[block]
    if kind == C.PROJECT_KIND_WIKI_REVIEW:
        return _REVIEW[block]
    lst = review_lists.list_of_kind(kind)
    return _ALONE[lst] if lst in _ALONE else _list_texts(lst)[block]
