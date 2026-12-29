package dev.outis.app.feature.projects

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.foundation.layout.size
import androidx.compose.ui.unit.dp
import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.ui.success

/** Work, after the project's own tasks (web work.js): agent plans of every chat, the review or
 * Restructure [run], open items of the wiki. */
internal fun LazyListScope.workItems(p: PageScope, run: List<Pair<String, @Composable () -> Unit>>) {
    val pad = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)
    item(key = "w:plans") {
        SectionHeader("Agent plans", action = if (p.readOnly) null else ({ LinkButton("Start a chat with a goal", { p.startGoal("") }) }))
    }
    val d = p.page
    when {
        d == null -> item(key = "w:load") { Column(pad) { Text(p.pageError?.let { "Couldn't load the plans. $it" } ?: "Loading…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) } }
        d.plans.isEmpty() -> item(key = "w:none") {
            Text(if (p.readOnly) "No plans." else "No plans yet. A chat with a goal makes one and works through it; so does any chat with Plan on.", pad,
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
        else -> d.plans.forEach { plan -> item(key = "w:" + plan.id) { Column(pad) { PlanCard(p, plan) } } }
    }
    run.forEach { (key, body) -> item(key = key) { Column(pad) { body() } } }
    // a one-off project has no wiki pages of its own
    if (d != null && (!p.project.oneOff || d.counts.items > 0)) {
        item(key = "w:items") {
            Column(pad) {
                OutisCard { ListRow("Open items from the wiki", subtitle = if (d.counts.items == 0) "None open" else "${d.counts.items} open", icon = OutisIcons.ListChecks,
                    chevron = true, onClick = { p.ctx.openFeature("notes", "open-items:${p.pid}") }) }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PlanCard(p: PageScope, plan: PagePlan) {
    val done = plan.status == "done"
    var open by rememberSaveable(plan.id) { mutableStateOf(!done) }
    val scope = rememberCoroutineScope()
    val board = remember { PlanChangeApi(p.ctx.container.api) }
    var busy by remember(plan.id) { mutableStateOf(false) }
    val c = MaterialTheme.colorScheme
    OutisCard {
        if (done) CollapsibleSectionHeader(plan.title, open, { open = !open }, gutter = 0.dp) else Text(plan.title, style = MaterialTheme.typography.titleSmall)
        Text(PageText.planLine(plan), style = MaterialTheme.typography.bodySmall, color = c.muted)
        if (open) {
            plan.steps.forEach { s ->
                val live = s.helper?.takeIf { it.status in PageText.LIVE }
                Row(Modifier.fillMaxWidth().padding(vertical = Space.xs), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
                    if (s.done) Icon(OutisIcons.Check, "Done", Modifier.size(14.dp), tint = c.success)
                    else StateDot(if (live?.status == "running" || s.current && plan.state == "running") "running" else "queued")
                    Column(Modifier.weight(1f)) {
                        Text(s.text, style = MaterialTheme.typography.bodyMedium)
                        if (s.done && s.result.isNotEmpty()) Text(s.result, style = MaterialTheme.typography.bodySmall, color = c.muted)
                        s.helper?.takeIf { !s.done }?.let { h -> Text(listOf(h.label.ifEmpty { h.name }, PageText.helper(h)).filter { it.isNotEmpty() }.joinToString(" · "),
                            Modifier.clickable(onClickLabel = "Open the helper") { p.ctx.openFeature(DeepLinks.HELPER_WINDOW, "${plan.sessionId}/${h.id}") }, style = MaterialTheme.typography.bodySmall, color = c.muted) }
                    }
                }
            }
            plan.change?.takeIf { !p.readOnly }?.let { ch ->
                PendingChangeCard(PendingChange(plan.id, ch.id, ch.diff, plan.chat), busy) { ok ->
                    busy = true
                    scope.runAction(p.notify, always = { busy = false; p.changed() }) { board.answerChange(plan.id, ch.id, ok) }
                }
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                if (!done) HoldButton(p, plan.sessionId, plan.state in setOf("paused", "pausing"), plan.goal && plan.state.isNotEmpty())
                GhostButton("Open chat", { p.openChat(plan.sessionId) }, small = true)
                if (!done && plan.note.isNotEmpty() && !p.readOnly) GhostButton("Edit text", { p.ctx.openFeature("notes", plan.note) }, small = true)
            }
        }
    }
}
