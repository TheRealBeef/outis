package dev.outis.app.feature.chat.composer

import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.muted
import dev.outis.app.core.network.PlanState
import dev.outis.app.feature.chat.list.IncognitoChats
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.intOrNull

/** One MCP server as a chat sees it (`GET /api/session/{id}/mcp`, src/mcp_host/chat_routes.py). */
data class ChatServer(
    val id: String, val name: String, val purpose: String, val tools: Int, val state: String,
    val connected: Boolean, val by: String, val reachable: Boolean,
    /** Read-only tools of a trusted server: what works in Ask and Plan. */
    val reads: Int = 0,
) {
    /** Off by the user's choice or the server's setting: the agent can't connect it. */
    val manual: Boolean get() = !connected && (state == "off" || state == "user_only")

    /** Same words as the web (chat/connections.js `_sub`); [mode]: "Ask" / "Plan" while only reading works. */
    fun line(mode: String?): String =
        listOfNotNull(
            purpose.replaceFirstChar { it.uppercase() }.ifBlank { null },
            if (tools > 0 || reachable) "$tools tool${if (tools == 1) "" else "s"}" else null,
            if (mode == null || !reachable) null else if (reads > 0) "$reads work in $mode" else "none work in $mode",
            when {
                connected && by == "agent" -> "connected by the agent"
                connected && by == "setting" -> "in every chat"
                connected -> null
                state == "off" -> "off in this chat"
                state == "user_only" -> "only you can connect it"
                else -> null
            },
            if (reachable) null else "not reachable",
        ).joinToString(" · ")
}

object ChatServers {
    const val SEARCH_FROM = 10

    /** Choices for a chat that is not made yet; they go with `POST /api/session`. */
    val newChat = MutableStateFlow<Map<String, Boolean>>(emptyMap())

    /** The form field `mcp`, or null; the choices are used up. */
    fun takeNewChat(): String? {
        val picked = newChat.value
        newChat.value = emptyMap()
        return if (picked.isEmpty()) null else JsonObject(picked.mapValues { JsonPrimitive(it.value) }).toString()
    }

    fun parse(root: JsonElement?): List<ChatServer> = ((root as? JsonObject)?.get("servers") as? JsonArray).orEmpty().mapNotNull { e ->
        val o = e as? JsonObject ?: return@mapNotNull null
        fun text(k: String) = (o[k] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content.orEmpty()
        fun yes(k: String) = (o[k] as? JsonPrimitive)?.booleanOrNull ?: false
        ChatServer(text("id").ifEmpty { return@mapNotNull null }, text("name"), text("purpose"), (o["tools"] as? JsonPrimitive)?.intOrNull ?: 0,
            text("state"), yes("connected"), text("by"), yes("reachable"),
            (o["reads"] as? JsonPrimitive)?.intOrNull ?: 0)
    }

    fun withChoices(rows: List<ChatServer>, picked: Map<String, Boolean>): List<ChatServer> = rows.map { s ->
        when (picked[s.id]) {
            null -> s
            true -> s.copy(connected = true, by = "user", state = if (s.reachable) "connected" else "unreachable")
            false -> s.copy(connected = false, by = "", state = "off")
        }
    }

    /** Title to rows, as the web groups them; empty groups left out. */
    fun groups(rows: List<ChatServer>, query: String = ""): List<Pair<String, List<ChatServer>>> {
        val q = query.trim()
        val shown = rows.filter { q.isEmpty() || "${it.name} ${it.purpose}".contains(q, ignoreCase = true) }
        return listOf(
            "Connected to this chat" to shown.filter { it.connected },
            "Available, the agent connects them when needed" to shown.filter { !it.connected && !it.manual },
            "Off until you connect them" to shown.filter { it.manual },
        ).filter { it.second.isNotEmpty() }
    }
}

internal class ChatServersApi(private val api: OutisApi, private val sessionId: String?) {
    private val base = if (sessionId == null) "/api/mcp/chat" else "/api/session/$sessionId/mcp"

    suspend fun list(): List<ChatServer> = ChatServers.parse(api.get(base).jsonElement())
    suspend fun switch(id: String, on: Boolean): List<ChatServer> =
        ChatServers.parse(api.postJson("$base/$id/${if (on) "connect" else "disconnect"}").jsonElement())
    suspend fun retry(id: String): List<ChatServer> = ChatServers.parse(api.postJson("$base/$id/retry").jsonElement())
}

/** The entry in the + sheet: shown when a server is set up. */
@Composable
internal fun ConnectionsEntry(api: OutisApi, sessionId: String?, nobodyTools: String, onOpen: () -> Unit) {
    var rows by remember(sessionId) { mutableStateOf<List<ChatServer>>(emptyList()) }
    val picked by ChatServers.newChat.collectAsState()
    LaunchedEffect(sessionId) { attempt { ChatServersApi(api, sessionId).list() }.onSuccess { rows = it } }
    if (rows.isEmpty()) return
    val n = (if (sessionId == null) ChatServers.withChoices(rows, picked) else rows).count { it.connected }
    CardGroup("Servers") {
        ListRow(
            "Connections",
            subtitle = when { IncognitoChats.contains(sessionId) -> "$nobodyTools in Nobody mode"; n > 0 -> "$n connected"; else -> "MCP servers of this chat" },
            icon = OutisIcons.Plug, chevron = true, onClick = onOpen,
        )
    }
}

/** MCP servers of the chat (web chat/connections.js): connect, disconnect, try again. */
@Composable
internal fun ConnectionsSheet(api: OutisApi, sessionId: String?, type: PlanState, nobodyTools: String, onDismiss: () -> Unit) {
    val scope = rememberCoroutineScope()
    val servers = remember(sessionId) { ChatServersApi(api, sessionId) }
    var rows by remember(sessionId) { mutableStateOf<List<ChatServer>?>(null) }
    var error by remember(sessionId) { mutableStateOf<String?>(null) }
    var trying by remember { mutableStateOf<Set<String>>(emptySet()) }
    var changing by remember { mutableStateOf(0) }
    var query by rememberSaveable { mutableStateOf("") }
    val picked by ChatServers.newChat.collectAsState()
    val nobody = IncognitoChats.contains(sessionId)

    suspend fun act(block: suspend () -> List<ChatServer>) {
        attempt { block() }.onSuccess { rows = it; error = null }.onFailure { error = it.userText() }
    }
    // The phone gets no ping for a chat row: read again while the sheet is open.
    LaunchedEffect(sessionId) {
        while (!nobody) {
            if (changing == 0 && trying.isEmpty()) {
                val got = attempt { servers.list() }
                if (changing == 0) got.onSuccess { rows = it }.onFailure { if (rows == null) error = it.userText() }
            }
            delay(REFRESH_MS)
        }
    }
    fun switch(s: ChatServer, on: Boolean) {
        if (sessionId == null) { ChatServers.newChat.update { it + (s.id to on) }; return }
        scope.launch {
            changing++
            try { act { servers.switch(s.id, on) } } finally { changing-- }
        }
    }
    OutisSheet(onDismiss = onDismiss, title = "Connections", icon = OutisIcons.Plug) {
        val all = rows?.let { if (sessionId == null) ChatServers.withChoices(it, picked) else it }
        when {
            nobody -> SheetNote("Nobody mode: $nobodyTools. Servers can't be used there.")
            all == null -> SheetNote(error ?: "Loading…")
            else -> {
                val mode = when (type) { PlanState.ASK -> "Ask"; PlanState.PLAN -> "Plan"; else -> null }
                if (mode != null && all.isNotEmpty()) {
                    SheetNote((if (mode == "Ask") "This chat is set to Ask" else "While this chat plans") + ": only read-only tools of servers you trust work.")
                }
                error?.let { SheetNote(it) }
                if (all.size >= ChatServers.SEARCH_FROM) SearchField(query, { query = it }, Modifier.padding(horizontal = Space.gutter), placeholder = "Search servers")
                val groups = ChatServers.groups(all, query)
                if (groups.isEmpty()) SheetNote(if (query.isBlank()) "No MCP server is set up" else "No server matches")
                groups.forEach { (title, list) ->
                    CardGroup(title) {
                        list.forEachIndexed { i, s ->
                            ListRow(
                                s.name, subtitle = s.line(mode), subtitleLines = 3, divider = i < list.lastIndex,
                                trailing = {
                                    if (!s.reachable) GhostButton(if (s.id in trying) "Trying…" else "Try again", small = true, enabled = s.id !in trying, onClick = {
                                        scope.launch {
                                            trying = trying + s.id
                                            try { act { servers.retry(s.id) } } finally { trying = trying - s.id }
                                        }
                                    })
                                    Switch(checked = s.connected, onCheckedChange = { switch(s, it) }, modifier = Modifier.semantics { contentDescription = s.name })
                                },
                            )
                        }
                    }
                }
            }
        }
    }
}

private const val REFRESH_MS = 3_000L

@Composable
private fun SheetNote(text: String) {
    Text(text, Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}
