package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.undoable
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.userText
import android.content.Context
import android.media.MediaPlayer
import android.speech.tts.TextToSpeech
import dev.outis.app.feature.chat.NO_OFFLINE_VOICE
import dev.outis.app.feature.chat.SPEECH_AUDIO
import dev.outis.app.feature.chat.useOfflineVoice
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SwitchRow
import io.ktor.client.statement.bodyAsChannel
import io.ktor.client.statement.bodyAsText
import io.ktor.utils.io.jvm.javaio.copyTo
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
import java.io.File


data class LookoutRow(val kind: String, val where: String, val text: String, val outcome: String?, val t: Long)
data class LookoutLog(val rows: List<LookoutRow>, val tally: List<Triple<String, Int, Triple<Int, Int, Int>>>, val undo: String?, val until: Long?)
data class PersonaRow(val id: String, val name: String, val tidyLens: String, val reviewLens: String)
data class WizardQ(val id: String, val question: String, val kind: String, val options: List<String>, val default: JsonElement?, val shipped: JsonElement?)
data class WizardDef(val id: String, val title: String, val description: String, val hidden: Boolean, val hideable: Boolean, val questions: List<WizardQ>)

object ToolsParse {
    private fun JsonElement?.o() = this as? JsonObject
    private fun JsonElement?.a() = (this as? JsonArray).orEmpty()
    private fun JsonObject.t(k: String) = (this[k] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content
    private fun JsonObject.i(k: String) = (this[k] as? JsonPrimitive)?.content?.toDoubleOrNull()?.toLong() ?: 0
    private fun JsonObject.b(k: String, d: Boolean = false) = (this[k] as? JsonPrimitive)?.booleanOrNull ?: d

    /** `GET /api/lookout/log` (src/lookout/routes.py:216, src/lookout/log.py:213). [labels] from `/settings/meta` kinds. */
    fun lookoutLog(root: JsonElement, labels: Map<String, String>): LookoutLog {
        val o = root.o() ?: JsonObject(emptyMap())
        fun label(k: String) = labels[k] ?: when (k) { "answer" -> "Answer"; "view" -> "View"; else -> humanise(k) }
        val rows = o["rows"].a().mapNotNull { r ->
            val ro = r.o() ?: return@mapNotNull null
            val out = ro["outcomes"].a().mapNotNull { it.o()?.t("label") ?: it.o()?.t("event") }
            LookoutRow(label(ro.t("kind").orEmpty()), ro.t("where").orEmpty(), ro.t("text").orEmpty(), out.joinToString(", ").ifBlank { null }, ro.i("t"))
        }
        val tally = o["tally"].o().orEmpty().map { (k, v) ->
            val vo = v.o()
            Triple(label(k), 0, Triple(vo?.i("offered")?.toInt() ?: 0, vo?.i("used")?.toInt() ?: 0, vo?.i("dismissed")?.toInt() ?: 0))
        }
        val u = o["undo"].o()
        return LookoutLog(rows, tally, u?.t("undo"), u?.i("until")?.takeIf { it > 0 })
    }

    fun kindLabels(meta: JsonElement): Map<String, String> =
        meta.o()?.get("kinds").a().mapNotNull { k -> k.o()?.let { (it.t("id") ?: return@mapNotNull null) to (it.t("label") ?: "") } }.toMap()

    /** `GET /api/personas` (src/chat/routes/presets.py:93); ids bare (no `persona:`). */
    fun personas(root: JsonElement): List<PersonaRow> = root.o()?.get("personas").a().mapNotNull { p ->
        val o = p.o() ?: return@mapNotNull null
        PersonaRow((o.t("id") ?: return@mapNotNull null).removePrefix("persona:"), o.t("name").orEmpty(), o.t("tidy_lens").orEmpty(), o.t("review_lens").orEmpty())
    }

    /** `GET /api/wizards` -> the Wizards page rows (toolSettings.js:171-325): available `create` wizards, static non-secret questions. */
    fun wizards(root: JsonElement): List<WizardDef> = root.o()?.get("wizards").a().mapNotNull { w ->
        val o = w.o() ?: return@mapNotNull null
        if (o.t("kind") != "create" || !o.b("available", true)) return@mapNotNull null
        val qs = o["steps"].a().filter { it.o()?.t("mode") == "static" }.flatMap { s -> s.o()?.get("questions").a() }.mapNotNull { q ->
            val qo = q.o() ?: return@mapNotNull null
            if (qo.b("secret")) return@mapNotNull null
            WizardQ(
                qo.t("id") ?: return@mapNotNull null, qo.t("question").orEmpty(), qo.t("kind").orEmpty(),
                qo["options"].a().mapNotNull { it.o()?.t("label") ?: (it as? JsonPrimitive)?.content }, qo["default"], qo["shipped_default"] ?: qo["default"],
            )
        }
        WizardDef(o.t("id") ?: return@mapNotNull null, o.t("title").orEmpty(), o.t("description").orEmpty(), o.b("hidden"), o.b("hideable", true), qs)
    }

    /**
     * The whole `wizard_overrides` map with [id]'s entry replaced (toolSettings.js): `hidden` only when
     * true, a default only when it differs from shipped; an empty entry is dropped.
     */
    fun overrides(all: JsonObject, id: String, hidden: Boolean, defaults: Map<String, JsonElement>, shipped: Map<String, JsonElement?>): JsonObject {
        val e = LinkedHashMap<String, JsonElement>()
        if (hidden) e["hidden"] = JsonPrimitive(true)
        val d = defaults.filter { (k, v) -> v.toString() != shipped[k].toString() }
        if (d.isNotEmpty()) e["defaults"] = JsonObject(d)
        val out = LinkedHashMap<String, JsonElement>(all)
        if (e.isEmpty()) out.remove(id) else out[id] = JsonObject(e)
        return JsonObject(out)
    }

    /** settings/cardDefs.js:514-517 approval Check wording. */
    fun checkText(o: JsonObject, command: String): String {
        val outcome = o.t("outcome")
        val c = command.trim().take(80)
        return when {
            outcome == "blocked" -> "Hard-blocked: never runs (\"$c\" matches a hard-block rule)."
            outcome == "reviewed" -> "Reviewed first: \"$c\" is on the watch list."
            o.t("watch_match") != null -> "\"$c\" is on the watch list, but Manual only is on: runs unless the approval gate holds it."
            else -> "Runs directly (unless the approval gate holds it)."
        }
    }

    /** tidyPage.js:20-38 (+ lookout_review_personas on the Lookout page). */
    val PERSONA_LISTS = mapOf(
        "organise" to listOf("organise_global_personas" to "Whole-collection plan", "organise_local_personas" to "Changes per topic", "organise_harvest_personas" to "Chat harvest", "organise_jury_personas" to "Review jury"),
        "lookout" to listOf("lookout_review_personas" to "Review lenses"),
    )
    /** Personas per step / lens list: app spec `personas.perspectives_max` (ORGANISE_MAX_PERSPECTIVES). */
    val MAX_PERSONAS: Int get() = dev.outis.app.core.network.AppSpecs.current.perspectivesMax
    /** cardDefs.js:1195-1196. */
    val TTS_VOICES = listOf("alloy", "ash", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer")
    val TTS_MODELS = listOf("tts-1", "tts-1-hd", "gpt-4o-mini-tts")

    fun ids(v: JsonElement?): List<String> = v.a().mapNotNull { (it as? JsonPrimitive)?.content?.removePrefix("persona:") }
}

class ToolsApi(private val api: OutisApi) {
    private suspend fun j(path: String, p: Map<String, Any?> = emptyMap()): JsonElement = api.get(path, p).jsonElement()
    private suspend fun io.ktor.client.statement.HttpResponse.j(): JsonElement = jsonElement()

    suspend fun lookoutLog(): LookoutLog {
        val labels = attempt { ToolsParse.kindLabels(j("/api/lookout/settings/meta")) }.getOrDefault(emptyMap())
        return ToolsParse.lookoutLog(j("/api/lookout/log"), labels)
    }
    /** `POST /api/lookout/log/clear {}` -> the undo token (src/lookout/routes.py:221). */
    suspend fun clearLookoutLog(): String? = ((api.postJson("/api/lookout/log/clear", JsonObject(emptyMap())).j() as? JsonObject)?.get("undo") as? JsonPrimitive)?.content
    suspend fun restoreLookoutLog(undo: String) { api.postJson("/api/lookout/log/restore", buildJsonObject { put("undo", undo) }) }

    /** `GET /api/shell/python-packages` -> scope keys (src/sandbox/routes/python_packages.py:64). */
    suspend fun pythonScopes(): List<String> = (j("/api/shell/python-packages") as? JsonObject)?.get("scopes").let { (it as? JsonArray).orEmpty() }
        .mapNotNull { ((it as? JsonObject)?.get("key") as? JsonPrimitive)?.content }

    /** `POST /api/shell/python-packages/run {action:"reset", scope, keep_list}` (src/sandbox/routes/python_packages.py:74); message when not started. */
    suspend fun resetVenv(scope: String, keepList: Boolean): String? {
        val o = api.postJson("/api/shell/python-packages/run", buildJsonObject { put("action", "reset"); put("scope", scope); put("packages", JsonArray(emptyList())); put("keep_list", keepList) }).j() as? JsonObject
        return if ((o?.get("started") as? JsonPrimitive)?.booleanOrNull == false) (o["message"] as? JsonPrimitive)?.content else null
    }

    /** `POST /api/approval-reviews/check {command, tool}` (src/trust/routes/approval_review.py:119). */
    suspend fun checkCommand(command: String): String = ToolsParse.checkText(api.postJson("/api/approval-reviews/check", buildJsonObject { put("command", command); put("tool", "bash") }).j() as JsonObject, command)

    suspend fun personas(): List<PersonaRow> = ToolsParse.personas(j("/api/personas"))

    /** `POST /api/tts/clear-cache` (src/speech/routes/tts.py:102), after a voice or model change. */
    suspend fun clearTtsCache() { api.postJson("/api/tts/clear-cache") }

    suspend fun wizards(): List<WizardDef> = ToolsParse.wizards(j("/api/wizards"))

    /** `GET /api/settings/forge/status[?fresh=1]` (src/integrations/routes/forge.py) as the card's lines. */
    suspend fun forgeStatus(fresh: Boolean): List<ForgeLine> =
        ForgeStatus.lines(j(ForgeStatus.PATH, if (fresh) mapOf("fresh" to "1") else emptyMap()))

    /**
     * Voice preview (cardDefs.js:1214-1305): `POST /api/tts/synthesize {text, format:"audio"}` -> audio
     * bytes in a cache file; null when TTS is set to this device (409 `device_tts`), so the phone speaks it.
     */
    suspend fun synthesize(context: Context, text: String): File? = try {
        val r = api.postJson("/api/tts/synthesize", buildJsonObject { put("text", text); put("format", "audio") })
        val f = File(context.cacheDir, "voice-preview")
        withContext(Dispatchers.IO) { f.outputStream().use { out -> r.bodyAsChannel().copyTo(out) } }
        f
    } catch (e: ApiException) {
        if (e.status == 409 || e.status == 503) null
        else throw IllegalStateException(dev.outis.app.feature.chat.ttsErrorText(e.status, dev.outis.app.feature.chat.speechErrorCode(e.body), e.message))
    }
}

const val VOICE_PREVIEW_TEXT = "Hello, this is a test of text to speech."

fun LazyListScope.toolCards(id: String, vm: SettingsViewModel, api: ToolsApi, snack: SnackbarHostState) {
    if (id == "lookout") item(key = "x:lookoutlog") { LookoutLogCard(api, snack) }
    if (id == "python" && vm.isAdmin) item(key = "x:python") { PythonResetCard(api, snack) }
    if (id == "approvals" && vm.isAdmin) item(key = "x:check") { ApprovalCheckCard(vm, api, snack) }
    ToolsParse.PERSONA_LISTS[id]?.let { lists -> if (vm.isAdmin) item(key = "x:personas") { PersonaListsCard(vm, api, lists) } }
    if (id == "voice") item(key = "x:voice") { VoicePreviewCard(vm, api, snack) }
    if (id == "wizards" && vm.isAdmin) item(key = "x:wizards") { WizardsCard(vm, api, snack) }
}

/**
 * The keys a native card or admin page draws instead of the generic rows of section [id] (admins):
 * the Voice pills for an endpoint provider, the Decision log page's keep / size.
 */
fun toolKeys(id: String, values: Map<String, JsonElement> = emptyMap()): Set<String> = when (id) {
    "wizards" -> setOf("wizard_overrides")
    "approvals" -> NativeKeys.DECISION_LOG
    "voice" -> if ((values["tts_provider"] as? JsonPrimitive)?.content.orEmpty().startsWith("endpoint:")) NativeKeys.TTS_PILLS else emptySet()
    else -> ToolsParse.PERSONA_LISTS[id].orEmpty().map { it.first }.toSet()
}

/** The Git forge page's status block (cardDefs.js `_forgeStatus`): does the sandbox's way to the forge work, do
 * Settings and the stack agree, the Vault entry and the Outis source, each with the server's fix text. Loaded
 * once on open and again (fresh) after one of the card's three fields is saved. */
@Composable
fun ForgeStatusCard(vm: SettingsViewModel, api: ToolsApi) {
    val scope = rememberCoroutineScope()
    var lines by remember { mutableStateOf<List<ForgeLine>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var seq by remember { mutableStateOf(0) }
    var shown by remember { mutableStateOf<String?>(null) }
    fun load(fresh: Boolean) {
        val mine = ++seq
        busy = true
        scope.launch {
            try {
                val l = api.forgeStatus(fresh)
                if (mine == seq) { lines = l; error = null }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                if (mine == seq) error = ForgeStatus.errorText((e as? ApiException)?.status, e.userText())
            } finally {
                if (mine == seq) busy = false
            }
        }
    }
    val sig = ForgeStatus.signature(vm.values)
    androidx.compose.runtime.LaunchedEffect(sig, vm.values.isEmpty()) {
        if (vm.values.isEmpty() || sig == shown) return@LaunchedEffect
        val fresh = shown != null
        shown = sig
        load(fresh)
    }
    CardGroup(null, modifier = Modifier.testTag("forge-status")) {
        val l = lines
        val err = error
        when {
            err != null -> Banner(err, tone = BannerTone.Error, modifier = Modifier.padding(Space.md))
            l == null -> LoadingState(label = "Checking…")
            else -> Column(Modifier.padding(horizontal = Space.md, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                l.forEach { line -> ForgeLineRow(line) }
            }
        }
        ButtonRow { GhostButton("Check again", small = true, enabled = !busy, onClick = { load(true) }) }
    }
}

@Composable
private fun ForgeLineRow(line: ForgeLine) {
    val c = MaterialTheme.colorScheme
    androidx.compose.foundation.layout.Row(
        Modifier.fillMaxWidth().testTag("forge-check-" + line.check),
        horizontalArrangement = Arrangement.spacedBy(Space.sm),
    ) {
        val mark = when (line.ok) { true -> dev.outis.app.core.ui.OutisIcons.Check; false -> dev.outis.app.core.ui.OutisIcons.Cross; null -> null }
        if (mark != null) {
            androidx.compose.material3.Icon(
                mark, contentDescription = if (line.ok == true) "OK" else "Needs a fix",
                tint = if (line.ok == true) c.success else c.error,
                modifier = Modifier.padding(top = Space.xxs).size(dev.outis.app.core.ui.Dimens.iconSmall),
            )
        } else androidx.compose.foundation.layout.Spacer(Modifier.width(dev.outis.app.core.ui.Dimens.iconSmall))
        Text(line.text, style = MaterialTheme.typography.bodyMedium, color = if (line.ok == null) c.muted else c.onSurface, modifier = Modifier.weight(1f))
    }
}

@Composable
private fun LookoutLogCard(api: ToolsApi, snack: SnackbarHostState) {
    val scope = rememberCoroutineScope()
    val log = rememberLoad(errorText = ::adminErrorText) { api.lookoutLog() }
    var confirm by remember { mutableStateOf(false) }
    CardGroup("Lookout log", action = { LinkButton("Refresh", onClick = log::reload) }) {
        val l = log.data
        when {
            l == null && log.error != null -> ErrorState(log.error!!, log::reload)
            l == null -> LoadingState()
            else -> {
                if (l.tally.isNotEmpty()) {
                    ListRow("Type", meta = "Suggested · Used · Dismissed", divider = true)
                    l.tally.forEach { (k, _, n) -> ListRow(k, meta = "${n.first} · ${n.second} · ${n.third}", divider = true) }
                }
                if (l.rows.isEmpty()) EmptyState("Nothing logged yet.")
                l.rows.take(30).forEach { r ->
                    ListRow(r.text.take(120).ifBlank { r.kind }, subtitle = listOf(r.kind, r.where, r.outcome ?: "No action yet").filter(String::isNotBlank).joinToString(" · "), divider = true)
                }
                ButtonRow {
                    if (l.rows.isNotEmpty()) GhostButton("Clear log", small = true, onClick = { confirm = true })
                    val until = l.until
                    if (l.undo != null && until != null && until * 1000 > System.currentTimeMillis()) GhostButton("Undo clear", small = true, onClick = {
                        scope.act(snack, "Restored", log::reload) { api.restoreLookoutLog(l.undo) }
                    })
                }
            }
        }
    }
    if (confirm) ConfirmDialog("Lookout log", "Clear the Lookout log? What it said and what you did with it is forgotten (Undo brings it back).", "Clear", danger = true, onDismiss = { confirm = false }) {
        scope.launch {
            attempt { api.clearLookoutLog() }.onSuccess { undo ->
                log.reload()
                if (undo != null) snack.undoable("Lookout log cleared") {
                    attempt { api.restoreLookoutLog(undo) }.onFailure { snack.showSnackbar(it.userText()) }
                    log.reload()
                }
            }.onFailure { snack.showSnackbar(it.userText()) }
        }
    }
}

@Composable
private fun PythonResetCard(api: ToolsApi, snack: SnackbarHostState) {
    val scope = rememberCoroutineScope()
    val scopes = rememberLoad(errorText = ::adminErrorText) { api.pythonScopes() }
    var target by remember { mutableStateOf<String?>(null) }
    CardGroup("Reset to default", footer = "Delete a venv and make it again on the image baseline. Packages are installed again from the list unless you clear it too.") {
        val s = scopes.data
        when {
            s == null && scopes.error != null -> ErrorState(scopes.error!!, scopes::reload)
            s == null -> LoadingState()
            else -> s.forEachIndexed { i, k -> ListRow(humanise(k) + " venv", trailing = { LinkButton("Reset…", onClick = { target = k }) }, divider = i < s.size - 1) }
        }
    }
    target?.let { k ->
        OutisDialog(
            onDismiss = { target = null },
            title = "Reset to default",
            text = { Text("Delete the $k venv and make it again on the image baseline? Packages installed in it are gone.") },
            confirmButton = {
                Column(horizontalAlignment = androidx.compose.ui.Alignment.End) {
                    LinkButton("Clear venv", danger = true, onClick = { target = null; scope.launch { snack.showSnackbar(attempt { api.resetVenv(k, true) }.getOrElse { it.userText() } ?: "Resetting the $k venv") } })
                    LinkButton("Clear venv and list", danger = true, onClick = { target = null; scope.launch { snack.showSnackbar(attempt { api.resetVenv(k, false) }.getOrElse { it.userText() } ?: "Resetting the $k venv and its list") } })
                }
            },
            dismissButton = { LinkButton("Cancel", onClick = { target = null }) },
        )
    }
}

/** Approval rules: Check a command, and Reset both lists to the defaults with Undo (cardDefs.js:442-527). */
@Composable
private fun ApprovalCheckCard(vm: SettingsViewModel, api: ToolsApi, snack: SnackbarHostState) {
    val scope = rememberCoroutineScope()
    var cmd by remember { mutableStateOf("") }
    var result by remember { mutableStateOf<String?>(null) }
    var confirm by remember { mutableStateOf(false) }
    CardGroup("Approval rules", footer = "Edit the watch and hard-block patterns in Approvals > Advanced below.") {
        Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            OutisTextField(cmd, { cmd = it }, label = "Check a command", placeholder = "rm -rf build", modifier = Modifier.fillMaxWidth())
            result?.let { Banner(it, tone = if (it.startsWith("Hard")) BannerTone.Error else BannerTone.Info) }
        }
        ButtonRow {
            GhostButton("Check", small = true, enabled = cmd.isNotBlank(), onClick = { scope.launch { result = attempt { api.checkCommand(cmd) }.getOrElse { it.userText() } } })
            GhostButton("Reset to defaults", small = true, onClick = { confirm = true })
        }
    }
    if (confirm) ConfirmDialog("Approval rules", "Put both pattern lists back to the defaults (a file named by the server, else the built-in lists)?", "Reset", danger = true, onDismiss = { confirm = false }) {
        val keys = listOf("approval_watch_patterns", "approval_blocked_patterns")
        val before = keys.associateWith { vm.values[it] ?: JsonArray(emptyList()) }
        keys.forEach { vm.save(it, JsonArray(emptyList())) }
        scope.launch {
            snack.undoable("Approval rules reset") {
                before.forEach { (k, v) -> vm.save(k, v) }
                snack.showSnackbar("Restored")
            }
        }
    }
}

/** Tidy perspectives / Lookout review lenses: ordered persona lists, at most 6 (tidyPage.js:20-38). */
@Composable
private fun PersonaListsCard(vm: SettingsViewModel, api: ToolsApi, lists: List<Pair<String, String>>) {
    val scope = rememberCoroutineScope()
    val personas = rememberLoad(errorText = ::adminErrorText) { api.personas() }
    var open by remember { mutableStateOf<Pair<String, String>?>(null) }
    val review = lists.any { it.first == "lookout_review_personas" }
    CardGroup(if (review) "Review lenses" else "Perspectives", footer = "Personas that look at the work from their angle (at most ${ToolsParse.MAX_PERSONAS}).") {
        lists.forEachIndexed { i, (key, label) ->
            val ids = ToolsParse.ids(vm.values[key])
            val names = ids.map { id -> personas.data?.firstOrNull { it.id == id }?.name ?: id }
            ListRow(label, subtitle = names.joinToString(", ").ifBlank { "None" }, chevron = true, enabled = vm.editable(key), divider = i < lists.size - 1, onClick = { open = key to label })
        }
    }
    open?.let { (key, label) ->
        val ids = ToolsParse.ids(vm.values[key])
        val usable = personas.data.orEmpty().filter { if (review) it.reviewLens.isNotBlank() else it.tidyLens.isNotBlank() }
        OutisSheet(onDismiss = { open = null }, title = label, closeButton = true) {
            CardGroup(null) {
                if (usable.isEmpty()) EmptyState("No persona has a ${if (review) "review" else "tidy"} lens yet.")
                usable.forEachIndexed { i, p ->
                    val on = p.id in ids
                    CheckRow(
                        p.name, on,
                        { v -> vm.save(key, JsonArray((if (v) ids + p.id else ids - p.id).map { JsonPrimitive(it) })) },
                        subtitle = (if (review) p.reviewLens else p.tidyLens).take(120),
                        enabled = on || ids.size < ToolsParse.MAX_PERSONAS,
                        divider = i < usable.size - 1,
                    )
                }
            }
        }
    }
}

/** Voice: Preview (the server's TTS, or this phone's when TTS is set to the device). */
@Composable
private fun VoicePreviewCard(vm: SettingsViewModel, api: ToolsApi, snack: SnackbarHostState) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var state by remember { mutableStateOf("Preview") }
    var player by remember { mutableStateOf<MediaPlayer?>(null) }
    var tts by remember { mutableStateOf<TextToSpeech?>(null) }
    var ttsReady by remember { mutableStateOf(false) }
    DisposableEffect(Unit) { onDispose { player?.release(); tts?.shutdown() } }
    fun stop() { player?.release(); player = null; tts?.stop(); state = "Preview" }
    fun failed(msg: String) { scope.launch { state = "Preview"; snack.showSnackbar(msg) } }
    fun speakOnPhone(t: TextToSpeech) {
        t.setOnUtteranceProgressListener(object : android.speech.tts.UtteranceProgressListener() {
            override fun onStart(utteranceId: String?) = Unit
            override fun onDone(utteranceId: String?) { scope.launch { state = "Preview" } }
            override fun onStop(utteranceId: String?, interrupted: Boolean) { scope.launch { state = "Preview" } }
            @Deprecated("Deprecated in Java") override fun onError(utteranceId: String?) { failed("This phone's voice could not speak") }
            override fun onError(utteranceId: String?, errorCode: Int) { failed("This phone's voice could not speak") }
        })
        if (t.speak(VOICE_PREVIEW_TEXT, TextToSpeech.QUEUE_FLUSH, null, "preview") != TextToSpeech.SUCCESS) failed("This phone's voice could not speak")
    }
    /** This phone's voice, offline voices only (as read aloud). */
    fun phoneSpeak() {
        val have = tts
        if (have != null && ttsReady) { speakOnPhone(have); return }
        have?.shutdown()
        ttsReady = false
        tts = TextToSpeech(context.applicationContext) { status ->
            val t = tts
            when {
                status != TextToSpeech.SUCCESS || t == null -> failed("This phone has no speech voice installed")
                !t.useOfflineVoice() -> failed(NO_OFFLINE_VOICE)
                else -> { t.setAudioAttributes(SPEECH_AUDIO); ttsReady = true; speakOnPhone(t) }
            }
        }
    }
    val provider = (vm.values["tts_provider"] as? JsonPrimitive)?.content.orEmpty()
    if (provider.startsWith("endpoint:") && vm.editable("tts_voice")) {
        val voice = (vm.values["tts_voice"] as? JsonPrimitive)?.content.orEmpty()
        val model = (vm.values["tts_model"] as? JsonPrimitive)?.content.orEmpty()
        CardGroup("Voice for this provider") {
            dev.outis.app.core.ui.components.PillRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(Space.md)) {
                ToolsParse.TTS_VOICES.forEach { v ->
                    dev.outis.app.core.ui.components.Pill(v.replaceFirstChar { it.uppercase() }, selected = voice == v, onClick = { vm.save("tts_voice", JsonPrimitive(v)) { scope.launch { attempt { api.clearTtsCache() } } } })
                }
            }
            dev.outis.app.core.ui.components.PillRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(Space.md)) {
                ToolsParse.TTS_MODELS.forEach { m ->
                    dev.outis.app.core.ui.components.Pill(m, selected = model == m, onClick = { vm.save("tts_model", JsonPrimitive(m)) { scope.launch { attempt { api.clearTtsCache() } } } })
                }
            }
        }
    }
    PhoneSpeechCard()
    CardGroup("Preview") {
        ListRow("Hear the voice", subtitle = "\"$VOICE_PREVIEW_TEXT\"", trailing = {
            GhostButton(state, small = true, enabled = state != "Loading…", onClick = {
                if (state == "Stop") { stop(); return@GhostButton }
                state = "Loading…"
                scope.launch {
                    attempt { api.synthesize(context, VOICE_PREVIEW_TEXT) }.onSuccess { f ->
                        if (f == null) {
                            state = "Stop"
                            phoneSpeak()
                        } else {
                            player?.release()
                            player = null
                            val p = MediaPlayer()
                            try {
                                p.setAudioAttributes(SPEECH_AUDIO)
                                p.setDataSource(f.absolutePath)
                                p.setOnCompletionListener { state = "Preview" }
                                p.setOnErrorListener { _, _, _ -> failed("The server's audio could not be played"); true }
                                p.prepare()
                                p.start()
                                player = p
                                state = "Stop"
                            } catch (e: Exception) {
                                p.release()
                                failed("The server's audio could not be played")
                            }
                        }
                    }.onFailure { state = "Preview"; snack.showSnackbar(it.userText()) }
                }
            })
        })
    }
}

/** This phone's engine choice (web: Settings > Voice > Where speech runs, "Only on this device"). */
@Composable
private fun PhoneSpeechCard() {
    val context = LocalContext.current
    var pref by remember { mutableStateOf(dev.outis.app.feature.chat.SpeechEngines.local(context)) }
    val shown = pref ?: dev.outis.app.feature.chat.SpeechEngines.Pref()
    fun save(p: dev.outis.app.feature.chat.SpeechEngines.Pref?) { dev.outis.app.feature.chat.SpeechEngines.saveLocal(context, p); pref = p }
    val labels = mapOf("auto" to "Auto", "device" to "On this phone", "server" to "On the server", "hold" to "Hold to talk", "toggle" to "Tap to start / stop")
    val onDevice = dev.outis.app.feature.chat.composer.DeviceSpeech.onDeviceAvailable(context)
    CardGroup("Speech on this phone", footer = "On this phone, audio stays on the phone (Android's on-device recognizer and voices). " +
        "On the server, it goes to your Outis server only. Never to a cloud recognizer." +
        (if (onDevice) "" else " This phone has no on-device recognizer, so speech to text uses the server.")) {
        listOf(
            Triple("Speech to text", dev.outis.app.feature.chat.SpeechEngines.ENGINES, shown.stt),
            Triple("Read aloud", dev.outis.app.feature.chat.SpeechEngines.ENGINES, shown.tts),
            Triple("Microphone button", dev.outis.app.feature.chat.SpeechEngines.MIC_MODES, shown.micMode),
        ).forEachIndexed { row, (title, options, current) ->
            Text(title, style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(start = Space.md, top = Space.sm))
            dev.outis.app.core.ui.components.PillRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(Space.md)) {
                options.forEach { o ->
                    dev.outis.app.core.ui.components.Pill(labels[o] ?: o, selected = pref != null && current == o, onClick = {
                        save(when (row) { 0 -> shown.copy(stt = o); 1 -> shown.copy(tts = o); else -> shown.copy(micMode = o) })
                    })
                }
            }
        }
        ListRow("Follow my account's choice", subtitle = if (pref == null) "On (set in the web app's Settings > Voice)" else "Off: this phone has its own",
            trailing = { if (pref != null) GhostButton("Reset", small = true, onClick = { save(null) }) })
    }
}

/** Settings > Wizards (toolSettings.js:171-325): Show switch and answer defaults per create wizard. */
@Composable
private fun WizardsCard(vm: SettingsViewModel, api: ToolsApi, snack: SnackbarHostState) {
    val scope = rememberCoroutineScope()
    val wizards = rememberLoad(errorText = ::adminErrorText) { api.wizards() }
    var open by remember { mutableStateOf<WizardDef?>(null) }
    val all = vm.values["wizard_overrides"] as? JsonObject ?: JsonObject(emptyMap())
    fun entry(id: String) = all[id] as? JsonObject
    fun save(w: WizardDef, hidden: Boolean, defaults: Map<String, JsonElement>) =
        vm.save("wizard_overrides", ToolsParse.overrides(all, w.id, hidden, defaults, w.questions.associate { it.id to it.shipped })) { wizards.reload() }
    CardGroup("Wizards", footer = "Which create wizards the menus offer, and the answers they start with.") {
        val list = wizards.data
        when {
            list == null && wizards.error != null -> ErrorState(wizards.error!!, wizards::reload)
            list == null -> LoadingState()
            list.isEmpty() -> EmptyState("No wizards.")
            else -> list.forEachIndexed { i, w ->
                val hidden = (entry(w.id)?.get("hidden") as? JsonPrimitive)?.booleanOrNull ?: w.hidden
                ListRow(
                    w.title, subtitle = w.description.take(120).ifBlank { null },
                    trailing = {
                        LinkButton("Start", onClick = { dev.outis.app.feature.wizards.Wizards.open(w.id, allowHidden = true) })
                        if (w.questions.isNotEmpty()) LinkButton("Defaults", onClick = { open = w })
                        dev.outis.app.core.ui.components.OutisSwitch(!hidden, if (w.hideable) ({ show -> save(w, !show, defaultsOf(entry(w.id))) }) else null)
                    },
                    divider = i < list.size - 1,
                )
            }
        }
    }
    open?.let { w ->
        val saved = defaultsOf(entry(w.id))
        val draft = remember(w.id) { androidx.compose.runtime.mutableStateMapOf<String, String>().apply { w.questions.forEach { q -> put(q.id, ((saved[q.id] ?: q.default) as? JsonPrimitive)?.content.orEmpty()) } } }
        OutisSheet(onDismiss = { open = null }, title = w.title, subtitle = "Defaults", closeButton = true) {
            Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                w.questions.forEach { q ->
                    when {
                        q.kind == "yes_no" -> SwitchRow(q.question, draft[q.id] == "true", { draft[q.id] = it.toString() })
                        q.options.isNotEmpty() && !q.kind.contains("multi") -> {
                            Text(q.question, style = MaterialTheme.typography.bodyMedium)
                            dev.outis.app.core.ui.components.PillRow(contentPadding = androidx.compose.foundation.layout.PaddingValues()) {
                                q.options.forEach { o -> dev.outis.app.core.ui.components.Pill(o, selected = draft[q.id] == o, onClick = { draft[q.id] = o }) }
                            }
                        }
                        q.kind.contains("multi") -> Text(q.question + ": " + (draft[q.id].orEmpty().ifBlank { "as shipped" }) + " (pick lists are set in the web's wizard)", style = MaterialTheme.typography.bodySmall)
                        else -> OutisTextField(draft[q.id].orEmpty(), { draft[q.id] = it }, label = q.question, modifier = Modifier.fillMaxWidth())
                    }
                }
                ButtonRow {
                    PrimaryButton("Save defaults", small = true, onClick = {
                        val hidden = (entry(w.id)?.get("hidden") as? JsonPrimitive)?.booleanOrNull ?: false
                        val d = w.questions.filter { !it.kind.contains("multi") }.associate { q ->
                            val v = draft[q.id].orEmpty()
                            q.id to when {
                                q.kind == "yes_no" -> JsonPrimitive(v == "true")
                                q.kind == "number" -> v.toDoubleOrNull()?.let { if (it % 1.0 == 0.0) JsonPrimitive(it.toLong()) else JsonPrimitive(it) } ?: JsonNull
                                else -> JsonPrimitive(v)
                            }
                        }.filterValues { it !is JsonNull } + saved.filterKeys { k -> w.questions.firstOrNull { it.id == k }?.kind?.contains("multi") == true }
                        save(w, hidden, d); open = null
                        scope.launch { snack.showSnackbar("Defaults saved") }
                    })
                    GhostButton("Reset to shipped", small = true, onClick = {
                        save(w, (entry(w.id)?.get("hidden") as? JsonPrimitive)?.booleanOrNull ?: false, emptyMap()); open = null
                    })
                }
            }
        }
    }
}

private fun defaultsOf(e: JsonObject?): Map<String, JsonElement> = (e?.get("defaults") as? JsonObject).orEmpty()

/** Your profile (memory/injection.js:232-252): `GET/PUT /api/agent/profile` (src/agent/routes/system_prompt.py:156-200), per user. */
@Composable
fun ProfileCard(api: OutisApi, snack: SnackbarHostState) {
    val scope = rememberCoroutineScope()
    val prof = rememberLoad(errorText = ::adminErrorText) {
        val o = api.get("/api/agent/profile").jsonElement() as? JsonObject
        ((o?.get("profile") as? JsonPrimitive)?.content.orEmpty()) to ((o?.get("max_chars") as? JsonPrimitive)?.content?.toIntOrNull() ?: 4000)
    }
    var text by remember(prof.data) { mutableStateOf(prof.data?.first.orEmpty()) }
    CardGroup("Your profile", footer = "Your user page summary (Profile/ in the wiki): who you are (name, location, language, work), sent as \"About the user\" in every chat. How you like answers is a rule: one line on the Rules page (Profile/Rules.md).") {
        val d = prof.data
        when {
            d == null && prof.error != null -> ErrorState(prof.error!!, prof::reload)
            d == null -> LoadingState()
            else -> {
                OutisTextField(text, { text = it.take(d.second) }, singleLine = false, minLines = 4, supportingText = "${text.length}/${d.second}", modifier = Modifier.fillMaxWidth().padding(start = Space.md, end = Space.md, top = Space.md))
                ButtonRow {
                    PrimaryButton("Save", small = true, enabled = text != d.first, onClick = {
                        scope.act(snack, "Profile saved", prof::reload) {
                            api.putJson("/api/agent/profile", buildJsonObject { put("profile", text) })
                        }
                    })
                }
            }
        }
    }
}
