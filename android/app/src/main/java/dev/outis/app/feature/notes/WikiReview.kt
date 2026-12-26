package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.input.ImeAction
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.warn
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


/** Page `review` (vault_editor.page_view; src/vault/review.py page_state + tracked). */
@Serializable
data class PageReview(
    val reviewed: String = "",
    val every: String = "",
    val due: String = "",
    val overdue: Boolean = false,
    /** needs_more | in_review | "". */
    val state: String = "",
    val note: String = "",
    val todo: List<String> = emptyList(),
    val tracked: Boolean = false,
)

@Serializable
data class ReviewSlice(val kind: String = "", val value: JsonElement? = null, val name: String = "")

/** POST /api/projects/review result. */
@Serializable
data class ReviewStart(
    @SerialName("project_id") val projectId: String = "",
    val action: String = "",
    val slice: ReviewSlice = ReviewSlice(),
    val pages: Int = 0,
)

/** A slice to review: kind folder | tag | moc | entity | project | query | paths | due. */
data class SliceReq(val kind: String, val value: JsonElement, val name: String? = null) {
    fun json(): JsonObject = buildJsonObject {
        put("kind", kind); put("value", value)
        if (!name.isNullOrBlank()) put("name", name)
    }

    companion object {
        fun folder(f: String) = SliceReq("folder", JsonPrimitive(f))
        fun moc(path: String) = SliceReq("moc", JsonPrimitive(path))
        fun paths(paths: Collection<String>) = SliceReq("paths", JsonArray(paths.map { JsonPrimitive(it) }))
    }
}

suspend fun NotesApi.startReview(slice: SliceReq): ReviewStart =
    http.postJson("/api/projects/review", slice.json()).decode(ReviewStart.serializer())

/** Review frontmatter edits; each goes through the page's normal set / remove save. */
object PageReviewEdit {
    val EVERY = listOf("week", "month", "year", "never")
    const val TODO_MAX = 160
    /** Keys the review block shows; left out of the plain property rows. */
    val KEYS = setOf("reviewed", "review_every", "review", "review_note", "todo", "expects")

    fun todos(fm: JsonObject): List<String> = when (val v = fm["todo"]) {
        is JsonArray -> v.mapNotNull { (it as? JsonPrimitive)?.content?.trim()?.takeIf { s -> s.isNotEmpty() } }
        is JsonPrimitive -> v.content.trim().takeIf { it.isNotEmpty() && v.isString }?.let { listOf(it) }.orEmpty()
        else -> emptyList()
    }

    fun expects(fm: JsonObject): List<String> = when (val v = fm["expects"]) {
        is JsonArray -> v.mapNotNull { (it as? JsonPrimitive)?.content?.trim()?.takeIf { s -> s.isNotEmpty() } }
        is JsonPrimitive -> v.content.trim().takeIf { it.isNotEmpty() && v.isString }?.let { listOf(it) }.orEmpty()
        else -> emptyList()
    }

    fun add(items: List<String>, text: String): List<String> {
        val t = text.trim().take(TODO_MAX)
        return if (t.isEmpty()) items else items + t
    }

    /** Tick (done) and Remove both drop the item; page history keeps it. */
    fun without(items: List<String>, index: Int): List<String> = items.filterIndexed { i, _ -> i != index }

    /** set / remove for one key: null value = remove. */
    fun diff(key: String, value: JsonElement?): Frontmatter.Diff =
        if (value == null) Frontmatter.Diff(emptyMap(), listOf(key)) else Frontmatter.Diff(mapOf(key to value), emptyList())

    /** `todo` save: empty list removes the key. */
    fun todoDiff(items: List<String>): Frontmatter.Diff =
        diff("todo", items.takeIf { it.isNotEmpty() }?.let { l -> JsonArray(l.map { JsonPrimitive(it) }) })

    /** Rhythm save: "" = the default (key removed). */
    fun everyDiff(every: String): Frontmatter.Diff = diff("review_every", every.takeIf { it in EVERY }?.let { JsonPrimitive(it) })

    fun currentEvery(fm: JsonObject): String = (fm["review_every"] as? JsonPrimitive)?.content?.takeIf { it in EVERY }.orEmpty()

    fun reviewedLine(r: PageReview): String = if (r.reviewed.isNotEmpty()) "Reviewed ${r.reviewed}" else "Not reviewed"

    /** Due date, "never due"; null before the first review. */
    fun dueLine(r: PageReview): String? = if (r.reviewed.isEmpty()) null else if (r.due.isNotEmpty()) "due ${r.due}" else "never due"

    fun stateLabel(state: String): String? = when (state) {
        "needs_more" -> "needs more"
        "in_review" -> "in review"
        else -> null
    }

    /** Rhythm picker label; "" = default. */
    fun everyLabel(v: String, reviewed: Boolean): String = v.ifEmpty { if (reviewed) "default" else "-" }

    fun isMoc(fm: JsonObject): Boolean {
        val v = fm["moc"] as? JsonPrimitive ?: return false
        return v.booleanOrNull == true || v.content.equals("true", ignoreCase = true)
    }
}

/** Review start wording (web vault/review.js). */
object ReviewText {
    fun started(r: ReviewStart): String {
        val name = r.slice.name
        return when (r.action) {
            "started" -> "Review of $name started: the lead reads the slice, then writes a brief for your Start."
            "continued" -> "Review of $name continued."
            "opened" -> "Review of $name is at work."
            else -> "Review"
        }
    }
}

/** Monochrome review icon (web vault/review.js REVIEW_ICON). */
val ReviewIcon: ImageVector get() = OutisIcons.ClipboardCheck

/** Starts (or reopens) the slice's review project and opens its Overview. */
fun startReview(ui: NotesUi, slice: SliceReq) {
    ui.scope.launch {
        attempt { ui.api.startReview(slice) }
            .onSuccess { r ->
                ui.toast(ReviewText.started(r))
                if (r.projectId.isNotEmpty()) ui.ctx.openFeature("projects", "${r.projectId}/overview")
            }
            .onFailure { ui.toast("Review: ${it.userText()}") }
    }
}

// ── property card ───────────────────────────────────────────────

/** Review line (reviewed, rhythm, due, state) and the page to-do list; [onEdit] = the page's frontmatter save (null = read-only). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ReviewBlock(p: VaultPage, onEdit: ((Frontmatter.Diff) -> Unit)?) {
    val r = p.review ?: return
    if (!r.tracked) return
    val c = MaterialTheme.colorScheme
    val small = MaterialTheme.typography.bodySmall
    var pick by remember { mutableStateOf(false) }
    var draft by remember(p.path) { mutableStateOf("") }
    val items = PageReviewEdit.todos(p.frontmatter)
    Column(Modifier.fillMaxWidth().padding(horizontal = Space.md, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.Center) {
            Text(PageReviewEdit.reviewedLine(r), style = small, modifier = Modifier.align(Alignment.CenterVertically))
            if (onEdit != null) Box(Modifier.align(Alignment.CenterVertically)) {
                val cur = PageReviewEdit.currentEvery(p.frontmatter)
                LinkButton("every " + PageReviewEdit.everyLabel(cur, r.reviewed.isNotEmpty()), { pick = true })
                DropdownMenu(expanded = pick, onDismissRequest = { pick = false }) {
                    (listOf("") + PageReviewEdit.EVERY).forEach { v ->
                        DropdownMenuItem(text = { Text(PageReviewEdit.everyLabel(v, r.reviewed.isNotEmpty())) },
                            trailingIcon = if (v == cur) ({ androidx.compose.material3.Icon(OutisIcons.Check, "Current") }) else null,
                            onClick = { pick = false; if (v != cur) onEdit(PageReviewEdit.everyDiff(v)) })
                    }
                }
            } else if (r.every.isNotEmpty()) Text("every ${r.every}", style = small, color = c.muted, modifier = Modifier.align(Alignment.CenterVertically))
            PageReviewEdit.dueLine(r)?.let { Text(it, style = small, color = if (r.overdue) c.warn else c.muted, modifier = Modifier.align(Alignment.CenterVertically)) }
            PageReviewEdit.stateLabel(r.state)?.let { Badge(it, tone = if (r.state == "needs_more") BadgeTone.Warn else BadgeTone.Accent, modifier = Modifier.align(Alignment.CenterVertically)) }
        }
        if (r.state == "needs_more" && r.note.isNotEmpty()) Text("needs: ${r.note}", style = small, color = c.muted)
        if (items.isEmpty() && onEdit == null) return@Column
        if (items.isNotEmpty()) Text("To-do", style = MaterialTheme.typography.labelMedium, color = c.muted)
        items.forEachIndexed { i, text ->
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                if (onEdit != null) OutisIconButton(NotesIcons.Box, "Done: $text", onClick = { onEdit(PageReviewEdit.todoDiff(PageReviewEdit.without(items, i))) }, size = Dimens.controlSmall)
                Text(text, style = small, modifier = Modifier.weight(1f))
                if (onEdit != null) LinkButton("Remove", { onEdit(PageReviewEdit.todoDiff(PageReviewEdit.without(items, i))) })
            }
        }
        if (onEdit != null) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            val add = { val next = PageReviewEdit.add(items, draft); if (next.size > items.size) { onEdit(PageReviewEdit.todoDiff(next)); draft = "" } }
            OutisTextField(draft, { draft = it.take(PageReviewEdit.TODO_MAX) }, Modifier.weight(1f), placeholder = "Add a to-do for this page",
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done), keyboardActions = KeyboardActions(onDone = { add() }))
            GhostButton("Add", { add() }, enabled = draft.isNotBlank(), small = true)
        }
    }
}

/** MOC pages: what the area must contain (read-only, set by a review). */
@Composable
fun ExpectsLine(p: VaultPage) {
    val ex = PageReviewEdit.expects(p.frontmatter)
    if (ex.isEmpty()) return
    Row(Modifier.fillMaxWidth().padding(horizontal = Space.md, vertical = Space.sm)) {
        Text("Expects", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(end = Space.sm))
        Text(ex.joinToString(" · "), style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
    }
}
