package dev.outis.app.feature.chat.drawer

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.network.s
import dev.outis.app.core.network.i
import dev.outis.app.core.network.b
import dev.outis.app.core.network.o
import dev.outis.app.core.network.a
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.jsonOrEmpty
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.warn
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject

/**
 * Lookout on another screen (lookout/pane.js; src/lookout/routes.py:85-190): Review / Ask about a pane, its
 * Tip / You can / Suggested action cards (Run... -> Will run -> Confirm / Cancel, Undo, Open, Open in Settings,
 * Tidy around this page), and the System review. The web follows the focused window; the phone picks the pane.
 */
class LookoutPaneApi(private val api: OutisApi) {
    private fun paneBody(paneId: String, label: String, sid: String?, extra: kotlinx.serialization.json.JsonObjectBuilder.() -> Unit = {}) = buildJsonObject {
        putJsonObject("pane") { put("id", paneId); put("label", label) }
        putJsonObject("context") { }
        if (sid != null) put("session_id", sid)
        put("incognito", false)
        extra()
    }

    suspend fun review(paneId: String, label: String, sid: String?): JsonObject =
        api.send(io.ktor.http.HttpMethod.Post, "/api/lookout/pane/review", paneBody(paneId, label, sid), timeoutMs = dev.outis.app.core.network.HttpTimeouts.LONG_CALL_MS).jsonOrEmpty()

    suspend fun ask(paneId: String, label: String, sid: String?, q: String): JsonObject =
        api.send(io.ktor.http.HttpMethod.Post, "/api/lookout/pane/ask", paneBody(paneId, label, sid) { put("question", q) }, timeoutMs = dev.outis.app.core.network.HttpTimeouts.LONG_CALL_MS).jsonOrEmpty()

    suspend fun last(paneId: String): JsonObject = api.get("/api/lookout/pane/last", mapOf("pane" to paneId)).jsonOrEmpty()
    suspend fun run(id: String, sid: String?): JsonObject = api.postJson("/api/lookout/pane/actions/$id/run", buildJsonObject { put("confirm", true); if (sid != null) put("session_id", sid) }).jsonOrEmpty()
    suspend fun undo(id: String, sid: String?): JsonObject = api.postJson("/api/lookout/pane/actions/$id/undo", buildJsonObject { if (sid != null) put("session_id", sid) }).jsonOrEmpty()
    suspend fun dismiss(id: String) { api.postJson("/api/lookout/pane/actions/$id/dismiss") }
    suspend fun restore(id: String) { api.postJson("/api/lookout/pane/actions/$id/restore") }

    /** System review (src/lookout/routes.py:164/172). */
    suspend fun reviewStatus(): JsonObject = api.get("/api/lookout/review").jsonOrEmpty()
    suspend fun reviewRun(): JsonObject = api.postJson("/api/lookout/review/run").jsonOrEmpty()

    suspend fun meta(): JsonObject = api.get("/api/lookout/settings/meta").jsonOrEmpty()
    suspend fun settings(): JsonObject = api.get("/api/auth/settings").jsonOrEmpty()
    suspend fun saveSetting(key: String, value: JsonElement) { api.postJson("/api/auth/settings", buildJsonObject { put(key, value) }) }
    suspend fun saveInstructions(mode: String, text: String): JsonObject = api.postJson("/api/lookout/settings/instructions", buildJsonObject { put("mode", mode); put("text", text) }).jsonOrEmpty()
    suspend fun log(): JsonObject = api.get("/api/lookout/log").jsonOrEmpty()
    suspend fun clearLog(): JsonObject = api.postJson("/api/lookout/log/clear").jsonOrEmpty()
    suspend fun restoreLog(token: String) { api.postJson("/api/lookout/log/restore", buildJsonObject { put("undo", token) }) }
}

/** The panes Lookout can look at (src/lookout/pane.py:60 AREA_BY_PANE) as the phone names them. */
val LOOKOUT_PANES = listOf(
    "chat" to "Chat", "todos-modal" to "Tasks", "calendar-modal" to "Calendar", "email-lib-modal" to "Email",
    "doclib-modal" to "Library", "automations-modal" to "Automations", "research-overlay" to "Research",
    "entities-modal" to "Entities", "memory-modal" to "Memory", "settings-modal" to "Settings", "review" to "System review",
)

private val PANE_KIND = mapOf("tip" to "Tip", "pointer" to "You can", "action" to "Suggested action")

/** The pane view: a pane picker, Review / Ask, the view and its cards; System review for "review". */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun LookoutPaneView(api: OutisApi, sid: String?, snackbar: SnackbarHostState, onOpenFeature: ((String, String?) -> Unit)?, onPick: (String) -> Unit, paneId: String) {
    val pa = remember(api) { LookoutPaneApi(api) }
    val scope = rememberCoroutineScope()
    val label = LOOKOUT_PANES.firstOrNull { it.first == paneId }?.second ?: "This window"
    var result by remember(paneId) { mutableStateOf<JsonObject?>(null) }
    var busy by remember(paneId) { mutableStateOf(false) }
    var question by rememberSaveable(paneId) { mutableStateOf("") }
    val cards = remember(paneId) { mutableStateListOf<JsonObject>() }
    val confirming = remember(paneId) { mutableStateMapOf<String, Boolean>() }
    var review by remember { mutableStateOf<JsonObject?>(null) }
    fun show(r: JsonObject) {
        result = r
        cards.clear()
        cards += r.a("suggestions").mapNotNull { it.obj() }.filter { it.s("status") != "dismissed" }
    }
    LaunchedEffect(paneId) {
        if (paneId == "review") review = attempt { pa.reviewStatus() }.getOrNull()?.also { st -> st.o("result")?.let(::show) }
        else attempt { pa.last(paneId) }.getOrNull()?.takeIf { it.b("ok") }?.let(::show)
    }
    fun say(t: String) = scope.launch { snackbar.showSnackbar(t) }
    fun look(q: String?) {
        busy = true
        scope.launch {
            try {
                val r = if (q.isNullOrBlank()) pa.review(paneId, label, sid) else pa.ask(paneId, label, sid, q)
                if (r.b("ok")) { show(r); question = "" } else if (!r.b("skipped")) say(r.s("error") ?: "Lookout could not answer")
            } catch (e: CancellationException) { throw e } catch (e: Exception) { say(e.userText("Lookout could not look.")) }
            busy = false
        }
    }
    fun replace(id: String, next: JsonObject) { val i = cards.indexOfFirst { it.s("id") == id }; if (i >= 0) cards[i] = next }

    Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        Text("Looking at: $label", style = MaterialTheme.typography.labelLarge)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            LOOKOUT_PANES.forEach { (id, l) -> Pill(l, selected = id == paneId, onClick = { onPick(id) }) }
        }
        if (paneId == "review") {
            val st = review
            st?.o("last")?.let { last ->
                Text("Last review: " + (last.s("date") ?: last.s("at")).orEmpty(), style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                last.s("summary")?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
            }
            st?.o("recommendations")?.let { r -> Text(r.entries.joinToString(" · ") { (k, v) -> "$k: ${(v as? JsonPrimitive)?.contentOrNull}" }, style = OutisText.meta, color = MaterialTheme.colorScheme.muted) }
            st?.o("quality")?.let { q -> qualityLines(q).forEach { Text(it, style = OutisText.meta, color = MaterialTheme.colorScheme.muted) } }
            PrimaryButton(if (st.b("running")) "Reviewing" else "Review now", small = true, enabled = !st.b("running"), loading = st.b("running"), onClick = {
                scope.launch {
                    try { pa.reviewRun(); review = pa.reviewStatus(); say("System review started") }
                    catch (e: CancellationException) { throw e } catch (e: Exception) { say(e.userText("Could not start the review")) }
                }
            })
        } else {
            Row(verticalAlignment = Alignment.CenterVertically) {
                PrimaryButton(if (busy) "Looking at $label…" else "Review", small = true, enabled = !busy, loading = busy, onClick = { look(null) })
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutisTextField(question, { question = it.take(1000) }, Modifier.weight(1f), placeholder = "Ask about $label")
                Spacer(Modifier.width(Space.sm))
                GhostButton("Ask", small = true, enabled = question.isNotBlank() && !busy, onClick = { look(question.trim()) })
            }
        }
        result?.let { r ->
            r.s("question")?.takeIf { it.isNotBlank() }?.let { Text("You asked: $it", style = OutisText.meta, color = MaterialTheme.colorScheme.muted) }
            r.s("view")?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
            if (r.b("untrusted")) Text("Based on outside content (mail, chats or web): check before you act.", style = OutisText.meta, color = MaterialTheme.colorScheme.warn)
        }
    }
    cards.toList().forEach { c ->
        val id = c.s("id").orEmpty()
        PaneCard(
            c, confirming[id] == true,
            onStart = { confirming[id] = true },
            onCancel = { confirming.remove(id) },
            onConfirm = {
                replace(id, JsonObject(c + ("status" to JsonPrimitive("running"))))
                scope.launch {
                    try {
                        val out = pa.run(id, sid)
                        val next = JsonObject(c + mapOf(
                            "status" to JsonPrimitive(out.s("status") ?: if (out.b("ok")) "done" else "failed"),
                            "summary" to JsonPrimitive(out.s("summary") ?: out.s("result").orEmpty()),
                            "can_undo" to JsonPrimitive(out.b("can_undo")),
                        ) + listOfNotNull(out.o("open")?.let { "open" to it }, out.o("open_settings")?.let { "open_settings" to it }))
                        replace(id, next)
                        val r = snackbar.showSnackbar(if (out.b("ok")) out.s("summary") ?: "Done" else "Lookout: that did not work", if (out.b("ok") && out.b("can_undo")) "Undo" else null)
                        if (r == androidx.compose.material3.SnackbarResult.ActionPerformed) {
                            val u = pa.undo(id, sid)
                            if (u.b("ok")) replace(id, JsonObject(next + mapOf("status" to JsonPrimitive("undone"), "summary" to JsonPrimitive(u.s("summary") ?: "Undone"), "can_undo" to JsonPrimitive(false))))
                        }
                    } catch (e: CancellationException) { throw e } catch (e: Exception) {
                        replace(id, JsonObject(c + ("status" to JsonPrimitive("failed"))))
                        say("Lookout: that did not work")
                    }
                    confirming.remove(id)
                }
            },
            onUndo = {
                scope.launch {
                    try {
                        val u = pa.undo(id, sid)
                        if (u.b("ok")) { replace(id, JsonObject(c + mapOf("status" to JsonPrimitive("undone"), "summary" to JsonPrimitive(u.s("summary") ?: "Undone"), "can_undo" to JsonPrimitive(false)))); say("Undone") }
                        else say("Lookout could not undo it" + (u.s("error")?.let { ": $it" } ?: "."))
                    } catch (e: CancellationException) { throw e } catch (e: Exception) { say("Lookout could not undo it.") }
                }
            },
            onDismiss = {
                cards.removeAll { it.s("id") == id }
                scope.launch {
                    attempt { pa.dismiss(id) }
                    val r = snackbar.showSnackbar("Dismissed", "Undo")
                    if (r == androidx.compose.material3.SnackbarResult.ActionPerformed) attempt { pa.restore(id) }.onSuccess { cards += c }
                }
            },
            onOpenFeature = onOpenFeature,
        )
    }
}

/** One pane card (lookout/pane.js:540-605). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PaneCard(
    c: JsonObject, confirming: Boolean,
    onStart: () -> Unit, onCancel: () -> Unit, onConfirm: () -> Unit, onUndo: () -> Unit, onDismiss: () -> Unit,
    onOpenFeature: ((String, String?) -> Unit)?,
) {
    val uri = androidx.compose.ui.platform.LocalUriHandler.current
    val kind = c.s("kind")
    val status = c.s("status") ?: "new"
    val gone = status == "withdrawn"
    val title = (PANE_KIND[kind] ?: kind ?: "Card").let { if (gone) "Withdrawn" else if ((c.i("revision") ?: 0) > 0) "$it \u00b7 Updated" else it }
    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs).alpha(if (gone) 0.6f else 1f), title = title, contentPadding = PaddingValues(Space.md)) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (gone) Text("Withdrawn: ${c.s("gone") ?: "no longer applies"}.", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
            Text(c.s("text").orEmpty(), style = MaterialTheme.typography.bodyMedium)
            c.s("reason")?.takeIf { it.isNotBlank() && status == "new" }?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
            val d = c.o("describe")
            val setting = c.o("setting")
            if (kind == "action" && status in setOf("done", "failed", "undone", "undoing")) {
                Text((if (status == "failed") "Failed: " else if (status == "undone") "" else "Done: ") + (c.s("summary") ?: c.s("result")).orEmpty(), style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
            } else if (kind == "action" && (confirming || status == "running")) {
                if (setting != null) {
                    Text("Change setting: ${setting.s("label").orEmpty()}", style = MaterialTheme.typography.labelLarge)
                    Text("${setting.s("old_text").orEmpty()} → ${setting.s("new_text").orEmpty()}", style = MaterialTheme.typography.bodySmall)
                    Text("Confirm applies it; Cancel leaves it as it is.", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                } else {
                    Text("Will run: " + (d.s("title") ?: c.o("action").s("tool")).orEmpty(), style = MaterialTheme.typography.labelLarge)
                    d.s("asked")?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                    d.a("args").forEach { e -> (e as? JsonArray)?.takeIf { it.size >= 2 }?.let { Text("${(it[0] as? JsonPrimitive)?.contentOrNull}: ${(it[1] as? JsonPrimitive)?.contentOrNull ?: it[1]}", style = OutisText.meta, color = MaterialTheme.colorScheme.muted) } }
                }
                if (c.b("untrusted")) Text("Based on outside content (mail, chats or web): check before you confirm.", style = OutisText.meta, color = MaterialTheme.colorScheme.warn)
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                if (kind == "action") {
                    when {
                        status == "done" -> {
                            c.o("open")?.let { o -> openHref(o)?.let { h -> PrimaryButton("Open", small = true, onClick = { attempt { uri.openUri(h) } }) } }
                            c.o("open_settings")?.let { os -> PrimaryButton("Open in Settings", small = true, onClick = { onOpenFeature?.invoke("settings", os.s("tab")) }) }
                            if (c.b("can_undo")) GhostButton("Undo", small = true, onClick = onUndo)
                        }
                        status == "running" -> PrimaryButton(if (setting != null) "Applying..." else "Running...", small = true, enabled = false, onClick = {})
                        confirming -> {
                            PrimaryButton("Confirm", small = true, onClick = onConfirm)
                            GhostButton("Cancel", small = true, onClick = onCancel)
                        }
                        status == "new" -> PrimaryButton("Run...", small = true, onClick = onStart)
                    }
                } else if (!gone) {
                    c.o("open_settings")?.let { os -> PrimaryButton("Open in Settings", small = true, onClick = { onOpenFeature?.invoke("settings", os.s("tab")) }) }
                    c.o("open_tidy")?.s("path")?.let { p -> PrimaryButton("Tidy around this page", small = true, onClick = { onOpenFeature?.invoke("notes", p) }) }
                }
                if (status !in setOf("running", "undoing")) GhostButton("Dismiss", small = true, onClick = onDismiss)
            }
        }
    }
}

/** lookout/pane.js `_openHref`: the item a done action made, as a `#<kind>-<id>` link. */
private fun openHref(o: JsonObject): String? {
    val kind = o.s("kind") ?: return null
    val id = o.s("id") ?: return null
    return when (kind) {
        "todo", "task_item", "task" -> "#todo-$id"
        "automation" -> "#automation-$id"
        else -> "#$kind-$id"
    }
}

/**
 * Settings > Lookout's own cards (static/js/settings/lookoutSettings.js): feedback types (on / name), actions on
 * panes, pane review on open, instructions per mode (Reset, last versions) and the Lookout log (Clear + Undo).
 * The plain switches and numbers are on the generic Settings page.
 */
@Composable
fun LookoutSettingsSheet(api: OutisApi, snackbar: SnackbarHostState, onOpenSettings: (() -> Unit)?, onDismiss: () -> Unit) {
    val pa = remember(api) { LookoutPaneApi(api) }
    val scope = rememberCoroutineScope()
    var meta by remember { mutableStateOf<JsonObject?>(null) }
    var settings by remember { mutableStateOf<JsonObject?>(null) }
    var log by remember { mutableStateOf<JsonObject?>(null) }
    var tick by remember { mutableStateOf(0) }
    LaunchedEffect(tick) {
        meta = attempt { pa.meta() }.getOrNull()
        settings = attempt { pa.settings() }.getOrNull()
        log = attempt { pa.log() }.getOrNull()
    }
    fun save(key: String, v: JsonElement, msg: String = "Saved") = scope.launch {
        try { pa.saveSetting(key, v); snackbar.showSnackbar(msg); tick++ }
        catch (e: CancellationException) { throw e } catch (e: Exception) { snackbar.showSnackbar(e.userText("Could not save")) }
    }
    OutisSheet(onDismiss = onDismiss, title = "Lookout settings", icon = dev.outis.app.core.ui.OutisIcons.Settings) {
        onOpenSettings?.let { open -> CardGroup(null) { ListRow("All Lookout settings", subtitle = "On / off, how often, interrupts, limits, model", chevron = true, onClick = open) } }
        val m = meta
        if (m == null) { dev.outis.app.core.ui.components.LoadingState(); return@OutisSheet }
        val fb = (settings?.get("lookout_feedback") as? JsonObject) ?: JsonObject(emptyMap())
        SectionHeader("Feedback types")
        CardGroup(null) {
            val kinds = m.a("kinds").mapNotNull { it.obj() }
            kinds.forEachIndexed { i, k ->
                val kid = k.s("id").orEmpty()
                var name by remember(kid, k.s("label")) { mutableStateOf(k.s("label").orEmpty()) }
                Column(Modifier.padding(horizontal = Space.md, vertical = Space.xs)) {
                    SwitchRow(k.s("default_label") ?: kid, checked = k.b("on"), subtitle = k.s("about"), onCheckedChange = { on ->
                        save("lookout_feedback", JsonObject(fb + (kid to JsonObject((fb[kid] as? JsonObject).orEmpty() + ("off" to JsonPrimitive(!on))))))
                    })
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        OutisTextField(name, { name = it.take(m.i("label_max") ?: 40) }, Modifier.weight(1f), placeholder = "Card name")
                        GhostButton("Rename", small = true, enabled = name.isNotBlank() && name != k.s("label"), onClick = {
                            save("lookout_feedback", JsonObject(fb + (kid to JsonObject((fb[kid] as? JsonObject).orEmpty() + ("label" to JsonPrimitive(if (name == k.s("default_label")) "" else name))))))
                        })
                    }
                }
                if (i < kinds.lastIndex) dev.outis.app.core.ui.components.OutisDivider()
            }
        }
        val off = (settings?.get("lookout_actions_off") as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }?.toSet().orEmpty()
        SectionHeader("Actions on windows")
        m.a("action_areas").mapNotNull { it.obj() }.forEach { area ->
            val rows = area.a("actions").mapNotNull { it.obj() }
            CardGroup(area.s("label")) {
                rows.forEachIndexed { i, r ->
                    val id = r.s("id").orEmpty()
                    SwitchRow(r.s("title") ?: r.s("tool").orEmpty(), subtitle = r.s("action")?.takeIf { it.isNotBlank() }, checked = id !in off, divider = i < rows.lastIndex, onCheckedChange = { on ->
                        save("lookout_actions_off", buildJsonArray { (if (on) off - id else off + id).forEach { add(JsonPrimitive(it)) } })
                    })
                }
            }
        }
        val auto = (settings?.get("lookout_pane_auto") as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }?.toSet().orEmpty()
        SectionHeader("Window review on open")
        CardGroup(null) {
            val areas = m.a("pane_areas").mapNotNull { it.obj() }
            areas.forEachIndexed { i, a ->
                val id = a.s("id").orEmpty()
                SwitchRow(a.s("label") ?: id, checked = id in auto, divider = i < areas.lastIndex, onCheckedChange = { on ->
                    save("lookout_pane_auto", buildJsonArray { (if (on) auto + id else auto - id).forEach { add(JsonPrimitive(it)) } })
                })
            }
        }
        SectionHeader("Instructions")
        m.a("modes").mapNotNull { it.obj() }.forEach { mode ->
            val mid = mode.s("id").orEmpty()
            var text by remember(mid, mode.s("current")) { mutableStateOf(mode.s("current")?.ifBlank { null } ?: mode.s("default").orEmpty()) }
            var history by remember { mutableStateOf(false) }
            CardGroup(mode.s("label") ?: mid) {
                Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    OutisTextField(text, { text = it.take(m.i("instructions_max") ?: 4000) }, Modifier.fillMaxWidth(), singleLine = false, minLines = 4)
                    Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        PrimaryButton("Save", small = true, onClick = { scope.launch { attempt { pa.saveInstructions(mid, text) }.onSuccess { snackbar.showSnackbar("Instructions saved"); tick++ }.onFailure { snackbar.showSnackbar(it.userText("Could not save")) } } })
                        GhostButton("Reset", small = true, onClick = { scope.launch { attempt { pa.saveInstructions(mid, "") }.onSuccess { snackbar.showSnackbar("Reset to the built-in text"); tick++ } } })
                        val hist = mode.a("history").mapNotNull { it.obj() }
                        if (hist.isNotEmpty()) GhostButton("Last versions (${hist.size.coerceAtMost(10)})", small = true, onClick = { history = !history })
                    }
                    if (history) mode.a("history").mapNotNull { it.obj() }.take(10).forEach { h ->
                        ListRow(h.s("text").orEmpty().take(120), subtitle = h.s("at"), subtitleLines = 1, onClick = { text = h.s("text").orEmpty() })
                    }
                }
            }
        }
        val lg = log
        SectionHeader("Lookout log", action = {
            GhostButton("Refresh", small = true, onClick = { tick++ })
            GhostButton("Clear", small = true, onClick = {
                scope.launch {
                    try {
                        val token = pa.clearLog().s("undo")
                        tick++
                        val r = snackbar.showSnackbar("Lookout log cleared", if (token != null) "Undo" else null)
                        if (r == androidx.compose.material3.SnackbarResult.ActionPerformed && token != null) { pa.restoreLog(token); tick++ }
                    } catch (e: CancellationException) { throw e } catch (e: Exception) { snackbar.showSnackbar(e.userText("Could not clear")) }
                }
            })
        })
        lg?.o("tally")?.takeIf { it.isNotEmpty() }?.let { t ->
            Text(
                t.entries.joinToString(" · ") { (k, v) -> val o = v as? JsonObject; "$k: ${o.i("offered") ?: 0} offered, ${o.i("used") ?: 0} used, ${o.i("dismissed") ?: 0} dismissed" },
                style = OutisText.meta, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter),
            )
        }
        val rows = lg?.a("rows")?.mapNotNull { it.obj() }.orEmpty()
        if (rows.isEmpty()) Text("Nothing logged yet.", Modifier.padding(Space.gutter), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        else CardGroup(null) {
            rows.take(60).forEachIndexed { i, r ->
                ListRow(
                    r.s("text").orEmpty().take(140),
                    subtitle = listOfNotNull(r.s("kind"), r.s("where"), r.a("outcomes").mapNotNull { it.obj().s("label") }.joinToString(", ").ifBlank { null }).joinToString(" · "),
                    subtitleLines = 2, divider = i < minOf(rows.size, 60) - 1,
                )
            }
        }
        lg?.a("notes")?.mapNotNull { it.obj() }?.takeIf { it.isNotEmpty() }?.let { notes ->
            SectionHeader("Failed runs and fallbacks")
            CardGroup(null) { notes.take(20).forEachIndexed { i, n -> ListRow(n.s("label").orEmpty(), subtitle = n.s("text"), divider = i < minOf(notes.size, 20) - 1) } }
        }
    }
}

/** System review quality lines: "area: rate (before)" per area, latest notes. */
private fun qualityLines(q: JsonObject): List<String> {
    fun pct(e: JsonElement?): String = (e as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull()?.let { "${(it * 100).toInt()}%" } ?: "-"
    val out = mutableListOf<String>()
    val areas = q.a("areas").mapNotNull { it.obj() }
    if (areas.isNotEmpty()) {
        out += "Quality ${q.s("week").orEmpty()}: " + areas.joinToString(" · ") { a ->
            "${a.s("area")} ${pct(a["rate"])} (before ${pct(a["before"])}, ${a.i("total") ?: 0} signals)"
        }
    }
    q.a("worst").mapNotNull { it.obj() }.take(3).forEach { w -> out += "${w.s("area")}: ${w.s("detail").orEmpty()}" }
    q.a("notes").mapNotNull { it.obj() }.take(3).forEach { n ->
        out += "Went wrong (${n.s("area").orEmpty()}): ${n.s("went_wrong").orEmpty()}" +
            (n.s("should")?.takeIf { it.isNotBlank() }?.let { " Should have: $it" } ?: "")
    }
    return out
}
