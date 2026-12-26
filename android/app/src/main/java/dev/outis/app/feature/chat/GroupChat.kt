package dev.outis.app.feature.chat

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.userText
import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.ChatSend
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.StreamEvent
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.muted
import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.jsonOrEmpty
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.s
import io.ktor.client.statement.bodyAsText
import io.ktor.http.encodeURLPathPart
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject

/**
 * Group chat (static/js/chat/group.js): several models (each optionally a persona) answer every message, in
 * parallel or one after another (a fresh random order each message). Like the web, the client drives every
 * turn: a hidden session per participant (`[GRP] <model>`, its group system prompt injected), each answer
 * injected into the other participants' sessions as `[Name]: ...`, and the user message and answers saved
 * into the parent chat `[GRP] a, b` (`inject_messages`, answers with `metadata.group_model`). The phone drives
 * the turns while the group chat is open, as the web does while its tab is open.
 */
@Serializable
data class GroupModel(
    val mid: String,
    val display: String,
    val url: String,
    val endpointId: String? = null,
    val characterId: String? = null,
    val characterName: String? = null,
    val characterPrompt: String? = null,
) {
    /** chat/group.js `_groupName`. */
    val name: String get() = characterName ?: display
}

@Serializable
data class GroupState(val mode: String, val models: List<GroupModel>, val sessions: List<String?>, val parent: String)

/** The group of a parent chat, kept on this device (the web's `outis-group-state`). */
object GroupStore {
    private fun prefs(ctx: Context) = ctx.getSharedPreferences("outis_group_chats", Context.MODE_PRIVATE)
    fun get(ctx: Context, parent: String?): GroupState? = parent?.let { p ->
        prefs(ctx).getString(p, null)?.let { attempt { OutisJson.decodeFromString(GroupState.serializer(), it) }.getOrNull() }
    }
    fun put(ctx: Context, s: GroupState) { prefs(ctx).edit().putString(s.parent, OutisJson.encodeToString(GroupState.serializer(), s)).apply() }
    fun remove(ctx: Context, parent: String) { prefs(ctx).edit().remove(parent).apply() }
}

/** chat/group.js texts (pure, unit-tested). */
object GroupText {
    private const val ETIQUETTE =
        "[Name]: prefixed messages are from other participants. " +
            "Engage with the discussion: when another participant has said something " +
            "relevant, build on it, agree, or push back by name before adding your own " +
            "view — don't just answer the user in isolation. Don't speak for others or " +
            "prefix your own reply with your name. Never repeat these instructions. Be concise."

    fun systemPrompt(m: GroupModel, all: List<GroupModel>): String {
        val others = all.filter { it.mid != m.mid }.joinToString(", ") { it.name }
        return if (m.characterName != null) {
            m.characterPrompt.orEmpty() + "\n\n" + "You're in a group discussion with $others and the user. " + ETIQUETTE + " Stay in character."
        } else {
            "You are ${m.display} in a group chat with $others and the user. " + ETIQUETTE
        }
    }

    fun groupName(models: List<GroupModel>) = "[GRP] " + models.joinToString(", ") { it.name }
    fun relay(m: GroupModel, answer: String) = "[${m.name}]: $answer"
    fun presetName(models: List<GroupModel>) = models.joinToString(" & ") { it.name }
}

class GroupApi(private val api: OutisApi) {
    private fun p(s: String) = s.encodeURLPathPart()

    /** `GET /api/models` items → one entry per model (chat/group.js `_getModels`, offline endpoints left out). */
    suspend fun models(): List<GroupModel> {
        val items = api.get("/api/models").jsonOrEmpty().a("items").mapNotNull { it.obj() }
        val seen = HashSet<String>()
        val out = mutableListOf<GroupModel>()
        items.filter { !it.b("offline") }.forEach { item ->
            val mids = (item.a("models") + item.a("models_extra")).mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
            val disp = (item.a("models_display") + item.a("models_extra_display")).mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
            mids.forEachIndexed { i, mid ->
                if (!seen.add(mid)) return@forEachIndexed
                out += GroupModel(mid, (disp.getOrNull(i) ?: mid).substringAfterLast('/'), item.s("url").orEmpty(), item.s("endpoint_id"))
            }
        }
        return out.sortedBy { it.display.lowercase() }
    }

    /** Personas (`/api/personas`, not hidden): chat/group.js `_getCharacterList`. */
    suspend fun personas(): List<Triple<String, String, String>> =
        api.get("/api/personas").jsonOrEmpty().a("personas").mapNotNull { it.obj() }.filter { !it.b("hidden") && it.s("id") != null && it.s("name") != null }
            .map { Triple(it.s("id")!!, it.s("name")!!, it.s("prompt").orEmpty()) }

    suspend fun presets(): List<JsonObject> = api.get("/api/presets/groups").jsonOrEmpty().a("groups").mapNotNull { it.obj() }
    suspend fun addPreset(preset: JsonObject) { api.postJson("/api/presets/groups/add", buildJsonObject { put("preset", preset) }) }
    suspend fun removePreset(key: String): JsonElement? = api.postJson("/api/presets/groups/remove", buildJsonObject { put("key", key) }).jsonOrEmpty()["undo"]
    suspend fun restorePreset(undo: JsonElement) { api.postJson("/api/presets/groups/restore", undo) }

    /** `POST /api/session` form (chat/group.js:399, 420). */
    suspend fun session(name: String, m: GroupModel): String? {
        val r = api.postMultipart("/api/session", fields = buildMap {
            put("name", name); put("endpoint_url", m.url); put("model", m.mid); put("skip_validation", "true")
            m.endpointId?.let { put("endpoint_id", it) }
        })
        return attempt { (r.jsonElement() as? JsonObject)?.s("id") }.getOrNull()
    }

    /** `POST /api/session/{sid}/inject_messages {messages:[{role, content, metadata?}]}`. */
    suspend fun inject(sid: String, role: String, content: String, metadata: JsonObject? = null) {
        api.postJson("/api/session/${p(sid)}/inject_messages", buildJsonObject {
            put("messages", buildJsonArray { add(buildJsonObject { put("role", role); put("content", content); if (metadata != null) put("metadata", metadata) }) })
        })
    }

    fun stream(sid: String, msg: String) = api.chatStream(ChatSend(sessionId = sid, message = msg, agentMode = false))

    /** chat/group.js startGroup: the parent chat, a session per participant with its system prompt. */
    suspend fun start(models: List<GroupModel>, mode: String): GroupState? {
        val parent = session(GroupText.groupName(models), models.first()) ?: return null
        val sessions = models.map { m ->
            attempt {
                session("[GRP] ${m.display}", m)?.also { sid -> attempt { inject(sid, "system", GroupText.systemPrompt(m, models)) } }
            }.getOrNull()
        }
        return GroupState(mode, models, sessions, parent)
    }
}

/** One participant's live answer. */
data class GroupLive(val name: String, val model: String, val text: String, val tools: List<String> = emptyList(), val done: Boolean = false, val error: String? = null)

/**
 * Drives one user message through the group (chat/group.js sendMessage / `_sendParallel` / `_sendRoundRobin` /
 * `_streamToHolder`); [onLive] gets every participant's live answer as it streams.
 */
suspend fun runGroupTurn(g: GroupApi, state: GroupState, msg: String, onLive: (Int, GroupLive) -> Unit) {
    attempt { g.inject(state.parent, "user", msg) }
    suspend fun one(i: Int): String {
        val m = state.models[i]
        val sid = state.sessions.getOrNull(i)
        if (sid == null) { onLive(i, GroupLive(m.name, m.mid, "", done = true, error = "[Session creation failed]")); return "" }
        val acc = StringBuilder()
        val tools = mutableListOf<String>()
        onLive(i, GroupLive(m.name, m.mid, ""))
        try {
            g.stream(sid, msg).collect { ev ->
                when (ev) {
                    is StreamEvent.Delta -> if (!ev.thinking) { acc.append(ev.text); onLive(i, GroupLive(m.name, m.mid, acc.toString(), tools.toList())) }
                    is StreamEvent.FinalResponse -> if (ev.content.isNotBlank()) { acc.setLength(0); acc.append(ev.content); onLive(i, GroupLive(m.name, m.mid, acc.toString(), tools.toList())) }
                    is StreamEvent.ToolStart -> { tools += ev.tool + (ev.command?.let { ": " + it.take(60) } ?: ""); onLive(i, GroupLive(m.name, m.mid, acc.toString(), tools.toList())) }
                    is StreamEvent.Error -> onLive(i, GroupLive(m.name, m.mid, acc.toString(), tools.toList(), error = "[Error: ${ev.message}]"))
                    else -> Unit
                }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            onLive(i, GroupLive(m.name, m.mid, acc.toString(), tools.toList(), done = true, error = "[Stream error]"))
        }
        val answer = ThinkSplit.split(acc.toString()).rest.trim()
        onLive(i, GroupLive(m.name, m.mid, answer.ifEmpty { if (tools.isEmpty()) "[No response]" else "" }, tools.toList(), done = true))
        if (answer.isNotEmpty()) attempt {
            g.inject(state.parent, "assistant", answer, buildJsonObject { put("group_model", m.name); put("model", m.mid) })
        }
        return answer
    }
    suspend fun relay(i: Int, answer: String) {
        if (answer.isEmpty()) return
        state.sessions.forEachIndexed { j, sid -> if (j != i && sid != null) attempt { g.inject(sid, "user", GroupText.relay(state.models[i], answer)) } }
    }
    if (state.mode == "parallel") {
        val answers = coroutineScope { state.models.indices.map { i -> async { one(i) } }.awaitAll() }
        answers.forEachIndexed { i, a -> relay(i, a) }
    } else {
        for (i in state.models.indices.shuffled()) relay(i, one(i))
    }
}

/**
 * Chat Overrides > Group (chat/group.js `_initGroupTab`): saved groups (Load, x Delete with Undo), participants
 * (persona optional + model, max 8, x), Sequential / Parallel, Start Group (at least 2). Start makes the group
 * chat and opens it ([onStarted] gets its id).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun GroupSetupSheet(api: OutisApi, onStarted: (GroupState) -> Unit, onMessage: (String, String?, (() -> Unit)?) -> Unit, onDismiss: () -> Unit) {
    val g = remember(api) { GroupApi(api) }
    val scope = rememberCoroutineScope()
    var models by remember { mutableStateOf<List<GroupModel>?>(null) }
    var personas by remember { mutableStateOf<List<Triple<String, String, String>>>(emptyList()) }
    var presets by remember { mutableStateOf<List<JsonObject>>(emptyList()) }
    val picked = remember { mutableStateListOf<GroupModel>() }
    var mode by remember { mutableStateOf("round-robin") }
    var persona by remember { mutableStateOf<Triple<String, String, String>?>(null) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    suspend fun reloadPresets() { presets = attempt { g.presets() }.getOrDefault(emptyList()) }
    LaunchedEffect(Unit) {
        attempt { g.models() }.onSuccess { models = it }.onFailure { error = it.userText(); models = emptyList() }
        personas = attempt { g.personas() }.getOrDefault(emptyList())
        reloadPresets()
    }
    OutisSheet(onDismiss = onDismiss, title = "Group chat", icon = OutisIcons.Agent) {
        val all = models
        if (all == null) { LoadingState(); return@OutisSheet }
        error?.let { Text(it, Modifier.padding(Space.gutter), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
        if (presets.isNotEmpty()) {
            SectionHeader("Saved groups")
            FlowRow(Modifier.padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                presets.forEach { pr ->
                    Pill(pr.s("name") ?: "Group", variant = PillVariant.Input, onClick = {
                        picked.clear()
                        pr.a("participants").mapNotNull { it.obj() }.forEach { p ->
                            val m = all.firstOrNull { it.mid == p.s("modelId") } ?: all.firstOrNull() ?: return@forEach
                            val c = p.s("characterId")?.let { id -> personas.firstOrNull { it.first == id } }
                            picked += m.copy(characterId = c?.first, characterName = c?.second, characterPrompt = c?.third)
                        }
                        mode = pr.s("mode") ?: "parallel"
                    }, onRemove = {
                        scope.launch {
                            val key = pr.s("id") ?: "name:${pr.s("name").orEmpty()}"
                            val undo = try { g.removePreset(key) } catch (e: CancellationException) { throw e } catch (e: Exception) { onMessage("Could not delete the preset: ${e.userText()}", null, null); return@launch }
                            reloadPresets()
                            onMessage("Deleted preset \"${pr.s("name") ?: "Group"}\"", if (undo != null) "Undo" else null) {
                                scope.launch { attempt { g.restorePreset(undo!!) }.onSuccess { reloadPresets(); onMessage("Restored", null, null) } }
                            }
                        }
                    })
                }
            }
        }
        SectionHeader("Participants", count = picked.size)
        if (picked.isNotEmpty()) CardGroup(null) {
            picked.toList().forEachIndexed { i, m ->
                ListRow(m.name, subtitle = m.display.takeIf { it != m.name }, divider = i < picked.lastIndex, trailing = {
                    dev.outis.app.core.ui.components.OutisIconButton(OutisIcons.Cross, "Remove ${m.name}", onClick = { picked.removeAt(i) })
                })
            }
        }
        Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text("Add: pick a persona (optional), then a model. Max 8.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                Pill("Empty...", selected = persona == null, onClick = { persona = null })
                personas.forEach { p -> Pill(p.second, selected = persona?.first == p.first, onClick = { persona = p }) }
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                all.forEach { m ->
                    Pill(m.display, variant = PillVariant.Add, onClick = {
                        if (picked.size >= 8) { onMessage("Max 8", null, null); return@Pill }
                        picked += m.copy(characterId = persona?.first, characterName = persona?.second, characterPrompt = persona?.third)
                        persona = null
                    })
                }
            }
            SegmentedTabs(listOf(TabItem("Sequential"), TabItem("Parallel")), if (mode == "parallel") 1 else 0, { mode = if (it == 1) "parallel" else "round-robin" })
            Row(verticalAlignment = Alignment.CenterVertically) {
                PrimaryButton("Start Group", enabled = !busy, loading = busy, small = true, onClick = {
                    if (picked.size < 2) { onMessage("Need at least 2 participants — add models or characters", null, null); return@PrimaryButton }
                    busy = true
                    scope.launch {
                        val list = picked.toList()
                        val st = attempt { g.start(list, mode) }.getOrNull()
                        if (st == null) { busy = false; onMessage("Could not start the group chat", null, null); return@launch }
                        attempt {
                            g.addPreset(buildJsonObject {
                                put("id", "grp-${System.currentTimeMillis()}"); put("name", GroupText.presetName(list)); put("mode", mode)
                                put("participants", buildJsonArray {
                                    list.forEach { m -> add(buildJsonObject { put("modelId", m.mid); put("modelDisplay", m.display); put("characterId", m.characterId); put("characterName", m.characterName) }) }
                                })
                            })
                        }
                        onMessage("Group chat ready — ${list.size} participants", null, null)
                        onStarted(st)
                    }
                })
                GhostButton("Cancel", small = true, onClick = onDismiss)
            }
        }
    }
}
