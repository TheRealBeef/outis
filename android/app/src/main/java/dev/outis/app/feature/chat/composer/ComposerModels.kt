package dev.outis.app.feature.chat.composer

import dev.outis.app.core.network.PlanState
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** A reference matched to the next message (`refs` item, src/agent/context/refs.py:35-54). */
data class Ref(val kind: String, val id: String, val label: String) {
    fun same(o: Ref): Boolean = kind == o.kind && id == o.id
}

/** An upload in the strip: [id] is set once `POST /api/upload` answered. */
data class Upload(
    val key: String,
    val name: String,
    val mime: String,
    val size: Long,
    val progress: Float = 0f,
    val id: String? = null,
    val error: String? = null,
    /** The picked content URI (string), so an image can be cropped and uploaded again. */
    val source: String? = null,
    /** An image's longest side in pixels (null = unknown / not an image), for the "Full" size toggle. */
    val longest: Int? = null,
    /** Uploaded marked "from outside sources" (chat/fileHandler.js `_outside`). */
    val outside: Boolean = false,
) {
    val done: Boolean get() = id != null
    val isImage: Boolean get() = mime.startsWith("image/") || Regex("""\.(png|jpe?g|gif|webp|svg|bmp)$""", RegexOption.IGNORE_CASE).containsMatchIn(name)
}

/**
 * What each chip kind is, from static/js/chat/chipKinds.js:39-60: label, what happens on send, and strip
 * order. [group] is the web's (0 uploads, 1 references, 2 Lookout notes, 3 other one-shot, 4 chat-scoped);
 * [sub] orders the chat-scoped run as the design lists it: loop, pins, tool grants, project.
 */
enum class ChipKind(val label: String, val send: String, val group: Int, val sub: Int = 0, val chatScoped: Boolean = false) {
    UPLOAD("Upload", "uploaded and sent with your next message", 0),
    IMAGE("Image", "uploaded and shown to the model with your next message", 0),
    ENTITY("Entity", "looked up and given to the model with your next message", 1),
    REF("Ref", "read and given to the model with your next message", 1),
    URL("Page", "fetched and given to the model with your next message", 1),
    LOOKOUT("Lookout note", "goes with your next message", 2),
    OTHER("Item", "goes with your next message", 3),
    LOOP("Wakeup", "the agent continues this chat by itself then", 4, 0, true),
    PIN("Pinned", "given to the model with every message in this chat", 4, 1, true),
    GRANT("Tool", "offered to the model with every message in this chat", 4, 2, true),
    /** A tool toggle that is on (Web, Shell, Research, Workspace); × turns it off. */
    TOOL("Tool", "offered to the model with every message", 5),
    /** Chat Overrides inject (static/js/chat/presets.js `#character-indicator-btn`); × turns it off. */
    OVERRIDES("Chat Overrides", "your text is added around every message you send", 5, 1),
}

/** Kind names of reference chips (chat/chipKinds.js labels). */
fun refKindLabel(kind: String): String = when (kind) {
    "note" -> "Wiki page"; "todo" -> "Task"; "doc" -> "Doc"; "chat" -> "Chat"; "memory" -> "Memory"
    "file" -> "File"; "workspace" -> "Workspace"; "url" -> "Page"; "entity" -> "Entity"
    else -> kind.replaceFirstChar { it.uppercase() }
}

/** One chip in the strip. [ref] / [itemId] say what × or the pin act on. */
data class Chip(
    val kind: ChipKind,
    val label: String,
    val itemId: String,
    val ref: Ref? = null,
    val muted: Boolean = false,
    val progress: Float? = null,
    val error: String? = null,
) {
    val kindLabel: String get() = ref?.let { if (kind == ChipKind.PIN) "Pinned " + refKindLabel(it.kind).lowercase() else refKindLabel(it.kind) } ?: kind.label

    /** "<Kind>: <name> — <what happens on send>" (chat/chipKinds.js `chipSummary`). */
    val summary: String get() {
        val n = label.replace(Regex("""\s+"""), " ").trim().let { if (it.length > 80) it.take(79) + "…" else it }
        return "$kindLabel: $n — ${kind.send}" + if (muted) " (switched off)" else ""
    }
}

object ChipStrip {
    /** References and pins together (chat/contextRefs.js:22, 73; the server keeps 8, src/constants.py CONTEXT_REF_MAX). */
    const val MAX_REFS = 8

    /** Every chip in the web's order: by group, then the chat-scoped sub order, then the order they came in. */
    fun order(chips: List<Chip>): List<Chip> =
        chips.withIndex().sortedWith(compareBy({ it.value.kind.group }, { it.value.kind.sub }, { it.index })).map { it.value }

    /** Whether one more one-shot ref fits. */
    fun canAdd(refs: List<Ref>, pins: List<Ref>): Boolean = refs.size + pins.size < MAX_REFS

    /** chat/contextRefs.js `addRef`: no duplicates, not when pinned, at most [MAX_REFS] with the pins; null when refused. */
    fun addRef(refs: List<Ref>, pins: List<Ref>, ref: Ref): List<Ref>? {
        if (ref.id.isBlank() || refs.any { it.same(ref) } || pins.any { it.same(ref) }) return null
        if (!canAdd(refs, pins)) return null
        return refs + ref.copy(label = ref.label.ifBlank { ref.id }.take(200))
    }

    fun build(
        uploads: List<Upload>,
        mentions: List<PickedMention>,
        refs: List<Ref>,
        lookout: List<Pair<String, String>>,
        loops: List<Pair<String, String>>,
        pins: List<Ref>,
        grants: List<Triple<String, String, Boolean>>,
        tools: List<Pair<String, String>> = emptyList(),
        overrides: Boolean = false,
    ): List<Chip> {
        val out = mutableListOf<Chip>()
        uploads.forEach { u ->
            out += Chip(if (u.isImage) ChipKind.IMAGE else ChipKind.UPLOAD, u.name, u.key, progress = if (u.done) null else u.progress, error = u.error)
        }
        mentions.forEach { m -> out += Chip(ChipKind.ENTITY, "@" + m.name, "mention:${m.start}") }
        refs.forEach { r -> out += Chip(if (r.kind == "url") ChipKind.URL else ChipKind.REF, r.label, "${r.kind}:${r.id}", ref = r) }
        lookout.forEach { (id, text) -> out += Chip(ChipKind.LOOKOUT, text, id) }
        loops.forEach { (id, text) -> out += Chip(ChipKind.LOOP, text, id) }
        pins.forEach { r -> out += Chip(ChipKind.PIN, r.label, "${r.kind}:${r.id}", ref = r) }
        grants.forEach { (name, label, active) -> out += Chip(ChipKind.GRANT, label, name, muted = !active) }
        tools.forEach { (id, label) -> out += Chip(ChipKind.TOOL, label, id) }
        if (overrides) out += Chip(ChipKind.OVERRIDES, "Inject on", "overrides")
        return order(out)
    }
}

/** Upload limit, checked before upload: app spec `uploads.chat_max_bytes` (DEFAULT_CHAT_UPLOAD_MAX_BYTES). */
object UploadRules {
    val MAX_BYTES: Long get() = dev.outis.app.core.network.AppSpecs.current.chatUploadMaxBytes
    /** Files per message (static/js/chat/fileHandler.js:135 `MAX_FILES`). */
    const val MAX_FILES = 10

    /** Null when the file may be uploaded, else the message to show. Unknown size (<0) is checked after reading. */
    fun check(name: String, size: Long): String? = when {
        size == 0L -> "$name is empty."
        size > MAX_BYTES -> "$name is ${mb(size)}; the limit is ${mb(MAX_BYTES)}."
        else -> null
    }

    fun mb(bytes: Long): String = if (bytes >= 1024 * 1024) "%.1f MB".format(bytes / 1048576.0) else "${(bytes + 1023) / 1024} KB"
}

/** The tool toggles the composer shows (the web's Web / Shell / Research / Group / Workspace controls). */
data class ToolToggles(
    val web: Boolean = true,
    val shell: Boolean = true,
    val research: Boolean = false,
)

/** What the server lets this user use (`GET /api/auth/status` `privileges`, core/auth.py:24-39). */
data class Privileges(
    val agent: Boolean = true,
    val bash: Boolean = true,
    val research: Boolean = true,
)

/** A model route picked in the model sheet; sent as `selected_*` (static/js/chat/index.js:2763-2765). */
data class ModelPick(val model: String, val endpointUrl: String, val endpointId: String?, val endpointName: String? = null)

/** Everything a send carries besides the text. */
data class SendInputs(
    val personaId: String?,
    val agentMode: Boolean,
    val planState: PlanState,
    val toggles: ToolToggles,
    val privileges: Privileges = Privileges(),
    val incognito: Boolean = false,
    val workspace: String? = null,
    val refs: List<Ref> = emptyList(),
    val model: ModelPick? = null,
    /** The Thinking choice for a chat that does not exist yet ("", "on", "off", "effort:<level>"). */
    val thinkingForNewChat: String? = null,
)

/** Plan events from the chat (its plan card was approved: the server turned that chat's plan into auto). */
object PlanEvents {
    val approved = kotlinx.coroutines.flow.MutableSharedFlow<String>(extraBufferCapacity = 8)
}

/** How the Plan control follows personas and taps (agent/personaChooser.js `_applyMode`). Pure, unit-tested. */
object PlanRules {
    /** A chat opened: a locked persona forces Plan; else the chat's remembered state; else Plan for a new chat whose persona defaults to it. */
    fun onLoad(p: Persona?, remembered: PlanState?, newChat: Boolean): PlanState = when {
        p?.planLocked == true -> PlanState.PLAN
        remembered != null -> remembered
        newChat && p?.planDefault == true -> PlanState.PLAN
        else -> PlanState.AUTO
    }

    /**
     * The chat's state once its load finished: a change made while loading ([before] -> [now]) wins;
     * otherwise the server's [stored] state; the cache [now] when the read failed.
     */
    fun loaded(before: PlanState?, now: PlanState?, stored: PlanState?): PlanState? = if (now != before) now else stored ?: now

    /** A persona was picked: its default (or lock) sets Plan; a non-default one leaves Plan for Auto and keeps the others. */
    fun onPick(p: Persona, current: PlanState): PlanState = when {
        p.planLocked || p.planDefault -> PlanState.PLAN
        current == PlanState.PLAN -> PlanState.AUTO
        else -> current
    }

    /** A tap on the Plan pill: the next state, or Plan again while the persona locks it. */
    fun onTap(current: PlanState, locked: Boolean): PlanState = if (locked) PlanState.PLAN else current.next()

    /** `/plan` usage (the hint for an unknown first word). */
    const val USAGE = "Usage: /plan [plan|autoplan|goal|auto|off] [request]"

    /**
     * `/plan [plan|autoplan|goal|auto|off] [request]`: the state (no argument or `plan` = plan, `autoplan`, `goal`, `auto` / `off` = auto)
     * and the request after it ("" when none). Any other first word starts the request itself, sent in Plan mode
     * (the old `/plan <request>`); never null (kept nullable for callers).
     */
    fun parseArg(arg: String): Pair<PlanState, String>? {
        val t = arg.trim()
        if (t.isEmpty()) return PlanState.PLAN to ""
        val parts = t.split(Regex("\\s+"), limit = 2)
        val word = parts[0]
        val rest = parts.getOrNull(1)?.trim().orEmpty()
        val s = when (word.lowercase()) {
            "plan" -> PlanState.PLAN
            "autoplan" -> PlanState.AUTOPLAN
            "goal" -> PlanState.GOAL
            "auto", "off" -> PlanState.AUTO
            else -> return PlanState.PLAN to t
        }
        return s to rest
    }

    /** The pill's accessibility line for [s] (what it does now, and what a tap does). */
    fun describe(s: PlanState, locked: Boolean): String = when {
        locked -> "Plan (locked)"
        s == PlanState.AUTO -> "Plan: agent decides (tap: plan first)"
        s == PlanState.PLAN -> "Plan first: proposes a plan and stops (tap: automatic planning)"
        s == PlanState.AUTOPLAN -> "Automatic planning: plans first, auto-review approves, runs on (tap: goal)"
        else -> "Goal: keeps working turn after turn until it is met (tap: agent decides)"
    }
}

/**
 * The Plan state each chat had in this composer: a cache of the server's per-chat state
 * (`/api/plans/state`). A new chat's state is kept under [NEW] and moves to the session id the
 * chat gets on its first send (that send's `plan_state` saves it on the server).
 */
class PlanMemory {
    private val states = HashMap<String, PlanState>()

    fun get(sessionId: String?): PlanState? = states[sessionId ?: NEW]

    fun put(sessionId: String?, s: PlanState) { states[sessionId ?: NEW] = s }

    /** The new chat got [sessionId]: its state now belongs to that chat. */
    fun adopt(sessionId: String) { states.remove(NEW)?.let { states[sessionId] = it } }

    /** The server turned an approved plan's chat from plan into auto. */
    fun planApproved(sessionId: String) { if (states[sessionId] == PlanState.PLAN) states[sessionId] = PlanState.AUTO }

    companion object { const val NEW = "new" }
}

/**
 * Builds the `/api/chat_stream` form fields the composer owns, with the server's names
 * (src/chat/routes/chat.py:1989-2070) and the web's value formats (static/js/chat/index.js:2746-2866).
 * `mode` / `plan_state` / `attachments` are carried by [TurnRequest.agentMode] / [TurnRequest.planState] /
 * [TurnRequest.attachmentIds] and so are not repeated here.
 */
object TurnFields {
    fun effectiveAgent(i: SendInputs): Boolean =
        i.privileges.agent && !researchOn(i) && (i.agentMode || i.planState != PlanState.AUTO)

    fun researchOn(i: SendInputs): Boolean = i.toggles.research && i.privileges.research

    /** The `plan_state` sent: [PlanState.AUTO] with Research on or without the agent privilege. Any other state forces agent mode. */
    fun effectivePlan(i: SendInputs): PlanState = if (researchOn(i) || !i.privileges.agent) PlanState.AUTO else i.planState

    fun build(i: SendInputs): Map<String, String> {
        val agent = effectiveAgent(i)
        val out = linkedMapOf<String, String>()
        i.personaId?.takeIf { it.isNotBlank() }?.let { out["preset_id"] = if (it.startsWith("persona:")) it else "persona:$it" }
        out["allow_web_search"] = i.toggles.web.toString()
        if (i.toggles.web && !agent) out["use_web"] = "true"
        // Shell is an agent tool; chat mode never offers it (app.js:1808).
        out["allow_bash"] = (i.toggles.shell && agent && i.privileges.bash).toString()
        if (researchOn(i)) out["use_research"] = "true"
        if (i.incognito) out["incognito"] = "true"
        i.workspace?.trim()?.takeIf { it.isNotEmpty() }?.let { out["workspace"] = it }
        if (i.refs.isNotEmpty()) {
            out["refs"] = JsonArray(i.refs.take(ChipStrip.MAX_REFS).map { r ->
                buildJsonObject { put("kind", r.kind); put("id", r.id); put("label", r.label.take(200)) }
            }).toString()
        }
        i.model?.let { m ->
            out["selected_model"] = m.model
            out["selected_endpoint_url"] = m.endpointUrl
            m.endpointId?.takeIf { it.isNotBlank() }?.let { out["selected_endpoint_id"] = it }
        }
        when (val t = i.thinkingForNewChat) {
            null, "", "default" -> Unit
            "on", "off" -> out["thinking_mode"] = t
            else -> if (t.startsWith("effort:")) out["reasoning_effort"] = t.removePrefix("effort:")
        }
        return out
    }
}
