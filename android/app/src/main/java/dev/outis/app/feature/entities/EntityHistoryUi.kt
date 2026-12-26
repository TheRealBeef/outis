package dev.outis.app.feature.entities

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.FeatureContext

/** What a tapped source chip refers to: confirm / reject [key] (+ list [value]). */
internal data class SourceAsk(val title: String, val source: EntitySource, val key: String, val value: String? = null)

internal fun openSource(ctx: FeatureContext, link: String?): (() -> Unit)? = when (val t = EntityHistory.target(link)) {
    is SourceTarget.Chat -> { { ctx.openChat(t.id) } }
    is SourceTarget.Feature -> { { ctx.openFeature(t.key, t.arg) } }
    null -> null
}

/** Dashed outline: an unconfirmed value (the app's `{?claim?}` look: marked + "(unconfirmed)"). */
internal fun Modifier.dashedOutline(color: Color): Modifier = drawBehind {
    drawRoundRect(color, style = Stroke(1.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 3.dp.toPx()))),
        cornerRadius = CornerRadius(4.dp.toPx()))
}

/** Small source word ("you", "email", ...); dashed icon while unconfirmed. Nothing for legacy values. */
@Composable
internal fun SourceChip(p: EntitySource?, onTap: () -> Unit) {
    if (p == null) return
    Badge(EntityHistory.chipWord(p), Modifier.clickable(onClick = onTap), tone = BadgeTone.Neutral,
        icon = if (p.confirmed) null else OutisIcons.Unconfirmed)
}

/** A value line with its source chip; unconfirmed: dashed, "(unconfirmed)", Confirm and Not right. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun SourcedValue(value: String, p: EntitySource?, onTap: () -> Unit, onConfirm: () -> Unit, onReject: () -> Unit) {
    val c = MaterialTheme.colorScheme
    val unconfirmed = p != null && !p.confirmed
    Column {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
            Text(value, Modifier.then(if (unconfirmed) Modifier.dashedOutline(c.muted).padding(horizontal = Space.xs) else Modifier),
                style = MaterialTheme.typography.bodyMedium)
            if (unconfirmed) Text("(unconfirmed)", style = OutisText.meta, fontStyle = FontStyle.Italic, color = c.muted)
            SourceChip(p, onTap)
        }
        if (unconfirmed) UnconfirmedActions(onConfirm, onReject)
    }
}

@Composable
internal fun UnconfirmedActions(onConfirm: () -> Unit, onReject: () -> Unit) {
    Row(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
        LinkButton("Confirm", onClick = onConfirm)
        LinkButton("Not right", onClick = onReject, danger = true)
    }
}

/** A tapped chip: full label and date; Open when the app has the source; Confirm / Not right while unconfirmed. */
@Composable
internal fun SourceSheet(ask: SourceAsk, ctx: FeatureContext, onConfirm: () -> Unit, onReject: () -> Unit, onDismiss: () -> Unit) {
    val p = ask.source
    val open = openSource(ctx, p.link)
    val actions = buildList {
        if (open != null) add(SheetAction("Open", OutisIcons.ExternalLink) { onDismiss(); open() })
        if (!p.confirmed) add(SheetAction("Confirm", OutisIcons.Check) { onDismiss(); onConfirm() })
        if (!p.confirmed) add(SheetAction("Not right", OutisIcons.Cross, danger = true) { onDismiss(); onReject() })
    }
    dev.outis.app.core.ui.ActionSheet(ask.title, actions, onDismiss, header = {
        Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm)) {
            Text(EntityHistory.detail(p.label.ifBlank { EntityHistory.chipWord(p) }, p.at), style = MaterialTheme.typography.bodyMedium)
            if (!p.confirmed) Text("Not confirmed yet.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
    })
}

/** Since / until fields (YYYY, YYYY-MM or YYYY-MM-DD; blank = none). */
@Composable
internal fun RelationDateFields(since: String, until: String, onSince: (String) -> Unit, onUntil: (String) -> Unit) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        OutisTextField(since, onSince, Modifier.weight(1f), label = "Since", placeholder = "YYYY-MM-DD",
            errorText = DATE_ERROR.takeUnless { EntityHistory.validDate(since) })
        OutisTextField(until, onUntil, Modifier.weight(1f), label = "Until", placeholder = "YYYY-MM-DD",
            errorText = DATE_ERROR.takeUnless { EntityHistory.validDate(until) })
    }
}

/** Set / edit a relation's since / until. */
@Composable
internal fun RelationDatesDialog(r: EntityRelation, onDismiss: () -> Unit, onSave: (String, String) -> Unit) {
    var since by rememberSaveable(r.id) { mutableStateOf(r.since.orEmpty()) }
    var until by rememberSaveable(r.id) { mutableStateOf(r.until.orEmpty()) }
    val ok = EntityHistory.validDate(since) && EntityHistory.validDate(until)
    OutisDialog(
        onDismiss = onDismiss,
        title = "Dates: ${r.typeLabel} ${r.otherName}",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                RelationDateFields(since, until, { since = it }, { until = it })
                Text("A year, year-month or full date; blank clears it.", style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.muted)
            }
        },
        confirmButton = { PrimaryButton("Save", enabled = ok, small = true, onClick = { onDismiss(); onSave(since.trim(), until.trim()) }) },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}

/** "Possibly the same: A and B (same email)" with Merge (keeps [keepId]) and Not the same. */
@Composable
internal fun MergeSuggestionRow(m: EntityMergeSuggestion, keepId: String, modifier: Modifier, onMerge: () -> Unit, onNotSame: () -> Unit) {
    Column(modifier) {
        Banner(EntityHistory.mergeText(m), tone = BannerTone.Info, icon = OutisIcons.GitMerge)
        Row(Modifier.padding(top = Space.xxs), horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            LinkButton("Merge", onClick = onMerge)
            LinkButton("Not the same", onClick = onNotSame)
        }
    }
}

/** Entities sharing a phone / email / address / domain; tap opens the other one. */
@Composable
internal fun SharedDetailsCard(shared: List<EntityShared>, onOpen: (String) -> Unit) {
    if (shared.isEmpty()) return
    CardGroup("Shared details", count = shared.size) {
        shared.forEachIndexed { i, s ->
            ListRow(
                title = EntityHistory.sharedText(s),
                subtitle = s.value.ifBlank { null },
                icon = kindIcon(s.otherKind.orEmpty()),
                divider = i < shared.lastIndex,
                chevron = true,
                onClick = { onOpen(s.otherId) },
            )
        }
    }
}

/** Newest first: date, the ready line, the source (tap opens it when the app can). */
@Composable
internal fun HistoryCard(events: List<EntityHistoryEvent>?, ctx: FeatureContext, onOpenEntity: (String) -> Unit) {
    if (events == null) return
    var all by rememberSaveable { mutableStateOf(false) }
    val shown = if (all) events else events.take(HISTORY_ROWS)
    CardGroup("History", count = events.size.takeIf { it > 0 }, action = if (events.size > HISTORY_ROWS) {
        { GhostButton(if (all) "Show less" else "Show all", onClick = { all = !all }, small = true) }
    } else null) {
        if (events.isEmpty()) {
            Text("Nothing recorded yet.", Modifier.padding(Space.md), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
        shown.forEachIndexed { i, ev ->
            val open = openSource(ctx, ev.link) ?: ev.otherId?.takeIf { it.isNotBlank() }?.let { id -> { onOpenEntity(id) } }
            ListRow(
                title = ev.text,
                subtitle = listOfNotNull(EntityHistory.detail(ev.label, ev.at).ifBlank { null }, if (!ev.confirmed) "unconfirmed" else null)
                    .joinToString(" · ").ifBlank { null },
                icon = if (ev.confirmed) null else OutisIcons.Unconfirmed,
                divider = i < shown.lastIndex,
                chevron = open != null,
                onClick = open,
            )
        }
    }
}

private const val HISTORY_ROWS = 20
private const val DATE_ERROR = "YYYY, YYYY-MM or YYYY-MM-DD"
