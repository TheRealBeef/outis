package dev.outis.app.feature.chat.cards

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.ui.components.InlineSpinner
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.FiraCode
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.feature.chat.drawer.DrawerApi
import dev.outis.app.feature.chat.drawer.HelperLine
import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.i
import dev.outis.app.core.network.o
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.s
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject

/** Helper statuses (src/agent/subagents.py:62-63). */
val HELPER_LIVE = setOf("queued", "running", "waiting", "paused")

private fun JsonObject.pauseWhy(): String = o("pause").s("reason").orEmpty().trim()

/** The helper waits for the user: an approval, or paused twice without progress. */
fun helperNeedsYou(h: JsonObject): Boolean = h.s("status") == "waiting" || (h.s("status") == "paused" && h.o("pause").b("ask_user"))

/** Saved work to go on with (chat/autonomy.js `_canContinue`). */
fun helperCanContinue(h: JsonObject): Boolean =
    // one held with the goal goes on with it
    h.b("resumable") && (if (h.s("status") == "paused") h.o("pause").s("kind") != "goal" else h.s("status") in RETRYABLE)

/** A restart cut it off and it goes on with the chat (chat/autonomy.js `_onHold`). */
private fun onHold(h: JsonObject): Boolean = h.s("status") == "interrupted" && h.b("resumable") && !h.b("delivered")

/** chat/autonomy.js `pauseLine`. */
fun helperPauseLine(h: JsonObject): String {
    val why = h.pauseWhy().let { if (it.isEmpty()) "" else ": $it" }
    return when (h.o("pause").s("kind")) {
        "ask" -> "asks the main agent$why"
        "host" -> "paused \u00b7 waits for the model host, goes on by itself"
        "review_wait" -> "waits for the progress review"
        "goal" -> "paused with the goal"
        else -> "paused \u00b7 " + (if (helperNeedsYou(h)) "waiting for you" else "the main agent decides") + why
    }
}

private fun planSteps(h: JsonObject): String? {
    val n = h.a("plan_steps").mapNotNull { (it as? kotlinx.serialization.json.JsonPrimitive)?.content }
        .ifEmpty { listOfNotNull(h.i("plan_step")?.toString()) }
    return if (n.isEmpty()) null else "plan step" + (if (n.size == 1) " " else "s ") + n.joinToString(", ")
}

/** chat/autonomy.js:270 helperLabel. */
fun helperLabel(h: JsonObject): String {
    val name = (h.s("label") ?: h.s("name")).orEmpty().trim()
    return if (name.isNotEmpty() && !Regex("^helper\\s*#?\\s*\\d+$", RegexOption.IGNORE_CASE).matches(name)) name else "Helper #${h.i("number") ?: "?"}"
}

/** chat/autonomy.js:75 formatAge. */
fun helperAge(sec: Int?): String {
    val s = (sec ?: 0).coerceAtLeast(0)
    return when {
        s < 60 -> "$s s"
        s < 3600 -> "${s / 60} m ${(s % 60).toString().padStart(2, '0')} s"
        else -> "${s / 3600} h ${((s % 3600) / 60).toString().padStart(2, '0')} m"
    }
}

/** chat/autonomy.js `cardProgress`: the state first, then the plan step and the persona. */
fun helperProgress(h: JsonObject): String {
    val n = h.i("rounds") ?: 0
    val ran = "$n step${if (n == 1) "" else "s"}"
    val steps = h.i("max_rounds")?.takeIf { it > 0 }?.let { "$n/$it steps" } ?: ran
    val base = when (h.s("status")) {
        "running" -> listOf(if (h.b("writing")) "writing" else "working", steps, helperAge(h.i("elapsed_s"))).joinToString(" \u00b7 ")
        "queued" -> if (h.b("no_room")) "queued \u00b7 waiting for room" else h.i("queue_ahead")?.takeIf { it > 0 }?.let { "queued \u00b7 $it ahead" } ?: "queued"
        "waiting" -> "waiting for your approval"
        "paused" -> helperPauseLine(h)
        "done" -> "done \u00b7 $ran \u00b7 ${helperAge(h.i("elapsed_s"))}"
        "stopped" -> "stopped \u00b7 $ran \u00b7 partial result"
        "failed" -> "failed" + (h.s("error")?.let { ": $it" } ?: "")
        "interrupted" -> (if (onHold(h)) "paused after a restart" else "cut off by a restart") + " \u00b7 $ran"
        else -> h.s("status").orEmpty()
    }
    return listOfNotNull(base, planSteps(h), h.s("persona")?.takeIf { it.isNotBlank() }, h.s("mode_label")?.takeIf { it.isNotBlank() }).joinToString(" \u00b7 ")
}

private val URGENCY = listOf("waiting", "paused", "failed", "running", "queued", "interrupted", "stopped", "done")

/** The head of a block of helpers (chat/autonomy.js `blockSummary`): "6 helpers · 1 waiting for you · 2 running". */
fun helpersSummary(hs: List<JsonObject>): String {
    fun n(st: String) = hs.count { it.s("status") == st }
    val needs = hs.count(::helperNeedsYou)
    val cut = hs.count(::onHold)
    return listOf(needs to "waiting for you", n("failed") to "failed", n("running") to "running", n("queued") to "queued",
        n("paused") + n("waiting") - needs + cut to "paused", n("stopped") + n("interrupted") - cut to "stopped", n("done") to "done")
        .filter { it.first > 0 }.joinToString("") { " \u00b7 ${it.first} ${it.second}" }.let { "${hs.size} helpers$it" }
}

/** The helpers a saved answer's delegate_task calls started (chat/autonomy.js:470 `_spawnRow`): their numbers. */
fun spawnedHelperNumbers(blocks: List<dev.outis.app.feature.chat.Block>): Set<Int> = blocks.filterIsInstance<dev.outis.app.feature.chat.Block.Tool>()
    .filter { it.name == "delegate_task" }
    .flatMap { t ->
        val out = t.output.orEmpty()
        if (!Regex("Started helper #|already works on this|waits for the user's approval|Sub-agent summary", RegexOption.IGNORE_CASE).containsMatchIn(out)) emptyList()
        else Regex("\\bhelper #(\\d+)\\b", RegexOption.IGNORE_CASE).findAll(out).mapNotNull { it.groupValues[1].toIntOrNull() }.toList()
    }.toSet()

private val RETRYABLE = setOf("failed", "interrupted", "stopped")

/**
 * Helper cards (chat/autonomy.js:368 `_buildCard` / `_patchCard`): one line each (state icon, name, progress;
 * Retry, Open, x Stop); the chevron opens the live tail or the report; a finished helper shows two lines of its
 * report. 3 or more share a collapsible block ([helpersSummary]). Every state is the server's.
 */
@Composable
fun HelperCards(helpers: List<JsonObject>, onOpen: (String) -> Unit) {
    if (helpers.isEmpty()) return
    var open by rememberSaveable { mutableStateOf(false) }
    val env = dev.outis.app.feature.chat.render.LocalChatEnv.current
    val scope = rememberCoroutineScope()
    val context = androidx.compose.ui.platform.LocalContext.current
    fun act(block: suspend DrawerApi.() -> Unit) {
        val api = env.api ?: return
        scope.runAction({ android.widget.Toast.makeText(context, it, android.widget.Toast.LENGTH_SHORT).show() }) { DrawerApi(api).block() }
    }
    dev.outis.app.core.ui.components.OutisCard(contentPadding = androidx.compose.foundation.layout.PaddingValues(0.dp)) {
        if (helpers.size >= 3) {
            dev.outis.app.core.ui.components.ListRow(
                helpersSummary(helpers),
                icon = if (open) OutisIcons.ChevronDown else OutisIcons.ChevronRight,
                divider = open,
                onClick = { open = !open },
            )
            if (!open) return@OutisCard
        }
        val sorted = if (helpers.size >= 3) helpers.sortedBy { URGENCY.indexOf(it.s("status")).let { i -> if (i < 0) 99 else i } } else helpers
        sorted.forEachIndexed { i, h ->
            HelperCardLine(h, inBlock = helpers.size >= 3, onOpen = { h.s("id")?.let(onOpen) }, onStop = { h.s("id")?.let { id -> act { helperStop(id) } } }, onRetry = { h.s("id")?.let { id -> act { helperRetry(id) } } }, onContinue = { h.s("id")?.let { id -> act { helperContinue(id) } } })
            if (i < sorted.lastIndex) dev.outis.app.core.ui.components.OutisDivider()
        }
    }
}

@Composable
private fun HelperCardLine(h: JsonObject, inBlock: Boolean, onOpen: () -> Unit, onStop: () -> Unit, onRetry: () -> Unit, onContinue: () -> Unit) {
    var expanded by rememberSaveable(h.s("id")) { mutableStateOf(false) }
    val status = h.s("status")
    val c = MaterialTheme.colorScheme
    val who = helperLabel(h)
    val live = status in HELPER_LIVE
    Column(Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth().clickable { expanded = !expanded }.padding(start = dev.outis.app.core.ui.Space.md, end = dev.outis.app.core.ui.Space.xs, top = dev.outis.app.core.ui.Space.xs, bottom = dev.outis.app.core.ui.Space.xs), verticalAlignment = Alignment.CenterVertically) {
            androidx.compose.foundation.layout.Box(Modifier.size(dev.outis.app.core.ui.Dimens.icon), contentAlignment = Alignment.Center) {
                when (status) {
                    "running", "queued" -> InlineSpinner()
                    "waiting", "paused" -> Icon(OutisIcons.Pause, null, Modifier.size(dev.outis.app.core.ui.Dimens.iconSmall), tint = c.primary)
                    "done" -> Icon(OutisIcons.Check, null, Modifier.size(dev.outis.app.core.ui.Dimens.iconSmall), tint = c.onSurfaceVariant)
                    else -> Icon(OutisIcons.Cross, null, Modifier.size(dev.outis.app.core.ui.Dimens.iconSmall), tint = c.error)
                }
            }
            Spacer(Modifier.width(dev.outis.app.core.ui.Space.sm))
            Column(Modifier.weight(1f)) {
                Text(who, style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(helperProgress(h), style = MaterialTheme.typography.labelSmall, color = c.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            if (helperCanContinue(h)) dev.outis.app.core.ui.components.OutisIconButton(OutisIcons.Play, "Continue $who", onClick = onContinue, size = dev.outis.app.core.ui.Dimens.controlSmall)
            if (status in RETRYABLE) dev.outis.app.core.ui.components.OutisIconButton(OutisIcons.Refresh, "Start $who again", onClick = onRetry, size = dev.outis.app.core.ui.Dimens.controlSmall)
            dev.outis.app.core.ui.components.OutisIconButton(OutisIcons.OpenExternal, "Open $who", onClick = onOpen, size = dev.outis.app.core.ui.Dimens.controlSmall)
            if (live) dev.outis.app.core.ui.components.OutisIconButton(OutisIcons.Cross, "Stop $who", onClick = onStop, size = dev.outis.app.core.ui.Dimens.controlSmall)
            Icon(if (expanded) OutisIcons.ChevronDown else OutisIcons.ChevronRight, null, Modifier.size(dev.outis.app.core.ui.Dimens.iconSmall), tint = c.onSurfaceVariant)
        }
        val report = (h.s("summary") ?: h.s("error")).orEmpty().trim()
        val preview = !live && report.isNotEmpty() && (if (inBlock) expanded else !expanded)
        Column(Modifier.padding(start = dev.outis.app.core.ui.Space.xl + dev.outis.app.core.ui.Space.md, end = dev.outis.app.core.ui.Space.md, bottom = dev.outis.app.core.ui.Space.xs)) {
            if (preview) dev.outis.app.feature.chat.RichText(report.lines().filter { it.isNotBlank() }.take(4).joinToString("\n"))
            if (expanded && !(inBlock && !live)) {
                if (live) {
                    val tail = h.a("tail").mapNotNull { it.obj() }.takeLast(3)
                    if (tail.isEmpty()) Text(if (status == "queued") "Waits for a model slot." else "Starting\u2026", style = MaterialTheme.typography.bodySmall, color = c.onSurfaceVariant)
                    tail.forEach { t ->
                        Text(
                            (if (t.s("kind") == "text") "\u201c${t.s("text").orEmpty()}\u201d" else t.s("text").orEmpty()) + (t.s("state")?.takeIf { t.s("kind") == "tool" }?.let { " \u00b7 $it" } ?: ""),
                            style = MaterialTheme.typography.bodySmall.copy(fontFamily = if (t.s("kind") == "tool") FiraCode else null), maxLines = 2, overflow = TextOverflow.Ellipsis,
                        )
                    }
                } else {
                    dev.outis.app.feature.chat.RichText(report.ifEmpty { "No result." })
                    if (report.length >= 600) Text("Open for the whole report.", style = MaterialTheme.typography.bodySmall, color = c.onSurfaceVariant)
                }
            }
        }
    }
}

/** Loop / wakeup chips of this chat ("Continues · 3 of 5 left") with Cancel (snapshot `wakeups`, chat/autonomy.js:129). */
@Composable
fun LoopChips(wakeups: List<JsonObject>, onCancel: (JsonObject) -> Unit) {
    wakeups.filter { it.s("status") in setOf("pending", "paused", null) }.forEach { w ->
        val n = w.i("loop_n") ?: 0
        val lead = if (w.s("status") == "paused") "Paused: continues" else "Continues"
        val label = if (n > 0) "$lead · ${w.i("loop_left") ?: 0} of $n left" else (w.s("loop_text") ?: w.s("when_text") ?: "Continues later")
        dev.outis.app.core.ui.components.Pill(
            label + (w.s("when_text")?.takeIf { n > 0 }?.let { " · $it" } ?: ""),
            icon = OutisIcons.Refresh,
            variant = dev.outis.app.core.ui.components.PillVariant.Input,
            onRemove = { onCancel(w) },
        )
    }
}

/**
 * Full-screen helper sub-chat: live transcript (polled `GET /api/autonomy/helpers/{hid}` every 1.5 s,
 * like SUBCHAT_POLL_MS in static/js/chat/autonomy.js:35), steer box, in-card approval, Stop / Retry.
 */
@Composable
fun HelperSubChat(helperId: String, api: OutisApi, chatTitle: String? = null, onClose: () -> Unit) {
    val d = remember(api) { DrawerApi(api) }
    val scope = rememberCoroutineScope()
    var data by remember { mutableStateOf<JsonObject?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var steer by rememberSaveable(helperId) { mutableStateOf("") }
    val context = androidx.compose.ui.platform.LocalContext.current
    val drafts = remember(context) { dev.outis.app.feature.chat.composer.ComposerStore(context) }
    val draftKey = data?.s("session_id")?.takeIf { !dev.outis.app.feature.chat.list.IncognitoChats.contains(it) }
        ?.let { dev.outis.app.feature.chat.composer.ComposerStore.helperKey(it, helperId) }
    var draftRead by remember(helperId) { mutableStateOf(false) }
    LaunchedEffect(draftKey) {
        val key = draftKey ?: return@LaunchedEffect
        if (steer.isBlank()) steer = drafts.draft(key)
        draftRead = true
    }
    LaunchedEffect(steer, draftRead) {
        if (!draftRead || draftKey == null) return@LaunchedEffect
        // not cut off when the screen closes
        kotlinx.coroutines.withContext(kotlinx.coroutines.NonCancellable) { drafts.setDraft(draftKey, steer) }
    }
    var tick by remember { mutableIntStateOf(0) }
    var older by remember(helperId) { mutableStateOf<List<JsonObject>>(emptyList()) }
    var noMore by remember(helperId) { mutableStateOf(false) }
    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(helperId, tick) {
        val poll = dev.outis.app.core.platform.events.JobPoll(1500)
        while (true) {
            dev.outis.app.core.ui.awaitResumed(lifecycle)
            attempt { d.helper(helperId) }.onSuccess { data = it; error = null }.onFailure { error = it.userText() }
            if (data?.s("status") !in HELPER_LIVE && data != null) break
            poll.pause()
        }
    }
    fun act(block: suspend () -> Unit) {
        scope.launch {
            dev.outis.app.core.ui.attempt { block() }.onFailure { error = dev.outis.app.core.ui.errorLine(it) }
            tick++
        }
    }
    Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            Column(Modifier.fillMaxSize().imePadding()) {
                Row(Modifier.fillMaxWidth().padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
                    dev.outis.app.core.ui.components.OutisIconButton(OutisIcons.Back, "Close", onClick = onClose)
                    Column(Modifier.weight(1f)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            chatTitle?.let {
                                Text(it, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false).clickable(onClick = onClose))
                                Text(" \u203a ", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            Text(data?.let { helperLabel(it) } ?: "Helper", style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                        val st = data?.s("status")
                        Text(
                            data?.let { helperProgress(it) } ?: "",
                            style = MaterialTheme.typography.labelSmall,
                            color = when (st) { "running", "queued" -> MaterialTheme.colorScheme.primary; "waiting", "paused" -> MaterialTheme.colorScheme.primary; "done" -> MaterialTheme.colorScheme.onSurfaceVariant; null -> MaterialTheme.colorScheme.onSurfaceVariant; else -> MaterialTheme.colorScheme.error },
                        )
                    }
                    val status = data?.s("status")
                    if (status in HELPER_LIVE) dev.outis.app.core.ui.components.GhostButton("Stop", onClick = { act { d.helperStop(helperId) } }, small = true)
                    if (data?.let(::helperCanContinue) == true) dev.outis.app.core.ui.components.GhostButton("Continue", onClick = { act { d.helperContinue(helperId) } }, small = true)
                    if (status in RETRYABLE) dev.outis.app.core.ui.components.GhostButton("Start again", onClick = { act { d.helperRetry(helperId) } }, small = true)
                }
                error?.let { Text(it, Modifier.padding(horizontal = 16.dp), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
                val list = rememberLazyListState()
                val newest = data?.a("steps").orEmpty().mapNotNull { it.obj() }
                val from = newest.firstOrNull()?.i("n") ?: 0
                val steps = older.filter { (it.i("n") ?: 0) < from } + newest
                val first = steps.firstOrNull()?.i("n") ?: 1
                LaunchedEffect(newest.lastOrNull()?.i("n")) { if (steps.isNotEmpty()) list.animateScrollToItem(steps.size) }
                LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = list, contentPadding = androidx.compose.foundation.layout.PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    item {
                        data?.s("task")?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
                        data?.let { h ->
                            listOfNotNull(
                                h.s("check")?.takeIf { it.isNotBlank() }?.let { "done when: $it" },
                                h.s("persona")?.takeIf { it.isNotBlank() }?.let { "persona: $it" },
                            ).joinToString(" \u00b7 ").takeIf { it.isNotEmpty() }?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                        }
                        if (data == null && error == null) CircularProgressIndicator()
                        if (first > 1 && !noMore) dev.outis.app.core.ui.components.GhostButton("Show earlier steps", onClick = {
                            scope.launch {
                                dev.outis.app.core.ui.attempt { d.helperSteps(helperId, first) }
                                    .onSuccess { r ->
                                        val got = r.a("steps").mapNotNull { it.obj() }
                                        noMore = got.isEmpty()
                                        // steps that leave the newest page stay shown too
                                        older = got + steps
                                    }
                                    .onFailure { error = dev.outis.app.core.ui.errorLine(it) }
                            }
                        }, small = true)
                    }
                    items(steps) { st -> HelperStep(st) }
                    item {
                        data?.s("result")?.takeIf { it.isNotBlank() }?.let {
                            Text("Result", style = MaterialTheme.typography.labelLarge)
                            Text(it, style = MaterialTheme.typography.bodyMedium)
                        } ?: data?.s("summary")?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
                        data?.s("error")?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
                    }
                    data?.o("approval")?.takeIf { data?.s("status") == "waiting" }?.let { ap ->
                        item {
                            dev.outis.app.core.ui.components.OutisCard(selected = true) {
                                Text("${data?.let(::helperLabel) ?: "The helper"} asks to do this", style = MaterialTheme.typography.titleSmall)
                                ap.s("summary")?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
                                ap.s("run_scope_words")?.takeIf { it.isNotBlank() }?.let { Text("Runs $it", style = MaterialTheme.typography.bodySmall) }
                                ap.a("effect_words").mapNotNull { (it as? kotlinx.serialization.json.JsonPrimitive)?.content }.takeIf { it.isNotEmpty() }
                                    ?.let { Text("This can ${it.joinToString(", ")}.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                                ap.o("action").s("content")?.takeIf { it.isNotBlank() }?.let { HeldCallBody(ap.o("action").s("tool").orEmpty(), it, helperId) }
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 8.dp)) {
                                    dev.outis.app.core.ui.components.PrimaryButton(dev.outis.app.core.network.AppSpecs.current.approvalLabel("approve_task", "Allow this time"), onClick = { act { d.helperApproval(helperId, true) } }, small = true)
                                    dev.outis.app.core.ui.components.GhostButton("Deny", onClick = { act { d.helperApproval(helperId, false) } }, small = true)
                                }
                            }
                        }
                    }
                }
                val goes = data?.let(::helperCanContinue) == true
                if (goes || data?.s("status") in HELPER_LIVE) {
                    Row(Modifier.fillMaxWidth().padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        dev.outis.app.core.ui.components.OutisTextField(steer, { steer = it }, Modifier.weight(1f), placeholder = if (goes) "Message it; it then goes on" else "Steer this helper")
                        Spacer(Modifier.width(8.dp))
                        dev.outis.app.core.ui.components.PrimaryButton("Send", enabled = steer.isNotBlank(), onClick = { val t = steer.trim(); steer = ""; act { if (goes) d.helperContinue(helperId, t) else d.helperSteer(helperId, t) } }, small = true)
                    }
                }
            }
        }
    }
}

@Composable
private fun HelperStep(st: JsonObject) {
    val kind = st.s("kind") ?: "text"
    when (kind) {
        "tool" -> Row(verticalAlignment = Alignment.CenterVertically) {
            val state = st.s("state")
            Icon(
                if (state == "error" || state == "failed") OutisIcons.Cross else OutisIcons.Tool, null, Modifier.size(14.dp),
                tint = if (state == "error" || state == "failed") MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.width(6.dp))
            Text(
                listOfNotNull(st.s("tool"), st.s("text") ?: st.s("command")).joinToString(" · "),
                style = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode),
                maxLines = 3, overflow = TextOverflow.Ellipsis,
            )
        }
        "compacted", "review", "ask" -> Text(st.s("text").orEmpty(), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        "steer" -> Text(st.s("text").orEmpty().let { if (Regex("^(You|Lookout|Main agent|Outis): ").containsMatchIn(it)) it else "You: $it" }, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.primary)
        else -> Text(st.s("text").orEmpty(), style = MaterialTheme.typography.bodyMedium)
    }
}
