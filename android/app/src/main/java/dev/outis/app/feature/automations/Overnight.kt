package dev.outis.app.feature.automations

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.CoroutineScope
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.time.Instant

/** Overnight queue job (`GET /api/overnight`, src/overnight/store.py). */
@Serializable
data class OvernightJob(
    val id: String,
    val kind: String = "",
    val title: String = "",
    val state: String = "queued",
    val priority: Int = 5,
    @SerialName("created_by") val createdBy: String = "system",
    val progress: OvernightProgress = OvernightProgress(),
    val note: String = "",
    val error: String = "",
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("finished_at") val finishedAt: String? = null,
)

@Serializable
data class OvernightProgress(val done: Int = 0, val total: Int? = null, val note: String = "")

/** An overnight automation due before the window ends, not queued yet. */
@Serializable
data class OvernightPlanned(
    @SerialName("automation_id") val automationId: String,
    val title: String = "",
    @SerialName("joins_at") val joinsAt: String? = null,
)

@Serializable
data class OvernightWindow(val from: String = "", val to: String = "")

@Serializable
data class OvernightStatus(
    val waiting: String = "",
    val enabled: Boolean = true,
    @SerialName("idle_minutes") val idleMinutes: Int = 15,
    val window: OvernightWindow? = null,
)

@Serializable
data class OvernightKind(val kind: String, val label: String = "")

@Serializable
data class OvernightState(
    val jobs: List<OvernightJob> = emptyList(),
    val finished: List<OvernightJob> = emptyList(),
    val planned: List<OvernightPlanned> = emptyList(),
    val paused: Boolean = false,
    val status: OvernightStatus = OvernightStatus(),
    val kinds: List<OvernightKind> = emptyList(),
)

/** Reading-list link (`GET /api/overnight/podcast`, src/overnight/podcast.py). */
@Serializable
data class PodcastItem(val id: String, val url: String = "", val title: String = "", val state: String = "new", val error: String = "")

@Serializable
data class PodcastList(val items: List<PodcastItem> = emptyList(), @SerialName("feed_url") val feedUrl: String = "")

/** Texts of the overnight section (web automations/overnightQueue.js). */
object OvernightText {
    private val STATE = mapOf("queued" to "Queued", "running" to "Running", "paused" to "Paused", "done" to "Done",
        "failed" to "Failed", "cancelled" to "Cancelled")
    private val BY = mapOf("user" to "you", "automation" to "an automation", "agent" to "the agent", "system" to "Outis")
    private val ITEM = mapOf("new" to "Waiting", "ready" to "Episode ready", "failed" to "Failed")

    fun parse(text: String): OvernightState = OutisJson.decodeFromString(OvernightState.serializer(), text)
    fun parsePodcast(text: String): PodcastList = OutisJson.decodeFromString(PodcastList.serializer(), text)

    fun state(s: String): String = STATE[s] ?: s
    fun item(s: String): String = ITEM[s] ?: s

    /** `headLine`: what the queue waits for, its window and idle rule. */
    fun head(d: OvernightState): String {
        val running = d.jobs.firstOrNull { it.state == "running" }
        val st = d.status
        val win = st.window?.let { "Window ${it.from} to ${it.to}" } ?: "No window: any idle time"
        val line = when {
            !st.enabled -> "The overnight queue is off (Settings > Automations)."
            d.paused -> "Paused."
            running != null -> "Running: ${running.title}."
            st.waiting.isNotBlank() -> st.waiting
            d.jobs.isNotEmpty() -> "Starts the next job now."
            else -> ""
        }
        return (if (line.isNotEmpty()) "$line " else "") + "$win; starts after ${st.idleMinutes} idle min, stops when you come back."
    }

    /** `jobMeta`: kind, progress, priority, who added it, when. */
    fun meta(j: OvernightJob, kinds: List<OvernightKind>, now: Instant): String = buildList {
        val kind = kinds.firstOrNull { it.kind == j.kind }?.label ?: if (j.kind == "automation_run") "Automation" else j.kind
        if (kind != j.title) add(kind)
        j.progress.total?.takeIf { it > 0 }?.let { add("${j.progress.done} of $it") }
        if (j.priority != 5) add("priority ${j.priority}")
        add("added by ${BY[j.createdBy] ?: j.createdBy}")
        val at = j.finishedAt ?: j.createdAt
        at?.let { AutomationLogic.relTime(it, now) }?.let { add(if (j.finishedAt != null) it else "added $it") }
    }.joinToString(" · ")

    /** The line under a job: failure, why it waits, or what it did. */
    fun note(j: OvernightJob): String = when {
        j.state == "failed" -> j.error
        j.note.isNotBlank() -> j.note
        j.state == "done" || j.state == "running" -> j.progress.note
        else -> ""
    }

    /** New order of open job ids with ``id`` moved one up (-1) or down (1); null at an end. */
    fun moved(jobs: List<OvernightJob>, id: String, delta: Int): List<String>? {
        val ids = jobs.map { it.id }.toMutableList()
        val at = ids.indexOf(id)
        val to = at + delta
        if (at < 0 || to !in ids.indices) return null
        ids.removeAt(at); ids.add(to, id)
        return ids
    }
}

/** Overnight queue section at the top of the Queue tab: header, tonight (jobs + planned automations), finished,
 * reading list. Rows open an action sheet (Up / Down / Pause or Resume / Cancel). */
internal fun LazyListScope.overnightItems(
    d: OvernightState?, podcast: PodcastList?, now: Instant,
    onJob: (OvernightJob) -> Unit, onPauseAll: (Boolean) -> Unit, onAddLink: () -> Unit, onFeed: () -> Unit,
    onItem: (PodcastItem) -> Unit,
) {
    if (d == null) return
    item { SectionHeader("Overnight queue", count = d.jobs.size + d.planned.size) }
    item {
        Text(OvernightText.head(d), Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
    }
    item {
        PillRow {
            if (d.paused) Pill("Resume overnight queue", icon = OutisIcons.Send, onClick = { onPauseAll(false) })
            else Pill("Pause overnight queue", icon = OutisIcons.Pause, onClick = { onPauseAll(true) })
            Pill("Add a link…", onClick = onAddLink)
            if (podcast?.feedUrl?.isNotBlank() == true) Pill("Podcast feed…", onClick = onFeed)
        }
    }
    cardItems(d.jobs, key = { "o:" + it.id }) { j ->
        ListRow(
            title = j.title,
            subtitle = listOf(OvernightText.meta(j, d.kinds, now), OvernightText.note(j)).filter { it.isNotBlank() }.joinToString("\n"),
            divider = true,
            onClick = { onJob(j) },
            onLongClick = { onJob(j) },
            trailing = { Badge(OvernightText.state(j.state), tone = if (j.state == "running") BadgeTone.Accent else BadgeTone.Neutral) },
        )
    }
    cardItems(d.planned, key = { "p:" + it.automationId }) { p ->
        ListRow(title = p.title, subtitle = "Automation · joins " + (p.joinsAt?.let { AutomationLogic.relTime(it, now) } ?: "tonight"),
            divider = true, trailing = { Badge("Planned", tone = BadgeTone.Neutral) })
    }
    val done = d.finished.take(10)
    if (done.isNotEmpty()) {
        item { SectionHeader("Overnight: finished", count = done.size) }
        cardItems(done, key = { "of:" + it.id }) { j ->
            ListRow(title = j.title,
                subtitle = listOf(OvernightText.meta(j, d.kinds, now), OvernightText.note(j)).filter { it.isNotBlank() }.joinToString("\n"),
                divider = true,
                trailing = { Badge(OvernightText.state(j.state), tone = if (j.state == "failed") BadgeTone.Error else BadgeTone.Neutral) })
        }
    }
    val links = podcast?.items.orEmpty().take(30)
    if (links.isNotEmpty()) {
        item { SectionHeader("Reading list", count = podcast?.items?.size ?: 0) }
        cardItems(links, key = { "pl:" + it.id }) { it2 ->
            ListRow(title = it2.title.ifBlank { it2.url }, subtitle = listOf(it2.url, it2.error).filter { it.isNotBlank() }.joinToString("\n"),
                divider = true, onClick = { onItem(it2) }, onLongClick = { onItem(it2) },
                trailing = { Badge(OvernightText.item(it2.state), tone = if (it2.state == "failed") BadgeTone.Error else BadgeTone.Neutral) })
        }
    }
    item { SectionHeader("Chat queue") }
}

/** Sheets of the overnight section (job actions, add a link, feed address, remove a link). */
@Composable
internal fun OvernightSheets(
    api: AutomationsApi, scope: CoroutineScope, snackbar: SnackbarHostState, jobs: List<OvernightJob>,
    jobFor: OvernightJob?, onJobDone: () -> Unit, addLink: Boolean, onAddDone: () -> Unit,
    feed: String?, onFeedDone: () -> Unit, itemFor: PodcastItem?, onItemDone: () -> Unit, reload: () -> Unit,
) {
    fun act(block: suspend () -> Unit) = scope.tryLaunch(snackbar) { block(); reload() }
    jobFor?.let { j ->
        ActionSheet(j.title, buildList {
            OvernightText.moved(jobs, j.id, -1)?.let { add(SheetAction("Move up") { act { api.moveOvernight(j.id, -1) } }) }
            OvernightText.moved(jobs, j.id, 1)?.let { add(SheetAction("Move down") { act { api.moveOvernight(j.id, 1) } }) }
            if (j.state == "paused") add(SheetAction("Resume") { act { api.overnightJob(j.id, "resume") } })
            else add(SheetAction("Pause", OutisIcons.Pause) { act { api.overnightJob(j.id, "pause") } })
            add(SheetAction("Cancel", danger = true) { act { api.overnightJob(j.id, "cancel") } })
        }, onDismiss = onJobDone)
    }
    if (addLink) {
        var url by remember { mutableStateOf("") }
        OutisSheet(onDismiss = onAddDone, title = "Add to the reading list") {
            OutisTextField(url, { url = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter), label = "Link (https://…)")
            Row(Modifier.padding(Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                PrimaryButton("Add", small = true, onClick = { act { api.addPodcastLink(url.trim()); onAddDone() } })
                GhostButton("Cancel", small = true, onClick = onAddDone)
            }
        }
    }
    feed?.let { address ->
        val clip = LocalClipboardManager.current
        ActionSheet("Podcast feed: subscribe in your podcast app", listOf(
            SheetAction("Copy feed address") { clip.setText(AnnotatedString(address)) },
            SheetAction("New address (the old one stops working)", danger = true) { act { api.rotatePodcastFeed() } },
        ), onDismiss = onFeedDone)
    }
    itemFor?.let { it2 ->
        ActionSheet(it2.title.ifBlank { it2.url }, listOf(
            SheetAction("Remove", danger = true) { act { api.removePodcastLink(it2.id) } },
        ), onDismiss = onItemDone)
    }
}
