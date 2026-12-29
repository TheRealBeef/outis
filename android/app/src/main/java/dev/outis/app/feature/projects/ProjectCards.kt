package dev.outis.app.feature.projects

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import dev.outis.app.AppContainer
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.RelTime
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import dev.outis.app.feature.machines.MachinesApi
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject
import java.time.Duration
import java.time.Instant


@Serializable
data class CardSummary(val tldr: String = "", val size: String = "", @SerialName("size_reason") val sizeReason: String = "",
                       @SerialName("updated_at") val updatedAt: String = "", val by: String = "")

@Serializable
data class CardWhere(val id: String = "", val machine: String = "", val role: String = "", val path: String = "",
                     @SerialName("claude_code") val claudeCode: Boolean = false,
                     @SerialName("tmux_session") val tmuxSession: String = "")

@Serializable
data class CardCode(val linked: Boolean = false, val repo: CodeRepo? = null, val where: List<CardWhere> = emptyList(),
                    val summary: CardSummary = CardSummary())

@Serializable
data class CardCount(val open: Int? = null, val done: Int? = null)

@Serializable
data class CardGoal(val status: String = "", val look: String = "", val paused: Boolean = false)

@Serializable
data class CardNext(val kind: String = "task", val text: String = "")

@Serializable
data class CardExtras(val tasks: CardCount = CardCount(), val issues: CardCount? = null, val remaining: Int = 0,
                      val goal: CardGoal? = null, val next: CardNext? = null, val stale: Boolean = false,
                      @SerialName("summary_stale") val summaryStale: Boolean = false,
                      val ci: ForgeCi? = null, val milestone: ForgeMilestone? = null)

/** One line of a Detailed card, picked by Settings (src/projects/facts.py). */
@Serializable
data class CardFact(val key: String = "", val label: String = "", val text: String = "", val warn: Boolean = false,
                    val url: String = "", val image: String = "", val width: Int? = null, val height: Int? = null)

/** Marked by the owner or the agent, never from activity (src/projects/marks.py). */
@Serializable
data class ProjectProgress(val at: String = "", val note: String = "", val by: String = "")

@Serializable
data class ProjectWaiting(val text: String = "", val since: String = "", val by: String = "")

/** The card's Gallery image; [url] is its thumbnail. */
@Serializable
data class ProjectPicture(val id: String = "", val url: String = "", val width: Int? = null, val height: Int? = null)

@Serializable
data class BoardProject(val id: String, val name: String = "", val status: String = "active",
                        @SerialName("last_activity") val lastActivity: String? = null,
                        val progress: ProjectProgress? = null, val waiting: ProjectWaiting? = null,
                        val priority: String = "none", val target: String = "", val picture: ProjectPicture? = null,
                        @SerialName("code_summary") val code: CardCode? = null,
                        val board: CardExtras = CardExtras(), val needs: Int = 0,
                        val stage: String = "", @SerialName("board_status") val boardStatus: String = "",
                        val category: String = "", val spot: String = "", val sections: List<String> = emptyList(), val place: PlaceRef? = null,
                        val nav: CardNav = CardNav(), val facts: List<CardFact> = emptyList(),
                        @SerialName("one_off") val oneOff: Boolean = false)

@Serializable
data class BoardMeta(@SerialName("stale_days") val staleDays: Int = 21, val sizes: List<String> = listOf("S", "M", "L", "XL"),
                     val refreshing: List<String> = emptyList(),
                     @SerialName("section_words") val sectionWords: Map<String, String> = SECTION_WORDS)

@Serializable
data class BoardList(val projects: List<BoardProject> = emptyList(), val board: BoardMeta = BoardMeta())

@Serializable
data class RefreshStarted(val started: List<String> = emptyList(), val message: String = "")

/** Board filters / sort (saved per device). sort: updated | remaining | size | name. Type / category / status
 * (open = active + paused) / place / tag filters, group ('' | category | type | status). */
data class BoardPrefs(val sort: String = "updated", val machine: String = "", val size: String = "", val stale: Boolean = false,
                      val waiting: Boolean = false, val type: String = "", val category: String = "", val status: String = "open", val place: String = "",
                      val tag: String = "", val group: String = "category",
                      val layout: String = "cards", val detail: String = "simple", val pictures: Boolean = true)

/** Pure board logic (JVM-tested; mirror of board.js filterSort / machinesOf / workOf). */
object ProjectCardsLogic {
    val SIZE_ORDER = mapOf("" to 0, "S" to 1, "M" to 2, "L" to 3, "XL" to 4)
    val SIZE_WORDS = mapOf("S" to "Small: hours left", "M" to "Medium: days left", "L" to "Large: a week or more",
        "XL" to "Extra large: many weeks")
    val SORTS = listOf("updated" to "Last updated", "needs" to "Needs me", "progress" to "Last progress", "priority" to "Highest priority",
        "target" to "Target date", "remaining" to "Most to do", "size" to "Largest first", "name" to "Name")

    data class Work(val open: Int, val done: Int) {
        val total get() = open + done
        val fraction get() = if (total == 0) 0f else done.toFloat() / total
    }

    fun work(p: BoardProject) = Work(p.board.tasks.open ?: 0, p.board.tasks.done ?: 0)

    fun machinesOf(rows: List<BoardProject>): List<String> =
        rows.flatMap { r -> r.code?.where.orEmpty().map { it.machine } }.filter { it.isNotBlank() }.distinct().sorted()

    private fun t(p: BoardProject): Long = RelTime.millis(p.lastActivity) ?: 0L
    private fun size(p: BoardProject): Int = SIZE_ORDER[p.code?.summary?.size.orEmpty()] ?: 0

    fun filterSort(rows: List<BoardProject>, prefs: BoardPrefs): List<BoardProject> {
        val kept = rows.filter { r ->
            (prefs.machine.isEmpty() || r.code?.where.orEmpty().any { it.machine == prefs.machine }) &&
                (prefs.size.isEmpty() || r.code?.summary?.size.orEmpty() == prefs.size) &&
                (!prefs.stale || r.board.stale) && (!prefs.waiting || r.waiting != null)
        }
        val newest = compareByDescending<BoardProject> { t(it) }
        return when (prefs.sort) {
            "needs" -> kept.sortedWith(compareByDescending<BoardProject> { it.needs }.thenByDescending { it.waiting != null }.then(newest))
            "progress" -> kept.sortedWith(compareByDescending<BoardProject> { RelTime.millis(it.progress?.at) ?: 0L }.then(newest))
            "priority" -> kept.sortedWith(compareByDescending<BoardProject> { PRIORITIES.indexOf(it.priority) }.then(newest))
            "target" -> kept.sortedWith(compareBy<BoardProject> { it.target.ifEmpty { "9999" } }.then(newest))
            "remaining" -> kept.sortedWith(compareByDescending<BoardProject> { it.board.remaining }.then(newest))
            "size" -> kept.sortedWith(compareByDescending<BoardProject> { size(it) }.then(newest))
            "name" -> kept.sortedBy { it.name.lowercase() }
            else -> kept.sortedWith(newest)
        }
    }

    /** "7 left · 12 of 19 done" / "All done · 9 of 9" / "No tasks yet". */
    fun workLine(w: Work): String = when {
        w.total == 0 -> "No tasks yet"
        w.open == 0 -> "All done · ${w.done} of ${w.total}"
        else -> "${w.open} left · ${w.done} of ${w.total} done"
    }

    fun issuesLine(p: BoardProject): String? = p.board.issues?.open?.let { "$it issue${if (it == 1) "" else "s"}" }

    /** What a goal is doing: its look is the word. */
    fun goalWord(look: String): String = if (look == "needs_you") "waiting for you" else look

    fun sizeTip(s: CardSummary): String =
        listOfNotNull(SIZE_WORDS[s.size], s.sizeReason.takeIf { it.isNotBlank() }).joinToString(". ")

    /** The owner wrote it: the agent leaves it until cleared or Refresh summary. */
    fun ownerHeld(s: CardSummary): Boolean = s.by == "user" && (s.tldr.isNotBlank() || s.size.isNotBlank())

    val PRIORITIES = listOf("none", "low", "medium", "high")

    private fun open(p: BoardProject) = p.status != "archived" && p.boardStatus != "done"

    /** "Waiting on the roofer's quote · 3 days ago" / "". */
    fun waitingLine(p: BoardProject, now: Instant = Instant.now()): String {
        val w = p.waiting?.takeIf { open(p) } ?: return ""
        return "Waiting on ${w.text}" + updated(w.since, now).let { if (it.isEmpty()) "" else " · $it" }
    }

    fun targetLine(p: BoardProject): String = if (p.target.isEmpty() || !open(p)) "" else "Target ${ForgeText.day(p.target)}"
    fun late(p: BoardProject, today: java.time.LocalDate = java.time.LocalDate.now()): Boolean = p.target.isNotEmpty() && p.target < today.toString()

    /** "Progress 3 days ago: note" / "" when never marked. */
    fun progressLine(p: ProjectProgress?, now: Instant = Instant.now()): String {
        val at = updated(p?.at, now).ifEmpty { return "" }
        return "Progress $at" + p?.note.orEmpty().let { if (it.isBlank()) "" else ": $it" }
    }

    /** Wall shade 0-4: how lately it moved on (4 = within 2 weeks; web boardFilters.js shadeOf). */
    fun shade(p: ProjectProgress?, now: Instant = Instant.now()): Int {
        val days = Duration.between(RelTime.parse(p?.at) ?: return 0, now).toDays()
        return when { days < 14 -> 4; days < 35 -> 3; days < 63 -> 2; days < 126 -> 1; else -> 0 }
    }

    fun initials(name: String): String =
        Regex("[\\p{L}\\p{N}]+").findAll(name).take(2).joinToString("") { it.value.take(1).uppercase() }.ifEmpty { "?" }

    /** Relative last activity; a year's reach like the web card. */
    fun updated(iso: String?, now: Instant = Instant.now(), maxDays: Long = 365): String {
        val t = RelTime.parse(iso) ?: return ""
        val days = Duration.between(t, now).toDays()
        return if (days in 7..maxDays) "$days days ago" else RelTime.of(t, now)
    }
}

/** Board read, summary edit (CORE's code PUT), agent refresh. */
class ProjectCardsApi(val api: OutisApi) {
    suspend fun board(): BoardList =
        api.get("/api/projects", mapOf("status" to "all", "board" to 1)).decode(BoardList.serializer())
            .let { b -> b.copy(projects = b.projects.filter { it.nav.topic.isEmpty() }) }

    suspend fun saveSummary(pid: String, tldr: String, size: String, reason: String) {
        api.putJson("/api/projects/$pid/code", buildJsonObject {
            putJsonObject("summary") { put("tldr", tldr.trim()); put("size", size); put("size_reason", reason.trim()) }
        })
    }

    /** Null note clears the mark. */
    suspend fun markProgress(pid: String, note: String?) {
        api.patchJson("/api/projects/$pid", buildJsonObject {
            if (note == null) put("progress", kotlinx.serialization.json.JsonNull)
            else putJsonObject("progress") { put("note", note.trim()) }
        })
    }

    suspend fun saveMarks(p: BoardProject, priority: String, target: String, waiting: String, picture: String) {
        val body = buildJsonObject {
            if (priority != p.priority) put("priority", priority)
            if (target != p.target) put("target", target)
            if (waiting.trim() != p.waiting?.text.orEmpty()) putJsonObject("waiting") { put("text", waiting.trim()) }
            if (picture != p.picture?.id.orEmpty()) put("picture", picture)
        }
        if (body.isNotEmpty()) api.patchJson("/api/projects/${p.id}", body)
    }

    suspend fun refresh(pid: String? = null): RefreshStarted =
        api.postJson("/api/projects/summaries/refresh", buildJsonObject { if (pid != null) put("pid", pid) })
            .decode(RefreshStarted.serializer())
}

/** Filter + sort chips over the cards. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun BoardFilters(rows: List<BoardProject>, prefs: BoardPrefs, staleDays: Int, onChange: (BoardPrefs) -> Unit) {
    val machines = ProjectCardsLogic.machinesOf(rows)
    FlowRow(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs),
        horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        machines.forEach { m ->
            Pill(m, selected = prefs.machine == m, icon = OutisIcons.HardDrive,
                onClick = { onChange(prefs.copy(machine = if (prefs.machine == m) "" else m)) })
        }
        ProjectCardsLogic.SIZE_WORDS.keys.forEach { s ->
            Pill(s, selected = prefs.size == s, onClick = { onChange(prefs.copy(size = if (prefs.size == s) "" else s)) })
        }
        Pill("Stale", selected = prefs.stale, icon = OutisIcons.Clock, onClick = { onChange(prefs.copy(stale = !prefs.stale)) })
        Pill("Waiting", selected = prefs.waiting, icon = OutisIcons.Hourglass, onClick = { onChange(prefs.copy(waiting = !prefs.waiting)) })
        val next = ProjectCardsLogic.SORTS.let { s -> s[(s.indexOfFirst { it.first == prefs.sort } + 1).mod(s.size)] }
        Pill(ProjectCardsLogic.SORTS.first { it.first == prefs.sort }.second, icon = OutisIcons.ArrowDownWideNarrow,
            variant = dev.outis.app.core.ui.components.PillVariant.Input, onClick = { onChange(prefs.copy(sort = next.first)) })
    }
    if (prefs.stale) {
        Text("No progress for $staleDays days or more (no activity, where none was marked)", Modifier.padding(horizontal = Space.gutter),
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
    }
}

/** Largest size of a project picture per place (web picPreview.js). */
object PicBox {
    val CARD = DpSize(120.dp, 80.dp)
    val FACT = DpSize(48.dp, 32.dp)
    val ROW = DpSize(64.dp, 44.dp)
    val PAGE = DpSize(280.dp, 180.dp)

    /** Size of a [w] x [h] picture inside [max]; never enlarged, no side under half the box height. Null = size unknown. */
    fun fit(w: Int?, h: Int?, max: DpSize): DpSize? {
        if (w == null || h == null || w <= 0 || h <= 0) return null
        val s = minOf(max.width.value / w, max.height.value / h, 1f)
        val min = minOf(max.height.value / 2, w.toFloat(), h.toFloat())
        return DpSize((w * s).coerceIn(min, max.width.value).dp, (h * s).coerceIn(min, max.height.value).dp)
    }
}

/** A project picture in its own shape inside [max]; cut only when much longer than wide or the other way round. */
@Composable
internal fun ProjectPic(api: OutisApi, url: String, width: Int?, height: Int?, max: DpSize, modifier: Modifier = Modifier,
                        description: String? = null, onClick: (() -> Unit)? = null) {
    val size = PicBox.fit(width, height, max)
    dev.outis.app.core.ui.ServerImage(api, url, description, modifier.size(size ?: max).clip(dev.outis.app.core.ui.OutisShapes.control)
        .then(if (onClick != null) Modifier.clickable(onClickLabel = "Show it full size", onClick = onClick) else Modifier),
        if (size != null) ContentScale.Crop else ContentScale.Fit)
}

/** One project card: name, size, TLDR, work bar, next step, where it lives, last activity, goal, repo. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ProjectCard(container: AppContainer, p: BoardProject, refreshing: Boolean, onOpen: () -> Unit, onEdit: (() -> Unit)?,
                         onPin: (() -> Unit)? = null, onPick: (BoardPrefs.() -> BoardPrefs) -> Unit = {},
                         onOpenProject: (String) -> Unit = {}, onOpenEntity: (String) -> Unit = {}, words: Map<String, String> = SECTION_WORDS,
                         full: Boolean = false, onExpand: (() -> Unit)? = null) {
    val c = MaterialTheme.colorScheme
    val s = p.code?.summary ?: CardSummary()
    val w = ProjectCardsLogic.work(p)
    val uri = LocalUriHandler.current
    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), onClick = onOpen) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text(p.name, Modifier.weight(1f), style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                dev.outis.app.feature.tasks.priorityColor(p.priority)?.let { Icon(OutisIcons.Flag, "${p.priority} priority", Modifier.size(14.dp), tint = it) }
                if (s.size.isNotBlank()) Badge(s.size, tone = BadgeTone.Neutral)
                if (onEdit != null) GhostButton("Edit", onEdit, icon = OutisIcons.SquarePen, small = true)
                if (onPin != null) {
                    androidx.compose.material3.IconButton(onClick = onPin, modifier = Modifier.size(32.dp)) {
                        Icon(OutisIcons.Pin, if (p.nav.pinned) "Unpin ${p.name}" else "Pin ${p.name}", Modifier.size(16.dp),
                            tint = if (p.nav.pinned) c.accent else c.muted)
                    }
                }
                if (onExpand != null) androidx.compose.material3.IconButton(onClick = onExpand, modifier = Modifier.size(32.dp)) {
                    Icon(if (full) OutisIcons.ChevronUp else OutisIcons.ChevronDown, "${if (full) "Less" else "More"} about ${p.name}",
                        Modifier.size(16.dp), tint = c.muted)
                }
            }
            CardMeta(p, onPick, words)
            if (s.size.isNotBlank()) {
                Text(ProjectCardsLogic.sizeTip(s), style = MaterialTheme.typography.bodySmall, color = c.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                p.picture?.let { ProjectPic(container.api, it.url, it.width, it.height, PicBox.CARD) }
                if (s.tldr.isNotBlank()) Text(s.tldr, style = MaterialTheme.typography.bodyMedium, maxLines = if (full) Int.MAX_VALUE else 3, overflow = TextOverflow.Ellipsis)
                else Text(if (refreshing) "The agent is writing a summary…" else "No summary yet.", style = MaterialTheme.typography.bodyMedium,
                    color = c.muted, fontStyle = FontStyle.Italic)
            }
            Column(verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
                androidx.compose.material3.LinearProgressIndicator(progress = { w.fraction }, modifier = Modifier.fillMaxWidth(),
                    color = c.success, trackColor = c.surfaceVariant)
                val issues = ProjectCardsLogic.issuesLine(p)
                Text(ProjectCardsLogic.workLine(w) + (issues?.let { " · $it" } ?: ""), style = MaterialTheme.typography.bodySmall, color = c.muted)
            }
            p.board.next?.let { n ->
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                    Icon(if (n.kind == "step") OutisIcons.ListChecks else OutisIcons.CircleDot, null, Modifier.size(14.dp), tint = c.accent)
                    Text(n.text, style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
            val where = p.code?.where.orEmpty()
            if (where.isNotEmpty()) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    where.forEach { l ->
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xxs)) {
                            if (l.machine.isNotBlank()) dev.outis.app.feature.machines.OnlineDot(container, l.machine)
                            if (l.claudeCode && l.tmuxSession.isNotBlank()) CcDot(container, l.machine, l.tmuxSession)
                            Badge("${l.machine} · ${l.role}", tone = BadgeTone.Neutral, icon = OutisIcons.HardDrive)
                        }
                    }
                }
            }
            val ci = p.board.ci?.takeIf { ForgeText.showCi(it) }
            val ms = p.board.milestone
            if (!full && (ci != null || ms != null)) FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                ci?.let { Badge(ForgeText.ci(it), tone = ForgeText.ciTone(it)) }
                ms?.let { Badge(ForgeText.milestone(it), tone = BadgeTone.Neutral) }
            }
            if (full) { CardFacts(container.api, p.facts); CardLinks(p, onOpenProject, onOpenEntity) }
            val waiting = ProjectCardsLogic.waitingLine(p)
            if (waiting.isNotEmpty()) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                Icon(OutisIcons.Hourglass, null, Modifier.size(12.dp), tint = c.warn)
                Text(waiting, style = MaterialTheme.typography.bodySmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
            val target = ProjectCardsLogic.targetLine(p)
            if (target.isNotEmpty()) Badge(target, tone = if (ProjectCardsLogic.late(p)) BadgeTone.Error else BadgeTone.Neutral)
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                WeekBars(p.nav.activity, p.nav.progress)
                Text(ProjectCardsLogic.progressLine(p.progress).ifEmpty { "No progress marked yet" }, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall,
                    color = if (p.board.stale) c.warn else c.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                p.board.goal?.let { l ->
                    Badge("Goal ${ProjectCardsLogic.goalWord(l.look)}", tone = when (l.look) {
                        "running" -> BadgeTone.Success
                        "needs_you" -> BadgeTone.Error
                        "paused" -> BadgeTone.Warn
                        else -> BadgeTone.Neutral
                    })
                }
            }
            p.code?.repo?.takeIf { full && it.fullName.isNotBlank() }?.let { r ->
                GhostButton(r.fullName, { if (r.url.isNotBlank()) uri.openUri(r.url) }, icon = OutisIcons.GitBranch, small = true)
            }
        }
    }
}

/** Detailed: the facts Settings > Library & Wiki > Projects picks for its type. */
@Composable
private fun CardFacts(api: OutisApi, facts: List<CardFact>) {
    val c = MaterialTheme.colorScheme
    val uri = LocalUriHandler.current
    Column(verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
        facts.forEach { f ->
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text(f.label, Modifier.weight(0.38f), style = MaterialTheme.typography.bodySmall, color = c.muted)
                Row(Modifier.weight(0.62f), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    if (f.image.isNotEmpty()) ProjectPic(api, f.image, f.width, f.height, PicBox.FACT)
                    val link = f.url.startsWith("https://") || f.url.startsWith("http://")
                    Text(f.text, if (link) Modifier.clickable { uri.openUri(f.url) } else Modifier, style = MaterialTheme.typography.bodySmall,
                        color = if (f.warn) c.warn else c.onSurface, maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
            }
        }
    }
}

/** List layout: name, last progress, what is next. */
@Composable
internal fun ProjectListRow(p: BoardProject, onOpen: () -> Unit) {
    val c = MaterialTheme.colorScheme
    Column(Modifier.fillMaxWidth().clickable(onClick = onOpen).padding(horizontal = Space.gutter, vertical = Space.sm)) {
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text(p.name, Modifier.weight(1f), style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(ProjectCardsLogic.updated(p.progress?.at), style = MaterialTheme.typography.bodySmall, color = if (p.board.stale) c.warn else c.muted)
        }
        val next = ProjectCardsLogic.waitingLine(p).ifEmpty { p.board.next?.text.orEmpty() }
        if (next.isNotEmpty()) Text(next, style = MaterialTheme.typography.bodySmall, color = c.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

private val SHADES = listOf(0.08f, 0.22f, 0.4f, 0.6f, 0.85f)

private val WALL_TILE = DpSize(104.dp, 78.dp)

/** Picture tiles that fit side by side in [width]. */
internal fun wallColumns(width: Dp): Int =
    ((width - Space.gutter * 2 + Space.xs) / (WALL_TILE.width + Space.xs)).toInt().coerceAtLeast(1)

/** Wall layout: a tile per project, stronger = moved on more lately; a tap opens it. With an [api]: larger tiles
 * with picture and name. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ProjectWall(rows: List<BoardProject>, api: OutisApi? = null, onOpen: (String) -> Unit) {
    val c = MaterialTheme.colorScheme
    FlowRow(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs),
        horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        rows.forEach { p ->
            val waits = ProjectCardsLogic.waitingLine(p).isNotEmpty()
            if (api != null) { PictureTile(api, p, waits) { onOpen(p.id) }; return@forEach }
            Box(Modifier.size(48.dp).clip(dev.outis.app.core.ui.OutisShapes.control)
                .background(c.accent.copy(alpha = SHADES[ProjectCardsLogic.shade(p.progress)]))
                .border(if (waits) 2.dp else 1.dp, if (waits) c.onSurface else c.outlineVariant, dev.outis.app.core.ui.OutisShapes.control)
                .clickable(onClickLabel = "Open ${p.name}") { onOpen(p.id) }, contentAlignment = Alignment.Center) {
                Text(ProjectCardsLogic.initials(p.name), Modifier.semantics { contentDescription = p.name }, style = MaterialTheme.typography.labelMedium)
            }
        }
    }
}

@Composable
private fun PictureTile(api: OutisApi, p: BoardProject, waits: Boolean, onOpen: () -> Unit) {
    val c = MaterialTheme.colorScheme
    val shape = dev.outis.app.core.ui.OutisShapes.control
    val shade = c.accent.copy(alpha = SHADES[ProjectCardsLogic.shade(p.progress)])
    val letters: @Composable () -> Unit = {
        Box(Modifier.fillMaxSize().background(shade), contentAlignment = Alignment.Center) {
            Text(ProjectCardsLogic.initials(p.name), Modifier.clearAndSetSemantics { }, style = MaterialTheme.typography.titleSmall)
        }
    }
    Column(Modifier.width(WALL_TILE.width).clickable(onClickLabel = "Open", onClick = onOpen)) {
        Box(Modifier.size(WALL_TILE).clip(shape).background(c.surfaceVariant)
            .border(if (waits) 2.dp else 1.dp, if (waits) c.onSurface else c.outlineVariant, shape)) {
            if (p.picture == null) letters()
            else {
                dev.outis.app.core.ui.ServerImage(api, p.picture.url, null, Modifier.fillMaxSize().padding(bottom = 6.dp), ContentScale.Fit, fallback = letters)
                Box(Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(6.dp).background(shade))
            }
        }
        Text(p.name, Modifier.padding(top = Space.xxs), style = MaterialTheme.typography.bodySmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun WallLegend() {
    val c = MaterialTheme.colorScheme
    FlowRow(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), horizontalArrangement = Arrangement.spacedBy(Space.md)) {
        listOf(4 to "last 2 weeks", 3 to "2 to 4 weeks", 2 to "5 to 8 weeks", 1 to "2 to 4 months", 0 to "longer ago or never").forEach { (i, w) ->
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                Box(Modifier.size(12.dp).background(c.accent.copy(alpha = SHADES[i])))
                Text(w, style = MaterialTheme.typography.bodySmall, color = c.muted)
            }
        }
        Text("Thick edge: waiting", style = MaterialTheme.typography.bodySmall, color = c.muted)
    }
}

/** MACHINES' session state as a dot only (admin; a 403 hides it). Start / Stop stay on the Overview Code card. */
@Composable
private fun CcDot(container: AppContainer, machine: String, session: String) {
    val api = remember(container) { MachinesApi(container.api) }
    var state by remember(machine, session) { mutableStateOf("checking") }
    LaunchedEffect(machine, session) {
        state = try {
            when (api.sessions(machine).running[session]) { true -> "running"; null -> "missing"; else -> "stopped" }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            if ((e as? ApiException)?.status == 403) "hidden" else "error"
        }
    }
    if (state == "hidden") return
    val c = MaterialTheme.colorScheme
    Box(Modifier.size(7.dp).clip(CircleShape).background(when (state) {
        "running" -> c.success
        "error" -> c.error
        "checking" -> c.warn
        else -> c.muted
    }))
}

/** Edit the card's TLDR / size (the owner's text stays until cleared or Refresh summary). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun CardSummarySheet(api: ProjectCardsApi, p: BoardProject, onDismiss: () -> Unit, onDone: (String) -> Unit) {
    val s = p.code?.summary ?: CardSummary()
    var tldr by remember(p.id) { mutableStateOf(s.tldr) }
    var size by remember(p.id) { mutableStateOf(s.size) }
    var reason by remember(p.id) { mutableStateOf(s.sizeReason) }
    var moved by remember(p.id) { mutableStateOf("") }
    var priority by remember(p.id) { mutableStateOf(p.priority) }
    var target by remember(p.id) { mutableStateOf(p.target) }
    var waiting by remember(p.id) { mutableStateOf(p.waiting?.text.orEmpty()) }
    var picture by remember(p.id) { mutableStateOf(p.picture?.id.orEmpty()) }
    // unsaved values survive closing the sheet, until Save
    val context = androidx.compose.ui.platform.LocalContext.current
    val drafts = remember(context) { dev.outis.app.feature.chat.composer.ComposerStore(context) }
    val draftKey = "project:${p.id}:card"
    var draftRead by remember(p.id) { mutableStateOf(false) }
    var saved by remember(p.id) { mutableStateOf(false) }
    val was = remember(p.id) { listOf(tldr, size, reason, priority, target, waiting, picture) }
    val now = listOf(tldr, size, reason, priority, target, waiting, picture)
    LaunchedEffect(p.id) {
        val kept = attempt { dev.outis.app.core.network.OutisJson.decodeFromString<List<String?>>(drafts.draft(draftKey)) }.getOrNull()
        if (kept?.size == was.size && now == was) {
            kept[0]?.let { tldr = it }; kept[1]?.let { size = it }; kept[2]?.let { reason = it }; kept[3]?.let { priority = it }
            kept[4]?.let { target = it }; kept[5]?.let { waiting = it }; kept[6]?.let { picture = it }
        }
        draftRead = true
    }
    LaunchedEffect(now, draftRead, saved) {
        if (!draftRead) return@LaunchedEffect
        val changed = now.mapIndexed { i, v -> v.takeIf { it != was[i] } }
        val text = if (saved || changed.all { it == null }) "" else dev.outis.app.core.network.OutisJson.encodeToString(changed)
        kotlinx.coroutines.withContext(kotlinx.coroutines.NonCancellable) { drafts.setDraft(draftKey, text) }
    }
    var pickPicture by remember { mutableStateOf(false) }
    var pickTarget by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    fun run(block: suspend () -> String) {
        busy = true
        scope.launch {
            try { onDone(block()) } catch (e: Exception) { error = e.userText("Not saved") } finally { busy = false }
        }
    }
    if (pickTarget) dev.outis.app.feature.tasks.DatePick(
        attempt { java.time.LocalDate.parse(target) }.getOrDefault(java.time.LocalDate.now()), onDismiss = { pickTarget = false },
    ) { d -> pickTarget = false; target = d.toString() }
    if (pickPicture) dev.outis.app.feature.notes.GalleryPickerSheet(remember { dev.outis.app.feature.notes.NotesApi(api.api) },
        onDismiss = { pickPicture = false }, title = "Card picture", imagesOnly = true) { g -> pickPicture = false; picture = g.id }
    OutisSheet(onDismiss = onDismiss, title = p.name, icon = OutisIcons.SquarePen, subtitle = "Summary, size, dates and progress") {
        Column(Modifier.padding(Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            OutisTextField(tldr, { tldr = it.take(400) }, Modifier.fillMaxWidth(), label = "Summary",
                placeholder = "What it is and where it stands", singleLine = false, minLines = 3)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                (listOf("") + ProjectCardsLogic.SIZE_WORDS.keys).forEach { k ->
                    Pill(if (k.isEmpty()) "No size" else k, selected = size == k, onClick = { size = k })
                }
            }
            OutisTextField(reason, { reason = it.take(500) }, Modifier.fillMaxWidth(), label = "Why this size",
                supportingText = ProjectCardsLogic.SIZE_WORDS[size])
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                ProjectCardsLogic.PRIORITIES.forEach { k ->
                    Pill(if (k == "none") "No priority" else k.replaceFirstChar { it.uppercase() }, selected = priority == k, onClick = { priority = k })
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
                GhostButton(if (target.isEmpty()) "Target date" else "Target ${ForgeText.day(target)}", { pickTarget = true }, icon = OutisIcons.Calendar)
                if (target.isNotEmpty()) GhostButton("No date", { target = "" })
            }
            OutisTextField(waiting, { waiting = it.take(500) }, Modifier.fillMaxWidth(), label = "Waiting on", placeholder = "Who or what; empty = nothing")
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
                val known = p.picture?.takeIf { it.id == picture }
                if (picture.isNotEmpty()) ProjectPic(api.api, "/api/vault/gallery/image/$picture?thumb=1", known?.width, known?.height, PicBox.CARD)
                GhostButton(if (picture.isEmpty()) "Add picture" else "Change picture", { pickPicture = true }, icon = OutisIcons.Image)
                if (picture.isNotEmpty()) GhostButton("Remove", { picture = "" })
            }
            Text("Your summary stays until you clear it or ask the agent.", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.muted)
            error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
                GhostButton("Refresh summary", { run { api.refresh(p.id); "Asked the agent to rewrite the summary." } },
                    icon = OutisIcons.Sparkles, enabled = !busy)
                Spacer(Modifier.weight(1f))
                PrimaryButton("Save", { run { api.saveSummary(p.id, tldr, size, reason); api.saveMarks(p, priority, target, waiting, picture); drafts.setDraft(draftKey, ""); saved = true; "Saved." } }, loading = busy)
            }
            OutisTextField(moved, { moved = it.take(500) }, Modifier.fillMaxWidth(), label = "What moved on (optional)",
                supportingText = ProjectCardsLogic.progressLine(p.progress).ifEmpty { "No progress marked yet" })
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
                GhostButton("Mark progress today", { run { api.markProgress(p.id, moved); "Progress marked." } }, icon = OutisIcons.TrendingUp, enabled = !busy)
                if (p.progress != null) GhostButton("Take the last one back", { run { api.markProgress(p.id, null); "Last mark taken back." } }, enabled = !busy)
            }
        }
    }
}
