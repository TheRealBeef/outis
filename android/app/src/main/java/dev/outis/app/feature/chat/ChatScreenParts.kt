package dev.outis.app.feature.chat

import dev.outis.app.core.ui.components.InlineSpinner
import android.content.Context
import android.print.PrintAttributes
import android.print.PrintManager
import android.webkit.WebView
import android.webkit.WebViewClient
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
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.divider
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.warn
import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.i
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.o
import dev.outis.app.core.network.s
import kotlinx.coroutines.delay
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.doubleOrNull

/** The chat screen's snackbar for nested composables: (text, action, onAction). */
val LocalChatSnack = staticCompositionLocalOf<(String, String?, (() -> Unit)?) -> Unit> { { _, _, _ -> } }

/** "Hide" of the outside-content line, per chat on this device (trust/outsideContent.js `_setCollapsed`). */
object OutsideHide {
    private fun prefs(ctx: Context) = ctx.getSharedPreferences("outis_chat_view", Context.MODE_PRIVATE)
    fun isHidden(ctx: Context, sid: String?) = sid != null && prefs(ctx).getBoolean("outside_hidden_$sid", false)
    fun set(ctx: Context, sid: String?, hidden: Boolean) { if (sid != null) prefs(ctx).edit().putBoolean("outside_hidden_$sid", hidden).apply() }
}

/** The outside-content line (trust/outsideContent.js): Why (the sources), Hide (to an icon by the title), Review, Mark trusted. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun OutsideContentBanner(state: ChatState, onHide: () -> Unit, onReview: () -> Unit) {
    var why by remember { mutableStateOf(false) }
    Column(Modifier.padding(horizontal = Space.md, vertical = Space.xs)) {
        Banner("Outside content was read in this chat", tone = BannerTone.Warn)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            LinkButton(if (why) "Hide why" else "Why", onClick = { why = !why })
            LinkButton("Hide", onClick = onHide)
            LinkButton("Review", onClick = onReview)
            LinkButton("Mark trusted", onClick = onReview)
        }
        if (why) {
            Text(
                "Text from outside (a web page, an email, a file, an untrusted tool result) was read here, so changes ask first." +
                    if (state.outsideSources.isNotEmpty()) " Sources: " + state.outsideSources.joinToString(", ") else "",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
            )
        }
    }
}

/** chat/turnStatus.js:81 formatSeconds. */
fun formatSeconds(sec: Long): String {
    val s = sec.coerceAtLeast(0)
    return when {
        s < 60 -> "$s s"
        s < 3600 -> "${s / 60} m ${(s % 60).toString().padStart(2, '0')} s"
        else -> "${s / 3600} h ${((s % 3600) / 60).toString().padStart(2, '0')} m"
    }
}

/**
 * The live line's words (B20: the server's): the stream's `turn_status` phase label, else the turn record's label
 * while it is live ("Preparing", "Loading the model", "Running · web_search"), else the spec's "Running".
 */
fun liveLineLabel(streamLabel: String?, turn: dev.outis.app.feature.status.StatusRecord?): String =
    streamLabel?.ifBlank { null } ?: turn?.takeIf { it.isLive() }?.text()
        ?: dev.outis.app.core.network.AppSpecs.current.status.label("running")

/** The line's facts after the label: steps from the record, the clock, and "no output for N s" after 20 s of quiet. */
fun liveLineMeta(turn: dev.outis.app.feature.status.StatusRecord?, startedAt: Long?, outputAt: Long?, now: Long): String {
    val live = turn?.takeIf { it.isLive() }
    val clock = live?.elapsedMs(now) ?: startedAt?.let { now - it }
    val quiet = outputAt?.let { (now - it) / 1000 } ?: 0
    return listOfNotNull(
        dev.outis.app.feature.status.StatusText.steps(live?.steps).ifBlank { null },
        clock?.let { formatSeconds(it / 1000) },
        if (quiet >= 20) "no output for ${formatSeconds(quiet)}" else null,
    ).joinToString(" · ")
}

/** The live turn line (chat/turnStatus.js): server words ([liveLineLabel]), steps, clock; Run anyway on a cache wait. */
@Composable
fun LiveStatusLine(state: ChatState, onRunAnyway: (() -> Unit)? = null) {
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    val tickLifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(state.running) { while (state.running) { dev.outis.app.core.ui.awaitResumed(tickLifecycle); now = System.currentTimeMillis(); delay(1000) } }
    val label = liveLineLabel(state.liveStatus, state.turn)
    val meta = liveLineMeta(state.turn, state.liveStartedAt, state.liveOutputAt, now)
    Row(verticalAlignment = Alignment.CenterVertically) {
        InlineSpinner()
        Spacer(Modifier.width(Space.sm))
        Text(label, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.weight(1f, fill = false))
        if (meta.isNotEmpty()) Text(" · $meta", style = OutisText.meta, color = MaterialTheme.colorScheme.muted, maxLines = 1)
        val anyway = state.turn?.action?.takeIf { it.kind == "run_anyway" }
        if ((state.liveRunAnyway || anyway != null) && onRunAnyway != null) {
            Spacer(Modifier.width(Space.sm))
            GhostButton(anyway?.label?.ifBlank { null } ?: "Run anyway", onClick = onRunAnyway, small = true)
        }
    }
}

/** The end state under the transcript (chat/turnStatus.js): Stopped / Error, or "Waiting for your approval / answer". */
@Composable
fun TurnEndLine(label: String?, error: Boolean) {
    if (label == null) return
    Text(label, style = OutisText.meta, color = if (error) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter))
}

/**
 * Edit message (chat/index.js:7565): the text, the kept attachments as removable chips, "Send replaces the N messages
 * below. Branch keeps them and sends this in a new chat." Send / Branch (New chat for the first message) / Cancel.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun EditMessageDialog(
    item: ChatItem.User,
    below: Int,
    first: Boolean,
    onDismiss: () -> Unit,
    onBranch: (String, List<String>) -> Unit,
    onSend: (String, List<String>) -> Unit,
) {
    var text by rememberSaveable(item.key) { mutableStateOf(dev.outis.app.feature.questions.QuestionForm.stripAnswersJson(item.text)) }
    val atts = remember(item.key) { mutableStateListOf<Attachment>().also { it.addAll(item.attachments.filter { a -> a.id != null }) } }
    val ids = atts.mapNotNull { it.id }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Edit message",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(text, { text = it }, Modifier.fillMaxWidth(), singleLine = false, minLines = 3)
                if (atts.isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    atts.toList().forEach { a -> Pill(a.name, variant = PillVariant.Input, icon = MsgIcons.Attach, onRemove = { atts.remove(a) }) }
                }
                if (below > 0) {
                    val word = if (first) "New chat" else "Branch"
                    Text(
                        (if (below == 1) "Send replaces the message below." else "Send replaces the $below messages below.") + " $word " + (if (below == 1) "keeps it" else "keeps them") + " and sends this in a new chat.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.warn,
                    )
                }
            }
        },
        confirmButton = {
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                if (below > 0) GhostButton(if (first) "New chat" else "Branch", enabled = text.isNotBlank() || ids.isNotEmpty(), icon = MsgIcons.Branch, onClick = { onBranch(text, ids) }, small = true)
                PrimaryButton("Send", enabled = text.isNotBlank() || ids.isNotEmpty(), onClick = { onSend(text, ids) }, small = true)
            }
        },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}

/** "Update which skill?" (skills/actions.js:89): what to fix (optional), search, used in this answer first. */
@Composable
fun SkillPickSheet(skills: List<JsonObject>, onPick: (String, String) -> Unit, onDismiss: () -> Unit) {
    var focus by rememberSaveable { mutableStateOf("") }
    var q by rememberSaveable { mutableStateOf("") }
    OutisSheet(onDismiss = onDismiss, title = "Update which skill?", icon = MsgIcons.Layers) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text("The review reads this answer and proposes changes as a card; nothing is saved until you Save.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            OutisTextField(focus, { focus = it.take(300) }, Modifier.fillMaxWidth(), placeholder = "What to fix (optional)")
            OutisTextField(q, { q = it }, Modifier.fillMaxWidth(), placeholder = "Search skills...")
        }
        val rows = skills.filter { q.isBlank() || it.s("name").orEmpty().contains(q, true) || it.s("description").orEmpty().contains(q, true) }
        val used = rows.filter { it.b("used") }
        val rest = rows.filter { !it.b("used") }
        if (rows.isEmpty()) Text("No skill matches.", Modifier.padding(Space.gutter), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        listOf("Used in this answer" to used, (if (used.isNotEmpty()) "Your other skills" else "Your skills") to rest).forEach { (title, list) ->
            if (list.isEmpty()) return@forEach
            CardGroup(title) {
                list.forEachIndexed { i, sk ->
                    ListRow(sk.s("name").orEmpty(), subtitle = if (sk.s("status") == "draft") "draft" else sk.s("description"), subtitleLines = 1, divider = i < list.lastIndex, onClick = { onPick(sk.s("name").orEmpty(), focus.trim()) })
                }
            }
        }
    }
}

/** "Your messages in this chat" (chat/slashCommands.js /messages): Jump, Rewind (Undo), Retry. */
@Composable
fun MessagesSheet(messages: List<ChatItem.User>, running: Boolean, onJump: (ChatItem.User) -> Unit, onRewind: (ChatItem.User) -> Unit, onRetry: (ChatItem.User) -> Unit, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = "Your messages in this chat", icon = MsgIcons.Branch) {
        Text(
            "Jump goes to a message. Rewind removes it and everything after (its text goes back into the box); Retry sends it again.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
        )
        if (messages.isEmpty()) Text("Nothing sent in this chat yet.", Modifier.padding(Space.gutter), style = MaterialTheme.typography.bodySmall)
        CardGroup(null) {
            messages.forEachIndexed { i, m ->
                val preview = m.text.replace(Regex("\\s+"), " ").trim().let { if (it.length > 120) it.take(119) + "…" else it }
                Column(Modifier.fillMaxWidth().padding(horizontal = Space.md, vertical = Space.sm)) {
                    Text(preview, style = MaterialTheme.typography.bodyMedium, maxLines = 3, overflow = TextOverflow.Ellipsis)
                    roleTime(m.timestamp)?.let { Text(it, style = OutisText.meta, color = MaterialTheme.colorScheme.muted) }
                    Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        LinkButton("Jump", onClick = { onJump(m) })
                        LinkButton("Rewind", enabled = !running, onClick = { onRewind(m) })
                        LinkButton("Retry", enabled = !running && m.dbId != null, onClick = { onRetry(m) })
                    }
                }
                if (i < messages.lastIndex) dev.outis.app.core.ui.components.OutisDivider()
            }
        }
    }
}

/** "Fork chat (keep first N msgs)" (`/chats fork N`). */
@Composable
fun ForkDialog(total: Int, onDismiss: () -> Unit, onFork: (Int) -> Unit) {
    var n by rememberSaveable { mutableStateOf(total.toString()) }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Fork chat",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                Text("A new chat with the first N messages of this one ($total in all).", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                OutisTextField(n, { v -> n = v.filter { it.isDigit() }.take(5) }, Modifier.fillMaxWidth(), label = "Messages to keep")
            }
        },
        confirmButton = { PrimaryButton("Fork", enabled = n.toIntOrNull() != null, onClick = { onFork(n.toInt()) }, small = true) },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}

/** Export formats of `/chats export` (chat/slashCommands.js:497). */
@Composable
fun ExportSheet(onPick: (String) -> Unit, onPrint: () -> Unit, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = "Export chat", icon = MsgIcons.Download, fullHeight = false) {
        CardGroup(null) {
            listOf("md" to "Markdown", "txt" to "Plain text", "json" to "JSON", "html" to "HTML").forEachIndexed { i, (fmt, label) ->
                ListRow(label, icon = MsgIcons.Download, divider = true, onClick = { onDismiss(); onPick(fmt) })
            }
            ListRow("PDF (print)", icon = PrintIcon, onClick = { onDismiss(); onPrint() })
        }
    }
}

/** Prints [html] through Android printing (the web's "PDF" button, app.js:657 window.print). */
fun printHtml(ctx: Context, title: String, html: String) {
    val web = WebView(ctx)
    web.webViewClient = object : WebViewClient() {
        override fun onPageFinished(view: WebView, url: String?) {
            val pm = ctx.getSystemService(Context.PRINT_SERVICE) as? PrintManager ?: return
            pm.print(title.take(60), view.createPrintDocumentAdapter(title.take(60)), PrintAttributes.Builder().build())
        }
    }
    web.loadDataWithBaseURL(null, html, "text/html", "utf-8", null)
}

/**
 * The context pill's popup (chat/contextHeader.js "Chat Context"): the bar, used / usage / window model / messages / cache
 * and the breakdown (top-level parts, children fold open, [contextBreakdown]), the per-chat switches (memory extraction, memory injection, skills in this chat), Temperature and Max
 * tokens, Compact.
 */
@Composable
fun ContextPillSheet(state: ChatState, onSwitch: (String, Boolean) -> Unit, onGeneration: (GenerationChange) -> Unit, onCompact: () -> Unit, onDismiss: () -> Unit) {
    val d = state.contextData
    OutisSheet(onDismiss = onDismiss, title = "Chat Context") {
        val pct = state.contextPercent ?: 0.0
        androidx.compose.material3.LinearProgressIndicator(
            progress = { (pct / 100).toFloat().coerceIn(0f, 1f) },
            modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm),
            color = if (pct >= 70) MaterialTheme.colorScheme.warn else MaterialTheme.colorScheme.primary,
            trackColor = MaterialTheme.colorScheme.divider,
        )
        val rows = listOfNotNull(
            "Used" to "${state.contextUsed?.let { "%,d".format(it) } ?: "?"} / ${state.contextLength?.let { "%,d".format(it) } ?: "?"}",
            "Usage" to "${"%.0f".format(pct)}%",
            "Window model" to (state.contextModel ?: "Unknown").substringAfterLast('/'),
            "Messages" to "%,d".format(state.contextMessages ?: 0),
            state.costUsd?.takeIf { it > 0 }?.let { "Session cost" to MessageStats.cost(it) },
            contextCacheLine(d)?.let { "Cached, last turn" to it },
        )
        val parts = contextBreakdown(d)
        var open by rememberSaveable { mutableStateOf(setOf<String>()) }
        CardGroup(null) {
            rows.forEachIndexed { i, (k, v) -> ListRow(k, meta = v, divider = i < rows.lastIndex || parts.isNotEmpty()) }
            parts.forEachIndexed { i, p ->
                val last = i == parts.lastIndex
                val meta = if (p.key == "free") "%,d".format(p.tokens) else "%,d~".format(p.tokens)
                if (p.children.isEmpty()) {
                    ListRow(p.label, meta = meta, divider = !last)
                    return@forEachIndexed
                }
                val isOpen = p.key in open
                ListRow(
                    p.label, meta = meta, divider = !last && !isOpen,
                    modifier = Modifier.semantics { stateDescription = if (isOpen) "Expanded" else "Collapsed" },
                    trailing = { Icon(if (isOpen) OutisIcons.ChevronUp else OutisIcons.ChevronDown, null, Modifier.size(16.dp), tint = MaterialTheme.colorScheme.muted) },
                    onClick = { open = if (isOpen) open - p.key else open + p.key },
                )
                if (isOpen) p.children.forEachIndexed { j, c ->
                    ListRow(c.label, meta = "%,d~".format(c.tokens), modifier = Modifier.padding(start = Space.lg),
                        divider = !last && j == p.children.lastIndex)
                }
            }
        }
        if (d != null) {
            SectionHeader("This chat")
            CardGroup(null) {
                SwitchRow("Memory extraction", checked = d["memory_extraction_enabled"].let { it !is JsonPrimitive || it.content != "false" }, onCheckedChange = { onSwitch("memory-extraction", it) }, divider = true)
                SwitchRow("Memory injection", checked = d["memory_injection_enabled"].let { it !is JsonPrimitive || it.content != "false" }, onCheckedChange = { onSwitch("memory-injection", it) }, divider = true)
                SwitchRow("Skills in this chat", checked = d["skill_injection_enabled"].let { it !is JsonPrimitive || it.content != "false" }, onCheckedChange = { onSwitch("skill-injection", it) })
            }
            val temp0 = (d["temperature_override"] as? JsonPrimitive)?.doubleOrNull ?: 1.0
            var temp by remember(temp0) { mutableStateOf(temp0.toFloat()) }
            Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) {
                Row { Text("Temperature", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f)); Text("%.1f".format(temp), style = OutisText.meta) }
                Slider(temp, { temp = (it * 10).toInt() / 10f }, valueRange = 0f..2f, steps = 19, onValueChangeFinished = { onGeneration(GenerationChange.Temperature(temp.toDouble())) })
            }
        }
        Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.md)) {
            PrimaryButton("Compact context", onClick = onCompact, enabled = !state.running, small = true)
        }
    }
}

// ── header chips (plan tab, background, Lookout) ────────────────

/**
 * The plan tab (plans/rail.js:181-262 phone chip): plan icon, done / total, a dot per step (current accented), the
 * most severe open added item's icon + count, and a dot for "a plan change waits for you" / "changed since you
 * last looked". Tap opens the Plan tab.
 */
@Composable
fun PlanChip(plan: JsonObject, onOpen: () -> Unit) {
    val c = MaterialTheme.colorScheme
    val steps = plan.a("steps").mapNotNull { it.obj() }
    if (steps.isEmpty()) return
    val done = steps.count { it.b("done") }
    val cur = if (plan.s("status") == "approved") plan.i("current") else null
    val open = plan.a("notes").mapNotNull { it.obj() }.filter { !it.b("done") && it.s("kind") != "note" }
    val pending = plan.o("pending_change")?.s("status") == "pending"
    val unseen = plan.b("unseen")
    val flag = if (pending) "a plan change waits for you" else if (unseen) "changed since you last looked" else null
    val label = "Show the plan: $done of ${steps.size} steps done" + (flag?.let { ", $it" } ?: "") + if (open.isNotEmpty()) ", ${open.size} added item${if (open.size == 1) "" else "s"} open" else ""
    Row(
        Modifier.clip(OutisShapes.pill).border(Borders.width, if (pending) c.primary else c.border, OutisShapes.pill).clickable(onClick = onOpen)
            .padding(horizontal = Space.sm, vertical = Space.xs).semantics { contentDescription = label },
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(Space.xs),
    ) {
        if (flag != null) Box(Modifier.size(6.dp).clip(CircleShape).background(if (pending) c.primary else c.warn))
        Icon(PlanChipIcon, null, Modifier.size(14.dp), tint = c.muted)
        Text("$done/${steps.size}", style = OutisText.meta, color = c.onSurface)
        Row(horizontalArrangement = Arrangement.spacedBy(2.dp)) {
            steps.take(12).forEachIndexed { i, s ->
                Box(Modifier.size(5.dp).clip(CircleShape).background(when { i == cur -> c.primary; s.b("done") -> c.muted; else -> c.divider }))
            }
        }
        val top = listOf("issue", "workaround", "todo").firstOrNull { k -> open.any { it.s("kind") == k } }
        if (top != null) {
            Icon(if (top == "issue") OutisIcons.Warning else OutisIcons.Check, null, Modifier.size(12.dp), tint = if (top == "issue") c.warn else c.muted)
            Text("${open.size}", style = OutisText.meta, color = c.muted)
        }
    }
}

/**
 * The Background tab's state on the header: the most urgent live helper / continuation / job record's server label
 * ("Waiting for your approval", "Running · web_search", "Continues at 14:05"), "+N" for the rest.
 */
@Composable
fun BackgroundChip(statuses: List<dev.outis.app.feature.status.StatusRecord>, onOpen: () -> Unit) {
    val c = MaterialTheme.colorScheme
    val live = dev.outis.app.feature.status.StatusText.background(statuses)
    val text = dev.outis.app.feature.status.StatusText.backgroundChip(live) ?: return
    val top = live.first()
    val needs = top.state == "waiting_you"
    Row(
        Modifier.clip(OutisShapes.pill).border(Borders.width, if (needs) c.primary else c.border, OutisShapes.pill).clickable(onClick = onOpen)
            .padding(horizontal = Space.sm, vertical = Space.xs).semantics { contentDescription = "Background: $text. Show the list" },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        dev.outis.app.feature.status.StatusDot(top)
        Spacer(Modifier.width(Space.xs))
        Text(text, style = OutisText.meta, color = if (needs) c.primary else c.muted, maxLines = 1)
    }
}

/** This chat's Send later items (chat/sendLater.js `_paintChip`): "Later: <start>" (+n); opens Automations > Queue. */
@Composable
fun LaterChip(queued: List<JsonObject>) {
    val first = queued.firstOrNull() ?: return
    val c = MaterialTheme.colorScheme
    val text = dev.outis.app.feature.chat.composer.SendLaterText.chip(queued)
    Row(
        Modifier.clip(OutisShapes.pill).border(Borders.width, c.border, OutisShapes.pill)
            .clickable { dev.outis.app.feature.shell.FeatureNav.requests.tryEmit("automations" to "queue") }
            .padding(horizontal = Space.sm, vertical = Space.xs).semantics { contentDescription = "${queued.size} queued in this chat: $text. Open the queue" },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (first.s("status") == "running") InlineSpinner(size = 12.dp)
        else Icon(OutisIcons.Queued, null, Modifier.size(12.dp), tint = c.muted)
        Spacer(Modifier.width(Space.xs))
        Text(text, style = OutisText.meta, color = c.muted)
    }
}

/** Goal target icon (chat/autonomy.js `ICONS.goal`). */
val GoalIcon: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Goal

/** The Goal tab on the header (chat/autonomy.js Goal dock tab): its label ("Goal · 3/10 · turn 4"), spinner while working or checking. */
@Composable
fun GoalChip(goal: GoalView?, running: Boolean, onOpen: () -> Unit) {
    val g = goal ?: return
    val c = MaterialTheme.colorScheme
    Row(
        Modifier.clip(OutisShapes.pill).border(Borders.width, c.primary, OutisShapes.pill).clickable(onClick = onOpen)
            .padding(horizontal = Space.sm, vertical = Space.xs).semantics { contentDescription = "${g.label}. Show the goal" },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if ((running || g.checking) && !g.paused) InlineSpinner(size = 12.dp)
        else Icon(if (g.paused) OutisIcons.Pause else GoalIcon, null, Modifier.size(12.dp), tint = c.primary)
        Spacer(Modifier.width(Space.xs))
        Text(g.label, style = OutisText.meta, color = c.primary)
    }
}

/** Lookout on the header (lookout/index.js: the cow with a badge of new cards, spinning while it reviews). */
@Composable
fun LookoutChip(newCards: Int, reviewing: Boolean, onOpen: () -> Unit) {
    if (newCards <= 0 && !reviewing) return
    val c = MaterialTheme.colorScheme
    Row(
        Modifier.clip(OutisShapes.pill).border(Borders.width, if (newCards > 0) c.accent else c.border, OutisShapes.pill).clickable(onClick = onOpen)
            .padding(horizontal = Space.sm, vertical = Space.xs)
            .semantics { contentDescription = if (reviewing) "Lookout is reviewing. Show Lookout" else "Lookout: $newCards new card${if (newCards == 1) "" else "s"}. Show Lookout" },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(LookoutChipIcon, null, Modifier.size(14.dp), tint = if (newCards > 0) c.accent else c.muted)
        Spacer(Modifier.width(Space.xs))
        if (reviewing) {
            InlineSpinner(size = 12.dp, color = c.muted)
            Spacer(Modifier.width(Space.xs))
        }
        Text(if (newCards > 0) "$newCards" else "Reviewing", style = OutisText.meta, color = if (newCards > 0) c.accent else c.muted)
    }
}

val PlanChipIcon: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Plan
val LookoutChipIcon: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Lookout
private val PrintIcon: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Printer

/** The chat display switches of Settings > Appearance (static/index.html:2212-2226), shared with the web. */
@Composable
fun ChatDisplaySheet(onChange: ((ChatDisplayPrefs.Values) -> ChatDisplayPrefs.Values) -> Unit, onDismiss: () -> Unit) {
    val v by ChatDisplayPrefs.values.collectAsState()
    OutisSheet(onDismiss = onDismiss, title = "Display", icon = EyeIcon, fullHeight = false) {
        CardGroup(null) {
            SwitchRow("Text-only Emojis", checked = v.textEmojis, subtitle = "Strip emojis from AI replies", onCheckedChange = { on -> onChange { it.copy(textEmojis = on) } }, divider = true)
            SwitchRow("Thinking Process", checked = v.showThinking, subtitle = "Show <think> collapsible bars (off: one compact line)", onCheckedChange = { on -> onChange { it.copy(showThinking = on) } }, divider = true)
            SwitchRow("Sensitive Blur", checked = v.blur, subtitle = "Blur emails, tokens, and secrets in AI output", onCheckedChange = { on -> onChange { it.copy(blur = on) } })
        }
        Text("Shared with the web's Settings > Appearance.", style = OutisText.meta, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(Space.gutter))
    }
}
