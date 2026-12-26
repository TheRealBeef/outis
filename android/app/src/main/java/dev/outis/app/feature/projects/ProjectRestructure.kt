package dev.outis.app.feature.projects

import dev.outis.app.core.network.decode
import dev.outis.app.core.ui.components.FoldLine
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import dev.outis.app.feature.notes.NotesIcons
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


@Serializable
data class ProposalMerge(val pages: List<String> = emptyList(), val into: String = "")

@Serializable
data class RsPage(val from: String = "", val to: String = "", val how: String = "stay", val move: Int? = null,
                  val merge: Int? = null, val unplaced: Boolean = false, val collision: Boolean = false,
                  /** Index into rewrites when the page is also rewritten. */
                  val rewrite: Int? = null,
                  /** Kept page split: the other pages that take part of it. */
                  val split: List<String> = emptyList())

@Serializable
data class RsFolder(val path: String = "", val pages: Int = 0, val total: Int = 0, val status: String = "unchanged",
                    val to: String = "", val source: String = "",
                    @SerialName("moved_in") val movedIn: Int = 0, @SerialName("moved_out") val movedOut: Int = 0)

@Serializable
data class RsMove(val i: Int = 0, val from: String = "", val to: String = "", val kind: String = "", val pages: Int = 0,
                  val status: String = "ok")

@Serializable
data class RsMerge(val i: Int = 0, val into: String = "", val pages: List<String> = emptyList(), val status: String = "ok",
                   val why: String = "",
                   /** More pages the text goes to (consolidated over several, or a split). */
                   val also: List<String> = emptyList(),
                   /** into is one of the pages it came from (a split). */
                   val split: Boolean = false) {
    val line: String get() = (pages + if (split) listOf(into) else emptyList()).joinToString(" + ") + " → " +
        (listOf(into) + also).joinToString(" + ")
}

/** Pages to Trash (`removes`). */
@Serializable
data class RsRemove(val i: Int = 0, val pages: List<String> = emptyList(), val status: String = "ok", val why: String = "")

/** A page rewritten whole in place (`rewrites`). */
@Serializable
data class RsRewrite(val i: Int = 0, val page: String = "", val status: String = "ok", val why: String = "")

@Serializable
data class RsIssue(val kind: String = "", val blocking: Boolean = false, val text: String = "",
                   val paths: List<String> = emptyList(), val count: Int = 0)

/** Execution instruction the workers follow (subfolder | merge | rename). */
@Serializable
data class RsInstruction(val kind: String = "", val from: String = "", val to: String = "", val text: String = "")

@Serializable
data class RsCounts(val pages: Int = 0, val moving: Int = 0, val merged: Int = 0, val unplaced: Int = 0,
                    val compacted: Int = 0, val removed: Int = 0, val rewritten: Int = 0, val split: Int = 0,
                    @SerialName("folders_before") val foldersBefore: Int = 0,
                    @SerialName("folders_after") val foldersAfter: Int = 0)

/** Resulting tree of the brief's proposal over the wiki now. */
@Serializable
data class RsTree(
    val pages: List<RsPage> = emptyList(),
    val now: List<RsFolder> = emptyList(),
    val proposed: List<RsFolder> = emptyList(),
    val moves: List<RsMove> = emptyList(),
    val merges: List<RsMerge> = emptyList(),
    /** Compact groups: same shape as merges. */
    val compacts: List<RsMerge> = emptyList(),
    val removes: List<RsRemove> = emptyList(),
    val rewrites: List<RsRewrite> = emptyList(),
    val issues: List<RsIssue> = emptyList(),
    val instructions: List<RsInstruction> = emptyList(),
    val counts: RsCounts = RsCounts(),
    val why: String = "",
    val revision: Int = 0,
    val review: Boolean = false,
    @SerialName("clipped_pages") val clippedPages: Int = 0,
)

/** One Exclude tick (POST .../lead/{rid}/change exclude). kind: move | merge | folder | page | compact | remove | rewrite. */
data class RsExclude(val kind: String, val from: String = "", val to: String = "", val into: String = "", val path: String = "") {
    val key: String get() = "$kind:${from.ifBlank { path.ifBlank { into } }}"
    fun json(): JsonObject = buildJsonObject {
        put("kind", kind)
        if (from.isNotBlank()) put("from", from)
        if (to.isNotBlank()) put("to", to)
        if (into.isNotBlank()) put("into", into)
        if (path.isNotBlank()) put("path", path)
    }
}

class RsApi(private val api: OutisApi) {
    suspend fun tree(pid: String, rid: String): RsTree =
        api.get("${LeadPaths.run(pid, rid)}/tree").decode(RsTree.serializer())
}

/** Pure text and rules (unit-tested; web restructure.js mirrors them). */
object RsText {
    private val START_KINDS = setOf("wiki_structure") + REVIEW_KINDS
    val STATUS = mapOf("new" to "new", "renamed" to "renamed", "moved" to "moved", "merged" to "merged",
        "emptied" to "emptied", "trimmed" to "trimmed", "moved_in" to "moved in", "moved_out" to "moved out",
        "unchanged" to "unchanged")
    /** How a page leaves (row wording). */
    val LEAVES = mapOf("merge" to "consolidated", "compact" to "compacted", "remove" to "removed")
    const val SEARCH_MAX = 60

    fun isStartKind(run: LeadRun?): Boolean = run?.projectKind in START_KINDS

    /** 1 Questions, 2 Proposal, 3 Start, 4 Restructuring, 5 Done; 6 = finished. */
    fun stepOf(run: LeadRun): Int = when {
        run.status == "done" -> 6
        run.phase == "working" -> 4
        run.phase == "awaiting_start" -> when (run.start?.block) { "questions" -> 1; "revising" -> 2; else -> 3 }
        run.waiting.any { it.status == "open" && it.scoping } || run.questionsAnswered == 0 -> 1
        else -> 2
    }

    fun labels(run: LeadRun): List<String> {
        val review = run.projectKind in REVIEW_KINDS
        return listOf("Questions", if (review) "Brief" else "Proposal", "Start", if (review) "Reviewing" else "Restructuring", "Done")
    }

    fun hint(run: LeadRun): String {
        WalkText.summaryLine(run.reviewWalk)?.let { return it }
        val cur = stepOf(run)
        val what = if (run.projectKind in REVIEW_KINDS) "brief" else "proposal"
        val held = if (run.phase == "awaiting_start") run.start?.block else null
        val hints = listOf(if (held == "questions") "Follow-up questions · round ${maxOf(run.round, 2)}" else "The lead asks what it can’t place",
            if (held == "revising") "The lead revises the $what after what you sent" else "The lead writes the $what",
            "Your turn: check the $what, then Start", "Workers carry it out", "Finished")
        val n = minOf(cur, 5)
        val text = when {
            cur > 5 -> hints[4]
            !run.isActive -> "${labels(run)[n - 1]}, stopped"
            else -> hints[n - 1]
        }
        return "Step $n of 5 · $text"
    }

    fun tone(status: String): BadgeTone = when (status) {
        "new", "moved_in" -> BadgeTone.Success
        "renamed", "moved" -> BadgeTone.Accent
        "moved_out", "merged" -> BadgeTone.Warn
        "emptied", "trimmed" -> BadgeTone.Error
        else -> BadgeTone.Neutral
    }

    const val CONSOLIDATE_HINT = "Rewritten by subject into the page(s) named; every fact kept, or the write is refused."
    const val COMPACT_HINT = "Key points kept on the page named; the full page goes to Trash."
    const val REMOVE_HINT = "To Trash (restorable)."
    const val REWRITE_HINT = "Same facts, clearer page."

    fun countLine(t: RsTree): String {
        val c = t.counts
        val bits = mutableListOf("${c.moving} page${if (c.moving == 1) "" else "s"} move")
        if (c.merged > 0) bits += "${c.merged} consolidated"
        if (c.compacted > 0) bits += "${c.compacted} compacted"
        if (c.removed > 0) bits += "${c.removed} removed"
        if (c.rewritten > 0) bits += "${c.rewritten} rewritten"
        if (c.split > 0) bits += "${c.split} split"
        val fresh = t.proposed.count { it.status == "new" }
        if (fresh > 0) bits += "$fresh new folder${if (fresh == 1) "" else "s"}"
        bits += "${c.foldersBefore} → ${c.foldersAfter} folders"
        return bits.joinToString(" · ")
    }

    fun folderOf(p: String): String = p.substringBeforeLast('/', "")
    fun title(p: String): String = p.substringAfterLast('/').removeSuffix(".md")

    /** "Home/" (same name), "Home/New name" (renamed), "consolidated into Kitchen basics", "Trash". */
    fun dest(p: RsPage): String = when {
        p.how == "remove" -> "Trash"
        p.how in LEAVES -> "${LEAVES[p.how]} into ${p.to.removeSuffix(".md")}"
        title(p.to) == title(p.from) -> "${folderOf(p.to).ifBlank { "top level" }}/"
        else -> p.to.removeSuffix(".md")
    }

    /** A page row's right side: "→ Home/" on Now, "← Knowledge/" on Proposed, "stays" / "no destination". */
    fun where(p: RsPage, now: Boolean): String {
        val rw = if (p.rewrite != null) " · rewritten" else ""
        return when {
            p.how == "remove" -> "→ Trash"
            p.to == p.from && p.split.isNotEmpty() -> "split: part to " + p.split.joinToString(", ") { title(it) }
            p.to == p.from -> if (p.rewrite != null) "rewritten" else if (p.unplaced) "no destination" else "stays"
            now -> "→ ${dest(p)}$rw"
            else -> "← ${folderOf(p.from).ifBlank { "top level" }}/" + (LEAVES[p.how]?.let { " ($it)" } ?: "") + rw
        }
    }

    /** A page's Exclude tick: keep it (removal), keep its text (rewrite in place), or leave it where it is. */
    fun pageExclude(p: RsPage): RsExclude? = when {
        p.how == "remove" -> RsExclude("remove", path = p.from)
        p.to == p.from && p.rewrite != null -> RsExclude("rewrite", path = p.from)
        p.to != p.from -> RsExclude("page", path = p.from)
        else -> null
    }

    fun changed(p: RsPage): Boolean = p.to != p.from || p.how == "remove" || p.rewrite != null || p.split.isNotEmpty()

    /** Folders shown (changed ones, their parents, the top level) and how many unchanged are folded. */
    fun visible(rows: List<RsFolder>, showUnchanged: Boolean): Pair<List<RsFolder>, Int> {
        val changed = mutableSetOf<String>()
        rows.filter { it.status != "unchanged" }.forEach { r ->
            var f = r.path
            changed += f
            while ('/' in f) { f = f.substringBeforeLast('/'); changed += f }
        }
        val hidden = rows.count { it.path.isNotEmpty() && it.path !in changed }
        return (if (showUnchanged) rows else rows.filter { it.path.isEmpty() || it.path in changed }) to hidden
    }

    fun pagesIn(t: RsTree, folder: String, now: Boolean): List<RsPage> =
        t.pages.filter { folderOf(if (now) it.from else it.to) == folder && (now || it.how != "remove") }

    fun search(t: RsTree, q: String): List<RsPage> {
        val n = q.trim().lowercase()
        if (n.isEmpty()) return emptyList()
        return t.pages.filter { n in it.from.lowercase() || n in it.to.lowercase() }
    }

    fun folderLine(r: RsFolder, now: Boolean): String {
        val name = if (r.path.isEmpty()) "Top level" else r.path.substringAfterLast('/')
        val arrow = if (now && r.to.isNotBlank()) " → ${r.to}/" else if (!now && r.source.isNotBlank()) " ← ${r.source}/" else ""
        return name + arrow
    }

    fun countText(r: RsFolder): String = "${if (r.path.isEmpty()) r.pages else r.total}" +
        (if (r.movedIn > 0) " +${r.movedIn}" else "") + (if (r.movedOut > 0) " −${r.movedOut}" else "")

    fun hasProposal(b: LeadBrief?): Boolean = b?.proposal != null || b?.slice?.moves?.isNotEmpty() == true ||
        b?.slice?.merges?.isNotEmpty() == true

    fun exclText(n: Int): String = if (n > 0) "$n left out: send them so the lead revises the proposal (Start waits until then)"
    else "Tick Exclude on a move, folder or page to leave it out."
}

/** Step indicator: numbered dots, the current step's label, "Step 3 of 5 · …". */
@Composable
internal fun RsStepper(run: LeadRun) {
    val c = MaterialTheme.colorScheme
    val cur = RsText.stepOf(run)
    val labels = RsText.labels(run)
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            labels.forEachIndexed { i, label ->
                val n = i + 1
                val done = n < cur
                val now = n == cur
                val tint = when { done -> c.success; now && run.isActive -> c.primary; now -> c.warn; else -> c.muted }
                Box(Modifier.size(20.dp).border(1.dp, tint, CircleShape), contentAlignment = Alignment.Center) {
                    if (done) Icon(OutisIcons.Check, null, Modifier.size(12.dp), tint = tint)
                    else Text("$n", style = MaterialTheme.typography.labelSmall, color = tint)
                }
                if (now) Text(label, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold)
                if (n < labels.size) Text("–", style = MaterialTheme.typography.labelSmall, color = if (done) c.success else c.muted)
            }
        }
        Text(RsText.hint(run), style = MaterialTheme.typography.bodySmall, color = c.muted)
    }
}

@Composable
private fun ExcludeBox(on: Boolean, enabled: Boolean, onChange: (Boolean) -> Unit) {
    val c = MaterialTheme.colorScheme
    Checkbox(checked = on, onCheckedChange = if (enabled) onChange else null, enabled = enabled, modifier = Modifier.size(32.dp),
        colors = CheckboxDefaults.colors(checkedColor = c.primary, uncheckedColor = c.border, checkmarkColor = c.surface))
}

@Composable
private fun PageRow(p: RsPage, now: Boolean, depth: Int, wait: Boolean, excl: Map<String, RsExclude>, onExclude: (RsExclude, Boolean) -> Unit,
                    openNote: (String) -> Unit) {
    val c = MaterialTheme.colorScheme
    val moved = RsText.changed(p)
    Row(Modifier.fillMaxWidth().padding(start = Space.md * depth), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
        Icon(NotesIcons.Page, null, Modifier.size(14.dp), tint = c.muted)
        Text(RsText.title(if (now) p.from else p.to), Modifier.weight(1f).clickable { openNote(p.from) }, style = MaterialTheme.typography.bodySmall,
            maxLines = 1, overflow = TextOverflow.Ellipsis, textDecoration = if (p.how == "remove") TextDecoration.LineThrough else null)
        Text(RsText.where(p, now), Modifier.weight(1f, fill = false), style = MaterialTheme.typography.labelSmall,
            color = if (p.unplaced || p.collision) c.warn else c.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        if (moved && wait) RsText.pageExclude(p)?.let { x -> ExcludeBox(x.key in excl, true) { onExclude(x, it) } }
    }
}

/** One row of a proposal list: what, why, its Exclude tick. */
internal data class RsLine(val text: String, val why: String, val exclude: RsExclude)

/** Folded list (Consolidations / Compactions / Removals / Rewrites) with a hint and an Exclude per row. */
@Composable
private fun RsList(label: String, hint: String, lines: List<RsLine>, wait: Boolean, excl: Map<String, RsExclude>,
                   onExclude: (RsExclude, Boolean) -> Unit) {
    if (lines.isEmpty()) return
    var open by remember(label) { mutableStateOf(false) }
    val c = MaterialTheme.colorScheme
    FoldLine("$label (${lines.size})", open, { open = !open }, color = MaterialTheme.colorScheme.onSurface, style = MaterialTheme.typography.labelMedium)
    if (open) {
        Text(hint, style = MaterialTheme.typography.labelSmall, color = c.muted)
        lines.forEach { l ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(l.text, style = MaterialTheme.typography.bodySmall)
                    if (l.why.isNotBlank()) Text(l.why, style = MaterialTheme.typography.labelSmall, color = c.muted)
                }
                if (wait) ExcludeBox(l.exclude.key in excl, true) { onExclude(l.exclude, it) }
            }
        }
    }
}

/** Proposal panel: summary, issues, "where does a page go?", Now / Proposed tree, drill-down, Exclude, Send. */
@Composable
internal fun RestructurePanel(tree: RsTree?, error: String?, wait: Boolean, excl: Map<String, RsExclude>, busy: Boolean,
                              onExclude: (RsExclude, Boolean) -> Unit, onSend: () -> Unit, openNote: (String) -> Unit, onRetry: () -> Unit) {
    val c = MaterialTheme.colorScheme
    var side by remember { mutableStateOf(1) }
    var query by remember { mutableStateOf("") }
    var showUnchanged by remember { mutableStateOf(false) }
    var issuesOpen by remember { mutableStateOf(false) }
    var movesOpen by remember { mutableStateOf(false) }
    var stepsOpen by remember { mutableStateOf(false) }
    val open = remember { mutableStateOf(setOf<String>()) }
    if (error != null) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text(error, style = MaterialTheme.typography.bodySmall, color = c.muted)
            GhostButton("Retry", small = true, onClick = onRetry)
        }
        return
    }
    if (tree == null) { Text("Working out the resulting tree…", style = MaterialTheme.typography.bodySmall, color = c.muted); return }
    Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        Text(RsText.countLine(tree), style = MaterialTheme.typography.bodyMedium)
        if (tree.issues.isNotEmpty()) {
            Column(Modifier.fillMaxWidth().border(1.dp, c.warn, MaterialTheme.shapes.small).padding(Space.sm),
                verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                tree.issues.forEach { i ->
                    FoldLine(i.text, issuesOpen, { issuesOpen = !issuesOpen }, color = if (i.blocking) c.error else c.warn)
                    if (issuesOpen) i.paths.forEach { p ->
                        Text(p, Modifier.padding(start = Space.md).clickable { openNote(p) }, style = MaterialTheme.typography.labelSmall)
                    }
                }
            }
        }
        if (tree.instructions.isNotEmpty()) {
            val n = tree.instructions.size
            FoldLine("Done when running: $n step${if (n == 1) "" else "s"} the workers carry out as written", stepsOpen, { stepsOpen = !stepsOpen },
                color = MaterialTheme.colorScheme.onSurface)
            if (stepsOpen) tree.instructions.forEach { i ->
                Text(i.text, Modifier.padding(start = Space.md), style = MaterialTheme.typography.labelSmall)
            }
        }
        OutisTextField(query, { query = it }, Modifier.fillMaxWidth(), placeholder = "Where does a page go?")
        if (query.isNotBlank()) {
            val hits = RsText.search(tree, query)
            if (hits.isEmpty()) Text("No page matches.", style = MaterialTheme.typography.bodySmall, color = c.muted)
            hits.take(RsText.SEARCH_MAX).forEach { p ->
                PageRow(p.copy(), now = true, depth = 0, wait = wait, excl = excl, onExclude = onExclude, openNote = openNote)
            }
        }
        SegmentedTabs(listOf(TabItem("Now"), TabItem("Proposed")), side, { side = it })
        val now = side == 0
        val (rows, hidden) = RsText.visible(if (now) tree.now else tree.proposed, showUnchanged)
        rows.forEach { r ->
            val depth = if (r.path.isEmpty()) 0 else r.path.count { it == '/' }
            val key = "${if (now) "now" else "proposed"}:${r.path}"
            val isOpen = key in open.value
            Row(Modifier.fillMaxWidth().clickable { open.value = if (isOpen) open.value - key else open.value + key }
                .padding(start = Space.md * depth, top = Space.xs, bottom = Space.xs),
                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                Icon(if (isOpen) OutisIcons.ChevronDown else OutisIcons.ChevronRight, null, Modifier.size(12.dp), tint = c.muted)
                Icon(NotesIcons.Folder, null, Modifier.size(14.dp), tint = c.muted)
                Text(RsText.folderLine(r, now), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, maxLines = 1,
                    overflow = TextOverflow.Ellipsis, textDecoration = if (r.status == "emptied") TextDecoration.LineThrough else null)
                Text(RsText.countText(r), style = MaterialTheme.typography.labelSmall, color = c.muted)
                if (r.status != "unchanged") Badge(RsText.STATUS[r.status] ?: r.status, tone = RsText.tone(r.status))
                if (now && wait && r.path.isNotEmpty() && r.status != "unchanged") RsExclude("folder", path = r.path).let { x ->
                    ExcludeBox(x.key in excl, true) { onExclude(x, it) }
                }
            }
            if (isOpen) {
                val pages = RsText.pagesIn(tree, r.path, now)
                if (pages.isEmpty()) Text("No pages here", Modifier.padding(start = Space.md * (depth + 1)), style = MaterialTheme.typography.labelSmall, color = c.muted)
                pages.forEach { p -> PageRow(p, now, depth + 1, wait, excl, onExclude, openNote) }
            }
        }
        if (hidden > 0) Text("${if (showUnchanged) "Hide" else "Show"} $hidden unchanged folder${if (hidden == 1) "" else "s"}",
            Modifier.clickable { showUnchanged = !showUnchanged }.padding(vertical = Space.xs), style = MaterialTheme.typography.bodySmall, color = c.primary)
        if (tree.moves.isNotEmpty()) {
            FoldLine("Moves (${tree.moves.size})", movesOpen, { movesOpen = !movesOpen }, color = MaterialTheme.colorScheme.onSurface, style = MaterialTheme.typography.labelMedium)
            if (movesOpen) {
                tree.moves.forEach { m ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("${m.from} → ${m.to}" + if (m.pages > 1) " · ${m.pages} pages" else "", Modifier.weight(1f),
                            style = MaterialTheme.typography.bodySmall, color = if (m.status in setOf("missing", "fixed")) c.error else c.onSurface)
                        if (wait) RsExclude("move", from = m.from, to = m.to).let { x -> ExcludeBox(x.key in excl, true) { onExclude(x, it) } }
                    }
                }
            }
        }
        RsList("Consolidations", RsText.CONSOLIDATE_HINT, tree.merges.map { m ->
            RsLine(m.line, m.why, RsExclude("merge", into = m.into)) }, wait, excl, onExclude)
        RsList("Compactions", RsText.COMPACT_HINT, tree.compacts.map { m ->
            RsLine(m.pages.joinToString(" + ") + " → " + m.into, m.why, RsExclude("compact", into = m.into)) }, wait, excl, onExclude)
        RsList("Removals", RsText.REMOVE_HINT, tree.removes.flatMap { m ->
            m.pages.map { pg -> RsLine(pg, m.why, RsExclude("remove", path = pg)) } }, wait, excl, onExclude)
        RsList("Rewrites", RsText.REWRITE_HINT, tree.rewrites.filter { it.status == "ok" }.map { m ->
            RsLine(m.page, m.why, RsExclude("rewrite", path = m.page)) }, wait, excl, onExclude)
        if (wait) {
            Text(RsText.exclText(excl.size), style = MaterialTheme.typography.bodySmall, color = c.muted)
            PrimaryButton("Send changes", small = true, enabled = excl.isNotEmpty() && !busy, onClick = onSend)
        }
    }
}
