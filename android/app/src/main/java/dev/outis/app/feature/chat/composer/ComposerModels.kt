package dev.outis.app.feature.chat.composer

import dev.outis.app.core.network.PlanState
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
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

/** The tool toggles the composer shows (the web's Web / Shell / Group / Workspace controls). */
data class ToolToggles(
    val web: Boolean = true,
    val shell: Boolean = true,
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

/** The chat's type as the server sees it (`GET /api/plans/state`, the snapshot's `chat_type`; src/plans/state.py `view`). */
data class ChatTypeView(
    val state: PlanState = PlanState.AUTO,
    /** Who approves a plan here: `ask` (the user) or `auto` (auto-review); "" = not known yet. */
    val approval: String = "",
    /** [approval] was picked for this chat (else it follows the approval setting). */
    val approvalSet: Boolean = false,
    /** A goal runs: the type stays until it ends. */
    val running: Boolean = false,
    /** Marker id -> what became of the agent's switch (`undone`, `approved`, `ended`…); only switches that are over. */
    val lines: Map<String, String> = emptyMap(),
) {
    companion object {
        fun from(o: JsonObject?): ChatTypeView? {
            val state = PlanState.fromWire(o?.str("state")) ?: return null
            return ChatTypeView(state, o?.str("approval").orEmpty(), o?.bool("approval_set") == true, o?.bool("running") == true,
                (o?.get("lines") as? JsonObject)?.mapNotNull { (k, v) -> (v as? kotlinx.serialization.json.JsonPrimitive)?.content?.takeIf { it.isNotBlank() }?.let { k to it } }.orEmpty().toMap())
        }
    }
}

/** What the chat screen learned about a chat's type, for the composer. */
object ChatTypes {
    /** A live snapshot asked for at [at] (elapsed ms): a change made after that wins. */
    data class Snapshot(val sessionId: String, val view: ChatTypeView, val at: Long)

    val snapshots = kotlinx.coroutines.flow.MutableSharedFlow<Snapshot>(extraBufferCapacity = 8)
    /** The server changed this chat's type (a plan approved, the agent's switch, Undo): read it again. */
    val changed = kotlinx.coroutines.flow.MutableSharedFlow<String>(extraBufferCapacity = 8)
}

/** How the chat's type follows personas, steps and slash commands. Pure. */
object PlanRules {
    /** A chat opened: a locked persona means Plan; else the chat's own type; else Plan for a new chat whose persona defaults to it. */
    fun onLoad(p: Persona?, known: ChatTypeView?, newChat: Boolean): ChatTypeView {
        val v = known ?: ChatTypeView()
        return when {
            v.running -> v
            p?.planLocked == true -> v.copy(state = PlanState.PLAN)
            newChat && p?.planDefault == true && v.state == PlanState.AUTO -> v.copy(state = PlanState.PLAN)
            else -> v
        }
    }

    /**
     * The chat's type once its load finished: a change made while loading ([before] -> [now]) wins;
     * otherwise the server's [stored] one; the cache [now] when the read failed.
     */
    fun loaded(before: ChatTypeView?, now: ChatTypeView?, stored: ChatTypeView?): ChatTypeView? = if (now != before) now else stored ?: now

    /** A persona was picked: its lock or default means Plan; leaving such a persona turns Plan back into Auto. */
    fun onPick(from: Persona?, to: Persona, current: PlanState): PlanState = when {
        to.planLocked -> PlanState.PLAN
        to.planDefault -> if (current == PlanState.AUTO) PlanState.PLAN else current
        (from?.planLocked == true || from?.planDefault == true) && current == PlanState.PLAN -> PlanState.AUTO
        else -> current
    }

    fun types(research: Boolean): List<PlanState> = PlanState.entries.filter { it != PlanState.RESEARCH || research }

    /** Why a Nobody chat can't have the type, or null (web chatType.js `blocked`). */
    fun privateRefusal(t: PlanState): String? = when (t) {
        PlanState.AUTO -> null
        PlanState.GOAL -> "Not in a Nobody chat: nothing of it is saved, so it can't keep working by itself"
        PlanState.RESEARCH -> "Not in a Nobody chat: nothing of it is saved, a report would be"
        else -> "Not in a Nobody chat: only Web works there"
    }

    /** The swipe's next type; [back] = the one before. */
    fun next(current: PlanState, research: Boolean, back: Boolean = false): PlanState =
        types(research).let { it[(it.indexOf(current) + if (back) it.size - 1 else 1) % it.size] }

    /** `/plan [type] [request]`: the type (none = plan) and the request after it; any other first word starts the request. */
    fun parseArg(arg: String): Pair<PlanState, String> {
        val t = arg.trim()
        val parts = t.split(Regex("\\s+"), limit = 2)
        val word = parts[0].lowercase()
        val state = if (word == "off") PlanState.AUTO else PlanState.entries.firstOrNull { it.wire == word }
        return if (state == null) PlanState.PLAN to t else state to parts.getOrNull(1)?.trim().orEmpty()
    }

    /** What a slash command without a request answers. */
    fun said(s: PlanState): String = when (s) {
        PlanState.AUTO -> "Auto: the agent picks what fits."
        PlanState.ASK -> "Ask: the chat only looks and answers; it changes nothing."
        PlanState.PLAN -> "Plan: the agent makes a plan before it changes anything."
        PlanState.GOAL -> "Goal: your next message is the goal; the chat keeps working until it is done and checked."
        PlanState.RESEARCH -> "Research: your next message is the question; many sources are read and a report is written."
    }
}

/**
 * The type each chat had in this composer: a cache of the server's (`/api/plans/state`). A new chat's is kept
 * under [NEW] and moves to the session id the chat gets on its first send (that send's `plan_state` saves it).
 */
class PlanMemory {
    private val views = HashMap<String, ChatTypeView>()

    fun get(sessionId: String?): ChatTypeView? = views[sessionId ?: NEW]

    fun put(sessionId: String?, v: ChatTypeView) { views[sessionId ?: NEW] = v }

    fun adopt(sessionId: String) { views.remove(NEW)?.let { views[sessionId] = it } }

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
        !i.incognito && i.privileges.agent && (i.agentMode || i.planState == PlanState.PLAN || i.planState == PlanState.GOAL)

    /** The type sent: Auto in a private chat; Goal and Plan need the agent. */
    fun effectivePlan(i: SendInputs): PlanState = when {
        i.incognito -> PlanState.AUTO
        !i.privileges.agent && (i.planState == PlanState.PLAN || i.planState == PlanState.GOAL) -> PlanState.AUTO
        else -> i.planState
    }

    fun build(i: SendInputs): Map<String, String> {
        val agent = effectiveAgent(i)
        val out = linkedMapOf<String, String>()
        i.personaId?.takeIf { it.isNotBlank() }?.let { out["preset_id"] = if (it.startsWith("persona:")) it else "persona:$it" }
        out["allow_web_search"] = i.toggles.web.toString()
        if (i.toggles.web && !agent) out["use_web"] = "true"
        // Shell is an agent tool; chat mode never offers it (app.js:1808).
        out["allow_bash"] = (i.toggles.shell && agent && i.privileges.bash).toString()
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
