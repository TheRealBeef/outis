package dev.outis.app.feature.automations

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.chat.cards.Card
import dev.outis.app.feature.chat.cards.CardParser
import dev.outis.app.feature.chat.cards.CardResume
import dev.outis.app.feature.chat.cards.CardsApi
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


/** One change of a version: label, text before, text after. */
data class VersionChange(val label: String, val before: String, val after: String)

/** One saved version (`GET /{id}/versions` entry). */
data class VersionRow(
    val number: Int, val source: String, val at: String?, val current: Boolean, val first: Boolean,
    val note: String, val runs: Int, val changes: List<VersionChange>,
)

/** A run's feedback (`details.feedback`). */
data class RunFeedback(val rating: String?, val comment: String, val edited: String, val lessonDraft: String?, val lessonNote: String?)

object QualityText {
    fun lessonsBody(lessons: List<Lesson>, baseVersion: Int?): JsonObject = buildJsonObject {
        put("lessons", JsonArray(lessons.map { l ->
            buildJsonObject { if (l.id.isNotBlank()) put("id", l.id); put("text", l.text.trim()) }
        }))
        if (baseVersion != null) put("base_version", baseVersion)
    }

    fun feedbackBody(rating: String?, comment: String, edited: String): JsonObject = buildJsonObject {
        put("rating", rating?.let { JsonPrimitive(it) } ?: JsonNull)
        put("comment", comment.trim())
        put("edited", edited)
    }

    /** Adds [text] (trimmed); blank or already listed (case-insensitive) = unchanged. */
    fun added(lessons: List<Lesson>, text: String): List<Lesson> {
        val t = text.trim()
        if (t.isEmpty() || lessons.any { it.text.trim().equals(t, ignoreCase = true) }) return lessons
        return lessons + Lesson(text = t)
    }

    fun edited(lessons: List<Lesson>, id: String, text: String): List<Lesson> =
        if (text.isBlank()) lessons else lessons.map { if (it.id == id) it.copy(text = text.trim()) else it }

    fun removed(lessons: List<Lesson>, id: String): List<Lesson> = lessons.filterNot { it.id == id }

    fun versions(o: JsonObject?): List<VersionRow> = o.jos("versions").mapNotNull { v ->
        val n = v.ji("number") ?: return@mapNotNull null
        VersionRow(
            number = n,
            source = v.js("source_label") ?: v.js("source") ?: "",
            at = v.js("at"),
            current = v.jb("current"),
            first = v.jb("first"),
            note = v.js("note").orEmpty(),
            runs = v.ji("runs") ?: 0,
            changes = v.jos("changes").map { c -> VersionChange(c.js("label").orEmpty(), c.js("before").orEmpty(), c.js("after").orEmpty()) },
        )
    }

    fun versionLine(v: VersionRow): String = listOfNotNull(
        "v${v.number}", v.source.takeIf { it.isNotBlank() }, v.at?.let { DateText.isoDateTime(it) },
        v.runs.takeIf { it > 0 }?.let { "$it run${if (it == 1) "" else "s"}" },
    ).joinToString(" · ")

    /** What changed: "Created", the change labels, plus a note (Roll back's "Back to version 1"). */
    fun versionWhat(v: VersionRow): String {
        if (v.first) return "Created"
        val labels = v.changes.joinToString(", ") { it.label }.ifEmpty { "No shown change" }
        return if (v.note.isNotBlank()) "$labels: ${v.note}" else labels
    }

    fun feedback(run: AutomationRun): RunFeedback {
        val f = run.details.jo("feedback")
        return RunFeedback(f.js("rating"), f.js("comment").orEmpty(), f.js("edited").orEmpty(), f.js("lesson_draft"), f.js("lesson_note"))
    }

    /** Feedback is for finished prompt runs that were real (not tests). */
    fun canGiveFeedback(run: AutomationRun, type: String?): Boolean =
        (type ?: run.automationType ?: "llm") == "llm" && !run.dryRun && run.status !in setOf("running", "queued", null)

    fun feedbackSummary(f: RunFeedback): String = listOfNotNull(
        when (f.rating) { "up" -> "You marked this good"; "down" -> "You marked this not good"; else -> null },
        f.comment.takeIf { it.isNotBlank() }?.let { "“$it”" },
        if (f.edited.isNotBlank()) "you rewrote the output" else null,
        f.lessonNote?.takeIf { it.isNotBlank() && f.lessonDraft.isNullOrBlank() },
    ).joinToString(" · ")

    /** Edited output equal to the run's own result is no edit. */
    fun editOf(result: String?, typed: String): String = if (typed.trim() == result.orEmpty().trim()) "" else typed

    /** Compare side: its text (messages or result), error, or a waiting line. */
    fun compareSide(side: JsonObject?): String = when {
        side == null -> "Waiting…"
        !side.jb("finished") -> "Running…"
        !side.js("error").isNullOrBlank() -> side.js("error")!!
        else -> side.ja("messages").mapNotNull { m -> (m as? JsonPrimitive)?.content ?: (m as? JsonObject).js("text") }
            .filter { it.isNotBlank() }.joinToString("\n\n").ifBlank { side.js("result").orEmpty() }.ifBlank { "No output." }
    }

    /** Newest real run with stored trigger input: Compare reuses it. */
    fun compareInput(runs: List<AutomationRun>): String? = runs.firstOrNull { it.inputCount > 0 && !it.dryRun }?.id
}

/** Lessons every run follows: list (Edit / Remove) and Add. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun LessonsCard(api: AutomationsApi, a: Automation, snackbar: SnackbarHostState, onChanged: () -> Unit) {
    val scope = rememberCoroutineScope()
    var adding by remember(a.id) { mutableStateOf("") }
    var editing by remember(a.id) { mutableStateOf<Lesson?>(null) }
    var editText by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    fun save(list: List<Lesson>) {
        busy = true
        scope.launch {
            try { api.setLessons(a.id, list, a.version); onChanged() } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
            busy = false
        }
    }
    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), title = "Lessons", count = a.lessons.size.takeIf { it > 0 }) {
        Text("Every run follows these next to its instructions. They come from your feedback on runs (you accept each one) or you add them here.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        a.lessons.forEach { l ->
            Column(Modifier.fillMaxWidth().padding(top = Space.sm)) {
                if (editing?.id == l.id) {
                    OutisTextField(editText, { editText = it }, Modifier.fillMaxWidth(), label = "Lesson")
                    FlowRow(Modifier.padding(top = Space.xs), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        PrimaryButton("Save", enabled = !busy && editText.isNotBlank(), small = true, onClick = { save(QualityText.edited(a.lessons, l.id, editText)); editing = null })
                        GhostButton("Cancel", small = true, onClick = { editing = null })
                    }
                } else {
                    Text(l.text, style = MaterialTheme.typography.bodyMedium)
                    l.at?.let { Text(DateText.isoDateTime(it), style = OutisText.meta, color = MaterialTheme.colorScheme.muted) }
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        LinkButton("Edit", onClick = { editing = l; editText = l.text })
                        LinkButton("Remove", enabled = !busy, onClick = { save(QualityText.removed(a.lessons, l.id)) })
                    }
                }
            }
        }
        OutisTextField(adding, { adding = it }, Modifier.fillMaxWidth().padding(top = Space.sm), placeholder = "Add a lesson, e.g. Skip newsletters")
        GhostButton("Add", enabled = !busy && adding.isNotBlank(), small = true, modifier = Modifier.padding(top = Space.xs), onClick = {
            val next = QualityText.added(a.lessons, adding)
            adding = ""
            if (next != a.lessons) save(next)
        })
    }
}

/** Versions (loaded when opened; Changes opens a diff, Roll back restores as a new version) and Improve. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun VersionsCard(api: AutomationsApi, a: Automation, runs: List<AutomationRun>, snackbar: SnackbarHostState, onChanged: () -> Unit) {
    val scope = rememberCoroutineScope()
    var open by remember(a.id) { mutableStateOf(false) }
    var rows by remember(a.id) { mutableStateOf<List<VersionRow>?>(null) }
    var loadError by remember { mutableStateOf<String?>(null) }
    var diff by remember { mutableStateOf<VersionChange?>(null) }
    var rollback by remember { mutableStateOf<VersionRow?>(null) }
    var improve by remember(a.id) { mutableStateOf<JsonObject?>(null) }
    var improveText by remember(a.id) { mutableStateOf("") }
    var improving by remember { mutableStateOf(false) }
    var compare by remember(a.id) { mutableStateOf<JsonObject?>(null) }
    var compareKey by remember { mutableIntStateOf(0) }
    LaunchedEffect(open, a.version) {
        if (!open) return@LaunchedEffect
        try { rows = QualityText.versions(api.versions(a.id)); loadError = null } catch (e: Exception) { loadError = e.userText() }
    }
    LaunchedEffect(compareKey) {
        while (compare != null && compare.js("status") == "running") {
            delay(2000)
            val cid = compare.js("compare_id") ?: break
            compare = attempt { api.compareJob(cid) }.getOrNull() ?: break
        }
    }
    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), title = "Versions",
        headerAction = { a.version?.let { Badge("current v$it", tone = BadgeTone.Neutral) } }) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            GhostButton(if (open) "Hide versions" else "Every saved change", small = true, onClick = { open = !open })
            if (a.automationType == "llm" && !a.prompt.isNullOrBlank()) GhostButton("Improve", loading = improving, enabled = !improving, small = true, onClick = {
                improving = true
                scope.launch {
                    try { val p = api.improve(a.id); improve = p; improveText = p.js("after").orEmpty(); compare = null } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
                    improving = false
                }
            })
        }
        improve?.let { p ->
            Column(Modifier.fillMaxWidth().padding(top = Space.sm)) {
                Text("Proposed instructions (not saved)", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                if (p.jb("unchanged")) Text("The model found nothing to change.", style = MaterialTheme.typography.bodySmall)
                p.jstrs("notes").forEach { Text("- $it", style = MaterialTheme.typography.bodySmall) }
                p.jstrs("lost").takeIf { it.isNotEmpty() }?.let { Banner("Missing from the rewrite: ${it.joinToString(", ")}", tone = BannerTone.Warn) }
                OutisTextField(improveText, { improveText = it }, Modifier.fillMaxWidth().padding(top = Space.xs), label = "Proposed instructions", singleLine = false, minLines = 4)
                FlowRow(Modifier.padding(top = Space.xs), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    GhostButton("Changes", small = true, onClick = { diff = VersionChange("Instructions", p.js("before").orEmpty(), improveText) })
                    GhostButton("Compare", small = true, enabled = compare.js("status") != "running", onClick = {
                        scope.launch {
                            try { compare = api.compare(a.id, improveText, QualityText.compareInput(runs)); compareKey++ } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
                        }
                    })
                    PrimaryButton("Use these", small = true, enabled = improveText.isNotBlank(), onClick = {
                        scope.launch {
                            try { api.applyImprove(a.id, improveText, p.ji("base_version")); improve = null; compare = null; snackbar.showSnackbar("Saved as a new version"); onChanged() }
                            catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
                        }
                    })
                    GhostButton("Discard", small = true, onClick = { improve = null; compare = null })
                }
                compare?.let { c ->
                    Text("Two tests (read-only tools, nothing delivered)" + (if (c.js("replay_of") != null) " on the same input." else ".") +
                        (c.js("error")?.takeIf { c.js("status") == "failed" }?.let { " $it" } ?: ""),
                        Modifier.padding(top = Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    listOf("Current instructions" to c.jo("current"), "Proposed instructions" to c.jo("candidate")).forEach { (title, side) ->
                        Text(title, Modifier.padding(top = Space.sm), style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                        SelectionContainer { Text(QualityText.compareSide(side), style = MaterialTheme.typography.bodySmall) }
                    }
                }
            }
        }
        if (open) {
            loadError?.let { Text(it, Modifier.padding(top = Space.sm), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            val list = rows
            if (list == null && loadError == null) Text("Loading…", Modifier.padding(top = Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            if (list != null && list.isEmpty()) Text("No versions yet: the first change starts the history.", Modifier.padding(top = Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            list?.forEach { v ->
                Column(Modifier.fillMaxWidth().padding(top = Space.sm)) {
                    Text(QualityText.versionLine(v) + if (v.current) " · current" else "", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                    Text(QualityText.versionWhat(v), style = MaterialTheme.typography.bodyMedium)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        if (!v.first) v.changes.forEach { c -> LinkButton(c.label, onClick = { diff = c }) }
                        if (!v.current) LinkButton("Roll back", onClick = { rollback = v })
                    }
                }
            }
        }
    }
    diff?.let { c -> DiffSheet(c.label, c.before, c.after, truncated = false, onDismiss = { diff = null }) }
    rollback?.let { v ->
        ConfirmDialog("Roll back", "Roll back to version ${v.number}? Its definition is saved as a new version; nothing is lost.", "Roll back",
            onDismiss = { rollback = null }, onConfirm = {
                scope.launch {
                    try { api.rollback(a.id, v.number); snackbar.showSnackbar("Back to version ${v.number}"); rows = null; onChanged() }
                    catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
                }
            })
    }
}

/** Feedback on a finished prompt run (Good / Not good, comment, the user's edit) and its lesson proposal (Accept / Skip). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun RunFeedbackCard(api: AutomationsApi, run: AutomationRun, type: String?, snackbar: SnackbarHostState, onChanged: () -> Unit) {
    if (!QualityText.canGiveFeedback(run, type)) return
    val scope = rememberCoroutineScope()
    val cards = remember { CardsApi(api.outis) }
    val fb = QualityText.feedback(run)
    var more by remember(run.id) { mutableStateOf(false) }
    var comment by remember(run.id) { mutableStateOf(fb.comment) }
    var edit by remember(run.id) { mutableStateOf(fb.edited.ifBlank { run.result.orEmpty() }) }
    var draft by remember(fb.lessonDraft) { mutableStateOf<Card.Draft?>(null) }
    LaunchedEffect(fb.lessonDraft) {
        val id = fb.lessonDraft ?: return@LaunchedEffect
        draft = attempt { CardParser.draft(cards.draft(id)) }.getOrNull()
    }
    fun send(rating: String?, c: String, e: String) {
        scope.launch {
            try {
                val out = api.feedback(run.id, rating, c, QualityText.editOf(run.result, e))
                if (out.jb("proposing")) snackbar.showSnackbar("Thanks: if it is a lasting change, a lesson is proposed for you to accept")
                onChanged()
                if (out.jb("proposing")) { delay(6000); onChanged() }
            } catch (ex: Exception) { snackbar.showSnackbar(ex.userText()) }
        }
    }
    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), title = "Feedback") {
        run.version?.let { Text("Version $it", style = OutisText.meta, color = MaterialTheme.colorScheme.muted) }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            val up = fb.rating == "up"
            val down = fb.rating == "down"
            if (up) PrimaryButton("Good", small = true, onClick = { send(null, fb.comment, fb.edited) }) else GhostButton("Good", small = true, onClick = { send("up", fb.comment, fb.edited) })
            if (down) PrimaryButton("Not good", small = true, onClick = { send(null, fb.comment, fb.edited) }) else GhostButton("Not good", small = true, onClick = { send("down", fb.comment, fb.edited) })
            GhostButton(if (more) "Hide" else "Say what to change", small = true, onClick = { more = !more })
        }
        QualityText.feedbackSummary(fb).takeIf { it.isNotBlank() }?.let { Text(it, Modifier.padding(top = Space.xs), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
        if (more) {
            OutisTextField(comment, { comment = it }, Modifier.fillMaxWidth().padding(top = Space.sm), label = "What should be different next time?", singleLine = false, minLines = 2)
            OutisTextField(edit, { edit = it }, Modifier.fillMaxWidth().padding(top = Space.sm), label = "Or edit the output as it should have been", singleLine = false, minLines = 4)
            PrimaryButton("Send feedback", small = true, modifier = Modifier.padding(top = Space.xs), onClick = { more = false; send(fb.rating, comment, edit) })
        }
        draft?.let { d ->
            Column(Modifier.fillMaxWidth().padding(top = Space.sm)) {
                Text("Proposed lesson", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                Text(d.fields.firstOrNull()?.second ?: d.title, style = MaterialTheme.typography.bodyMedium)
                when (d.status) {
                    "pending" -> FlowRow(Modifier.padding(top = Space.xs), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        listOf("save" to "Accept", "discard" to "Skip").forEach { (decision, label) ->
                            val act = {
                                scope.launch {
                                    try {
                                        val live = cards.draft(d.draftId)
                                        cards.resolveDraft(d.draftId, CardResume.draftResolveBody(live.js("session_id") ?: d.raw.js("session_id") ?: "", decision, live.js("args_digest") ?: d.digest))
                                        draft = attempt { CardParser.draft(cards.draft(d.draftId)) }.getOrNull()
                                        onChanged()
                                    } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
                                }
                                Unit
                            }
                            if (decision == "save") PrimaryButton(label, small = true, onClick = act) else GhostButton(label, small = true, onClick = act)
                        }
                    }
                    "saved" -> Text(d.resultText ?: "Added to the lessons", style = MaterialTheme.typography.bodySmall)
                    "discarded" -> Text("Skipped; it won't be proposed again.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    else -> Text(d.status, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                }
            }
        }
    }
}
