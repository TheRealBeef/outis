package dev.outis.app.feature.automations

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.codeBg
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import java.time.Instant

/** A labelled value line inside a card (the web's `automation-kv` rows). */
@Composable
private fun KeyValue(label: String, value: String) {
    Column(Modifier.fillMaxWidth().padding(vertical = Space.xxs)) {
        Text(label, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
        Text(value, style = MaterialTheme.typography.bodyMedium)
    }
}

/** One automation: state, schedule, delivery, held call, remembered approvals, actions and its run log (web automations/detail.js). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun AutomationDetailScreen(api: AutomationsApi, id: String, nav: AutoNav) {
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    var automation by remember { mutableStateOf<Automation?>(null) }
    var runs by remember { mutableStateOf<List<AutomationRun>>(emptyList()) }
    var total by remember { mutableIntStateOf(0) }
    var hasMore by remember { mutableStateOf(false) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var key by remember { mutableIntStateOf(0) }
    var menu by remember { mutableStateOf(false) }
    var promptOpen by remember { mutableStateOf(true) }
    var confirm by remember { mutableStateOf<Confirm?>(null) }
    var now by remember { mutableStateOf(Instant.now()) }
    var clearRuns by remember { mutableStateOf(false) }
    var base by remember { mutableStateOf("") }
    val actions = remember { AutomationActions(api, scope, snackbar) { key++ } }
    LaunchedEffect(Unit) { base = api.baseUrl().orEmpty().trimEnd('/') }
    LaunchedEffect(id) { dev.outis.app.core.ui.attempt { api.seen.viewed(dev.outis.app.core.network.Seen.AUTOMATIONS, listOf(id)) } }

    var quiet by remember { mutableStateOf(false) }
    dev.outis.app.core.platform.events.OnLive("automations", busy = { confirm != null || clearRuns }) { quiet = true; key++ }
    LaunchedEffect(key) {
        if (!quiet) loading = true
        quiet = false
        try {
            automation = api.get(id)
            val page = api.runs(id, 0)
            runs = page.runs; total = page.total; hasMore = page.hasMore
            error = null
        } catch (e: Exception) {
            error = e.userText()
        }
        now = Instant.now()
        loading = false
    }

    Scaffold(
        topBar = {
            OutisTopBar(automation?.name ?: "Automation", onBack = { nav.pop() }, accentTitle = false) {
                if (automation != null) OutisIconButton(AutomationsIcons.Kebab, "More actions", onClick = { menu = true })
            }
        },
        snackbarHost = { OutisSnackbarHost(snackbar) },
    ) { pad ->
        AutoList(loading, error, automation == null, "Automation not found.", onRefresh = { key++ }, modifier = Modifier.padding(pad)) {
            val a = automation!!
            val st = AutomationLogic.state(a)
            item {
                OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), title = AutomationLogic.typeLabel(a), headerAction = { StateBadge(st) }) {
                    KeyValue("When", AutomationLogic.triggerText(a))
                    if (a.triggerType == "event" && a.triggerEvent == TriggerLogic.EXPECT_EVENT) {
                        TriggerLogic.describeExpect(a.triggerExpect).takeIf { it.isNotEmpty() }?.let { KeyValue("Expects", "$it; runs once per missed period") }
                        TriggerLogic.describeConditions(a.eventFilter).takeIf { it.isNotEmpty() }?.let { KeyValue("Counts", "only events where $it") }
                        KeyValue("Last seen", a.expectLastSeen?.let { AutomationLogic.absTime(it) } ?: "not yet")
                    } else if (a.triggerType == "event") {
                        TriggerLogic.describeFolder(a.triggerFolder).takeIf { it.isNotEmpty() }?.let { KeyValue("Watches", it) }
                        TriggerLogic.describeConditions(a.eventFilter).takeIf { it.isNotEmpty() }?.let { KeyValue("Only", "when $it") }
                    }
                    if (a.triggerType == "event" || a.triggerType == "webhook") {
                        TriggerLogic.describeWindow(a.triggerWindow).takeIf { it.isNotEmpty() }?.let { KeyValue("Window", "$it; outside it, triggers wait for the window") }
                        a.runModeText?.takeIf { it.isNotBlank() }?.let { KeyValue("While running", it) }
                        a.triggerBatchText?.takeIf { it.isNotBlank() }?.let { KeyValue("Collects", it) }
                    }
                    if (a.status == "active" && a.nextRuns.isNotEmpty()) {
                        KeyValue("Next", a.nextRuns.joinToString(", ") { AutomationLogic.localTime(it) } + (a.timezone?.let { " ($it)" } ?: ""))
                    }
                    KeyValue("Delivery", AutomationLogic.deliveryText(a))
                    KeyValue("Category", AutomationLogic.categoryFor(a) + if (a.tags.isNotEmpty()) "  " + a.tags.joinToString(" ") { "#$it" } else "")
                    AutomationLogic.lastRunLine(a, now)?.let { KeyValue("Last run", it.removePrefix("Last run: ")) }
                    a.waitingReason?.takeIf { it.isNotBlank() }?.let { KeyValue("Waiting", it) }
                    AutomationLogic.alertsText(a)?.let { KeyValue("Failure alerts", it) }
                    QualityLogic.rows(a).forEach { (k, v) -> KeyValue(k, v) }
                    if (a.gatherContext) KeyValue("Context", "Gathers related wiki pages, entities and memories before each run")
                    if (a.overnight) KeyValue("Runs", "In the overnight window: a due run waits in Automations > Queue until you are away")
                    if (a.sinceViewed) KeyValue("Since last look", "What changed on items you opened, since you last opened each, goes into each run")
                    if (a.replyNote.isNotBlank()) KeyValue("Your replies", "Saved, dated, to the wiki page ${replyNotePage(a.replyNote)}")
                    FlowRow(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                        if (st == AutomationState.RUNNING) PrimaryButton("Stop", onClick = { actions.stop(a) }, small = true)
                        else if (AutomationLogic.canStart(a)) PrimaryButton("Run now", onClick = { actions.runNow(a) }, small = true)
                        if (st != AutomationState.RUNNING && (a.canDryRun ?: (a.automationType == "llm")) && AutomationLogic.canStart(a)) GhostButton("Test (no changes)", onClick = { actions.dryRun(a) }, small = true)
                        if (st == AutomationState.WAITING && AutomationLogic.canStart(a)) GhostButton("Run anyway", onClick = { actions.runNow(a, force = true) }, small = true)
                        if (a.status == "paused") {
                            if (AutomationLogic.canStart(a)) GhostButton("Resume", onClick = { actions.setEnabled(a, true) }, small = true)
                        } else if (a.status != "completed") GhostButton("Pause", onClick = { actions.setEnabled(a, false) }, small = true)
                        GhostButton("Edit", onClick = { nav.push(AutoScreen.Form(a.id)) }, small = true)
                        GhostButton("Adjust", onClick = { actions.adjust(a.id, null, nav::openChat) }, small = true)
                        if (st == AutomationState.FAILED) GhostButton("Dismiss", onClick = { actions.dismissFailure(a) }, small = true)
                        if (a.noRepeats && a.reportedCount > 0) GhostButton("Forget reported items", onClick = { actions.forgetReported(a) }, small = true)
                    }
                }
            }
            item(key = "talk") {
                dev.outis.app.core.ui.ItemTalkBox(api.outis, "automation", a.id, Modifier.padding(horizontal = Space.gutter, vertical = Space.xs),
                    onChanged = { quiet = true; key++ })
            }
            if (a.triggerType == "webhook" && !a.webhookToken.isNullOrBlank()) item {
                WebhookCard(api, a, base, snackbar) { key++ }
            }
            if (!AutomationLogic.canStart(a)) item {
                Banner("This built-in was retired; Run now and Resume are off.", Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), tone = BannerTone.Warn)
            }
            AutomationsJson.held(a)?.let { h ->
                item { HeldCallCard(a, h, onAnswer = { confirm = it }, actions = actions) }
            }
            if (a.approvalRules.isNotEmpty()) {
                item {
                    Column {
                        SectionHeader("Remembered approvals", count = a.approvalRules.size)
                        Text(
                            "Your answers to held calls on this automation. Matching calls run (Allow) or are refused (Refuse) without asking; hard-blocked commands never run.",
                            Modifier.padding(horizontal = Space.gutter).padding(bottom = Space.xs),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.muted,
                        )
                    }
                }
                cardItems(a.approvalRules, key = { "r:" + it.id }) { r ->
                    val deny = r.decision == "deny"
                    ListRow(
                        title = r.description ?: r.tool.orEmpty(),
                        subtitle = listOfNotNull(
                            r.createdAt?.let { AutomationLogic.relTime(Instant.ofEpochMilli((it * 1000).toLong()).toString(), now) },
                            r.note.takeIf { it.isNotBlank() },
                        ).joinToString(" · ").ifEmpty { null },
                        leading = { Badge(if (deny) "Refuse" else "Allow", tone = if (deny) BadgeTone.Error else BadgeTone.Success) },
                        divider = true,
                        trailing = { LinkButton("Remove", onClick = { confirm = Confirm.RemoveRule(r) }) },
                    )
                }
            }
            if (!a.prompt.isNullOrBlank() && a.automationType != "action") {
                item { CollapsibleSectionHeader("Prompt", expanded = promptOpen, onToggle = { promptOpen = !promptOpen }) }
                if (promptOpen) item {
                    OutisCard(Modifier.padding(horizontal = Space.gutter)) {
                        SelectionContainer { Text(a.prompt, style = MaterialTheme.typography.bodyMedium) }
                    }
                }
            }
            if (a.automationType == "llm") item(key = "lessons") { LessonsCard(api, a, snackbar) { quiet = true; key++ } }
            item(key = "versions") { VersionsCard(api, a, runs, snackbar) { quiet = true; key++ } }
            item {
                SectionHeader("Runs", count = total, action = {
                    if (total > 1) LinkButton("Clear old runs", onClick = { clearRuns = true })
                })
            }
            if (runs.isEmpty()) item {
                CardGroup(null) { EmptyState("No runs yet.") }
            }
            cardItems(runs, key = { it.id }) { r -> RunRow(r, now, showAutomation = false) { nav.push(AutoScreen.Run(r.id)) } }
            if (hasMore) item {
                LinkButton("Load older runs", onClick = {
                    scope.launch {
                        try {
                            val page = api.runs(id, runs.size)
                            runs = runs + page.runs; hasMore = page.hasMore; total = page.total
                        } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
                    }
                }, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
            }
        }
    }
    val a = automation
    if (menu && a != null) {
        ActionSheet(
            a.name,
            rowActions(a, nav, actions, includeOpen = false, onDelete = { actions.delete(a) { restored -> if (restored) key++ else nav.pop() } }),
            onDismiss = { menu = false },
        )
    }
    if (clearRuns && a != null) {
        ClearOldRunsDialog(api, listOf(a), a.id, a.name, onDismiss = { clearRuns = false }) { n, batch, name ->
            scope.runsTrashUndo(api, snackbar, n, listOfNotNull(batch), "$n run${if (n == 1) "" else "s"} of $name moved to the Trash") { key++ }
        }
    }
    val c = confirm
    if (c != null && a != null) {
        val h = AutomationsJson.held(a)
        when (c) {
            Confirm.DenyRemember -> ConfirmDialog(
                "Deny and remember",
                "Refuse calls like this on \"${a.name}\" from now on? Later runs get \"you denied this for this automation\" for any call matching: " +
                    "${h?.rememberAs?.ifBlank { h.tool } ?: ""}. You can remove this under Remembered approvals.",
                "Deny and remember", onDismiss = { confirm = null },
            ) { if (h != null) actions.denyRemember(a, h) }
            Confirm.AllowTool -> {
                val name = AutomationLogic.toolLabel(h?.tool)
                ConfirmDialog(
                    "Always allow for this automation",
                    "Always allow $name for \"${a.name}\"? It is added to this automation's tools, so later runs can use it without it counting as outside the automation. " +
                        "The safety checks still apply: a call they flag (for example after the run read outside content) can still ask you. " +
                        "This held call is approved once and the automation runs again now. You can remove the tool later by editing the automation.",
                    "Allow and re-run", onDismiss = { confirm = null },
                ) { if (h != null) actions.allowTool(a, h) }
            }
            is Confirm.RemoveRule -> ConfirmDialog(
                "Remove remembered approval",
                "Forget this remembered ${if (c.rule.decision == "deny") "denial" else "approval"}? Matching calls ask again. (${c.rule.description.orEmpty()})",
                "Remove", onDismiss = { confirm = null },
            ) { actions.removeRule(a, c.rule) }
        }
    }
}

internal sealed interface Confirm {
    data object DenyRemember : Confirm
    data object AllowTool : Confirm
    data class RemoveRule(val rule: ApprovalRule) : Confirm
}

/** The held call box (web automations/detail.js:250-298): tool, reviewer, why, fields or the exact call, answers. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun HeldCallCard(a: Automation, h: HeldCall, onAnswer: (Confirm) -> Unit, actions: AutomationActions) {
    val open = !h.approved
    val shape = h.rememberAs
    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), title = AutomationLogic.heldTitle(h), icon = OutisIcons.Warning) {
        if (h.tool.isNotBlank()) KeyValue("Tool", h.tool)
        val review = h.review
        val reviewReason = (review?.get("reason") as? kotlinx.serialization.json.JsonPrimitive)?.content
        val risk = (review?.get("risk") as? kotlinx.serialization.json.JsonPrimitive)?.content
        if (!reviewReason.isNullOrBlank()) KeyValue("Reviewer" + (risk?.let { " ($it risk)" } ?: ""), reviewReason)
        if (!h.reason.isNullOrBlank() && h.reason != reviewReason) KeyValue("Held because", h.reason)
        val fields = AutomationLogic.heldCallFields(h.command)
        fields?.forEach { (k, v) -> KeyValue(k, v.ifEmpty { "(empty)" }) }
        if (h.command.isNotBlank()) {
            Text(
                if (fields == null) "Exact call (approve only if this is what you expect)" else "Exact call",
                Modifier.padding(top = Space.sm),
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.muted,
            )
            SelectionContainer {
                Text(
                    h.command,
                    Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.codeBg, OutisShapes.control).padding(Space.sm),
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = FontFamily.Monospace,
                )
            }
        }
        if (open) {
            val help = buildList {
                if (shape.isNotBlank()) add("Approve and remember: runs now; later calls matching $shape run without asking.")
                add("Approve once: only this exact call, this time; the next one asks again.")
                if (shape.isNotBlank()) add("Deny and remember: drops it; later matching calls are refused without asking.")
            }
            Text(help.joinToString("\n"), Modifier.padding(top = Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
        FlowRow(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (open && shape.isNotBlank()) PrimaryButton("Approve and remember", onClick = { actions.approveHeld(a, h, true) }, small = true)
            if (open) GhostButton("Approve once", onClick = { actions.approveHeld(a, h, false) }, small = true)
            if (open && a.automationType == "llm" && h.tool.isNotBlank()) GhostButton("Always allow for this automation", onClick = { onAnswer(Confirm.AllowTool) }, small = true)
            if (open && shape.isNotBlank()) DangerButton("Deny and remember", onClick = { onAnswer(Confirm.DenyRemember) }, small = true)
            GhostButton("Dismiss", onClick = { actions.dismissHeld(a) }, small = true)
        }
    }
}


/**
 * A webhook automation's URL, Copy, Regenerate (confirm) and "Send test payload" (web automations/detail.js:337-353,
 * `_sendTestPayload`, `regen-webhook` handler; `POST /{id}/webhook-regenerate`, `POST /{id}/test-payload`).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun WebhookCard(api: AutomationsApi, a: Automation, base: String, snackbar: SnackbarHostState, reload: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val url = "$base/api/automations/${java.net.URLEncoder.encode(a.id, "UTF-8").replace("+", "%20")}/webhook/${java.net.URLEncoder.encode(a.webhookToken.orEmpty(), "UTF-8")}"
    var regen by remember { mutableStateOf(false) }
    var payload by remember { mutableStateOf("") }
    var msg by remember { mutableStateOf("") }
    var sending by remember { mutableStateOf(false) }
    var testOpen by remember { mutableStateOf(false) }
    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), title = "Webhook") {
        SelectionContainer {
            Text(url, Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.codeBg, OutisShapes.control).padding(Space.sm),
                style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
        }
        FlowRow(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            GhostButton("Copy", onClick = { copyText(context, url); scope.launch { snackbar.showSnackbar("Copied") } }, small = true)
            GhostButton("Regenerate", onClick = { regen = true }, small = true)
            GhostButton(if (testOpen) "Hide test payload" else "Send test payload", onClick = { testOpen = !testOpen }, small = true)
        }
        Text("POST to this URL to run the automation. Anyone with the URL can trigger it.", Modifier.padding(top = Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        Text("curl -X POST '$url'", Modifier.padding(top = Space.xs), style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace, color = MaterialTheme.colorScheme.muted)
        Text(FormLogic.WEBHOOK_DATA_NOTE, Modifier.padding(top = Space.xs), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        if (testOpen) {
            dev.outis.app.core.ui.components.OutisTextField(
                payload, { payload = it }, Modifier.fillMaxWidth().padding(top = Space.sm), label = "Request body (JSON or plain text)",
                placeholder = "{\"alert\": \"disk full\", \"host\": \"nas\"}", singleLine = false, minLines = 3,
            )
            if (msg.isNotEmpty()) Text(msg, Modifier.padding(top = Space.xs), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            PrimaryButton("Send and run", enabled = !sending, loading = sending, small = true, modifier = Modifier.padding(top = Space.sm), onClick = {
                sending = true
                msg = "Sending…"
                scope.launch {
                    val body: kotlinx.serialization.json.JsonElement = payload.takeIf { it.isNotBlank() }?.let {
                        attempt { dev.outis.app.core.network.OutisJson.parseToJsonElement(it) }.getOrNull()
                    } ?: kotlinx.serialization.json.JsonPrimitive(payload)
                    msg = try {
                        val res = api.testPayload(a.id, body)
                        if (res.jb("queued")) res.js("message") ?: "The automation is running; the test data is queued for its next run."
                        else "Started with the test data. The result shows in Runs."
                    } catch (e: Exception) { e.userText() }
                    sending = false
                    reload()
                }
            })
        }
    }
    if (regen) {
        ConfirmDialog("Regenerate", "Make a new webhook URL? The current one stops working.", "Regenerate", onDismiss = { regen = false }) {
            scope.launch {
                try { api.regenerateWebhook(a.id); reload() } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
            }
        }
    }
}
