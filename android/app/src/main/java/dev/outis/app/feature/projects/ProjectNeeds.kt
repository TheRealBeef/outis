package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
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
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.AppSpecs
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.undoable
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.runAction
import dev.outis.app.feature.questions.QItem
import dev.outis.app.feature.questions.QuestionCard
import dev.outis.app.feature.questions.QuestionCardBox
import dev.outis.app.feature.questions.QuestionsApi
import dev.outis.app.feature.shell.InboxLogic
import dev.outis.app.feature.today.NeedsChange
import dev.outis.app.feature.today.NeedsItem
import dev.outis.app.feature.today.NeedsSource
import dev.outis.app.feature.today.NeedsYouMap
import dev.outis.app.feature.today.TodayApi
import kotlinx.coroutines.delay
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

/** Rules of the compact rows (web needsRows.js). */
object NeedsRows {
    const val SHOWN = 5
    const val SENT_MS = 2500L
    private const val QUICK_OPTIONS = 4
    private const val QUICK_CHARS = 24

    /** The one question of a card that a tap can answer, with its choices: few, short, nothing to read first. */
    fun quick(card: QuestionCard): Pair<QItem, List<String>>? {
        val q = card.questions.singleOrNull()?.takeIf { it.excerpt.isBlank() && it.about == null } ?: return null
        val options = when (q.kind) { "yes_no" -> listOf("Yes", "No"); "single" -> q.options.map { it.label }; else -> emptyList() }
        return if (options.isNotEmpty() && options.size <= QUICK_OPTIONS && options.all { it.length <= QUICK_CHARS }) q to options else null
    }

    fun where(card: QuestionCard, detail: String): String = listOf(
        if (detail.isNotEmpty() && card.askerLabel.isEmpty() && card.scope != "project") "asked in \"$detail\"" else detail,
        if (card.questions.size > 1) "${card.questions.size} questions" else "").filter { it.isNotEmpty() }.joinToString(" · ")

    fun changeLine(plan: PagePlan): String {
        val n = plan.change?.diff.orEmpty().groupingBy { it.op }.eachCount()
        val what = listOf("added", "removed", "reworded", "moved").mapNotNull { op -> n[op]?.let { "$it $op" } }.joinToString(", ")
        return listOf("chat \"${plan.chat}\"", if (what.isEmpty()) "" else "steps: $what").filter { it.isNotEmpty() }.joinToString(" · ")
    }
}

/** Needs you: one row per item, answered in place; at most one row is open. */
@Composable
internal fun NeedsCard(p: PageScope) {
    var kept by remember(p.pid) { mutableStateOf<PageData?>(null) }
    val d = kept ?: p.page
    val scope = rememberCoroutineScope()
    val api = p.ctx.container.api
    val pageApi = remember { ProjectPageApi(api) }
    val questions = remember { QuestionsApi(api) }
    val today = remember { TodayApi(api) }
    val board = remember { PlanChangeApi(api) }
    val calls = remember(d?.needs) { d?.let { PageText.calls(it.needs) }.orEmpty() }
    val needs = remember(d?.needs) { d?.let { PageText.needs(it.needs, calls) } }
    val waiting = p.project.waiting?.takeIf { !p.readOnly }
    val rows = needs?.sources.orEmpty().flatMap { s -> s.items.map { s to it } }
    val n = rows.size + calls.size + if (waiting != null) 1 else 0
    if (n == 0) return
    var open by rememberSaveable(p.pid) { mutableStateOf("") }
    var all by rememberSaveable(p.pid) { mutableStateOf(false) }
    var sent by remember(p.pid) { mutableStateOf(mapOf<String, String>()) }
    var busy by remember(p.pid) { mutableStateOf("") }

    /** The row keeps its last words a moment, then the list is read again. */
    suspend fun settled(id: String, words: String) {
        kept = d
        sent = sent + (id to words)
        delay(NeedsRows.SENT_MS)
        sent = sent - id
        if (sent.isEmpty()) kept = null
        if (open == id) open = ""
        p.changed()
    }
    fun answer(id: String, words: String, send: suspend () -> Unit) {
        if (busy.isNotEmpty()) return
        busy = id
        scope.runAction(p.notify, always = { busy = ""; p.changed() }) { send(); busy = ""; settled(id, words) }
    }
    fun undoing(text: String, act: suspend () -> Unit, undo: suspend () -> Unit) {
        scope.runAction(p.notify, always = p.changed) { act(); p.changed(); p.snack.undoable(text) { undo() } }
    }
    fun openItem(src: NeedsSource, i: NeedsItem) {
        when (val link = InboxLogic.link(NeedsYouMap.open(i, src), dev.outis.app.feature.shell.Features.all.map { it.key }.toSet())) {
            is DeepLink.Chat -> link.sessionId?.let(p.openChat)
            is DeepLink.Feature -> p.ctx.openFeature(link.key, link.arg)
        }
    }
    fun chatOf(i: NeedsItem) = (i.link?.get("session_id") as? JsonPrimitive)?.contentOrNull.orEmpty()
    fun toggle(id: String) { open = if (open == id) "" else id }

    fun dismiss(src: NeedsSource, i: NeedsItem) {
        if (i.restorable) undoing("Dismissed", { today.dismiss(src.key, i.id) }) { today.restore(src.key, i.id); p.changed() }
        else answer(i.key, "Dismissed") { today.dismiss(src.key, i.id) }
    }

    fun menu(src: NeedsSource, i: NeedsItem): List<SheetAction> = buildList {
        val q = i.card
        if (q != null && NeedsRows.quick(q) != null && open != i.key) add(SheetAction("Answer with details…", OutisIcons.PencilLine) { open = i.key })
        if (chatOf(i).isNotEmpty()) add(SheetAction("Open its chat", OutisIcons.Chat) { p.openChat(chatOf(i)) })
        if (i.snooze) add(SheetAction(AppSpecs.current.inbox.decideLaterLabel.ifBlank { "Decide later" }, OutisIcons.Clock) {
            undoing("Put off", { today.later(src.key, i.id) }) { today.wake(src.key, i.id); p.changed() }
        })
        if (q != null) {
            add(SheetAction("Skip", OutisIcons.Close) { answer(i.key, "Skipped") { questions.dismiss(q.id, q.skips) } })
        } else if (i.dismissable) add(SheetAction("Dismiss", OutisIcons.Close) { dismiss(src, i) })
    }

    OutisCard(title = "Needs you", icon = OutisIcons.NeedsYou, count = n, selected = true) {
        calls.forEach { c ->
            key(c.id) {
                val label = AppSpecs.current.approvalLabel("approve_task", "Allow this time")
                NeedRow(c.title, c.detail, sent[c.id], if (c.chat.isEmpty()) emptyList() else listOf(SheetAction("Open its chat", OutisIcons.Chat) { p.openChat(c.chat) }), buttons = {
                    PrimaryButton(label, { answer(c.id, "Allowed this time") { pageApi.decide(c, true) } }, small = true, enabled = busy != c.id)
                    GhostButton("Deny", { answer(c.id, "Denied") { pageApi.decide(c, false) } }, small = true, enabled = busy != c.id)
                }) {
                    dev.outis.app.feature.chat.cards.HeldCallBody(c.tool, c.content, c.id)
                }
            }
        }
        val few = if (all || rows.size <= NeedsRows.SHOWN + 1) rows else rows.filterIndexed { i, r -> i < NeedsRows.SHOWN || r.second.key == open }
        few.forEach { (src, i) ->
            key(i.key) {
                val q = i.card
                val plan = d?.plans?.firstOrNull { it.change?.id == i.id }?.takeIf { src.key == PLAN_CHANGES }
                val isOpen = open == i.key
                val idle = busy != i.key
                when {
                    q != null -> {
                        val quick = NeedsRows.quick(q)
                        NeedRow(quick?.first?.question ?: q.title, NeedsRows.where(q, i.detail), sent[i.key], menu(src, i), side = isOpen || quick == null, buttons = {
                            if (isOpen) GhostButton("Close", { toggle(i.key) }, small = true)
                            else if (quick == null) GhostButton("Answer", { toggle(i.key) }, small = true)
                            else {
                                quick.second.forEach { o -> GhostButton(o, { answer(i.key, "Sent: $o") { questions.answer(q.id, mapOf(quick.first.id to (JsonPrimitive(o) to ""))) } }, small = true, enabled = idle) }
                                if (quick.first.kind == "single") GhostButton("Other…", { toggle(i.key) }, small = true)
                            }
                        }) {
                            if (isOpen) QuestionCardBox(q, questions, onChanged = { scope.runAction(p.notify) { settled(i.key, "Sent") } }, openNote = { p.ctx.openFeature("notes", it) }, toast = p.notify, onStale = p.changed)
                        }
                    }
                    plan != null -> NeedRow(i.title, NeedsRows.changeLine(plan), sent[i.key], menu(src, i), buttons = {
                        val change = plan.change!!
                        if (!p.readOnly) {
                            PrimaryButton("Approve", { answer(i.key, "Approved") { board.answerChange(plan.id, change.id, true) } }, small = true, enabled = idle)
                            GhostButton("Reject", { answer(i.key, "Rejected") { board.answerChange(plan.id, change.id, false) } }, small = true, enabled = idle)
                        }
                        GhostButton(if (isOpen) "Hide" else "Show", { toggle(i.key) }, small = true)
                    }) {
                        if (isOpen) plan.change?.diff.orEmpty().mapNotNull { PlanText.diffLine(it) }.forEach { Text(it, style = MaterialTheme.typography.bodySmall) }
                    }
                    i.action != null -> NeedRow(i.title, i.detail, sent[i.key], menu(src, i), side = true, buttons = {
                        if (!p.readOnly) PrimaryButton(i.action.label, { answer(i.key, "Going on") { today.run(i.action) } }, small = true, enabled = idle)
                    })
                    i.lines.isNotEmpty() || i.appliable -> {
                        ListRow(i.title, subtitle = i.detail.ifBlank { null }, subtitleLines = Int.MAX_VALUE, chevron = true, onClick = { openItem(src, i) })
                        NeedsChange(i, onApply = { undoing("Applied", { today.apply(src.key, i.id) }) { today.restore(src.key, i.id); p.changed() } }, onDismiss = { dismiss(src, i) })
                    }
                    else -> NeedRow(i.title, i.detail, sent[i.key], menu(src, i), side = true, buttons = { GhostButton("Open", { openItem(src, i) }, small = true) })
                }
            }
        }
        if (rows.size > NeedsRows.SHOWN + 1) LinkButton(if (all) "Show fewer" else "${rows.size - few.size} more", { all = !all })
        waiting?.let { w ->
            NeedRow("Waiting for ${w.text}", PageText.waitingAge(w), null, emptyList(), side = true, buttons = {
                GhostButton("Arrived", { undoing("No longer waiting", { pageApi.waiting(p.pid, null) }) { pageApi.waiting(p.pid, w); p.changed() } }, small = true)
            })
        }
    }
}

/** Title and muted [words]; [buttons] beside them ([side]) or below, [sent] instead of them once answered. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun NeedRow(title: String, words: String, sent: String?, menu: List<SheetAction>, side: Boolean = false, buttons: @Composable () -> Unit, body: @Composable () -> Unit = {}) {
    var sheet by remember { mutableStateOf(false) }
    val muted = MaterialTheme.colorScheme.muted
    val done: @Composable () -> Unit = { Text(sent.orEmpty(), style = MaterialTheme.typography.bodySmall, color = muted) }
    Column(Modifier.fillMaxWidth().padding(vertical = Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.titleSmall)
                if (words.isNotEmpty()) Text(words, style = MaterialTheme.typography.bodySmall, color = muted)
            }
            if (sent != null) done() else if (side) buttons()
            if (sent == null && menu.isNotEmpty()) OutisIconButton(OutisIcons.More, "More: $title", onClick = { sheet = true })
        }
        if (sent == null && !side) FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) { buttons() }
        body()
    }
    if (sheet) ActionSheet(title, menu, onDismiss = { sheet = false })
}
