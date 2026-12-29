package dev.outis.app.feature.timeline

import dev.outis.app.core.ui.attempt
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import dev.outis.app.core.network.userText
import dev.outis.app.core.platform.events.LiveRefresh
import dev.outis.app.core.platform.events.OnLive
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSwitch
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.runAction
import dev.outis.app.feature.research.ChoicePicker
import dev.outis.app.feature.shell.FeatureContext

/**
 * The Timeline of one subject (`entity` | `project` | `page`): open goals and deadlines, then events and changes
 * by year, then the Tasks / Calendar roll-ups. Add, edit, Confirm, Mark met / missed and Remove on stored
 * entries; derived ones open their home. Reloads on the `timeline` ping.
 */
@Composable
fun TimelineCard(ctx: FeatureContext, type: String, id: String, modifier: Modifier = Modifier, readOnly: Boolean = false,
                 title: String = "Timeline", without: String = "") {
    val api = remember(ctx.container) { TimelineApi(ctx.container.api) }
    val scope = rememberCoroutineScope()
    var data by remember(type, id) { mutableStateOf<TimelineData?>(null) }
    var error by remember(type, id) { mutableStateOf<String?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    var hideHistory by rememberSaveable(type, id) { mutableStateOf(false) }
    var picked by remember { mutableStateOf<TimelineEntry?>(null) }
    var editing by remember { mutableStateOf<TimelineEntry?>(null) }
    var adding by remember { mutableStateOf(false) }
    var open by rememberSaveable(type, id) { mutableStateOf(setOf<String>()) }

    LaunchedEffect(type, id, reload) {
        attempt { api.read(type, id) }
            .onSuccess { d -> data = if (without.isEmpty()) d else d.copy(entries = d.entries.filter { it.basis != without }); error = null }
            .onFailure { error = "Couldn't load the timeline. " + it.userText() }
    }
    OnLive(LiveRefresh.TIMELINE, busy = { adding || editing != null }) { reload++ }

    fun act(block: suspend () -> Unit) {
        scope.runAction({ error = it }) { block(); reload++ }
    }

    val d = data
    val writable = !readOnly && d?.subject?.writable == true
    val hasHistory = d?.entries?.any { it.basis == "history" } == true
    CardGroup(
        title, modifier,
        count = d?.entries?.size?.takeIf { it > 0 },
        action = if (writable) { { GhostButton("Add", { adding = true }, icon = OutisIcons.Plus, small = true) } } else null,
    ) {
        val muted = MaterialTheme.colorScheme.muted
        when {
            d == null && error == null -> Text("Loading timeline…", Modifier.padding(Space.md), style = MaterialTheme.typography.bodySmall, color = muted)
            d == null -> Text(error.orEmpty(), Modifier.padding(Space.md), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            else -> {
                error?.let { Text(it, Modifier.padding(horizontal = Space.md, vertical = Space.xs), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error) }
                if (hasHistory) {
                    Row(Modifier.padding(horizontal = Space.md, vertical = Space.xs)) {
                        LinkButton(if (hideHistory) "Show recorded changes" else "Hide recorded changes", onClick = { hideHistory = !hideHistory })
                    }
                }
                val groups = TimelineLogic.groups(d.entries, hideHistory)
                if (groups.isEmpty() && d.rollups.isEmpty()) {
                    Text(if (writable) "Nothing dated yet. Add an event, a goal or a deadline." else "Nothing dated yet.",
                        Modifier.padding(Space.md), style = MaterialTheme.typography.bodySmall, color = muted)
                }
                groups.forEach { g ->
                    Text(g.title, Modifier.padding(start = Space.md, end = Space.md, top = Space.sm), style = MaterialTheme.typography.labelMedium, color = muted)
                    g.entries.forEach { e ->
                        val target = TimelineLogic.target(e)
                        val tappable = e.editable && e.origin != "derived" || target != null
                        ListRow(
                            title = TimelineLogic.title(e),
                            modifier = if (e.confirmed) Modifier else Modifier.alpha(0.7f),
                            subtitle = TimelineLogic.subtitle(e).ifBlank { null },
                            icon = when {
                                !e.confirmed -> OutisIcons.Unconfirmed
                                e.hasStatus -> if (e.open) OutisIcons.Goal else OutisIcons.Done
                                else -> null
                            },
                            chevron = tappable,
                            onClick = if (tappable) ({ picked = e }) else null,
                        )
                    }
                }
                d.rollups.forEach { r ->
                    val expanded = r.key in open
                    ListRow(
                        title = r.label,
                        subtitle = TimelineLogic.rollupLine(r),
                        icon = if (r.key == "calendar") OutisIcons.Calendar else OutisIcons.Tasks,
                        trailing = { Text(if (expanded) "Hide" else "Show", style = MaterialTheme.typography.labelMedium, color = muted) },
                        onClick = { open = if (expanded) open - r.key else open + r.key },
                    )
                    if (expanded) r.items.forEach { it2 ->
                        ListRow(
                            title = it2.title.ifBlank { "Untitled" },
                            subtitle = listOfNotNull(TimelineLogic.dueText(it2.due), it2.repeat, "overdue".takeIf { it2.overdue }).joinToString(" · ").ifBlank { null },
                            modifier = Modifier.padding(start = Space.lg),
                            chevron = true,
                            onClick = { TimelineLogic.rollupTarget(r, it2).let { (k, a) -> ctx.openFeature(k, a) } },
                        )
                    }
                }
            }
        }
    }

    picked?.let { e ->
        val target = TimelineLogic.target(e)
        val own = e.editable && e.origin != "derived" && writable
        val actions = buildList {
            if (target != null) add(SheetAction("Open", OutisIcons.ExternalLink) { picked = null; ctx.openFeature(target.first, target.second) })
            if (own && !e.confirmed && e.origin == "stored") add(SheetAction("Confirm", OutisIcons.Check) { picked = null; act { api.confirm(e.id) } })
            if (own && e.hasStatus) TimelineLogic.STATUSES.filter { it.first != (e.status ?: "open") }.forEach { (s, label) ->
                add(SheetAction(if (s == "open") "Reopen" else "Mark $label".lowercase().replaceFirstChar { it.uppercase() }, if (s == "open") OutisIcons.Undo else OutisIcons.Check) {
                    picked = null; act { api.setStatus(e.id, s) }
                })
            }
            if (own && e.origin == "stored") add(SheetAction("Edit", OutisIcons.Edit) { picked = null; editing = e })
            if (own && e.origin == "stored") add(SheetAction("Remove", OutisIcons.Trash, danger = true) { picked = null; act { api.remove(e.id) } })
        }
        ActionSheet(TimelineLogic.title(e), actions, onDismiss = { picked = null }, header = {
            Text(TimelineLogic.subtitle(e), Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        })
    }
    if (adding) TimelineEntrySheet(null, onDismiss = { adding = false }) { draft -> adding = false; act { api.add(type, id, draft) } }
    editing?.let { e -> TimelineEntrySheet(e, onDismiss = { editing = null }) { draft -> editing = null; act { api.update(e.id, draft) } } }
}

/** Add / edit form: kind, on / by / from / until, a fuzzy date (year, quarter, month or day), an optional end for On / From, approximate, text. */
@Composable
internal fun TimelineEntrySheet(e: TimelineEntry?, onDismiss: () -> Unit, onSave: (TimelineDraft) -> Unit) {
    var kind by rememberSaveable { mutableStateOf(e?.kind ?: "event") }
    var rel by rememberSaveable { mutableStateOf(e?.rel ?: "at") }
    var whenText by rememberSaveable { mutableStateOf(e?.whenText.orEmpty()) }
    var end by rememberSaveable { mutableStateOf(e?.end.orEmpty()) }
    var approx by rememberSaveable { mutableStateOf(e?.approx ?: false) }
    var text by rememberSaveable { mutableStateOf(e?.text.orEmpty()) }
    val span = TimelineLogic.spanRel(rel)
    val ok = TimelineLogic.validWhen(whenText) && (!span || TimelineLogic.validWhen(end, blankOk = true)) && text.isNotBlank()
    OutisSheet(onDismiss = onDismiss, title = if (e == null) "Add to the timeline" else "Edit timeline entry", closeButton = true) {
        Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                ChoicePicker("Kind", TimelineLogic.KINDS, kind, { kind = it }, Modifier.weight(1f))
                ChoicePicker("When", TimelineLogic.RELS, rel, { rel = it }, Modifier.weight(1f))
            }
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(whenText, { whenText = it }, Modifier.weight(1f), label = "Date", placeholder = "2027, 2026-Q3, 2026-06",
                    errorText = DATE_HINT.takeUnless { whenText.isBlank() || TimelineLogic.validWhen(whenText) })
                if (span) OutisTextField(end, { end = it }, Modifier.weight(1f), label = "To (optional)", placeholder = "2027, 2026-Q3, 2026-06",
                    errorText = DATE_HINT.takeUnless { TimelineLogic.validWhen(end, blankOk = true) })
            }
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text("Approximate", Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                OutisSwitch(approx, { approx = it })
            }
            OutisTextField(text, { text = it }, Modifier.fillMaxWidth(), label = "What", singleLine = false, minLines = 2)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Space.sm, Alignment.End)) {
                GhostButton("Cancel", onDismiss)
                PrimaryButton(if (e == null) "Add" else "Save", { onSave(TimelineDraft(kind, whenText.trim(), if (span) end.trim() else "", approx, rel, text.trim())) }, enabled = ok)
            }
        }
    }
}

/**
 * A memory's "True from / until" (atom meta `from:` / `until:`); `~` in front = approximate, both blank clears.
 * Loads the memory's one Timeline entry and saves through `/api/timeline`.
 */
@Composable
fun MemoryDatesFields(ctx: FeatureContext, memoryId: String) {
    val api = remember(ctx.container) { TimelineApi(ctx.container.api) }
    val scope = rememberCoroutineScope()
    var from by rememberSaveable(memoryId) { mutableStateOf("") }
    var until by rememberSaveable(memoryId) { mutableStateOf("") }
    var loaded by remember(memoryId) { mutableStateOf<Pair<String, String>?>(null) }
    var note by remember(memoryId) { mutableStateOf<String?>(null) }
    LaunchedEffect(memoryId) {
        attempt { api.read("memory", memoryId) }.onSuccess { d ->
            val f = TimelineLogic.memoryFields(d.entries.firstOrNull { it.id == "mem:$memoryId" })
            from = f.first; until = f.second; loaded = f
        }.onFailure { note = "Couldn't load the dates. " + it.userText() }
    }
    val ok = TimelineLogic.validFuzzy(from) && TimelineLogic.validFuzzy(until)
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            OutisTextField(from, { from = it; note = null }, Modifier.weight(1f), label = "True from", placeholder = "~2024-06",
                errorText = DATE_HINT.takeUnless { TimelineLogic.validFuzzy(from) })
            OutisTextField(until, { until = it; note = null }, Modifier.weight(1f), label = "True until", placeholder = "2026",
                errorText = DATE_HINT.takeUnless { TimelineLogic.validFuzzy(until) })
        }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            GhostButton("Save dates", {
                scope.runAction({ note = it }) {
                    api.setMemoryDates(memoryId, from, until)
                    loaded = from.trim() to until.trim(); note = "Dates saved."
                }
            }, enabled = ok && loaded != null && loaded != (from.trim() to until.trim()), small = true)
            note?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
        }
    }
}

private const val DATE_HINT = "YYYY, YYYY-Qn, YYYY-MM or YYYY-MM-DD"
