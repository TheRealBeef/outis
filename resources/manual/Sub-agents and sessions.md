---
area: agents
title: Sub-agents and sessions
summary: "Agent working with other models and chats: asking a named model, the teacher (through ask_lookout), and chats as tools (create, list, manage, message, search, read). Helpers (sub-agents): Continuations and helpers."
---
# Sub-agents and sessions

Agent working with other models and chats: asking a named model, the teacher (through ask_lookout), and chats as tools (create, list, manage, message, search, read). Helpers (sub-agents): Continuations and helpers.

## What it is

- Other model: a model you name on a configured host (`model` or `model@endpoint_name`). One-shot, no tools. Only when you name the model; a second look goes to the Lookout, work to a sub-agent.
- Teacher: stronger model (Teacher role) for when the agent is stuck. Asked on demand through `ask_lookout` with `escalate` on, or automatically after a failed agent turn (teacher escalation), which can save a skill.
- Helpers (sub-agents for side work), loops and wakeups: [[Manual/Continuations and helpers]].
- Chats as tools: agent creates, lists, renames, archives, forks, truncates, deletes your chats, sends a message into another chat, searches and reads old transcripts. "Session" = internal word for chat.

## Where in the UI

- Chat: each call is a tool row. Results of model calls show as tool output.
- Teacher escalation: banner in chat "Teacher takeover: escalating to ...", then "Skill learned: ..." (or "Teacher could not solve it" / "Skill not saved").
- `list_sessions` links (`[title](#session-id)`) open that chat on click.
- New chats made by the agent appear in the Chats menu and the Chats window ([[Manual/Chat and personas#Manage chats]]).
- Settings > Agent Tools > Tools card, Agents & sessions group: tool on/off switches (gear opens the tool's settings).

## What you can do

### Second opinion

- "Ask qwen3-32b what it thinks of this plan": agent calls `chat_with_model`. Model sees only that one message, not the chat.
- A second look without naming a model: `ask_lookout` ([[Manual/Lookout]]).

### Ask the teacher

- "Ask the teacher" / agent stuck: `ask_lookout` with `escalate` on and the whole problem in `question` (the teacher does not read the chat). Goes to the Teacher role model (`teacher_model`). When its guidance is a reusable procedure it proposes a skill; the agent saves it with `manage_skills` (usual approval).
- Automatic escalation: agent mode, `teacher_enabled` on, `teacher_model` set. After a turn that fails (error patterns in tool output or reply), the teacher gets the failed context, answers, and writes a skill page (`Skills/<name>.md`) so the agent can do it alone next time ([[Manual/Integrations and skills#Write a skill]]). Skill saved only if the teacher's own answer passes the same check.

### Delegate to a sub-agent

- Helpers (background sub-agents) and their cards: [[Manual/Continuations and helpers#Helpers]].

### Manage chats by asking

- "Make a new chat called Garden": `create_session`. New chat copies this chat's model, endpoint, thinking, temperature, memory and skill switches, workspace.
- "List my chats about taxes": `list_sessions` with `filter`.
- "Archive / rename / favourite / fork / trim that chat": `manage_session`.
- "Send this to my Research chat": `send_to_session`; that chat's model answers with its own history; both messages saved there.

### Find old conversations

- "What did we decide last week about the router?": `search_chats` (keyword; this chat incl. compacted turns, other chats, archived chats; tool calls and results too).
- Then `read_chat` around a hit for the exact exchange. Also recovers details a compaction summary dropped ([[Manual/Context and compaction]]).

## Agent tools

- `chat_with_model`: [[Manual/Reference/Tools#chat_with_model]]
  - `model`, `message`. Reply up to one tool result (100,000 chars on big windows).
- `ask_lookout`: [[Manual/Reference/Tools#ask_lookout]]
  - `question`, `focus`, `escalate` (true = ask the teacher). Teacher reply cut at 8,000 chars. Error when no teacher configured.
- `create_session`: [[Manual/Reference/Tools#create_session]]
  - `name`. No model parameter (copies this chat's settings).
- `list_sessions`: [[Manual/Reference/Tools#list_sessions]]
  - Optional `filter` on chat name.
- `manage_session`: [[Manual/Reference/Tools#manage_session]]
  - `rename` (value = name), `archive`, `unarchive`, `delete`, `important` / `unimportant` (favourite), `truncate` (value = keep last N, default 10), `fork` (value = keep first N, 0 = all; new chat). `session_id` from `list_sessions` or `current`.
- `send_to_session`: [[Manual/Reference/Tools#send_to_session]]
  - `session_id`, `message`. Not for reading old chats.
- `search_chats`: [[Manual/Reference/Tools#search_chats]]
  - `query`, `scope` `this_chat` / `all` (default) / a session id. Returns message ids + context.
- `read_chat`: [[Manual/Reference/Tools#read_chat]]
  - `session_id` (or `current`), `around` (message id), `start` / `end` (index, 0 = oldest), `last` (default 20). Includes tool calls and compacted turns.

## Settings

None of its own. Related:
- `teacher_model`, `teacher_enabled`, `teacher_tier2_enabled`, `utility_model` (helper `fast`): [[Manual/Reference/Settings#Roles]], [[Manual/Model hosts#Assign roles]]. Set on Settings > Roles: Teacher row (host + model; options Ask automatically = `teacher_enabled`, Self-check = `teacher_tier2_enabled`).
- `agent_verifier_subagent`: [[Manual/Chat and personas]].

### Teacher

- Automatic escalation needs both `teacher_enabled` and `teacher_model`; `ask_lookout` `escalate` needs only `teacher_model`. Only agent-mode turns escalate (not the Chat persona).
- Self-check (`teacher_tier2_enabled`): the model also judges turns without error patterns (extra call per turn); a turn it judges failed escalates too.
- Teacher-created skills carry a "teacher-created" badge in Skills.

## Automations

- No built-ins. Automation tool family Memory (read) includes `search_chats` and `read_chat`: [[Manual/Automations and wizards]].

## Tips & limits

- `chat_with_model`, `ask_lookout` with `escalate`, `send_to_session` send text to other models (may cost money, outside data back).
- Agent cannot delete the chat it is in, cannot delete a favourite, cannot unfavourite your chats. Its `delete` moves the chat to the Trash.
- `delete` and `truncate` are high danger: approval gate and reviewer decide ([[Manual/Safety and approvals]]). Deleted chats: Trash ([[Manual/Safety and approvals#Trash and Undo]]).
- `search_chats` / `read_chat` admin only (single-user owner counts as admin).
- Use ids from `list_sessions`; never guessed ids.

## See also

- [[Manual/Chat and personas]]: chats, personas, `/chats` commands
- [[Manual/Model hosts]]: endpoints, utility and teacher roles
- [[Manual/Integrations and skills]]: skills the teacher writes
- [[Manual/Context and compaction]]: compacted turns, recap
- [[Manual/Manual]]: all areas
