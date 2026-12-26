package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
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
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.feature.workspace.ui.downloadToUri
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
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

// ── shapes (src/data/routes/data.py, src/data/registry.py:344, src/data/backups.py:84/254, src/data/backup_schedule.py:156) ───

data class DataArea(val id: String, val label: String, val hint: String, val defaultExport: Boolean)
data class BackupRow(val id: String, val kind: String, val size: Long, val createdAt: String, val parts: Int, val encrypted: Boolean)
data class DataJob(val kind: String, val state: String, val step: String, val result: JsonObject?, val error: String?)
data class BackupSchedule(
    val folder: String, val defaultFolder: String, val keep: Int, val keepMax: Int, val includeVectors: Boolean,
    val passphraseSet: Boolean, val folderError: String?, val canSetUp: Boolean, val automation: String?,
)
/** Knowledge library migration state (src/data/knowledge_migration.py `status`). */
data class Migration(val status: String, val backup: String?, val error: String?, val pending: Boolean,
                     val skipped: List<String> = emptyList()) {
    /** Run now: paused, or old layout found again (a restored backup). */
    val canRun: Boolean get() = status == "failed" || (pending && status != "running")
}
data class DataOverview(
    val areas: List<DataArea>, val backups: List<BackupRow>, val resetBlocked: List<String>, val purge: List<String>, val keep: List<String>,
    val interrupted: String?, val schedule: BackupSchedule?, val job: DataJob?, val running: Boolean,
    val migration: Migration? = null,
)
data class PreviewArea(val id: String, val label: String, val incoming: String)
data class ImportPreview(val trusted: Boolean, val note: String, val kind: String, val createdAt: String, val areas: List<PreviewArea>)

object DataParse {
    private fun JsonElement?.o(): JsonObject? = this as? JsonObject
    private fun JsonElement?.a(): List<JsonElement> = (this as? JsonArray).orEmpty()
    private fun JsonObject.t(k: String): String? = (this[k] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content
    private fun JsonObject.b(k: String): Boolean = (this[k] as? JsonPrimitive)?.booleanOrNull ?: false
    private fun JsonObject.n(k: String): Long? = (this[k] as? JsonPrimitive)?.takeIf { !it.isString }?.content?.toDoubleOrNull()?.toLong()
    private fun labels(e: JsonElement?) = e.a().mapNotNull { it.o()?.t("label") ?: (it as? JsonPrimitive)?.content }

    fun job(e: JsonElement?): DataJob? {
        val o = e.o() ?: return null
        return DataJob(o.t("kind").orEmpty(), o.t("state").orEmpty(), o.t("step").orEmpty(), o["result"].o(), o.t("error")?.takeIf { it.isNotBlank() })
    }

    fun overview(root: JsonElement): DataOverview {
        val o = root.o() ?: JsonObject(emptyMap())
        val reset = o["reset"].o()
        val sch = o["schedule"].o()
        val automation = sch?.get("automation").o()
        return DataOverview(
            areas = o["areas"].a().mapNotNull { a -> a.o()?.let { DataArea(it.t("id") ?: return@mapNotNull null, it.t("label").orEmpty(), it.t("hint").orEmpty(), it.b("default_export")) } },
            backups = o["backups"].a().mapNotNull { b ->
                val bo = b.o() ?: return@mapNotNull null
                BackupRow(bo.t("id") ?: return@mapNotNull null, bo.t("kind").orEmpty(), bo.n("size") ?: 0, bo.t("created_at").orEmpty(), bo["areas"].a().size, bo.t("secrets") == "encrypted")
            },
            resetBlocked = reset?.get("blocked").a().mapNotNull { (it as? JsonPrimitive)?.content },
            purge = labels(reset?.get("purge")),
            keep = labels(reset?.get("keep")),
            interrupted = o["interrupted"].o()?.t("message"),
            schedule = sch?.let {
                BackupSchedule(
                    it.t("folder").orEmpty(), it.t("default_folder").orEmpty(), it.n("keep")?.toInt() ?: 7, it.n("keep_max")?.toInt() ?: 365,
                    it.b("include_vectors"), it.b("passphrase_set"), it.t("folder_error")?.takeIf(String::isNotBlank), it.b("can_set_up"),
                    automation?.let { tk ->
                        val last = tk["last_run"].o()
                        listOfNotNull(
                            tk.t("status")?.let { "Status: $it" },
                            tk.t("next_run")?.let { "next ${it.take(16).replace('T', ' ')}" },
                            last?.t("at")?.let { "last ${it.take(16).replace('T', ' ')} ${last.t("status").orEmpty()}".trim() },
                            last?.t("error")?.takeIf(String::isNotBlank),
                        ).joinToString(" · ")
                    },
                )
            },
            job = job(o["job"]),
            running = o.b("running"),
            migration = o["knowledge_migration"].o()?.let { m ->
                val pending = m.b("pending")
                val skipped = m["skipped"].a().mapNotNull { (it as? JsonPrimitive)?.content }
                (m.t("status") ?: if (pending) "" else null)?.let { st -> Migration(st, m.t("backup"), m.t("error"), pending, skipped) }
            },
        )
    }

    /** dataPage.js `_renderMigration` line. */
    fun migrationLine(m: Migration): String = when {
        m.status == "running" -> "Knowledge library migration running…"
        m.status == "failed" -> "Knowledge library migration paused: ${m.error ?: "error"}. It tries again every 30 minutes."
        m.pending -> "Old knowledge layout found (an update or a restored backup). The migration runs by itself on the next start."
        else -> "Knowledge library migration done${m.backup?.let { " · backup $it" }.orEmpty()}. $MIGRATION_UNDO_NOTE" +
            skippedNote(m.skipped) + (if (m.backup != null) " $MIGRATION_BACKUP_NOTE" else "")
    }

    const val MIGRATION_UNDO_NOTE = "Its changes are in Automations > Activity; moved memories and skills undo one by one."

    /** Items the run could not move: left as they were, never a reason to run again. */
    fun skippedNote(skipped: List<String>): String = if (skipped.isEmpty()) "" else
        " Not moved (left as they were): ${skipped.size} item${if (skipped.size == 1) "" else "s"}: " +
            skipped.take(5).joinToString(", ") + (if (skipped.size > 5) ", …" else "") + "."

    const val MIGRATION_BACKUP_NOTE = "Its backup is for going back to the previous app version (restore it there); restored here, the migration runs again on the next start."

    fun preview(e: JsonElement?): ImportPreview? {
        val o = e.o() ?: return null
        return ImportPreview(
            trusted = (o["trusted"] as? JsonPrimitive)?.booleanOrNull ?: true,
            note = o.t("note").orEmpty(),
            kind = o.t("kind").orEmpty(),
            createdAt = o.t("created_at").orEmpty(),
            areas = o["areas"].a().mapNotNull { a ->
                val ao = a.o() ?: return@mapNotNull null
                val inc = ao["incoming"].o()
                val rows = inc?.get("tables").o()?.values?.sumOf { (it as? JsonPrimitive)?.content?.toDoubleOrNull()?.toLong() ?: 0 } ?: 0
                val pages = inc?.n("pages") ?: 0
                val files = inc?.n("files") ?: 0
                val parts = listOfNotNull(rows.takeIf { it > 0 }?.let { "$it rows" }, pages.takeIf { it > 0 }?.let { "$it pages" }, files.takeIf { it > 0 }?.let { "$it files" })
                PreviewArea(ao.t("id") ?: return@mapNotNull null, ao.t("label").orEmpty(), parts.joinToString(", ").ifEmpty { "empty" })
            },
        )
    }

    fun size(bytes: Long): String = when {
        bytes >= 1L shl 30 -> "%.1f GB".format(bytes / (1L shl 30).toDouble())
        bytes >= 1L shl 20 -> "%.1f MB".format(bytes / (1L shl 20).toDouble())
        bytes >= 1024 -> "${bytes / 1024} KB"
        else -> "$bytes B"
    }

    /** dataPage.js backup row: "Full backup"/"Export" · size · N parts · "keys encrypted". */
    fun backupLine(b: BackupRow): String = listOfNotNull(
        if (b.kind == "backup") "Full backup" else "Export", size(b.size), "${b.parts} part${if (b.parts == 1) "" else "s"}", "keys encrypted".takeIf { b.encrypted },
    ).joinToString(" · ")

    /** dataPage.js:460-469 `_resetMessage`. */
    fun resetMessage(purge: List<String>, keep: List<String>): String = listOf(
        "Deleted for good: ${purge.joinToString(", ")}, the TickTick tasks cache (fetched again afterwards) and caches.",
        "The whole wiki goes too, with its history and bin. Copies of the wiki that Syncthing or Obsidian keep in sync are deleted with it.",
        "Kept: ${keep.joinToString(", ")}, your login and the backups.",
        "First a full backup of every part is made and downloaded; a copy stays on the server. If the backup fails, nothing is deleted. To undo the reset, import that backup.",
    ).joinToString("\n\n")

    fun passphraseOk(p: String): Boolean = p.isEmpty() || p.length in 8..1024
}

/** Settings > Data (static/js/settings/dataPage.js; admin, and only a person: src/data/routes/data.py:38 `_gate`). */
class DataApi(private val api: OutisApi) {
    private suspend fun j(r: io.ktor.client.statement.HttpResponse) = r.jsonElement()

    suspend fun overview(): DataOverview = DataParse.overview(j(api.get("/api/data")))
    suspend fun job(): Pair<DataJob?, Boolean> = j(api.get("/api/data/job")).let { e -> DataParse.job((e as? JsonObject)?.get("job")) to (((e as? JsonObject)?.get("running") as? JsonPrimitive)?.booleanOrNull ?: false) }

    /** Starts a job with [path] [body], then polls `GET /api/data/job` every second until it ends (dataPage.js). */
    suspend fun runJob(path: String, body: JsonObject, onStep: (String) -> Unit): DataJob {
        api.postJson(path, body)
        val poll = dev.outis.app.core.platform.events.JobPoll(1000)
        while (true) {
            poll.pause()
            val (job, running) = job()
            job?.step?.let(onStep)
            if (!running) {
                val j = job ?: error("The job ended without a result")
                if (j.state == "error") error(j.error ?: "Failed")
                return j
            }
        }
    }

    suspend fun deleteBackup(id: String) { api.delete("/api/data/backups/$id") }
    suspend fun runMigration() { api.postJson("/api/data/knowledge-migration/apply", JsonObject(emptyMap())) }
    suspend fun saveSchedule(body: JsonObject) { api.postJson("/api/data/schedule", body) }
    suspend fun setUpSchedule() { api.postJson("/api/data/schedule/set-up", JsonObject(emptyMap())) }

    /** `POST /api/data/import/upload` raw zip + `X-File-Name` -> `{upload, preview}` (src/data/routes/data.py:206). */
    suspend fun upload(bytes: ByteArray, name: String): Pair<String, ImportPreview?> {
        val o = j(api.postBytes("/api/data/import/upload", bytes, "application/zip", mapOf("X-File-Name" to name.take(200)))) as? JsonObject
        return ((o?.get("upload") as? JsonPrimitive)?.content.orEmpty()) to DataParse.preview(o?.get("preview"))
    }

    /** `POST /api/data/import/preview {source, passphrase?}` (src/data/routes/data.py:241). */
    suspend fun preview(source: JsonObject, passphrase: String): ImportPreview? =
        DataParse.preview(j(api.postJson("/api/data/import/preview", buildJsonObject { put("source", source); if (passphrase.isNotEmpty()) put("passphrase", passphrase) })))
}

private sealed interface Pending {
    data class Download(val id: String) : Pending
}

@Composable
fun DataScreen(container: AppContainer, onBack: () -> Unit) {
    val api = remember { DataApi(container.api) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val context = LocalContext.current
    val data = rememberLoad(errorText = ::adminErrorText) { api.overview() }
    var step by remember { mutableStateOf<String?>(null) }
    var jobKind by remember { mutableStateOf<String?>(null) }
    var picked by remember { mutableStateOf<Set<String>?>(null) }
    var exportPass by remember { mutableStateOf("") }
    var backupPass by remember { mutableStateOf("") }
    var menu by remember { mutableStateOf<BackupRow?>(null) }
    var deleting by remember { mutableStateOf<BackupRow?>(null) }
    var resetting by remember { mutableStateOf(false) }
    var resetDone by remember { mutableStateOf(false) }
    var download by remember { mutableStateOf<Pending.Download?>(null) }
    var importing by remember { mutableStateOf<Pair<JsonObject, ImportPreview>?>(null) }

    val saver = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/zip")) { uri: Uri? ->
        val d = download
        download = null
        if (uri != null && d != null) scope.launch {
            attempt { downloadToUri(context, container.api, "/api/data/backups/${d.id}", emptyMap(), uri) }
                .onSuccess { snack.showSnackbar("Saved") }.onFailure { snack.showSnackbar("Not saved: " + it.userText()) }
        }
    }
    LaunchedEffect(download) { download?.let { saver.launch("outis-${it.id}.zip") } }

    val opener = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri != null) scope.launch {
            jobKind = "Upload"; step = "uploading"
            attempt {
                val bytes = withContext(Dispatchers.IO) { context.contentResolver.openInputStream(uri)?.use { it.readBytes() } } ?: error("Could not read the file")
                val name = uri.lastPathSegment?.substringAfterLast('/') ?: "import.zip"
                api.upload(bytes, name)
            }.onSuccess { (id, prev) ->
                if (prev != null) importing = JsonObject(mapOf("upload" to JsonPrimitive(id))) to prev else snack.showSnackbar("Not an Outis export")
            }.onFailure { snack.showSnackbar(it.userText()) }
            jobKind = null; step = null
        }
    }

    fun job(kind: String, path: String, body: JsonObject, done: (DataJob) -> Unit) {
        jobKind = kind; step = null
        scope.launch {
            attempt { api.runJob(path, body) { step = it } }.onSuccess(done).onFailure { snack.showSnackbar("$kind failed: " + it.userText()) }
            jobKind = null; step = null
            data.reload()
        }
    }

    Scaffold(
        topBar = { OutisTopBar("Data", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            val d = data.data
            when {
                d == null && data.error != null -> item { ErrorState(data.error!!, data::reload) }
                d == null -> item { LoadingState(label = "Loading") }
                else -> {
                    val busy = jobKind != null || d.running
                    if (busy) item {
                        Banner((jobKind ?: d.job?.kind?.let(::humanise) ?: "Job") + " running…" + ((step ?: d.job?.step)?.let { "\n$it" } ?: ""), modifier = Modifier.padding(Space.gutter))
                    }
                    if (resetDone) item {
                        Banner("Reset done. Reload Outis on every device to see the empty parts.", tone = BannerTone.Success, onDismiss = { resetDone = false }, modifier = Modifier.padding(Space.gutter))
                    }
                    item {
                        val sel = picked ?: d.areas.filter { it.defaultExport }.map { it.id }.toSet()
                        CardGroup("Export", footer = "A passphrase (8+ characters) encrypts the keys and secrets in the file; without one they are left out.") {
                            d.areas.forEach { a -> CheckRow(a.label, a.id in sel, { on -> picked = if (on) sel + a.id else sel - a.id }, subtitle = a.hint.ifBlank { null }, divider = true) }
                            Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                                PassField(exportPass) { exportPass = it }
                                PrimaryButton("Export", small = true, enabled = !busy && sel.isNotEmpty() && DataParse.passphraseOk(exportPass), onClick = {
                                    job("Export", "/api/data/export", buildJsonObject {
                                        put("areas", JsonArray(d.areas.filter { it.id in sel }.map { JsonPrimitive(it.id) }))
                                        if (exportPass.isNotEmpty()) put("passphrase", exportPass)
                                    }) { j ->
                                        val id = (j.result?.get("id") as? JsonPrimitive)?.content
                                        if (id != null) download = Pending.Download(id)
                                        scope.launch { snack.showSnackbar("Export ready; pick where to save it.") }
                                    }
                                })
                            }
                        }
                    }
                    item {
                        CardGroup("Import", footer = "An Outis export or backup (.zip). You see what it holds before anything changes.") {
                            ButtonRow { GhostButton("Choose file…", enabled = !busy, small = true, onClick = { opener.launch(arrayOf("application/zip", "application/octet-stream")) }) }
                        }
                    }
                    item {
                        CardGroup("Backups", count = d.backups.size) {
                            d.interrupted?.let { Banner(it, tone = BannerTone.Warn, modifier = Modifier.padding(Space.md)) }
                            if (d.backups.isEmpty()) EmptyState("No backups on the server yet.")
                            d.backups.forEach { b ->
                                ListRow(b.createdAt.take(16).replace('T', ' ').ifBlank { b.id }, subtitle = DataParse.backupLine(b), chevron = true, divider = true, onClick = { menu = b })
                            }
                            d.migration?.let { m ->
                                Text(DataParse.migrationLine(m), style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(Space.md))
                                if (m.canRun) ButtonRow {
                                    GhostButton("Run now", small = true, enabled = !busy, onClick = {
                                        scope.act(snack, "Done", data::reload) { api.runMigration() }
                                    })
                                }
                            }
                            Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                                PassField(backupPass) { backupPass = it }
                                PrimaryButton("Back up now", small = true, enabled = !busy && DataParse.passphraseOk(backupPass), onClick = {
                                    job("Backup", "/api/data/backups", buildJsonObject { if (backupPass.isNotEmpty()) put("passphrase", backupPass) }) { j ->
                                        (j.result?.get("id") as? JsonPrimitive)?.content?.let { download = Pending.Download(it) }
                                    }
                                })
                            }
                        }
                    }
                    d.schedule?.let { s -> item { ScheduleCard(s, api, snack, data::reload) } }
                    item {
                        CardGroup("Reset data") {
                            Text(
                                "Delete: ${d.purge.joinToString(", ")}. Kept: ${d.keep.joinToString(", ")}.",
                                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(Space.md),
                            )
                            if (d.resetBlocked.isNotEmpty()) Banner(d.resetBlocked.joinToString(" "), tone = BannerTone.Warn, modifier = Modifier.padding(Space.md))
                            ButtonRow { DangerButton("Reset data…", small = true, enabled = !busy && d.resetBlocked.isEmpty(), onClick = { resetting = true }) }
                        }
                    }
                }
            }
        }
    }

    menu?.let { b ->
        ActionSheet(b.id, listOf(
            SheetAction("Download") { menu = null; download = Pending.Download(b.id) },
            SheetAction("Restore…") {
                menu = null
                scope.launch {
                    val src = JsonObject(mapOf("backup" to JsonPrimitive(b.id)))
                    attempt { api.preview(src, "") }.onSuccess { p -> p?.let { importing = src to it } }.onFailure { snack.showSnackbar(it.userText()) }
                }
            },
            SheetAction("Delete", danger = true) { menu = null; deleting = b },
        ), { menu = null })
    }
    deleting?.let { b ->
        ConfirmDialog("Delete backup", "Delete backup ${b.id} from the server? Downloaded copies are not touched.", "Delete", danger = true, onDismiss = { deleting = null }) {
            scope.act(snack, "Deleted", data::reload) { api.deleteBackup(b.id) }
        }
    }
    if (resetting) {
        val d = data.data
        ConfirmDialog("Reset data?", DataParse.resetMessage(d?.purge.orEmpty(), d?.keep.orEmpty()), "Back up and reset", danger = true, onDismiss = { resetting = false }) {
            job("Backup", "/api/data/backups", JsonObject(emptyMap())) { b ->
                val id = (b.result?.get("id") as? JsonPrimitive)?.content.orEmpty()
                job("Reset", "/api/data/reset", buildJsonObject { put("confirm", true); put("backup", id) }) { r ->
                    val newer = ((r.result?.get("backup") as? JsonObject)?.get("id") as? JsonPrimitive)?.content ?: id
                    resetDone = true
                    if (newer.isNotEmpty()) download = Pending.Download(newer)
                }
            }
        }
    }
    importing?.let { (src, prev) ->
        ImportSheet(src, prev, api, onDismiss = { importing = null }) { body, replace ->
            importing = null
            job("Import", "/api/data/import", body) { j ->
                val inbox = j.result?.get("inbox") as? JsonObject
                val pages = (inbox?.get("pages") as? JsonArray)?.size
                scope.launch {
                    snack.showSnackbar(
                        if (inbox != null) "$pages page${if (pages == 1) "" else "s"} added to Inbox/ as untrusted pages."
                        else "Imported. Search indexes are being rebuilt; reload Outis to see everything." + if (replace) "" else "",
                    )
                }
            }
        }
    }
}

@Composable
private fun PassField(v: String, onChange: (String) -> Unit) {
    OutisTextField(
        v, onChange, label = "Passphrase (optional)", modifier = Modifier.fillMaxWidth(),
        errorText = if (!DataParse.passphraseOk(v)) "8 characters or more" else null,
        visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
    )
}

@Composable
private fun ScheduleCard(s: BackupSchedule, api: DataApi, snack: SnackbarHostState, reload: () -> Unit) {
    val scope = rememberCoroutineScope()
    var folder by remember(s) { mutableStateOf(s.folder) }
    var keep by remember(s) { mutableStateOf(s.keep.toString()) }
    var vectors by remember(s) { mutableStateOf(s.includeVectors) }
    var pass by remember(s) { mutableStateOf("") }
    CardGroup("Scheduled backups", footer = s.automation ?: "Not scheduled yet.") {
        Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            s.folderError?.let { Banner(it, tone = BannerTone.Error) }
            OutisTextField(folder, { folder = it }, label = "Folder", placeholder = s.defaultFolder, modifier = Modifier.fillMaxWidth())
            OutisTextField(keep, { keep = it.filter(Char::isDigit) }, label = "Keep (1-${s.keepMax})", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth())
        }
        SwitchRow("Include search vectors", vectors, { vectors = it }, subtitle = "Bigger files; an import still rebuilds vectors (copy for manual restore).", divider = true)
        Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            PassField(pass) { pass = it }
            if (s.passphraseSet) Text("A passphrase is set.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        ButtonRow {
            PrimaryButton("Save", small = true, enabled = DataParse.passphraseOk(pass) && (keep.toIntOrNull() ?: 0) in 1..s.keepMax, onClick = {
                scope.act(snack, "Saved", reload) {
                    api.saveSchedule(buildJsonObject {
                        put("folder", folder.trim()); put("keep", keep.toInt()); put("include_vectors", vectors)
                        if (pass.isNotEmpty()) put("passphrase", pass)
                    })
                }
            })
            if (s.automation == null && s.canSetUp) GhostButton("Turn on daily backups", small = true, onClick = { scope.act(snack, "Daily backups on", reload) { api.setUpSchedule() } })
            if (s.passphraseSet) GhostButton("Forget passphrase", small = true, onClick = {
                scope.act(snack, "Passphrase forgotten", reload) { api.saveSchedule(buildJsonObject { put("clear_passphrase", true) }) }
            })
        }
    }
}

/** Import preview: per part Merge / Replace (dataPage.js); an untrusted file goes to Inbox/ only. */
@Composable
private fun ImportSheet(source: JsonObject, first: ImportPreview, api: DataApi, onDismiss: () -> Unit, onRun: (JsonObject, Boolean) -> Unit) {
    val scope = rememberCoroutineScope()
    var prev by remember { mutableStateOf(first) }
    var pass by remember { mutableStateOf("") }
    var sel by remember { mutableStateOf(first.areas.map { it.id }.toSet()) }
    var replace by remember { mutableStateOf(setOf<String>()) }
    var confirm by remember { mutableStateOf(false) }
    var err by remember { mutableStateOf<String?>(null) }
    fun body() = buildJsonObject {
        put("source", source)
        if (pass.isNotEmpty()) put("passphrase", pass)
        if (prev.trusted) {
            put("areas", JsonArray(prev.areas.filter { it.id in sel }.map { JsonPrimitive(it.id) }))
            put("modes", JsonObject(prev.areas.filter { it.id in sel }.associate { it.id to JsonPrimitive(if (it.id in replace) "replace" else "merge") }))
        }
    }
    OutisSheet(onDismiss = onDismiss, title = "Import", subtitle = listOf(prev.kind, prev.createdAt.take(16).replace('T', ' ')).filter(String::isNotBlank).joinToString(" · "), closeButton = true) {
        if (prev.note.isNotBlank()) Banner(prev.note, tone = if (prev.trusted) BannerTone.Info else BannerTone.Warn, modifier = Modifier.padding(Space.gutter))
        err?.let { Banner(it, tone = BannerTone.Error, modifier = Modifier.padding(Space.gutter)) }
        if (prev.trusted) CardGroup("Parts") {
            prev.areas.forEach { a ->
                CheckRow(a.label, a.id in sel, { on -> sel = if (on) sel + a.id else sel - a.id }, subtitle = a.incoming, divider = a.id !in sel)
                if (a.id in sel) SegmentedTabs(
                    listOf(TabItem("Merge"), TabItem("Replace")), if (a.id in replace) 1 else 0,
                    { i -> replace = if (i == 1) replace + a.id else replace - a.id },
                    modifier = Modifier.padding(horizontal = Space.md, vertical = Space.xs),
                )
            }
        }
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            PassField(pass) { pass = it }
            ButtonRow {
                GhostButton("Check passphrase", small = true, enabled = pass.length >= 8, onClick = {
                    scope.launch { attempt { api.preview(source, pass) }.onSuccess { p -> p?.let { prev = it }; err = null }.onFailure { err = it.userText() } }
                })
                PrimaryButton(if (prev.trusted) "Import" else "Import into Inbox/", small = true, enabled = !prev.trusted || sel.isNotEmpty(), onClick = {
                    if (prev.trusted && (replace intersect sel).isNotEmpty()) confirm = true else onRun(body(), false)
                })
            }
        }
    }
    if (confirm) {
        val names = prev.areas.filter { it.id in replace && it.id in sel }.joinToString(", ") { it.label }
        ConfirmDialog("Replace", "Replace $names with the file's copy? What is there now in those parts is deleted first.", "Replace", danger = true, onDismiss = { confirm = false }) {
            onRun(body(), true)
        }
    }
}
