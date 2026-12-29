package dev.outis.app.feature.projects

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.CircularProgressIndicator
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
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.NameDialog
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import dev.outis.app.feature.chat.render.PicturePager
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.time.Instant
import java.time.LocalDate
import java.time.temporal.ChronoUnit


@Serializable
data class GlancePhoto(val id: String = "", val url: String = "", val title: String = "", val width: Int? = null, val height: Int? = null, val day: String = "")

/** `GET /api/projects/{pid}/glance`; [photos]: the newest, without the card picture. */
@Serializable
data class ProjectGlance(val tasks: CardCount = CardCount(), val next: CardNext? = null, val stale: Boolean = false,
                         val activity: List<Int> = emptyList(), val progress: List<Int> = emptyList(), val album: String = "",
                         val photos: List<GlancePhoto> = emptyList(), @SerialName("photos_total") val photosTotal: Int = 0)

/** Words of the Overview top (web glance.js). */
object GlanceText {
    fun isOpen(p: Project): Boolean = p.isActive && p.boardStatus in setOf("active", "paused")
    private fun days(n: Long) = "$n day${if (n == 1L) "" else "s"}"

    fun tasksLeft(open: Int): String = if (open > 0) "$open left" else "All done"

    /** "" = nothing happened in these weeks. */
    fun weeks(g: ProjectGlance): String {
        if ((g.activity + g.progress).none { it > 0 }) return ""
        val moved = g.progress.count { it > 0 }
        return "Last ${g.activity.size} weeks, ${if (moved > 0) "$moved with progress" else "none with progress"}"
    }

    /** Days to the target date, below 0 = late; null = no target, or not active or paused. */
    fun daysLeft(p: Project, today: LocalDate = LocalDate.now()): Long? =
        if (!isOpen(p)) null else attempt { ChronoUnit.DAYS.between(today, LocalDate.parse(p.target)) }.getOrNull()

    fun targetWords(left: Long): String = if (left < 0) "${days(-left)} late" else if (left > 0) "${days(left)} left" else "Due today"

    /** "4 days ago: note" / "" when never marked. */
    fun progress(p: Project, now: Instant = Instant.now()): String {
        val at = ProjectCardsLogic.updated(p.progress?.at, now).ifEmpty { return "" }
        return at + p.progress?.note.orEmpty().let { if (it.isBlank()) "" else ": $it" }
    }

    /** Full-size (url, name): the project's picture, then its photos. */
    fun pictures(p: Project, g: ProjectGlance?): List<Pair<String, String>> =
        (listOfNotNull(p.picture?.let { it.url to p.name }) + g?.photos.orEmpty().map { it.url to it.title }).map { (u, n) -> u.replace("?thumb=1", "") to n }
}

/** Top of the Overview: picture, summary, tasks, weeks, target, last progress. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ProjectGlanceTop(api: OutisApi, p: Project, summary: String, g: ProjectGlance?, error: String?, readOnly: Boolean, onRetry: () -> Unit,
                              onMark: (String) -> Unit) {
    val c = MaterialTheme.colorScheme
    var shown by remember(p.id) { mutableStateOf(false) }
    var marking by remember(p.id) { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(Space.md)) {
        p.picture?.let { ProjectPic(api, it.url, it.width, it.height, PicBox.PAGE, description = "Picture of ${p.name}", onClick = { shown = true }) }
        if (summary.isNotBlank()) Text(summary, style = MaterialTheme.typography.bodyMedium)
        val left = GlanceText.daysLeft(p)
        val done = g?.tasks?.done ?: 0
        val total = done + (g?.tasks?.open ?: 0)
        val weeks = g?.let(GlanceText::weeks).orEmpty()
        if (total > 0 || weeks.isNotEmpty() || left != null) FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.lg), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            if (total > 0) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                Box(Modifier.clearAndSetSemantics { }, contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(progress = { done.toFloat() / total }, Modifier.size(48.dp), color = c.success, trackColor = c.surfaceVariant)
                    Text("${done * 100 / total}%", style = MaterialTheme.typography.labelSmall)
                }
                Words(GlanceText.tasksLeft(total - done), "$done of $total tasks done")
            }
            if (weeks.isNotEmpty()) Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                WeekBars(g!!.activity, g.progress, Modifier.size(168.dp, 32.dp))
                Text(weeks, style = MaterialTheme.typography.bodySmall, color = c.muted)
            }
            if (left != null) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                Icon(OutisIcons.CalendarRange, null, Modifier.size(20.dp), tint = c.muted)
                Words(GlanceText.targetWords(left), "Target ${DateText.isoDate(p.target)}", late = left < 0)
            }
        }
        if (g == null && error != null) Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Couldn't load tasks and activity. $error", Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = c.error)
            LinkButton("Retry", onRetry)
        }
        Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            val progress = GlanceText.progress(p)
            if (progress.isNotEmpty() || !readOnly) Fact("Last progress",
                if (readOnly) Modifier else Modifier.clickable(onClickLabel = "Mark progress") { marking = true }.padding(vertical = Space.xs)) {
                Icon(OutisIcons.TrendingUp, null, Modifier.size(14.dp), tint = c.muted)
                Text(progress.ifEmpty { "Mark progress" }, style = MaterialTheme.typography.bodyMedium, color = if (g?.stale == true && progress.isNotEmpty()) c.warn else c.onSurface)
            }
        }
    }
    if (shown) PicturePager(api, GlanceText.pictures(p, g), 0) { shown = false }
    if (marking) NameDialog("Mark progress", label = "What moved on (optional)", placeholder = "e.g. Frame welded", confirm = "Mark progress", allowEmpty = true, maxLength = 500,
        text = p.progress?.let { "Last: " + listOf(DateText.isoDate(it.at), it.note).filter(String::isNotBlank).joinToString(", ") }
            ?: "Mark when the project itself moved on. Talk and tidying tasks only count as activity.",
        onDismiss = { marking = false }) { note -> marking = false; onMark(note) }
}

@Composable
private fun Words(head: String, sub: String, late: Boolean = false) {
    val c = MaterialTheme.colorScheme
    Column {
        Text(head, style = MaterialTheme.typography.titleSmall, color = if (late) c.error else c.onSurface)
        Text(sub, style = MaterialTheme.typography.bodySmall, color = c.muted)
    }
}

@Composable
private fun Fact(label: String, modifier: Modifier = Modifier, value: @Composable () -> Unit) {
    Row(modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        Text(label, Modifier.width(96.dp), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        value()
    }
}
