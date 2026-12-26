package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.undoable
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.userText
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisSwitch
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.feature.workspace.ui.downloadToUri
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

// ── shapes ──────────────────────────────────────────────────────

/** Locked tool line (web: settings/admin.js switch tooltip). */
const val ALWAYS_ON_NOTE = "Always on: the agent needs it to talk to you"

/** A `GET /api/tools` row (src/models/routes/models.py:2951, src/tools/categories.py:225). */
data class ToolRow(val id: String, val name: String, val desc: String, val category: String, val enabled: Boolean, val labels: List<String>, val danger: Boolean, val locked: Boolean)
data class SafetyLabel(val id: String, val label: String, val description: String)
data class PromptSection(val id: String, val title: String, val mode: String, val text: String, val defaultText: String, val updateAvailable: Boolean, val dynamic: Boolean, val tokens: Int)
data class PromptCatalog(val sections: List<PromptSection>, val version: String, val overrideActive: Boolean, val overrideUpdate: Boolean)
data class Decision(val id: String, val ts: String, val source: String, val tool: String, val action: String, val human: String?, val disagreement: Boolean, val label: String?, val excerpt: String, val reviewer: String?)
data class DecisionPage(val total: Int, val items: List<Decision>, val counts: Triple<Int, Int, Int>)
data class Persona(val id: String, val raw: JsonObject, val builtin: Boolean) {
    fun s(k: String) = (raw[k] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content.orEmpty()
    val name get() = s("name")
}

object AgentParse {
    private fun JsonElement?.o() = this as? JsonObject
    private fun JsonElement?.a() = (this as? JsonArray).orEmpty()
    private fun JsonObject.t(k: String) = (this[k] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content
    private fun JsonObject.b(k: String, d: Boolean = false) = (this[k] as? JsonPrimitive)?.booleanOrNull ?: d
    private fun JsonObject.i(k: String) = (this[k] as? JsonPrimitive)?.content?.toDoubleOrNull()?.toInt() ?: 0

    fun tools(root: JsonElement): Pair<List<ToolRow>, List<SafetyLabel>> {
        val o = root.o() ?: return emptyList<ToolRow>() to emptyList()
        val tools = o["tools"].a().mapNotNull { t ->
            val to = t.o() ?: return@mapNotNull null
            val s = to["safety"].o()
            ToolRow(
                to.t("id") ?: return@mapNotNull null, to.t("name") ?: to.t("id")!!, to.t("desc").orEmpty(), to.t("category").orEmpty(), to.b("enabled", true),
                s?.get("labels").a().mapNotNull { (it as? JsonPrimitive)?.content }, s?.b("danger") ?: false, to.b("locked"),
            )
        }
        val labels = o["safety_labels"].a().mapNotNull { l -> l.o()?.let { SafetyLabel(it.t("id") ?: return@mapNotNull null, it.t("label").orEmpty(), it.t("description").orEmpty()) } }
        return tools to labels
    }

    /** The `POST /api/tools {disabled}` list: every tool off now, with [id] set to [on] (settings/admin.js:1814-1838). */
    fun disabledWith(tools: List<ToolRow>, id: String, on: Boolean): List<String> =
        tools.filter { if (it.id == id) !on else !it.enabled }.map { it.id }

    fun catalog(root: JsonElement): PromptCatalog {
        val o = root.o() ?: JsonObject(emptyMap())
        val raw = o["raw_override"].o()
        return PromptCatalog(
            o["sections"].a().mapNotNull { s ->
                val so = s.o() ?: return@mapNotNull null
                PromptSection(so.t("id") ?: return@mapNotNull null, so.t("title").orEmpty(), so.t("mode") ?: "default", so.t("text") ?: so.t("effective_text").orEmpty(),
                    so.t("default_text").orEmpty(), so.b("update_available"), so.b("dynamic"), so.i("tokens"))
            },
            o.t("version").orEmpty(), raw?.b("active") ?: false, raw?.b("update_available") ?: false,
        )
    }

    fun decisions(root: JsonElement): DecisionPage {
        val o = root.o() ?: JsonObject(emptyMap())
        val c = o["counts"].o()
        return DecisionPage(
            o.i("total"),
            o["items"].a().mapNotNull { d ->
                val dO = d.o() ?: return@mapNotNull null
                val h = dO["human"].o()
                val r = dO["reviewer"].o()
                Decision(
                    dO.t("decision_id") ?: return@mapNotNull null, dO.t("ts").orEmpty(), dO.t("source").orEmpty(), dO.t("tool").orEmpty(), dO.t("final_action").orEmpty(),
                    h?.t("decision"), dO.b("disagreement"), dO["label"].o()?.t("label"), dO.t("call_excerpt").orEmpty(),
                    r?.let { listOfNotNull(it.t("action"), it.t("risk")?.let { k -> "risk $k" }, it.t("reason")).joinToString(" · ") },
                )
            },
            Triple(c?.i("all") ?: 0, c?.i("disagreements") ?: 0, c?.i("labelled") ?: 0),
        )
    }

    fun personas(root: JsonElement): Pair<List<Persona>, Boolean> {
        val o = root.o() ?: return emptyList<Persona>() to false
        return o["personas"].a().mapNotNull { p -> p.o()?.let { Persona(it.t("id") ?: return@mapNotNull null, it, it.b("builtin")) } } to o.b("can_edit")
    }
}

class AgentApi(private val api: OutisApi) {
    private suspend fun j(path: String, p: Map<String, Any?> = emptyMap()): JsonElement = api.get(path, p).jsonElement()
    private suspend fun io.ktor.client.statement.HttpResponse.j(): JsonElement = jsonElement()

    suspend fun tools() = AgentParse.tools(j("/api/tools"))
    /** Re-reads the list first and changes only [id], as the web (settings/admin.js:1814-1838). */
    suspend fun setTool(id: String, on: Boolean) {
        val now = tools().first
        api.postJson("/api/tools", JsonObject(mapOf("disabled" to JsonArray(AgentParse.disabledWith(now, id, on).map { JsonPrimitive(it) }))))
    }
    /** `POST /api/tools/by-label {label, enabled}` (src/models/routes/models.py:2991) -> changed count. */
    suspend fun setLabel(label: String, on: Boolean): Int =
        ((api.postJson("/api/tools/by-label", buildJsonObject { put("label", label); put("enabled", on) }).j() as? JsonObject)?.get("changed") as? JsonArray)?.size ?: 0

    private val sp = "/api/agent/system-prompt"
    suspend fun catalog() = AgentParse.catalog(j("$sp/sections"))
    suspend fun setSection(id: String, mode: String, text: String?) = AgentParse.catalog(api.postJson("$sp/sections/$id", buildJsonObject { put("mode", mode); if (text != null) put("text", text) }).j())
    suspend fun resetSection(id: String) = AgentParse.catalog(api.postJson("$sp/sections/$id/reset", JsonObject(emptyMap())).j())
    /** `GET .../preview?context=chat|automation` (src/agent/routes/system_prompt.py:51) -> text and size line. */
    suspend fun preview(context: String): Pair<String, String> {
        val o = j("$sp/preview", mapOf("context" to context)) as? JsonObject
        val text = (o?.get("text") as? JsonPrimitive)?.content.orEmpty()
        val tok = (o?.get("approx_tokens") as? JsonPrimitive)?.content
        return text to "${text.length} characters" + (tok?.let { " · about $it tokens" } ?: "")
    }
    suspend fun importConfig(body: JsonElement) { api.postJson("$sp/import", body) }

    suspend fun decisions(filter: String, offset: Int) = AgentParse.decisions(j("/api/approval-reviews/decisions", mapOf("filter" to filter, "limit" to 50, "offset" to offset)))
    suspend fun label(id: String, label: String) { api.postJson("/api/approval-reviews/decisions/$id/label", buildJsonObject { put("label", label) }) }

    suspend fun personas() = AgentParse.personas(j("/api/personas"))
    suspend fun deletePersona(id: String) { api.delete("/api/personas/$id") }
    suspend fun undoPersona(id: String) { api.postJson("/api/personas/$id/undo") }
    suspend fun restorePersona(id: String) { api.postJson("/api/personas/$id/restore") }
}

/** Settings > Agent Tools > Tools (settings/admin.js tools): per-tool switch, safety-label filter and label on / off. */
@Composable
fun AgentToolsScreen(container: AppContainer, onBack: () -> Unit) {
    val api = remember { AgentApi(container.api) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val tools = rememberLoad(errorText = ::adminErrorText) { api.tools() }
    var query by rememberSaveable { mutableStateOf("") }
    var label by rememberSaveable { mutableStateOf<String?>(null) }
    var labelMenu by remember { mutableStateOf<SafetyLabel?>(null) }
    Scaffold(
        topBar = { OutisTopBar("Tools", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            val d = tools.data
            SearchField(query, { query = it }, placeholder = "Filter tools", modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm))
            if (d != null && d.second.isNotEmpty()) PillRow {
                Pill("All", selected = label == null, onClick = { label = null })
                d.second.forEach { l -> Pill(l.label, selected = label == l.id, onClick = { label = if (label == l.id) null else l.id }) }
            }
            when {
                d == null && tools.error != null -> ErrorState(tools.error!!, tools::reload)
                d == null -> LoadingState(label = "Loading tools")
                else -> LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
                    label?.let { id ->
                        val l = d.second.first { it.id == id }
                        item { Banner(l.description.ifBlank { l.label }, actionLabel = "Turn all on / off", onAction = { labelMenu = l }, modifier = Modifier.padding(Space.gutter)) }
                    }
                    val shown = d.first.filter { t -> (label == null || label in t.labels) && (query.isBlank() || t.name.contains(query, true) || t.id.contains(query, true) || t.desc.contains(query, true)) }
                    shown.groupBy { it.category.ifBlank { "Other" } }.forEach { (cat, list) ->
                        item(key = "c:$cat") {
                            CardGroup(humanise(cat), count = list.count { it.enabled }) {
                                list.forEachIndexed { i, t ->
                                    val names = t.labels.mapNotNull { id -> d.second.firstOrNull { it.id == id }?.label }
                                    ListRow(
                                        t.name, subtitle = listOf(t.desc.take(140), names.joinToString(", "), if (t.locked) ALWAYS_ON_NOTE else "").filter(String::isNotBlank).joinToString("\n").ifBlank { null },
                                        subtitleLines = 3, danger = t.danger && t.enabled,
                                        trailing = {
                                            OutisSwitch(t.enabled || t.locked, if (t.locked) null else ({ on ->
                                                tools.data = d.copy(first = d.first.map { if (it.id == t.id) it.copy(enabled = on) else it })
                                                scope.act(snack, null, tools::reload) { api.setTool(t.id, on) }
                                            }))
                                        },
                                        divider = i < list.size - 1,
                                    )
                                }
                            }
                        }
                    }
                    if (shown.isEmpty()) item { EmptyState("No tool matches.") }
                }
            }
        }
    }
    labelMenu?.let { l ->
        ActionSheet(l.label, listOf(
            SheetAction("Turn on every \"${l.label}\" tool") { labelMenu = null; scope.act(snack, "Turned on", tools::reload) { api.setLabel(l.id, true) } },
            SheetAction("Turn off every \"${l.label}\" tool", danger = true) { labelMenu = null; scope.act(snack, "Turned off", tools::reload) { api.setLabel(l.id, false) } },
        ), { labelMenu = null })
    }
}

/**
 * Settings > Agent Tools > System prompt (settings/promptSections.js): sections (default / custom / off,
 * edit, Revert with confirm, Keep mine on an update), Preview as Chat / Automation, Export / Import,
 * and Mark reviewed for the advanced override. [tabRows]: the web Personas tab's keys (send the agent
 * manual, its length `agent_prompt_variant`) as rows; persona switching is on Settings > Personas.
 */
@Composable
fun SystemPromptScreen(container: AppContainer, vm: SettingsViewModel, onBack: () -> Unit, tabRows: TabRows? = null) {
    val advancedOpen = remember { androidx.compose.runtime.mutableStateMapOf<String, Boolean>() }
    val api = remember { AgentApi(container.api) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val context = LocalContext.current
    val cat = rememberLoad(errorText = ::adminErrorText) { api.catalog() }
    var edit by remember { mutableStateOf<PromptSection?>(null) }
    var revert by remember { mutableStateOf<PromptSection?>(null) }
    var preview by remember { mutableStateOf<Triple<String, String, String>?>(null) }
    var resetAll by remember { mutableStateOf(false) }
    var clearRaw by remember { mutableStateOf(false) }
    val exporter = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri: Uri? ->
        if (uri != null) scope.launch {
            attempt { downloadToUri(context, container.api, "/api/agent/system-prompt/export", emptyMap(), uri) }
                .onSuccess { snack.showSnackbar("Exported") }.onFailure { snack.showSnackbar(it.userText()) }
        }
    }
    val importer = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri != null) scope.launch {
            attempt {
                val text = withContext(Dispatchers.IO) { context.contentResolver.openInputStream(uri)?.use { it.readBytes().decodeToString() } } ?: error("Could not read the file")
                api.importConfig(OutisJson.parseToJsonElement(text))
            }.onSuccess { snack.showSnackbar("Imported"); cat.reload() }.onFailure { snack.showSnackbar(it.userText()) }
        }
    }
    Scaffold(
        topBar = { OutisTopBar("System prompt", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            val c = cat.data
            when {
                c == null && cat.error != null -> item { ErrorState(cat.error!!, cat::reload) }
                c == null -> item { LoadingState(label = "Loading the prompt") }
                else -> {
                    if (c.overrideActive) item {
                        Banner(
                            if (c.overrideUpdate) "An advanced override replaces the whole prompt, and the built-in prompt changed since it was written." else "An advanced override replaces the whole prompt.",
                            tone = BannerTone.Warn, actionLabel = if (c.overrideUpdate) "Mark reviewed" else null,
                            onAction = { vm.save("agent_system_prompt_base_version", JsonPrimitive(c.version.toDoubleOrNull()?.toLong() ?: 0)) { ok -> if (ok) scope.launch { snack.showSnackbar("Override marked as reviewed") }; cat.reload() } },
                            modifier = Modifier.padding(Space.gutter),
                        )
                    }
                    item {
                        ButtonRow(gutter = true) {
                            GhostButton("Preview as Chat", small = true, onClick = { scope.launch { attempt { api.preview("chat") }.onSuccess { preview = Triple("Chat", it.first, it.second) }.onFailure { snack.showSnackbar(it.userText()) } } })
                            GhostButton("Preview as Automation", small = true, onClick = { scope.launch { attempt { api.preview("automation") }.onSuccess { preview = Triple("Automation", it.first, it.second) }.onFailure { snack.showSnackbar(it.userText()) } } })
                            GhostButton("Export", small = true, onClick = { exporter.launch("outis-system-prompt.json") })
                            GhostButton("Import", small = true, onClick = { importer.launch(arrayOf("application/json", "text/plain", "application/octet-stream")) })
                            GhostButton("Reset all", small = true, onClick = { resetAll = true })
                        }
                    }
                    nativeTabRows(tabRows, advancedOpen, setOf("persona_auto_switch"))
                    if (vm.editable("agent_system_prompt")) item {
                        val saved = (vm.values["agent_system_prompt"] as? JsonPrimitive)?.content.orEmpty()
                        var raw by remember(saved) { mutableStateOf(saved) }
                        CardGroup("Advanced: full override", footer = "Replaces every section with your own text. Empty = the sections.") {
                            OutisTextField(raw, { raw = it }, singleLine = false, minLines = 3, modifier = Modifier.fillMaxWidth().padding(start = Space.md, end = Space.md, top = Space.md))
                            ButtonRow {
                                PrimaryButton("Save", small = true, enabled = raw != saved && raw.isNotBlank(), onClick = {
                                    vm.save("agent_system_prompt", JsonPrimitive(raw)) { ok ->
                                        if (ok) vm.save("agent_system_prompt_base_version", JsonPrimitive(c.version.toDoubleOrNull()?.toLong() ?: 0)) { cat.reload() }
                                        if (ok) scope.launch { snack.showSnackbar("Full override saved: it replaces all sections") }
                                    }
                                })
                                if (saved.isNotBlank()) GhostButton("Clear", small = true, onClick = { clearRaw = true })
                            }
                        }
                    }
                    item {
                        CardGroup("Sections", count = c.sections.size) {
                            c.sections.forEachIndexed { i, s ->
                                ListRow(
                                    s.title.ifBlank { s.id },
                                    subtitle = listOfNotNull(
                                        when (s.mode) { "custom" -> "Your text"; "off" -> "Off"; else -> "Built-in" },
                                        "${s.tokens} tokens".takeIf { s.tokens > 0 }, "dynamic".takeIf { s.dynamic }, "update available".takeIf { s.updateAvailable },
                                    ).joinToString(" · "),
                                    danger = s.updateAvailable, chevron = true, divider = i < c.sections.size - 1, onClick = { edit = s },
                                )
                            }
                        }
                    }
                }
            }
        }
    }
    if (resetAll) {
        val c = cat.data
        val changed = c?.sections.orEmpty().filter { it.mode != "default" }
        val raw = (vm.values["agent_system_prompt"] as? JsonPrimitive)?.content.orEmpty().isNotBlank()
        val parts = listOfNotNull(
            changed.size.takeIf { it > 0 }?.let { "$it customised or turned-off section" + if (it == 1) "" else "s" },
            "the full override".takeIf { raw },
        )
        if (parts.isEmpty()) androidx.compose.runtime.LaunchedEffect(Unit) { scope.launch { snack.showSnackbar("Everything already uses the defaults") }; resetAll = false }
        else ConfirmDialog("Reset all", "Reset ${parts.joinToString(" and ")} to the built-in defaults? Export first if you want a copy.", "Reset all", danger = true, onDismiss = { resetAll = false }) {
            scope.launch {
                attempt {
                    changed.forEach { api.resetSection(it.id) }
                    if (raw) vm.save("agent_system_prompt", JsonPrimitive(""))
                }.onSuccess { snack.showSnackbar("All sections use the defaults") }.onFailure { snack.showSnackbar(it.userText()) }
                cat.reload()
            }
        }
    }
    if (clearRaw) ConfirmDialog("Clear override", "Remove the full override and go back to the sections?", "Clear", danger = true, onDismiss = { clearRaw = false }) {
        vm.save("agent_system_prompt", JsonPrimitive("")) { ok -> if (ok) scope.launch { snack.showSnackbar("Full override cleared: using the sections") }; cat.reload() }
    }
    edit?.let { s ->
        var text by remember(s.id) { mutableStateOf(s.text.ifBlank { s.defaultText }) }
        var mode by remember(s.id) { mutableStateOf(s.mode) }
        OutisSheet(onDismiss = { edit = null }, title = s.title.ifBlank { s.id }, closeButton = true) {
            Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                val modes = listOf("default", "custom", "off")
                SegmentedTabs(listOf(TabItem("Built-in"), TabItem("Custom"), TabItem("Off")), modes.indexOf(mode).coerceAtLeast(0), { mode = modes[it] })
                if (s.updateAvailable) Banner("The built-in text of this section changed since you edited it.", tone = BannerTone.Warn)
                if (mode == "custom") OutisTextField(text, { text = it }, singleLine = false, minLines = 8, modifier = Modifier.fillMaxWidth())
                else if (mode == "default") Text(s.defaultText, fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall)
                ButtonRow {
                    PrimaryButton(if (s.updateAvailable && mode == "custom") "Keep mine" else "Save", small = true, onClick = {
                        edit = null
                        scope.launch { attempt { api.setSection(s.id, mode, if (mode == "custom") text else null) }.onSuccess { cat.data = it; snack.showSnackbar("Saved") }.onFailure { snack.showSnackbar(it.userText()) } }
                    })
                    if (s.mode == "custom") GhostButton("Revert", small = true, onClick = { edit = null; revert = s })
                }
            }
        }
    }
    revert?.let { s ->
        ConfirmDialog("Revert", "Replace your text for \"${s.title}\" with the built-in default?", "Revert", danger = true, onDismiss = { revert = null }) {
            scope.launch { attempt { api.resetSection(s.id) }.onSuccess { cat.data = it }.onFailure { snack.showSnackbar(it.userText()) } }
        }
    }
    preview?.let { (title, text, size) ->
        OutisSheet(onDismiss = { preview = null }, title = "Preview as $title", subtitle = size, closeButton = true) {
            Text(text, fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = Space.gutter))
        }
    }
}

/** Settings > Agent Tools > Decision log (settings/approvals.js:346-404): filters, label, Load more, Export. */
@Composable
fun DecisionLogScreen(container: AppContainer, vm: SettingsViewModel, onBack: () -> Unit) {
    val api = remember { AgentApi(container.api) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val context = LocalContext.current
    var filter by rememberSaveable { mutableStateOf("all") }
    var page by remember { mutableStateOf<DecisionPage?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var menu by remember { mutableStateOf<Decision?>(null) }
    var exportFmt by remember { mutableStateOf("jsonl") }
    fun load(more: Boolean = false) = scope.launch {
        error = null
        attempt { api.decisions(filter, if (more) page?.items?.size ?: 0 else 0) }
            .onSuccess { p -> page = if (more && page != null) p.copy(items = page!!.items + p.items) else p }
            .onFailure { error = it.userText() }
    }
    androidx.compose.runtime.LaunchedEffect(filter) { page = null; load() }
    val exporter = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/octet-stream")) { uri: Uri? ->
        if (uri != null) scope.launch {
            attempt { downloadToUri(context, container.api, "/api/approval-reviews/decisions/export", mapOf("format" to exportFmt), uri) }
                .onSuccess { snack.showSnackbar("Exported") }.onFailure { snack.showSnackbar(it.userText()) }
        }
    }
    Scaffold(
        topBar = { OutisTopBar("Decision log", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            item {
                PillRow(Modifier.padding(top = Space.sm)) {
                    listOf("all" to "All", "disagreements" to "Disagreements", "labelled" to "Labelled", "unlabelled" to "Unlabelled").forEach { (v, l) ->
                        Pill(l, selected = filter == v, onClick = { filter = v })
                    }
                }
            }
            item {
                val keep = vm.values["approval_decision_log_enabled"]
                CardGroup("Keep") {
                    SwitchRow("Keep the decision log", (keep as? JsonPrimitive)?.booleanOrNull ?: true, { vm.save("approval_decision_log_enabled", JsonPrimitive(it)) }, enabled = vm.editable("approval_decision_log_enabled"), divider = true)
                    val mb = (vm.values["approval_decision_log_max_mb"] as? JsonPrimitive)?.content?.toDoubleOrNull()?.toInt() ?: 100
                    var v by remember(mb) { mutableStateOf(mb.toString()) }
                    OutisTextField(
                        v, { v = it.filter(Char::isDigit) }, label = "Size limit (MB, all files)", modifier = Modifier.fillMaxWidth().padding(start = Space.md, end = Space.md, top = Space.md),
                        trailing = { if (v.toIntOrNull()?.let { it in 1..10000 && it != mb } == true) LinkButton("Save", onClick = { vm.save("approval_decision_log_max_mb", JsonPrimitive(v.toInt())) }) },
                    )
                    ButtonRow {
                        GhostButton("Export JSONL", small = true, onClick = { exportFmt = "jsonl"; exporter.launch("approval_decisions.jsonl") })
                        GhostButton("Export eval cases", small = true, onClick = { exportFmt = "eval"; exporter.launch("approval_reviewer_cases_from_log.json") })
                    }
                }
            }
            val p = page
            when {
                p == null && error != null -> item { ErrorState(error!!, { load() }) }
                p == null -> item { LoadingState() }
                else -> {
                    item { Muted("${p.counts.first} logged · ${p.counts.second} disagreements · ${p.counts.third} labelled") }
                    item {
                        CardGroup(null) {
                            if (p.items.isEmpty()) EmptyState("Nothing logged.")
                            p.items.forEachIndexed { i, d ->
                                ListRow(
                                    "${d.tool} · ${d.action}" + (d.human?.let { " · you: $it" } ?: ""),
                                    subtitle = listOfNotNull(d.ts.take(16).replace('T', ' ') + " · " + d.source, d.reviewer, d.excerpt.take(160), d.label?.let { "Label: " + it.replace('_', ' ') }).joinToString("\n"),
                                    subtitleLines = 5, danger = d.disagreement, divider = i < p.items.size - 1, onClick = { menu = d },
                                )
                            }
                        }
                    }
                    if (p.items.size < p.total) item { ButtonRow(gutter = true) { GhostButton("Load more", small = true, onClick = { load(more = true) }) } }
                }
            }
        }
    }
    menu?.let { d ->
        ActionSheet("Label", listOf("reviewer_right" to "reviewer right", "reviewer_wrong" to "reviewer wrong", "unsure" to "unsure").map { (v, l) ->
            SheetAction(l) { menu = null; scope.act(snack, "Labelled", { load() }) { api.label(d.id, v) } }
        }, { menu = null })
    }
}

/** `persona_auto_switch` (src/settings/schema.py:69; cardDefs.js:1863 hint): how a persona switch and its handoff happen. */
internal val PERSONA_SWITCH = listOf("off" to "Only when I pick", "suggest" to "Suggest a switch", "auto" to "Switch automatically")

/**
 * Settings > Personas (index.html:1898-1905, agent/personaEditor.js): the list (Built-in / Yours / hidden); tap opens the
 * full persona editor (feature/chat/composer/PersonaEditor.kt `PersonaEditorSheet`, the same one the composer opens);
 * New / New (guided); long-press hides a built-in (tap a hidden one to show it again) or deletes yours with Undo;
 * and the "Persona switching" choice (the handoff card setting, Agent Tools > Plans and answers on the web).
 */
@Composable
fun PersonasScreen(container: AppContainer, onBack: () -> Unit) {
    val api = remember { AgentApi(container.api) }
    val settings = remember { SettingsApi(container.api) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val list = rememberLoad(errorText = ::adminErrorText) { api.personas() }
    var editing by remember { mutableStateOf<String?>(null) }
    var deleting by remember { mutableStateOf<Persona?>(null) }
    var switching by remember { mutableStateOf<String?>(null) }
    androidx.compose.runtime.LaunchedEffect(Unit) {
        switching = attempt { (settings.values()["persona_auto_switch"] as? JsonPrimitive)?.content }.getOrNull() ?: "auto"
    }
    Scaffold(
        topBar = { OutisTopBar("Personas", onBack = onBack) {
            if (list.data?.second == true) {
                LinkButton("New (guided)", onClick = { dev.outis.app.feature.wizards.Wizards.open("persona") })
                LinkButton("New", onClick = { editing = "" })
            }
        } },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            item {
                Text("Who the assistant is in a chat: name, intro, tone, what to avoid, a greeting, chat or agent mode, the tools it reaches for first and its usual skills. Pick one with the persona chip in the composer. Personas are preferences, never tool limits.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.md))
            }
            val d = list.data
            when {
                d == null && list.error != null -> item { ErrorState(list.error!!, list::reload) }
                d == null -> item { LoadingState() }
                else -> item {
                    CardGroup("Personas", count = d.first.size, footer = "Tap to edit. Long-press to hide a built-in or delete yours.") {
                        d.first.forEachIndexed { i, p ->
                            val hidden = (p.raw["hidden"] as? JsonPrimitive)?.booleanOrNull == true
                            ListRow(
                                p.name, subtitle = listOf(p.s("description").take(120), if (p.builtin) "Built-in" else "Yours", "hidden".takeIf { hidden }.orEmpty()).filter(String::isNotBlank).joinToString(" · "),
                                chevron = true, divider = i < d.first.size - 1,
                                onClick = { if (hidden) scope.act(snack, "Shown again", list::reload) { api.restorePersona(p.id) } else editing = p.id },
                                onLongClick = { deleting = p },
                            )
                        }
                    }
                }
            }
            switching?.let { cur ->
                item {
                    CardGroup("Persona switching", footer = "Whether the agent may propose a better-suited persona (Researcher, Sysadmin, ...). Suggest: it shows a \"Switch to ...\" chip. Automatically: it switches for the next message, with a handoff card you can undo. At most one switch per message, and never straight back and forth.") {
                        PERSONA_SWITCH.forEachIndexed { i, (v, label) ->
                            dev.outis.app.core.ui.components.RadioRow(label, cur == v, {
                                val before = cur
                                switching = v
                                scope.launch { attempt { settings.save("persona_auto_switch", JsonPrimitive(v)) }.onFailure { switching = before; snack.showSnackbar(it.userText()) } }
                            }, divider = i < PERSONA_SWITCH.size - 1)
                        }
                    }
                }
            }
        }
    }
    editing?.let { id ->
        dev.outis.app.feature.chat.composer.PersonaEditorSheet(container, startId = id, onDismiss = { editing = null; list.reload() }, onChanged = { list.reload() },
            onTryIt = { pid -> editing = null; dev.outis.app.feature.shell.ChatNav.newChatWith(pid) })
    }
    deleting?.let { p ->
        ConfirmDialog("Delete", if (p.builtin) "Hide the persona \"${p.name}\"? You can show it again from this list." else "Delete the persona \"${p.name}\"? Undo in this editor can bring it back.", if (p.builtin) "Hide" else "Delete", danger = true, onDismiss = { deleting = null }) {
            scope.launch {
                attempt { api.deletePersona(p.id) }.onSuccess {
                    list.reload()
                    if (!p.builtin) snack.undoable("Persona deleted") { attempt { api.undoPersona(p.id) }.onFailure { snack.showSnackbar(it.userText()) }; list.reload() }
                }.onFailure { snack.showSnackbar(it.userText()) }
            }
        }
    }
}
