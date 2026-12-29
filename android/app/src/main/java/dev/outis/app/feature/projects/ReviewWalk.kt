package dev.outis.app.feature.projects

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.FoldLine
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.notes.NotesApi
import dev.outis.app.feature.notes.WikiMarkdown
import io.ktor.http.encodeURLPathPart
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


/** One stored check of a page (`review_walk._clean_check`). kind: unconfirmed | doubt | contradiction | gap | placement. */
@Serializable
data class WalkCheck(
    val id: String = "",
    val kind: String = "",
    val claim: String = "",
    val question: String = "",
    val state: String = "open",
    val answer: String = "",
    val options: List<String> = emptyList(),
)

/** A list review item's reading view (`review_lists.item`): memory, rule / preference line, skill. */
@Serializable
data class WalkItem(
    val ref: String = "",
    val label: String = "",
    val text: String = "",
    val where: String = "",
    val page: String = "",
    val sub: String = "",
    val reviewed: String = "",
    /** A project's id. */
    val id: String = "",
    val gone: Boolean = false,
)

/** Questions written ahead of the walk. state: preparing | ready | off ([why]). */
@Serializable
data class WalkAhead(val state: String = "", val why: String = "")

/** The page (or list item: [path] = its ref, [item] its view) being walked. status: pending | checking | checked | skipped | later (left with an open question). */
@Serializable
data class WalkPage(
    val path: String = "",
    val id: String = "",
    val status: String = "pending",
    val checks: List<WalkCheck> = emptyList(),
    val label: String = "",
    val item: WalkItem? = null,
)

@Serializable
data class WalkPageRow(val path: String = "", val status: String = "pending", val open: Int = 0, val label: String = "")

@Serializable
data class WalkCounts(
    val total: Int = 0,
    val pending: Int = 0,
    val checking: Int = 0,
    val checked: Int = 0,
    val skipped: Int = 0,
    val later: Int = 0,
    @SerialName("open_checks") val openChecks: Int = 0,
)

@Serializable
data class RippleRow(
    val path: String = "",
    val before: String = "",
    val after: String = "",
    val apply: Boolean = true,
    val reason: String = "",
    val status: String = "open",
)

/** One correction offered elsewhere: rows pre-ticked by the agent's judgement. */
@Serializable
data class RippleBatch(
    val id: String = "",
    val from: String = "",
    val to: String = "",
    val why: String = "",
    val rows: List<RippleRow> = emptyList(),
    val status: String = "open",
)

/** `review_walk.view_of` (run view `review_walk`). */
@Serializable
data class ReviewWalk(
    val active: Boolean = false,
    val done: Boolean = false,
    val index: Int = -1,
    val current: WalkPage? = null,
    val pages: List<WalkPageRow> = emptyList(),
    val counts: WalkCounts = WalkCounts(),
    val ripples: List<RippleBatch> = emptyList(),
    val started: Boolean = false,
    /** List reviews: wiki | memories | entities | rules | skills | projects; noun page | memory | entity | line | skill | project. */
    val list: String = "wiki",
    val noun: String = "page",
    /** The user goes through it without waiting for the agent. */
    val alone: Boolean = false,
    val ahead: WalkAhead? = null,
)

/** `/api/projects/{pid}/review/...` (src/projects/routes.py). */
class WalkApi(private val api: OutisApi) {
    private fun base(pid: String) = "/api/projects/$pid/review"

    /** go: start | next | skip | back | goto (path); the run's Pause holds the walk. [at]: the item on
     * screen, so a second tap moves nothing. */
    suspend fun move(pid: String, go: String, path: String? = null, at: String? = null): RunView =
        api.postJson("${base(pid)}/walk", buildJsonObject { put("go", go); path?.let { put("path", it) }; at?.let { put("at", it) } }).decode(RunView.serializer())

    suspend fun apply(pid: String, rid: String, paths: List<String>): RunView =
        api.postJson("${base(pid)}/ripple/${rid.encodeURLPathPart()}", buildJsonObject {
            put("paths", JsonArray(paths.map { JsonPrimitive(it) }))
        }).decode(RunView.serializer())

    suspend fun dismiss(pid: String, rid: String): RunView =
        api.postJson("${base(pid)}/ripple/${rid.encodeURLPathPart()}", buildJsonObject { put("dismiss", true) }).decode(RunView.serializer())
}

/** Walk wording (web reviewWalk.js). */
object WalkText {
    val KIND = mapOf("unconfirmed" to "unconfirmed", "doubt" to "doubt", "contradiction" to "contradiction", "gap" to "gap", "placement" to "placement")
    val STATUS = mapOf("pending" to "to walk", "checking" to "now", "checked" to "checked", "skipped" to "skipped", "later" to "to come back to")

    fun has(w: ReviewWalk?): Boolean = w != null && (w.pages.isNotEmpty() || w.ripples.isNotEmpty())

    fun stem(path: String): String = path.substringAfterLast('/').removeSuffix(".md")

    /** A walk row's name: its label (list items), else the page's stem. */
    fun name(path: String, label: String): String = label.ifEmpty { stem(path) }

    /** The run's noun: its walk's, else (before the walk) from the slice's list. */
    fun nounOf(run: GuidedRun): String = run.reviewWalk?.noun?.ifEmpty { null } ?: when (run.reviewSlice?.list) {
        "memories" -> "memory"; "entities" -> "entity"; "rules" -> "line"; "skills" -> "skill"; "projects" -> "project"; else -> "page"
    }

    /** pages, memories, entities, lines, skills. */
    fun plural(noun: String): String = when (noun) { "memory" -> "memories"; "entity" -> "entities"; "" -> "pages"; else -> "${noun}s" }

    fun intro(noun: String): String = "Go through each ${noun.ifEmpty { "page" }} with the agent: it asks what it inferred or doubts, you confirm, correct or add."

    /** A list item's "where it lives · reviewed …" line. */
    fun itemLine(i: WalkItem): String = listOf(i.where, if (i.reviewed.isNotEmpty()) "reviewed ${i.reviewed}" else "never reviewed")
        .filter { it.isNotEmpty() }.joinToString(" · ")

    fun progress(c: WalkCounts): Float = if (c.total == 0) 0f else (c.checked + c.skipped).toFloat() / c.total

    /** Walk under way (started, not done). */
    fun walking(w: ReviewWalk?): Boolean = w != null && w.started && !w.done

    /** Current page number (1-based; 0 = none). */
    fun pageNo(w: ReviewWalk): Int = if (w.index >= 0) w.index + 1 else 0

    /** Review tab: "Page 4 of 12 · 3 checked · 1 skipped · 8 to walk". */
    fun tabLine(w: ReviewWalk): String {
        val c = w.counts
        val total = c.total.takeIf { it > 0 } ?: w.pages.size
        val left = (total - c.checked - c.skipped - c.later).coerceAtLeast(0)
        val noun = w.noun.ifEmpty { "page" }.replaceFirstChar { it.uppercase() }
        return listOfNotNull(pageNo(w).takeIf { it > 0 && !w.done }?.let { "$noun $it of $total" },
            "${c.checked} ${if (w.alone) "reviewed" else "checked"}", "${c.skipped} skipped", "$left ${if (w.alone) "to go" else "to walk"}",
            c.later.takeIf { it > 0 }?.let { "$it to come back to" }).joinToString(" · ")
    }

    /** Pages a finished walk left with an open question. */
    fun left(w: ReviewWalk?): List<WalkPageRow> = w?.takeIf { it.done }?.pages.orEmpty().filter { it.status == "later" }

    fun leftLine(rows: List<WalkPageRow>): String = rows.sumOf { it.open }.let { "$it question${if (it == 1) "" else "s"} left: " } +
        rows.joinToString(", ") { name(it.path, it.label) }

    /** Summary / stepper line while walking: "Walking pages: 4 of 12" (null = not walking). */
    fun summaryLine(w: ReviewWalk?): String? = w?.takeIf { walking(it) }?.let {
        "Walking ${plural(it.noun)}: ${pageNo(it)} of ${it.counts.total.takeIf { t -> t > 0 } ?: it.pages.size}"
    }

    /** Beside a project without question cards. */
    fun aheadLine(a: WalkAhead?): String? = when (a?.state) {
        "preparing" -> "Looking for questions; no need to wait."
        "off" -> "No questions: ${a.why}"
        else -> null
    }

    fun progressLine(c: WalkCounts): String =
        "${c.checked} checked · ${c.skipped} skipped · ${c.pending} to walk of ${c.total}" +
            (if (c.openChecks > 0) " · ${c.openChecks} open question${if (c.openChecks == 1) "" else "s"}" else "")

    fun openChecks(p: WalkPage?): List<WalkCheck> = p?.checks.orEmpty().filter { it.state == "open" }

    fun settled(p: WalkPage?): List<WalkCheck> = p?.checks.orEmpty().filter { it.state != "open" }

    fun judgement(r: RippleRow): String = (if (r.apply) "Agent: fix here" else "Agent: leave it, still true here") +
        (if (r.reason.isNotBlank()) " · ${r.reason}" else "")

    /** Ticked paths: the user's ticks over the agent's pre-ticks. */
    fun ticked(b: RippleBatch, user: Map<String, Boolean>): List<String> = b.rows.filter { user[it.path] ?: it.apply }.map { it.path }

    const val RIPPLE_NOTE = "The agent ticked the pages where the correction holds; untick any where the old statement is still true."
}

/**
 * Review tab (wiki review projects): [control] (the run's badge + action), walk progress, Back / Skip / Next, the
 * current page, its questions ([pageQuestions]), all pages, ripple cards, then [message].
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ReviewTab(
    run: GuidedRun,
    notes: NotesApi,
    busy: Boolean,
    control: @Composable () -> Unit,
    onGo: (String, String?) -> Unit,
    onApply: (String, List<String>) -> Unit,
    onDismiss: (String) -> Unit,
    message: @Composable () -> Unit,
    openNote: (String) -> Unit,
    pageQuestions: @Composable (pagePath: String) -> Unit = {},
    reviewProject: @Composable (String, String, () -> Unit) -> Unit = { _, _, _ -> },
    onPause: () -> Unit = {},
) {
    val w = run.reviewWalk
    val muted = MaterialTheme.colorScheme.muted
    val small = MaterialTheme.typography.bodySmall
    var showPages by remember { mutableStateOf(false) }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
        item { control() }
        item {
            OutisCard(title = "Walk through the ${WalkText.plural(WalkText.nounOf(run))}") {
                if (w == null || !w.started) {
                    Text(WalkText.intro(WalkText.nounOf(run)), style = small, color = muted)
                    if (run.isActive && run.phase != "working") Text("The walk starts after you press Start on the plan (under Work).", style = small, color = muted)
                    else if (run.isActive) PrimaryButton("Start the walk", small = true, enabled = !busy, onClick = { onGo("start", null) })
                    return@OutisCard
                }
                LinearProgressIndicator(progress = { WalkText.progress(w.counts) }, modifier = Modifier.fillMaxWidth())
                Text(WalkText.tabLine(w), style = small, color = muted)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    if (w.done) Text(if (w.alone) "Done. Skipped ones stay not reviewed." else "Every ${w.noun.ifEmpty { "page" }} walked.", style = small, color = muted, modifier = Modifier.align(Alignment.CenterVertically))
                    GhostButton("Back", small = true, enabled = !busy, onClick = { onGo("back", null) })
                    if (!w.done) {
                        GhostButton("Skip", small = true, enabled = !busy, onClick = { onGo("skip", null) })
                        PrimaryButton(if (w.alone) "Looks right, next" else "Next", small = true, enabled = !busy, onClick = { onGo("next", null) })
                        if (w.alone) GhostButton("Pause", small = true, onClick = onPause)
                    }
                }
            }
        }
        val cur = w?.current?.takeIf { !w.done }
        val curItem = cur?.item
        if (cur != null && curItem != null && w.list == "projects" && !curItem.gone) {
            item(key = "project:${cur.path}") { reviewProject(curItem.id, curItem.reviewed) { onGo("next", null) } }
            item(key = "questions:${cur.path}") {
                pageQuestions(cur.path)
                WalkText.aheadLine(w.ahead)?.let { Text(it, style = small, color = muted) }
            }
        } else if (cur != null && curItem != null) {
            item(key = "item:${cur.path}") {
                OutisCard {
                    Text(curItem.label.ifEmpty { WalkText.name(cur.path, cur.label) }, style = MaterialTheme.typography.titleSmall,
                        color = MaterialTheme.colorScheme.primary, modifier = Modifier.clickable(enabled = curItem.page.isNotEmpty()) { openNote(curItem.page) })
                    Text(WalkText.itemLine(curItem), style = small, color = muted)
                    if (curItem.text.isNotEmpty()) WikiMarkdown(dev.outis.app.feature.notes.WikiLinks.toMarkdown(curItem.text), onWikiLink = { t, _ -> openNote(t) }, onUrl = {})
                }
            }
            item(key = "questions:${cur.path}") { pageQuestions(cur.path) }
        } else if (cur != null) {
            item(key = "page:${cur.path}") {
                OutisCard {
                    Text(WalkText.stem(cur.path), style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.clickable { openNote(cur.path) })
                    var body by remember(cur.path) { mutableStateOf<String?>(null) }
                    LaunchedEffect(cur.path, w.counts.openChecks) {
                        body = attempt { notes.page(cur.path).body }.getOrElse { "The page could not be loaded: ${it.userText()}" }
                    }
                    body?.let { WikiMarkdown(dev.outis.app.feature.notes.WikiLinks.toMarkdown(it), onWikiLink = { t, _ -> openNote(t) }, onUrl = {}) }
                        ?: Text("Loading the page…", style = small, color = muted)
                }
            }
            item(key = "questions:${cur.path}") { pageQuestions(cur.path) }
        }
        val left = if (run.isActive) WalkText.left(w) else emptyList()
        if (left.isNotEmpty()) item(key = "left") { Text(WalkText.leftLine(left), style = MaterialTheme.typography.titleSmall) }
        left.forEach { p ->
            item(key = "left:${p.path}") {
                pageQuestions(p.path)
                GhostButton(if (left.size > 1) "Leave as it is: ${WalkText.name(p.path, p.label)}" else "Leave as it is", small = true,
                    enabled = !busy, onClick = { onGo("skip", p.path) })
            }
        }
        if (w != null && w.pages.isNotEmpty()) {
            item { FoldLine("All ${w.pages.size} ${WalkText.plural(w.noun)}", showPages, { showPages = !showPages }, color = muted, style = small, fill = false) }
            if (showPages) item {
                Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    w.pages.forEach { p ->
                        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm), modifier = Modifier.fillMaxWidth().clickable(enabled = !busy) { onGo("goto", p.path) }) {
                            Text(WalkText.name(p.path, p.label), style = small, color = MaterialTheme.colorScheme.primary)
                            Text(WalkText.STATUS[p.status] ?: p.status, style = small, color = if (p.status == "checking") MaterialTheme.colorScheme.primary else muted)
                            if (p.open > 0) Text("${p.open} open", style = small, color = muted)
                        }
                    }
                }
            }
        }
        w?.ripples.orEmpty().forEach { b -> item(key = "ripple:${b.id}") { OutisCard { RippleBlock(b, busy, onApply, onDismiss, openNote) } } }
        if (run.isActive && run.sessionId.isNotEmpty()) item { message() }
    }
}

@Composable
private fun RippleBlock(b: RippleBatch, busy: Boolean, onApply: (String, List<String>) -> Unit, onDismiss: (String) -> Unit, openNote: (String) -> Unit) {
    val ticks = remember(b.id) { mutableStateMapOf<String, Boolean>() }
    val small = MaterialTheme.typography.bodySmall
    val muted = MaterialTheme.colorScheme.muted
    Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        Text("Same fix elsewhere?", style = MaterialTheme.typography.labelLarge)
        Text(b.from, style = small, color = muted, textDecoration = TextDecoration.LineThrough)
        Text("→ ${b.to}" + if (b.why.isNotBlank()) " (${b.why})" else "", style = small)
        Text(WalkText.RIPPLE_NOTE, style = small, color = muted)
        b.rows.forEach { r ->
            val on = ticks[r.path] ?: r.apply
            Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    val c = MaterialTheme.colorScheme
                    Checkbox(checked = on, onCheckedChange = { ticks[r.path] = it }, modifier = Modifier.size(32.dp),
                        colors = CheckboxDefaults.colors(checkedColor = c.primary, uncheckedColor = c.border, checkmarkColor = c.surface))
                    Text(WalkText.stem(r.path), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.clickable { openNote(r.path) })
                }
                Text(WalkText.judgement(r), style = small, color = muted)
                Text(r.before, style = small, color = muted, textDecoration = TextDecoration.LineThrough)
                Text(r.after.ifEmpty { "(removed)" }, style = small)
            }
        }
        val picked = WalkText.ticked(b, ticks)
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            PrimaryButton("Apply ticked", small = true, enabled = picked.isNotEmpty() && !busy, onClick = { onApply(b.id, picked) })
            GhostButton("Dismiss", small = true, enabled = !busy, onClick = { onDismiss(b.id) })
        }
    }
}
