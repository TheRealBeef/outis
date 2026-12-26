package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.FiraCode
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.codeBg
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch

/** The page's raw frontmatter as saved (vault/editor.js:873 `_renderSource`). */
fun sourceText(p: VaultPage): String = if (p.frontmatterText.isNotEmpty()) "---\n${p.frontmatterText.trimEnd('\n')}\n---" else "(no frontmatter)"

/** "Source": the raw YAML in a code box. */
@Composable
fun SourceBox(p: VaultPage) {
    Text(sourceText(p), style = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode),
        modifier = Modifier.fillMaxWidth().padding(top = Space.sm).clip(OutisShapes.control).background(MaterialTheme.colorScheme.codeBg).padding(Space.sm))
}

/**
 * The Links pane (vault/editor.js:1098-1144): each link of the page with what it opens; a name several pages share says
 * which one it opens and offers "Point every [[name]] at:" one of them (POST /api/vault/qualify, Undo = /api/vault/undo).
 */
@Composable
fun LinksSection(ui: NotesUi, links: List<PageLinkFull>?, readOnly: Boolean, onOpen: (PageLinkFull) -> Unit, onChanged: () -> Unit, onPreview: ((PageLinkFull) -> Unit)? = null) {
    val seen = HashSet<String>()
    val out = links.orEmpty().filter { seen.add(it.target.lowercase()) }
    Column(Modifier.fillMaxWidth().padding(top = Space.lg)) {
        SectionHeader("Links", count = out.size, gutter = 0.dp)
        if (links == null) { Text("Not loaded", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted); return@Column }
        if (out.isEmpty()) { Text("None", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted); return@Column }
        OutisCard(contentPadding = PaddingValues(0.dp)) {
            out.forEachIndexed { i, l ->
                val many = l.kind == "page" && l.matches.size > 1
                val sub = when {
                    many -> "opens ${l.path}; also matches " + l.matches.filter { it.path != l.path }.joinToString(", ") { "${it.path} (${it.kind})" }
                    l.kind == "unresolved" -> "no page yet"
                    l.kind == "page" -> l.path
                    else -> l.kind
                }
                ListRow(
                    l.target,
                    subtitle = sub,
                    icon = NotesIcons.Link,
                    trailing = if (many) ({ Badge("${l.matches.size}", tone = BadgeTone.Warn) }) else null,
                    divider = i < out.lastIndex && !(many && !readOnly),
                    onClick = { onOpen(l) },
                    onLongClick = if (onPreview != null && l.kind == "page" && l.path != null) ({ onPreview(l) }) else null,
                )
                if (many && !readOnly) {
                    Text("Point every [[${l.target}]] at:", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
                        modifier = Modifier.padding(horizontal = Space.md))
                    PillRow(contentPadding = PaddingValues(horizontal = Space.md, vertical = Space.xs)) {
                        l.matches.forEach { m ->
                            Pill("${m.kind}: ${WikiResolver.noExt(m.path)}", onClick = {
                                ui.scope.launch {
                                    attempt { ui.api.qualify(l.target, m.path) }.onSuccess { r ->
                                        onChanged()
                                        if (r.changed.isEmpty() || r.job.isEmpty()) ui.toast("No [[${l.target}]] links to change")
                                        else ui.undoable("[[${l.target}]] now opens ${WikiResolver.noExt(m.path)} (${r.changed.size} page${if (r.changed.size == 1) "" else "s"})") {
                                            ui.api.undoJob(r.job); onChanged(); ui.toast("Links put back")
                                        }
                                    }.onFailure { ui.toast(it.userText().ifBlank { "Could not change the links" }) }
                                }
                            })
                        }
                    }
                    if (i < out.lastIndex) dev.outis.app.core.ui.components.OutisDivider()
                }
            }
        }
    }
}

// ── block edit ──────────────────────────────────────────────────

/** A drawable block of a page (static/js/vault/blockEdit.js:79 `findBlocks`): fences, display math, tables, image lines. */
data class PageBlockRange(val kind: String, val from: Int, val to: Int, val src: String)

object BlockFind {
    private val FENCE = Regex("""(?m)^[ \t]*(```|~~~)([^\n]*)\n[\s\S]*?\n[ \t]*\1[ \t]*$""")
    private val MATH = Regex("""\$\$([\s\S]*?)\$\$|\\\[([\s\S]*?)\\\]""")
    private val IMAGE = Regex("""!\[[^\]\n]*]\([^)\s]+(?:\s+"[^"\n]*")?\)""")
    private val TABLE_ROW = Regex("""^[^\n]*\|[^\n]*\|[^\n]*$""")

    fun find(md: String): List<PageBlockRange> {
        val out = ArrayList<PageBlockRange>()
        val fences = ArrayList<IntRange>()
        for (m in FENCE.findAll(md)) {
            val lang = m.groupValues[2].trim().lowercase()
            fences += m.range
            out += PageBlockRange(if (lang == "mermaid") "mermaid" else if (lang == "svg") "svg" else "code", m.range.first, m.range.last + 1, m.value)
        }
        fun inside(a: Int, b: Int, rs: List<IntRange>) = rs.any { a <= it.last && b > it.first }
        val maths = ArrayList<IntRange>()
        for (m in MATH.findAll(md)) if (!inside(m.range.first, m.range.last + 1, fences)) { maths += m.range; out += PageBlockRange("math", m.range.first, m.range.last + 1, m.value) }
        val tables = ArrayList<IntRange>()
        var pos = 0
        var start = -1; var end = -1; var rows = 0
        fun flush() {
            if (start >= 0 && rows >= 2 && !inside(start, end, fences) && !inside(start, end, maths)) { tables += start until end; out += PageBlockRange("table", start, end, md.substring(start, end)) }
            start = -1; rows = 0
        }
        for (line in md.split('\n')) {
            val e = pos + line.length
            if (TABLE_ROW.matches(line) && !inside(pos, e, fences)) { if (start < 0) { start = pos; rows = 1 } else rows++; end = e } else flush()
            pos = e + 1
        }
        flush()
        for (m in IMAGE.findAll(md)) {
            val a = m.range.first; val b = m.range.last + 1
            if (!inside(a, b, fences) && !inside(a, b, maths) && !inside(a, b, tables)) out += PageBlockRange("image", a, b, m.value)
        }
        return out.sortedBy { it.from }
    }

    /** The text around a block for the agent (vault/blockEdit.js `contextAround`), trimmed to a window. */
    fun context(md: String, b: PageBlockRange, window: Int = 1500): String =
        md.substring(maxOf(0, b.from - window), b.from) + "\n[BLOCK]\n" + md.substring(b.to, minOf(md.length, b.to + window))

    fun label(kind: String) = when (kind) { "mermaid" -> "diagram"; "svg" -> "SVG image"; "code" -> "code block"; "math" -> "formula"; "table" -> "table"; "image" -> "image"; else -> "block" }
}

/**
 * "Edit source" and "Edit with agent" for a page's blocks (static/js/vault/blockEdit.js `blockMenuItems`, `openAgentEdit`): pick a
 * block, then edit its source, or tell the agent what should change (POST /api/block-edit), check the proposal, Replace.
 * [apply] writes the new body; it returns the old one for the Undo.
 */
@Composable
fun BlockEditSheet(ui: NotesUi, page: VaultPage, onDismiss: () -> Unit, apply: suspend (String) -> Unit) {
    val blocks = remember(page.body) { BlockFind.find(page.body) }
    var picked by remember { mutableStateOf<PageBlockRange?>(null) }
    var mode by remember { mutableStateOf("") }
    var source by remember { mutableStateOf("") }
    var instruction by remember { mutableStateOf("") }
    var proposal by remember { mutableStateOf<String?>(null) }
    val chat = remember { mutableStateListOf<Pair<String, String>>() }
    val history = remember { mutableStateListOf<Pair<String, String>>() }
    var busy by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("") }

    fun replace(with: String) {
        val b = picked ?: return
        val old = page.body
        val next = old.substring(0, b.from) + with + old.substring(b.to)
        busy = true; status = "Replacing…"
        ui.scope.launch {
            attempt { apply(next) }.onSuccess {
                onDismiss()
                ui.undoable("Replaced the ${BlockFind.label(b.kind)}") { apply(old); ui.toast("Put the ${BlockFind.label(b.kind)} back") }
            }.onFailure { busy = false; status = it.userText().ifBlank { "Could not replace it." } }
        }
    }

    OutisSheet(onDismiss = onDismiss, title = picked?.let { if (mode == "agent") "Edit with agent" else "Edit source" } ?: "Edit a block", closeButton = true) {
        val b = picked
        if (b == null) {
            if (blocks.isEmpty()) Text("This page has no diagrams, code, tables, formulas or images to edit.", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter))
            blocks.forEachIndexed { i, blk ->
                SectionHeader(BlockFind.label(blk.kind).replaceFirstChar { it.uppercase() } + " ${i + 1}")
                OutisCard(Modifier.padding(horizontal = Space.gutter)) {
                    Text(blk.src.lines().take(4).joinToString("\n"), style = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode), maxLines = 4)
                    Row(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        if (!page.readOnly) GhostButton("Edit source", { picked = blk; mode = "source"; source = blk.src }, icon = NotesIcons.Source, small = true)
                        if (!page.readOnly) GhostButton("Edit with agent", { picked = blk; mode = "agent"; proposal = null; chat.clear(); history.clear() }, icon = NotesIcons.Agent, small = true)
                    }
                }
            }
        } else if (mode == "source") {
            OutisTextField(source, { source = it }, singleLine = false, minLines = 6, textStyle = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode),
                modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter).heightIn(max = Dimens.row * 8))
            Row(Modifier.fillMaxWidth().padding(Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm, Alignment.End), verticalAlignment = Alignment.CenterVertically) {
                if (status.isNotEmpty()) Text(status, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.weight(1f))
                GhostButton("Back", { picked = null })
                PrimaryButton("Save", { replace(source) }, enabled = !busy && source != b.src, loading = busy)
            }
        } else {
            Column(Modifier.padding(horizontal = Space.gutter).verticalScroll(rememberScrollState()).heightIn(max = Dimens.row * 10), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                Text(b.src.lines().take(6).joinToString("\n"), style = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode),
                    modifier = Modifier.fillMaxWidth().clip(OutisShapes.control).background(MaterialTheme.colorScheme.codeBg).padding(Space.sm))
                chat.forEach { (who, t) -> Text((if (who == "user") "You: " else if (who == "error") "" else "Agent: ") + t, style = MaterialTheme.typography.bodySmall,
                    color = if (who == "error") MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface) }
                proposal?.let {
                    Text("Proposal", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
                    Text(it, style = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode),
                        modifier = Modifier.fillMaxWidth().clip(OutisShapes.control).background(MaterialTheme.colorScheme.codeBg).padding(Space.sm))
                }
            }
            OutisTextField(instruction, { instruction = it }, placeholder = "What should change?", singleLine = false,
                modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm))
            Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm, Alignment.End), verticalAlignment = Alignment.CenterVertically) {
                Text(status, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.weight(1f))
                GhostButton("Discard", { picked = null })
                GhostButton("Send", {
                    val text = instruction.trim()
                    if (text.isEmpty()) return@GhostButton
                    instruction = ""; chat += "user" to text; busy = true; status = "The agent is working…"
                    ui.scope.launch {
                        attempt { ui.api.blockEdit(b.kind, b.src, proposal ?: b.src, text, BlockFind.context(page.body, b), page.title, history.toList()) }
                            .onSuccess { r ->
                                if (!r.ok) { chat += "error" to (r.error ?: "No proposal."); status = "Nothing changed." }
                                else {
                                    val reply = r.reply ?: if (r.replacement != null) "Here is a new version." else ""
                                    history += "user" to text
                                    history += "assistant" to (reply + (r.replacement?.let { "\n<block>\n$it\n</block>" } ?: ""))
                                    if (reply.isNotEmpty()) chat += "agent" to reply
                                    if (r.replacement != null) proposal = r.replacement
                                    status = if (proposal != null) "Check the proposal, then Replace or ask for more changes." else "No proposal yet."
                                }
                            }
                            .onFailure { chat += "error" to it.userText().ifBlank { "The agent could not answer." }; status = "Nothing changed." }
                        busy = false
                    }
                }, enabled = !busy && instruction.isNotBlank(), loading = busy)
                PrimaryButton("Replace", { proposal?.let { replace(it) } }, enabled = !busy && proposal != null)
            }
        }
    }
}

/** "Mark trusted" confirm (trust/review.js `_mark` -> `_confirm`), then POST /api/trust/mark with Undo. */
@Composable
fun MarkTrustedDialog(ui: NotesUi, p: VaultPage, onDismiss: () -> Unit, onChanged: () -> Unit) {
    OutisDialog(
        onDismiss = onDismiss,
        title = "Mark trusted?",
        text = { Text("\"${p.title}\" came from outside content. Marking it trusted lets the agent use it like your own writing. Review it in Trust first if unsure.") },
        confirmButton = {
            PrimaryButton("Mark trusted", {
                onDismiss()
                val id = p.id ?: return@PrimaryButton
                ui.scope.launch {
                    attempt { ui.api.markTrusted(id, p.hash) }.onSuccess { mark ->
                        onChanged()
                        if (mark != null) ui.undoable("Marked trusted") { ui.api.undoMark(mark); onChanged() } else ui.toast("Marked trusted")
                    }.onFailure { ui.toast(it.userText()) }
                }
            }, small = true)
        },
        dismissButton = {
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                GhostButton("Review", { onDismiss(); p.id?.let { ui.ctx.openFeature("trust", it) } }, small = true)
                GhostButton("Cancel", onDismiss, small = true)
            }
        },
    )
}

/** "Make skill" on a page with steps (vault/editor.js:1176; POST /api/skills/from-page; the server checks for steps): the draft waits in Needs you / Skills. */
fun makeSkill(ui: NotesUi, p: VaultPage) {
    ui.scope.launch {
        attempt { ui.api.skillFromPage(p.path) }
            .onSuccess { ui.withAction("Skill draft made: review it before it is saved", "Open") { ui.ctx.openFeature("skills", null) } }
            .onFailure { ui.toast("No skill made: ${it.userText()}") }
    }
}

/** The page view's tabs, as the web's (vault/pageTabs.js): Page, History (its own screen), Timeline. */
object PageTabs {
    const val PAGE = 0
    const val HISTORY = 1
    const val TIMELINE = 2
    val LABELS = listOf("Page", "History", "Timeline")

    /** The tab a pick shows: History opens its screen and the view stays where it was. */
    fun next(current: Int, pick: Int): Int = if (pick == HISTORY) current else pick
}

/** Page / History / Timeline under the top bar; [onHistory] opens the History screen. */
@Composable
fun PageTabsBar(tab: Int, onTab: (Int) -> Unit, onHistory: () -> Unit) {
    dev.outis.app.core.ui.components.UnderlineTabs(PageTabs.LABELS.map { dev.outis.app.core.ui.components.TabItem(it) }, tab,
        { t -> if (t == PageTabs.HISTORY) onHistory(); onTab(PageTabs.next(tab, t)) })
}

/** The Timeline tab: the page's timeline card (`/api/timeline/page/{id}`). */
@Composable
fun PageTimelineTab(ui: NotesUi, pageId: String, readOnly: Boolean) {
    androidx.compose.foundation.lazy.LazyColumn(Modifier.fillMaxWidth(), contentPadding = PaddingValues(start = Space.gutter, top = Space.md, end = Space.gutter, bottom = Space.xxl)) {
        item(key = "timeline") { dev.outis.app.feature.timeline.TimelineCard(ui.ctx, "page", pageId, readOnly = readOnly) }
    }
}
