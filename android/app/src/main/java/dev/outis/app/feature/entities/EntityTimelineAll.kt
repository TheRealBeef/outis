package dev.outis.app.feature.entities

import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.userText
import dev.outis.app.core.platform.events.LiveRefresh
import dev.outis.app.core.platform.events.OnLive
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.timeline.ComingUp
import dev.outis.app.feature.timeline.TimelineAllFilter
import dev.outis.app.feature.timeline.TimelineApi
import dev.outis.app.feature.timeline.TimelineEntry
import dev.outis.app.feature.timeline.TimelineLogic
import kotlinx.coroutines.launch

/** Entities arg that opens the all-entities Timeline view. */
internal const val TIMELINE_ARG = "timeline"

/** The all-entities Timeline view's sections and rows (pure; JVM-tested). Web: static/js/entities/timelineAll.js. */
internal object TimelineAllLogic {
    const val ENTRIES = "Entries"
    const val GOALS = "Goals and deadlines"
    const val UNDATED = "Undated"

    /** Open goals and deadlines first, then by year in the server's order (newest first); an entry once. */
    fun sections(entries: List<TimelineEntry>): List<TimelineLogic.Group> {
        val (goals, rest) = entries.partition { it.open }
        val out = mutableListOf<TimelineLogic.Group>()
        if (goals.isNotEmpty()) out += TimelineLogic.Group(GOALS, goals)
        val years = LinkedHashMap<String, MutableList<TimelineEntry>>()
        rest.forEach { e -> years.getOrPut(e.year.ifBlank { UNDATED }) { mutableListOf() } += e }
        years.remove(UNDATED)?.let { years[UNDATED] = it }
        years.forEach { (y, list) -> out += TimelineLogic.Group(y, list) }
        return out
    }

    /** "Anna · Person · by 2027 · from a chat". */
    fun subtitle(e: TimelineEntry): String = listOfNotNull(
        e.subject?.title?.ifBlank { null },
        e.subject?.entityKind?.ifBlank { null }?.let { EntityKind.one(it) },
        TimelineLogic.subtitle(e).ifBlank { null },
    ).joinToString(" · ")

    /** The entity a row opens. */
    fun entityId(e: TimelineEntry): String? = e.subject?.takeIf { it.type == "entity" }?.id?.ifBlank { null }

    fun more(shown: Int, total: Int): Boolean = shown < total
}

/**
 * Entities > Timeline (beside Map): every entity's entries on one dated list, entry kind and entity kind as filters
 * (two labelled rows, apart from the views). A row opens its entity, whose detail carries the Timeline card.
 */
@Composable
internal fun EntityTimelineAllScreen(api: TimelineApi, onBack: () -> Unit, onOpenEntity: (String) -> Unit) {
    var kind by rememberSaveable { mutableStateOf<String?>(null) }
    var entityKind by rememberSaveable { mutableStateOf<String?>(null) }
    var entries by remember { mutableStateOf<List<TimelineEntry>?>(null) }
    var total by remember { mutableIntStateOf(0) }
    var error by remember { mutableStateOf<String?>(null) }
    var loadingMore by remember { mutableStateOf(false) }
    var reload by remember { mutableIntStateOf(0) }
    val scope = rememberCoroutineScope()
    val filter = TimelineAllFilter(kind, entityKind)

    LaunchedEffect(filter, reload) {
        attempt { api.entries(filter) }
            .onSuccess { entries = it.entries; total = it.total; error = null }
            .onFailure { error = "Couldn't load the timeline. " + it.userText() }
    }
    OnLive(LiveRefresh.TIMELINE, LiveRefresh.ENTITIES, busy = { loadingMore }) { reload++ }

    fun loadMore() {
        val have = entries ?: return
        loadingMore = true
        scope.launch {
            attempt { api.entries(filter, offset = have.size) }
                .onSuccess { entries = ComingUp.merge(have, it.entries); total = it.total }
                .onFailure { error = "Couldn't load more. " + it.userText() }
            loadingMore = false
        }
    }

    Scaffold(
        topBar = { OutisTopBar("Timeline", onBack = onBack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        val list = entries
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            item("filters") {
                PillRow {
                    Text(TimelineAllLogic.ENTRIES, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    TimelineLogic.KINDS.forEach { (id, label) ->
                        Pill(label, selected = kind == id, onClick = { kind = if (kind == id) null else id })
                    }
                }
                PillRow {
                    Text(EntityNav.KINDS, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    EntityKind.entries.forEach { k ->
                        Pill(k.label, selected = entityKind == k.id, onClick = { entityKind = if (entityKind == k.id) null else k.id })
                    }
                }
            }
            when {
                list == null && error == null -> item("loading") { LoadingState(label = "Loading timeline") }
                list == null -> item("error") { ErrorState(error.orEmpty(), onRetry = { reload++ }) }
                else -> {
                    error?.let { item("error") { ErrorState(it, onRetry = { reload++ }) } }
                    if (list.isEmpty()) item("empty") {
                        EmptyState(if (kind != null || entityKind != null) "Nothing matches." else "No dated entries yet.",
                            body = if (kind == null && entityKind == null) "Dates added to an entity's Timeline show here." else null,
                            icon = OutisIcons.Milestone)
                    }
                    TimelineAllLogic.sections(list).forEach { g ->
                        item("h:" + g.title) { SectionHeader(g.title, count = g.entries.size) }
                        cardItems(g.entries, key = { g.title + ":" + it.id + ":" + it.subject?.id }) { e ->
                            val id = TimelineAllLogic.entityId(e)
                            ListRow(
                                TimelineLogic.title(e),
                                subtitle = TimelineAllLogic.subtitle(e),
                                icon = kindIcon(e.subject?.entityKind.orEmpty()),
                                iconTint = MaterialTheme.colorScheme.muted,
                                trailing = if (e.overdue) ({ Badge("Overdue", tone = BadgeTone.Error) }) else null,
                                chevron = id != null,
                                onClick = id?.let { { onOpenEntity(it) } },
                            )
                        }
                    }
                    if (TimelineAllLogic.more(list.size, total)) item("more") {
                        Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) {
                            GhostButton("Show more", onClick = ::loadMore, small = true, loading = loadingMore, enabled = !loadingMore)
                        }
                    }
                }
            }
        }
    }
}
