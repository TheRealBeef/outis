package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


/** One list's filters (`GET /api/projects/review/lists?list=`). */
@Serializable
data class ReviewList(
    val list: String = "",
    val label: String = "",
    val noun: String = "",
    val filters: List<String> = emptyList(),
    val counts: Map<String, Int> = emptyMap(),
    val choices: Map<String, List<String>> = emptyMap(),
    /** Scope value -> its name (the Rules page, a project). */
    val labels: Map<String, String> = emptyMap(),
    @SerialName("stale_months") val staleMonths: Int = 6,
    /** The dialog's first pick: "due" once any item has a rhythm, else "all". */
    val default: String = "all",
    /** How to review: walk; wiki: restructure; skills: updates. */
    val modes: List<String> = listOf("walk"),
    /** The user goes through it without waiting for the lead. */
    val alone: Boolean = false,
    /** Wiki only: page counts for the line on top. */
    val summary: Map<String, Int> = emptyMap(),
)

@Serializable
private data class RestructureStart(@SerialName("project_id") val projectId: String = "", val action: String = "")

@Serializable
data class ReviewLists(val lists: List<ReviewList> = emptyList())

@Serializable
data class ListReviewStart(@SerialName("project_id") val projectId: String = "", val action: String = "")

/** Review… wording and the slice the dialog posts. */
object ListReviewText {
    val LISTS = listOf("wiki" to "Wiki pages", "memories" to "Memories", "entities" to "Entities", "rules" to "Rules & preferences", "skills" to "Skills", "projects" to "Projects")
    private val LABEL = mapOf(
        "due" to "Due for review", "all" to "All", "unreviewed" to "Never reviewed", "stale" to "Not reviewed in", "kind" to "Of kind", "type" to "Of type",
        "category" to "In category", "scope" to "In", "waiting" to "Not in the wiki yet", "no_facts" to "With no facts",
        "status" to "With status", "no_progress" to "No progress in", "missing" to "Missing", "folder" to "In folder", "tag" to "With tag", "query" to "Pages a search finds",
    )
    /** How to review: mode -> (label, help, Start button) (web projects/reviewStart.js `MODES`). */
    val MODES = mapOf(
        "walk" to Triple("Walk through", "A lead walks the items with you: its questions beside each (quick ones several at a time, up to 10 on one card), you confirm, correct or add. Nothing changes before you press Start on its brief.", "Start review"),
        "restructure" to Triple("Restructure proposal", "A lead reads the whole wiki and proposes a new layout (moves, merges, new folders). Nothing moves before you press Start on it.", "Start restructure"),
        "updates" to Triple("Check for updates", "Proposes updated versions of your skills for new features. Nothing changes until you save one.", "Check for updates"),
    )

    /** Wiki: "N pages: x not reviewed, y due, z changed since review." */
    fun summary(l: ReviewList): String {
        val s = l.summary
        if (s.isEmpty()) return ""
        val parts = mutableListOf("${s["unreviewed"] ?: 0} not reviewed", "${s["due"] ?: 0} due", "${s["changed"] ?: 0} changed since review")
        if ((s["unconfirmed"] ?: 0) > 0) parts += "${s["unconfirmed"]} with unconfirmed claims"
        val todo = (s["todo"] ?: 0) + (s["needs_more"] ?: 0)
        if (todo > 0) parts += "$todo with review to-dos"
        return "${s["total"] ?: 0} pages: ${parts.joinToString(", ")}."
    }
    private val KIND_WORD = mapOf("fact" to "facts", "rule" to "rules", "pref" to "preferences", "target" to "targets")
    val VALUE_KINDS = setOf("kind", "type", "category", "scope", "folder", "tag", "status", "missing")
    val MONTH_KINDS = setOf("stale", "no_progress")

    /** Filters the dialog shows: picked is API-only; value filters only with values to pick. */
    fun shown(l: ReviewList): List<String> = l.filters.filter { it != "picked" && (it !in VALUE_KINDS || l.choices[it].orEmpty().isNotEmpty()) }

    fun label(f: String): String = LABEL[f] ?: f

    fun value(f: String, v: String, labels: Map<String, String> = emptyMap()): String = when {
        f == "scope" && v == "global" -> "the Rules page"
        f == "scope" -> labels[v] ?: v.removePrefix("project:")
        f == "status" || f == "missing" -> labels[v] ?: v
        f == "folder" -> labels[v] ?: "$v/"
        f == "tag" -> "#$v"
        else -> KIND_WORD[v] ?: v
    }

    fun row(l: ReviewList, f: String): String = label(f) + (l.counts[f]?.let { " ($it)" } ?: "")

    const val INTRO = "A lead walks these with you one by one: its questions beside each, you confirm, correct or add. Nothing changes before you press Start on its brief."

    const val ALONE = "One at a time: change its card right there, answer a question or two if there are any, then go on to the next. Nothing to wait for; stop any time and carry on later."

    fun slice(list: String, kind: String, value: String, months: Int): JsonObject = buildJsonObject {
        if (list == "wiki") {
            put("kind", kind); put("value", if (kind == "due") "" else value)
            return@buildJsonObject
        }
        put("list", list); put("kind", kind)
        when {
            kind in MONTH_KINDS -> put("value", months)
            kind in VALUE_KINDS -> put("value", value)
        }
    }

    /** "Review picked" slice: item refs (or entity ids). */
    fun picked(list: String, refs: Collection<String>): JsonObject = buildJsonObject {
        put("list", list); put("kind", "picked")
        put("value", kotlinx.serialization.json.JsonArray(refs.map { kotlinx.serialization.json.JsonPrimitive(it) }))
    }

    fun started(action: String, label: String, alone: Boolean = false): String = if (alone) "Stop any time; Review… carries on where you left off." else when (action) {
        "started" -> "Review of $label started: the lead reads them, then writes a brief for your Start."
        "resumed" -> "Review of $label resumed."
        else -> "Review of $label is at work."
    }
}

class ListReviewApi(private val api: OutisApi) {
    suspend fun lists(list: String): List<ReviewList> =
        api.get("/api/projects/review/lists", mapOf("list" to list)).decode(ReviewLists.serializer()).lists

    suspend fun start(slice: JsonObject): ListReviewStart =
        api.postJson("/api/projects/review", slice).decode(ListReviewStart.serializer())

    /** Wiki Review… > Restructure proposal: `POST /api/projects/restructure` -> the Wiki structure project. */
    suspend fun restructure(): ListReviewStart =
        api.postJson("/api/projects/restructure", buildJsonObject { }).decode(RestructureStart.serializer()).let { ListReviewStart(it.projectId, it.action) }
}

/** Top-bar "Review…" icon that owns its dialog. [presetKind] / [presetValue] pre-pick a filter. */
@Composable
fun ListReviewButton(
    list: String,
    api: OutisApi,
    openProject: (String) -> Unit,
    toast: ((String) -> Unit)? = null,
    presetKind: String = "",
    presetValue: String = "",
    onUpdates: (() -> Unit)? = null,
) {
    var open by remember { mutableStateOf(false) }
    val context = androidx.compose.ui.platform.LocalContext.current
    val say = toast ?: { t: String -> android.widget.Toast.makeText(context, t, android.widget.Toast.LENGTH_LONG).show() }
    OutisIconButton(OutisIcons.ClipboardCheck, contentDescription = "Review…", onClick = { open = true })
    if (open) ListReviewDialog(list, api, openProject, say, presetKind, presetValue, onUpdates = onUpdates, onDismiss = { open = false })
}

@Composable
fun ListReviewDialog(
    list: String,
    api: OutisApi,
    openProject: (String) -> Unit,
    toast: (String) -> Unit,
    presetKind: String = "",
    presetValue: String = "",
    onUpdates: (() -> Unit)? = null,
    onDismiss: () -> Unit,
) {
    var mode by remember { mutableStateOf("walk") }
    var text by remember { mutableStateOf(if (presetKind == "query") presetValue else "") }
    val reviews = remember(api) { ListReviewApi(api) }
    val scope = rememberCoroutineScope()
    var info by remember { mutableStateOf<ReviewList?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var kind by remember { mutableStateOf(presetKind) }
    var value by remember { mutableStateOf(presetValue) }
    var months by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(list) {
        attempt { reviews.lists(list).first() }
            .onSuccess { info = it; if (months.isEmpty()) months = it.staleMonths.toString(); if (kind.isEmpty()) kind = it.default.ifEmpty { "all" } }
            .onFailure { error = "The lists could not be loaded: ${it.userText()}" }
    }
    val l = info
    OutisDialog(
        onDismiss = onDismiss,
        title = l?.let { "Review ${it.label.lowercase()}…" } ?: "Review…",
        confirmButton = {
            PrimaryButton(ListReviewText.MODES[mode]?.third ?: "Start review", small = true, enabled = l != null && !busy, onClick = {
                val cur = l ?: return@PrimaryButton
                if (mode == "updates") { onDismiss(); onUpdates?.invoke(); return@PrimaryButton }
                if (mode == "restructure") {
                    busy = true
                    scope.launch {
                        attempt { reviews.restructure() }
                            .onSuccess { r -> toast(if (r.action == "started") "Restructure started: the lead reads the wiki, then proposes a structure." else "Restructure is at work."); onDismiss(); if (r.projectId.isNotEmpty()) openProject(r.projectId) }
                            .onFailure { toast("Restructure: ${it.userText()}") }
                        busy = false
                    }
                    return@PrimaryButton
                }
                val v = when {
                    kind == "query" -> text.trim()
                    kind in ListReviewText.VALUE_KINDS -> value.ifEmpty { cur.choices[kind].orEmpty().firstOrNull().orEmpty() }
                    else -> ""
                }
                if (kind == "query" && v.isEmpty()) { toast("Type what the pages should contain."); return@PrimaryButton }
                busy = true
                scope.launch {
                    attempt { reviews.start(ListReviewText.slice(list, kind, v, months.toIntOrNull() ?: cur.staleMonths)) }
                        .onSuccess { r -> toast(ListReviewText.started(r.action, cur.label.lowercase(), cur.alone)); onDismiss(); if (r.projectId.isNotEmpty()) openProject(r.projectId) }
                        .onFailure { toast("Review: ${it.userText()}") }
                    busy = false
                }
            })
        },
        dismissButton = { GhostButton("Cancel", onDismiss, small = true) },
        text = {
            Column(Modifier.heightIn(max = 420.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                val small = MaterialTheme.typography.bodySmall
                val muted = MaterialTheme.colorScheme.muted
                when {
                    error != null -> Text(error!!, style = small, color = MaterialTheme.colorScheme.error)
                    l == null -> Text("Loading…", style = small, color = muted)
                    else -> {
                        ListReviewText.summary(l).takeIf { it.isNotEmpty() }?.let { Text(it, style = small) }
                        val modes = l.modes.filter { it in ListReviewText.MODES && (it != "updates" || onUpdates != null) }
                        if (modes.size > 1) {
                            Text("How", style = small, color = muted)
                            modes.forEach { m -> RadioRow(ListReviewText.MODES.getValue(m).first, selected = mode == m, onClick = { mode = m }) }
                            Text(ListReviewText.MODES.getValue(mode).second, style = small, color = muted)
                        } else Text(if (l.alone) ListReviewText.ALONE else ListReviewText.INTRO, style = small, color = muted)
                        if (mode == "walk") ListReviewText.shown(l).forEach { f ->
                            RadioRow(ListReviewText.row(l, f), selected = kind == f, onClick = { kind = f; if (f in ListReviewText.VALUE_KINDS && value !in l.choices[f].orEmpty()) value = "" })
                            if (kind == f && f in ListReviewText.MONTH_KINDS) OutisTextField(months, { months = it.filter(Char::isDigit).take(3) }, placeholder = "Months", singleLine = true)
                            if (kind == f && f == "query") OutisTextField(text, { text = it }, placeholder = "Words in the pages", singleLine = true)
                            if (kind == f && f in ListReviewText.VALUE_KINDS) l.choices[f].orEmpty().forEach { v ->
                                RadioRow("  " + ListReviewText.value(f, v, l.labels), selected = (value.ifEmpty { l.choices[f].orEmpty().firstOrNull() }) == v, onClick = { value = v })
                            }
                        }
                    }
                }
            }
        },
    )
}

/** "Review picked" of a Select bar: `(list, refs) -> Unit` that starts the picked items' review and opens it. */
@Composable
fun rememberReviewPicked(api: OutisApi, openProject: (String) -> Unit): (String, Collection<String>) -> Unit {
    val reviews = remember(api) { ListReviewApi(api) }
    val scope = rememberCoroutineScope()
    val context = androidx.compose.ui.platform.LocalContext.current
    return { list, refs ->
        if (refs.isNotEmpty()) scope.launch {
            attempt { reviews.start(ListReviewText.picked(list, refs)) }
                .onSuccess { r -> android.widget.Toast.makeText(context, ListReviewText.started(r.action, "${refs.size} picked"), android.widget.Toast.LENGTH_LONG).show(); if (r.projectId.isNotEmpty()) openProject(r.projectId) }
                .onFailure { android.widget.Toast.makeText(context, "Review: ${it.userText()}", android.widget.Toast.LENGTH_LONG).show() }
        }
    }
}

/** New project: "Or review a list" (wiki opens the wiki's Review view). */
@Composable
fun ReviewListsRow(onPick: (String) -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Text("Or review a list:", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        ListReviewText.LISTS.forEach { (k, label) -> dev.outis.app.core.ui.components.LinkButton(label, { onPick(k) }) }
    }
}
