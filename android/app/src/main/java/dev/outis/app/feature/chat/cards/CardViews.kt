package dev.outis.app.feature.chat.cards

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.FiraCode
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.feature.chat.composer.icon
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.codeBg
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.InlineSpinner
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSwitch
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.o
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.s
import dev.outis.app.feature.chat.render.LocalChatEnv
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject

/** What a card can ask the chat to do. Implemented by the chat view model. */
interface CardActions {
    fun approval(card: Card.Approval, decision: String, reason: String?)
    /** Answers a question card: in the asking chat, the formatted answer is the message (with `question_id`). */
    fun answerQuestion(card: dev.outis.app.feature.questions.QuestionCard, answers: dev.outis.app.feature.questions.QAnswers) {}
    /** Dismisses a question card ([skip]: the agent goes on its assumptions). */
    fun dismissQuestion(card: dev.outis.app.feature.questions.QuestionCard, skip: Boolean) {}
    /** Sends [text] as the user's message (a rewrite card's request). */
    fun answerForm(text: String)
    fun draftResolve(card: Card.Draft, decision: String, args: JsonObject? = null, reason: String? = null, remember: String? = null)
    fun draftUndo(card: Card.Draft)
    fun refreshDraft(card: Card.Draft)
    fun planApprove(card: Card.Plan)
    fun planEdit(card: Card.Plan)
    fun planDrop(card: Card.Plan)
    fun planChange(card: Card.PlanChange, approve: Boolean, reason: String?)
    /** Resolve / Reopen / Remove (+ Undo) on a plan item; [onPlan] gets the updated plan. */
    fun planNoteAction(planId: String, note: JsonObject, action: String, onPlan: (JsonObject) -> Unit)
    /** Opens the Plan tab of the chat's drawer ("Open in the plan rail", plans/card.js:395). */
    fun openPlanPanel()
    fun personaUndo(card: Card.Persona)
    /** Switches to the suggested persona (agent/personaChooser.js:319 `_appendSwitchChip`). */
    fun personaSwitch(card: Card.Persona)
    /** Undo / Switch on the agent's chat type line. */
    fun chatTypeLine(card: Card.ChatType) {}
    fun openWeb(path: String)
    /** "Save as new version" of a draft whose document changed since (agent/draftCard.js:426). */
    fun draftSaveNewVersion(card: Card.Draft) {}
    /** Opens an app screen (a saved automation, a skill). */
    fun openFeature(key: String, arg: String?) {}
}

/** This chat's server question cards by id (`GET /api/questions?session_id=`): a card's state comes from here. */
val LocalQuestionCards = compositionLocalOf { emptyMap<String, dev.outis.app.feature.questions.QuestionCard>() }

/** True while this chat's turn streams (the approved plan card's "Running" vs "Paused after step N"). */
val LocalChatRunning = compositionLocalOf { false }

/** A card in the transcript: the bordered [OutisCard]; pending cards get the accent outline. */
@Composable
private fun CardBox(
    title: String? = null,
    icon: ImageVector? = null,
    accent: Boolean = false,
    headerAction: (@Composable androidx.compose.foundation.layout.RowScope.() -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit,
) {
    OutisCard(title = title, icon = icon, selected = accent, headerAction = headerAction, contentPadding = PaddingValues(Space.md)) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.sm), content = content)
    }
}

@Composable
private fun Muted(t: String) = Text(t, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)

@Composable
private fun OutsideBanner(text: String) = Banner(text, tone = BannerTone.Warn)

@Composable
fun CardView(card: Card, actions: CardActions) {
    when (card) {
        is Card.Approval -> ApprovalCardView(card, actions)
        is Card.Question -> {
            val q = LocalQuestionCards.current[card.q.id] ?: card.q
            dev.outis.app.feature.questions.QuestionCardView(q, onSubmit = { actions.answerQuestion(q, it) },
                onDismiss = { actions.dismissQuestion(q, it) }, openNote = { actions.openFeature("notes", it) })
        }
        is Card.Draft -> DraftCardView(card, actions)
        is Card.Plan -> PlanCardView(card, actions)
        is Card.PlanChange -> PlanChangeCardView(card, actions)
        is Card.Persona -> PersonaCardView(card, actions)
        is Card.ChatType -> ChatTypeLineView(card, actions)
        is Card.Line -> LineView(card)
        is Card.Unsupported -> UnsupportedRow(card.type, actions)
        is Card.VaultReveal -> LocalChatEnv.current.api?.let { api ->
            dev.outis.app.feature.vault.VaultRevealCard(api, card.ref, onOpenVault = { entry -> actions.openFeature("vault", entry) })
        }
        is Card.VaultProposal -> LocalChatEnv.current.api?.let { api ->
            dev.outis.app.feature.vault.VaultProposalCard(api, card.proposal, onOpenVault = { actions.openFeature("vault", "proposals") })
        }
        is Card.WikiRewrite -> LocalChatEnv.current.api?.let { api ->
            dev.outis.app.feature.notes.RewriteCard(api, card.ref, onSend = { actions.answerForm(it) },
                onOpenPage = { actions.openFeature("notes", it) })
        }
        is Card.Studio -> StudioCardView(card, actions)
    }
}

/** Storyboard / video timeline card (web storyboard/card.js, video/card.js): edited in the web app's window. */
@Composable
private fun StudioCardView(c: Card.Studio, actions: CardActions) {
    val length = c.seconds?.takeIf { c.isVideo && it > 0 }?.let { s -> val t = s.toInt(); "%d:%02d".format(t / 60, t % 60) }
    val changed = c.updatedAt?.let { dev.outis.app.core.ui.DateText.isoDateTime(it, fallback = "") }?.takeIf { it.isNotBlank() }?.let { "changed $it" }
    CardBox(
        title = (if (c.isVideo) "Timeline: " else "Storyboard: ") + c.title,
        icon = if (c.isVideo) OutisIcons.Video else OutisIcons.LayoutTemplate,
        headerAction = { LinkButton(if (c.isVideo) "Open timeline" else "Open storyboard", onClick = { actions.openWeb(c.webPath) }) },
    ) {
        Muted(listOfNotNull(c.countText, length, changed).joinToString(" · "))
    }
}

/** Generic row for a card-like item this app cannot draw (design §2.3). */
@Composable
fun UnsupportedRow(type: String, actions: CardActions) {
    Banner("This item needs a newer app ($type)", actionLabel = "Open in web", onAction = { actions.openWeb("/") })
}

@Composable
private fun LineView(card: Card.Line) {
    val icon = when (card.kind) {
        "lookout" -> OutisIcons.Warning
        "continuation" -> OutisIcons.Refresh
        else -> OutisIcons.ChevronRight
    }
    val uri = androidx.compose.ui.platform.LocalUriHandler.current
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(horizontal = Space.xs)) {
        Icon(icon, null, Modifier.size(14.dp()), tint = MaterialTheme.colorScheme.muted)
        Spacer(Modifier.width(Space.sm))
        Box(Modifier.weight(1f, fill = false)) { Muted(card.text) }
        if (card.href != null) LinkButton(card.action ?: "Open", onClick = { attempt { uri.openUri(card.href) } })
    }
}

private fun Int.dp() = androidx.compose.ui.unit.Dp(this.toFloat())

// ── Approval ────────────────────────────────────────────────────

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ApprovalCardView(c: Card.Approval, actions: CardActions) {
    var denying by remember(c.approvalId) { mutableStateOf(false) }
    var reason by rememberSaveable(c.approvalId) { mutableStateOf("") }
    if (!c.pending) {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(horizontal = Space.xs)) {
            Icon(if (c.resolved == CardResume.DENY) OutisIcons.Cross else OutisIcons.Check, null, Modifier.size(14.dp()), tint = MaterialTheme.colorScheme.muted)
            Spacer(Modifier.width(Space.sm))
            Muted((if (c.timedOut) "Denied: not answered in time" else "Approval answered") + (c.tool?.let { ": $it" } ?: ""))
        }
        return
    }
    CardBox(title = "Approval needed", icon = OutisIcons.Approval, accent = true) {
        (c.summary ?: c.description)?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
        if (c.description != null && c.summary != null) Muted(c.description)
        if (c.effects.isNotEmpty()) Muted("This can " + c.effects.joinToString(", ") + ".")
        c.denyAt?.let { denyAt ->
            var now by remember(c.approvalId) { mutableStateOf(System.currentTimeMillis()) }
            LaunchedEffect(c.approvalId) {
                while (ApprovalDeadline.line(denyAt, now) != null) {
                    kotlinx.coroutines.delay(15_000)
                    now = System.currentTimeMillis()
                }
            }
            Muted(ApprovalDeadline.line(denyAt, now) ?: "Not answered in time: denied.")
        }
        dev.outis.app.feature.vault.VaultCardText.approvalLines(c.raw)?.let { Muted(it) }
        c.raw.s("run_scope_words")?.let { Muted(it) }
        c.content?.takeIf { it.isNotBlank() }?.let { HeldCallBody(c.tool.orEmpty(), it, c.approvalId) }
        if (denying) {
            OutisTextField(reason, { reason = it }, Modifier.fillMaxWidth(), placeholder = "Reason (optional)", singleLine = false)
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                DangerButton("Deny", onClick = { actions.approval(c, CardResume.DENY, reason) }, small = true)
                GhostButton("Back", onClick = { denying = false }, small = true)
            }
        } else {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                PrimaryButton(dev.outis.app.core.network.AppSpecs.current.approvalLabel("approve_task", "Allow this time"), onClick = { actions.approval(c, CardResume.ALLOW_ONCE, null) }, small = true)
                if (c.canAllowForChat) GhostButton(dev.outis.app.core.network.AppSpecs.current.approvalLabel("approve", "Allow for this chat"), onClick = { actions.approval(c, CardResume.ALLOW_CHAT, null) }, small = true)
                GhostButton("Deny", onClick = { denying = true }, small = true)
            }
        }
    }
}

// ── Draft ───────────────────────────────────────────────────────

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun DraftCardView(c: Card.Draft, actions: CardActions) {
    val confirmed = c.raw.containsKey("stale")
    LaunchedEffect(c.draftId) { if (!confirmed) actions.refreshDraft(c) }
    var editing by remember(c.draftId) { mutableStateOf(false) }
    var reason by rememberSaveable(c.draftId) { mutableStateOf("") }
    val edits = remember(c.draftId) { mutableStateMapOf<String, String>() }
    val d = c.raw
    val review = d.b("review") || (d.containsKey("user_action") && d["user_action"] !is kotlinx.serialization.json.JsonNull)
    val wizard = d.b("wizard_preview")
    val notice = d.b("notice") && c.status == "saved"
    // agent/draftCard.js: a card that starts something: own button, never "don't ask again"
    val starts = d.b("starts")
    val saveLabel = d.s("save_label")?.takeIf { it.isNotBlank() } ?: "Save"
    var sheet by remember(c.draftId) { mutableStateOf(false) }
    val uri = androidx.compose.ui.platform.LocalUriHandler.current
    CardBox(
        title = (if (c.pending) (if (wizard) "Preview: " else "Proposed: ") else if (notice && d.s("undone") != "true") "Saved: " else "") + c.title,
        icon = DraftIcon, accent = c.pending,
        headerAction = if (wizard && c.pending) ({ LinkButton("Show in a sheet", onClick = { sheet = true }) }) else null,
    ) {
        c.label?.let { if (it != c.title) Muted(it) }
        if (c.untrustedSeen && c.pending) {
            OutsideBanner(c.untrustedNote ?: "Outside content was read in this ${if (d.b("chat_marked")) "chat" else "turn"}, so this change asks first; check every field.")
        }
        if (c.pending && review) d.a("reasons").mapNotNull { (it as? JsonPrimitive)?.content }.forEach { Muted("\u2022 $it") }
        if (c.pending && d.b("review")) d.a("family_effects").mapNotNull { it.obj() }.takeIf { it.isNotEmpty() }?.let { fx ->
            Banner(fx.joinToString("\n") { f -> (f.s("label") ?: f.s("id").orEmpty()) + (if (f.b("added")) " (new)" else "") + ": " + (f.s("note") ?: "can change things") }, tone = BannerTone.Warn)
        }
        if (c.kind == "update" && c.changes.isNotEmpty()) {
            c.changes.forEach { (label, before, after) ->
                Text(label, style = MaterialTheme.typography.labelMedium)
                before?.let { Text(it, style = MaterialTheme.typography.bodySmall, textDecoration = TextDecoration.LineThrough, color = MaterialTheme.colorScheme.muted) }
                after?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
            }
        } else {
            c.fields.forEach { (k, v) ->
                Column {
                    Text(k, style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                    Text(v, style = MaterialTheme.typography.bodySmall)
                }
            }
        }
        if (c.pending && wizard) Muted("Live preview: it updates as you answer. When it looks right, Save (or Edit first).")
        d.s("plan_text")?.takeIf { c.pending && it.isNotBlank() }?.let { plan ->
            var open by remember { mutableStateOf(false) }
            LinkButton(if (open) "Hide what the server checked" else "What the server checked", onClick = { open = !open })
            if (open) Text(plan, style = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode), modifier = Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.codeBg, OutisShapes.control).padding(Space.sm))
        }
        val docConflict = confirmed && c.stale && d.s("object_type") == "documents" && c.kind == "update"
        if (docConflict) {
            Muted("The document changed since this card was made. Save as a new version keeps both in its history, or discard it.")
        } else if (c.stale) Muted("The ${c.label ?: "automation"} changed since this draft was made; Save is off. Discard it and ask again.")
        when (c.status) {
            "pending" -> {
                if (editing && c.form.isNotEmpty()) {
                    c.form.forEach { f ->
                        val cur = edits[f.key] ?: f.value
                        when (f.kind) {
                            "bool" -> Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(f.label, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                                OutisSwitch(cur == "true", { edits[f.key] = it.toString() })
                            }
                            "select" -> {
                                Text(f.label, style = MaterialTheme.typography.labelMedium)
                                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                                    f.options.forEach { o -> Pill(o, selected = cur == o, onClick = { edits[f.key] = o }) }
                                }
                            }
                            else -> OutisTextField(cur, { edits[f.key] = it }, Modifier.fillMaxWidth(), label = f.label, singleLine = f.kind != "long")
                        }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        PrimaryButton(saveLabel, enabled = confirmed && !c.stale, small = true, onClick = {
                            val args = buildJsonObject { edits.forEach { (k, v) -> put(k, JsonPrimitive(v)) } }
                            actions.draftResolve(c, "save", args = args)
                            editing = false
                        })
                        GhostButton("Cancel", onClick = { editing = false; edits.clear() }, small = true)
                    }
                } else if (!c.informational || c.raw.containsKey("review") || c.raw.containsKey("user_action")) {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                        if (docConflict) PrimaryButton("Save as new version", small = true, onClick = { actions.draftSaveNewVersion(c) })
                        if (c.kind == "delete") DangerButton("Delete", enabled = confirmed && !c.stale, small = true, onClick = { actions.draftResolve(c, "save") })
                        else if (!docConflict) PrimaryButton(saveLabel, enabled = confirmed && !c.stale, small = true, onClick = { actions.draftResolve(c, "save") })
                        if (c.form.isNotEmpty() && c.editable && confirmed && !c.stale) GhostButton("Edit", onClick = { editing = true }, small = true)
                        GhostButton(if (d.b("review")) "Skip" else "Discard", onClick = { actions.draftResolve(c, "discard", reason = reason.takeIf { !review }) }, small = true)
                    }
                    if (!review) OutisTextField(reason, { reason = it }, Modifier.fillMaxWidth(), placeholder = "Reason, sent with Discard (optional)")
                    if (confirmed && !c.stale && !review && !starts) {
                        Muted("Save and don't ask again:")
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                            LinkButton("In this chat", onClick = { actions.draftResolve(c, "save", remember = "chat") })
                            LinkButton("For this ${c.label ?: "item"}", onClick = { actions.draftResolve(c, "save", remember = "object") })
                        }
                    }
                }
            }
            "saved" -> Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(OutisIcons.Check, null, Modifier.size(Dimens.iconSmall), tint = MaterialTheme.colorScheme.success)
                Spacer(Modifier.width(Space.sm))
                Text(c.resultText ?: "Saved", style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                val rid = d.s("result_id")
                if (rid != null && d.s("undone") != "true" && c.kind != "delete") {
                    val type = d.s("object_type")
                    when {
                        type == null || type == "automations" -> LinkButton("Open", onClick = { actions.openFeature("automations", rid) })
                        type == "skills" -> LinkButton("Open", onClick = { actions.openFeature("skills", rid) })
                        d.s("open_href") != null -> LinkButton("Open", onClick = { attempt { uri.openUri(d.s("open_href")!!) } })
                    }
                }
                if (c.undoAvailable) LinkButton("Undo", onClick = { actions.draftUndo(c) })
            }
            "saving" -> Muted("Saving")
            else -> Muted(
                when (c.status) {
                    "discarded" -> "Discarded"
                    "expired" -> "Expired"
                    "failed" -> "Failed" + (c.note?.let { ": $it" } ?: "")
                    else -> c.status
                } + if (c.raw.s("undone") == "true") " (undone)" else "",
            )
        }
    }
    if (sheet) DraftPreviewSheet(c) { sheet = false }
}

/** A wizard's live preview in a sheet (agent/draftCard.js "Show the preview in a side panel"; a phone has no side panel). */
@Composable
private fun DraftPreviewSheet(c: Card.Draft, onDismiss: () -> Unit) {
    dev.outis.app.core.ui.components.OutisSheet(onDismiss = onDismiss, title = "Preview: " + c.title, icon = DraftIcon) {
        Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            c.fields.forEach { (k, v) ->
                Column {
                    Text(k, style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                    Text(v, style = MaterialTheme.typography.bodyMedium)
                }
            }
        }
    }
}

// ── Plan ────────────────────────────────────────────────────────

private val PLAN_STATUS = mapOf("proposed" to "Proposed", "approved" to "Approved", "done" to "Done", "dropped" to "Dropped")

/**
 * Plan card (plans/card.js:362 `_fill`). The live plan (`GET /api/plans/{id}`) replaces the saved snapshot,
 * so the buttons follow the plan's status now; they show only once that read confirmed it.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PlanCardView(c: Card.Plan, actions: CardActions) {
    val env = LocalChatEnv.current
    val running = LocalChatRunning.current
    var live by remember(c.planId) { mutableStateOf<JsonObject?>(null) }
    var tick by remember { mutableStateOf(0) }
    LaunchedEffect(c.planId, c.status, tick) {
        val api = env.api ?: return@LaunchedEffect
        attempt { CardsApi(api).plan(c.planId) }.getOrNull()?.let { live = it }
    }
    val plan = live ?: c.raw
    val confirmed = live != null
    val status = plan.s("status")?.takeIf { it in PLAN_STATUS } ?: c.status
    val card = (if (live != null) CardParser.plan(plan) else null) ?: c
    val kind = if (plan.s("kind") == "checklist") "Checklist: " else "Plan: "
    CardBox(
        title = kind + card.title,
        icon = PlanIcon,
        accent = status == "proposed",
        headerAction = { dev.outis.app.core.ui.components.Badge(PLAN_STATUS[status] ?: status, tone = if (status == "proposed") dev.outis.app.core.ui.components.BadgeTone.Accent else dev.outis.app.core.ui.components.BadgeTone.Neutral) },
    ) {
        card.goal?.takeIf { it.isNotBlank() }?.let { Muted(it) }
        PlanSteps(plan)
        PlanRisks(plan)
        PlanNotesList(plan)
        PlanAddedItems(plan, editable = confirmed && status != "dropped") { note, action ->
            actions.planNoteAction(c.planId, note, action) { live = it }
        }
        val review = plan.o("review")
        when {
            review?.s("action") == "approved" && (status == "approved" || status == "done") ->
                Muted("Approved by auto-review" + (review.s("reason")?.takeIf { it != "ok" }?.let { ": $it" } ?: "."))
            review?.s("action") == "held" && status == "proposed" ->
                Muted("Auto-review held this plan for you: " + (review.s("reason") ?: "it needs your approval."))
        }
        if (plan.s("untrusted") == "true") OutsideBanner("Made after outside content was read; check each step.")
        if (status == "approved") {
            val steps = plan.a("steps").mapNotNull { it.obj() }
            val done = steps.count { it.b("done") }
            val tally = "$done of ${steps.size} steps done."
            val work = dev.outis.app.feature.chat.LocalChatWork.current
            Muted(when {
                running -> "Running: $tally"
                work.pause != null -> "Paused: $tally"
                work.helpersWork -> "Running, by its helpers: $tally"
                work.goalAsks -> "Waiting for you: $tally"
                work.goalRuns -> "Running: $tally"
                done > 0 -> "Paused after step $done: $tally"
                else -> "Not started: $tally"
            })
            LinkButton("Open in the plan rail", onClick = actions::openPlanPanel)
        }
        if (confirmed) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                when (status) {
                    "proposed" -> {
                        PrimaryButton(if (card.brief) "Start" else "Approve and run", onClick = { actions.planApprove(card); if (card.brief) tick++ }, small = true)
                        val run = dev.outis.app.feature.projects.RunChats.get(env.sessionId)
                        if (card.brief && run != null) GhostButton("See the proposal", onClick = { actions.openFeature("projects", "${run.projectId}/work") }, small = true)
                        GhostButton("Edit plan", onClick = { actions.planEdit(card) }, small = true)
                        GhostButton("Drop", onClick = { actions.planDrop(card); tick++ }, small = true)
                    }
                    "approved" -> {
                        GhostButton("Edit plan", onClick = { actions.planEdit(card) }, small = true)
                        GhostButton("Drop", onClick = { actions.planDrop(card); tick++ }, small = true)
                    }
                }
                if (status !in setOf("proposed", "approved", "dropped")) LinkButton("Edit plan", onClick = { actions.planEdit(card) })
            }
        }
    }
}

// ── Plan change ─────────────────────────────────────────────────

private val CHANGE_STATUS = mapOf(
    "approved" to "Plan change approved.",
    "applied" to "Step change applied; Undo puts the earlier steps back.",
    "rejected" to "Plan change rejected; the plan is unchanged.",
    "stale" to "Not applied: the plan changed before you answered.",
    "undone" to "Plan change undone.",
)

/** Plan change card (plans/change.js `planChangeBlock`): Approve / Reject + reason; Undo of an approved or directly applied change while `change_undo` holds. */
@Composable
private fun PlanChangeCardView(c: Card.PlanChange, actions: CardActions) {
    val env = LocalChatEnv.current
    val scope = rememberCoroutineScope()
    var plan by remember(c.changeId) { mutableStateOf<JsonObject?>(null) }
    var error by remember(c.changeId) { mutableStateOf<String?>(null) }
    var rejecting by remember(c.changeId) { mutableStateOf(false) }
    var reason by rememberSaveable(c.changeId) { mutableStateOf("") }
    var tick by remember { mutableStateOf(0) }
    LaunchedEffect(c.changeId, tick) {
        val api = env.api ?: return@LaunchedEffect
        attempt { CardsApi(api).plan(c.planId) }
            .onSuccess { plan = it; error = null }
            .onFailure { error = it.userText() }
    }
    val change = plan?.o("pending_change")?.takeIf { it.s("id") == c.changeId }
    val pending = change?.s("status") == "pending"
    CardBox(title = "Plan change", icon = PlanIcon, accent = pending) {
        error?.let {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                LinkButton("Retry", onClick = { tick++ })
            }
        }
        if (plan == null) {
            if (error == null) InlineSpinner(size = Dimens.iconSmall)
            return@CardBox
        }
        if (change == null) {
            Muted("No longer waiting")
            return@CardBox
        }
        val outside = if (change.b("outside")) " (after reading outside content)" else ""
        if (pending) Muted("The agent wants to change the plan steps$outside:")
        else if (change.s("status") == "applied") Muted("Step change$outside:")
        StepDiff(change.a("diff").mapNotNull { it.obj() })
        when {
            pending && rejecting -> {
                OutisTextField(reason, { reason = it.take(500) }, Modifier.fillMaxWidth(), placeholder = "Reason, sent with Reject (optional)")
                Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    DangerButton("Reject", onClick = { actions.planChange(c, false, reason); tick++ }, small = true)
                    GhostButton("Back", onClick = { rejecting = false }, small = true)
                }
            }
            pending -> Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                PrimaryButton("Approve", onClick = { actions.planChange(c, true, null); tick++ }, small = true)
                GhostButton("Reject", onClick = { rejecting = true }, small = true)
            }
            else -> Row(verticalAlignment = Alignment.CenterVertically) {
                Text(CHANGE_STATUS[change.s("status")] ?: change.s("status").orEmpty(), style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                if ((change.s("status") == "approved" || change.s("status") == "applied") && plan.b("change_undo")) {
                    LinkButton("Undo", onClick = {
                        val api = env.api ?: return@LinkButton
                        scope.launch {
                            attempt { PlanCalls.changeUndo(api, c.planId) }
                                .onSuccess { tick++ }
                                .onFailure { error = PlanCalls.errorText(it); tick++ }
                        }
                    })
                }
            }
        }
    }
}

/** The step diff of a plan change: `[{op: same|added|removed|moved|reworded, text, old?}]` (src/plans/store.py:357-364). */
@Composable
fun StepDiff(diff: List<JsonObject>) {
    diff.forEach { d ->
        val op = d.s("op") ?: "same"
        val text = d.s("text").orEmpty()
        val (mark, color) = when (op) {
            "added" -> "+ " to MaterialTheme.colorScheme.success
            "removed" -> "- " to MaterialTheme.colorScheme.error
            "moved" -> "~ " to MaterialTheme.colorScheme.warn
            "reworded" -> "* " to MaterialTheme.colorScheme.warn
            else -> "  " to MaterialTheme.colorScheme.muted
        }
        Text(
            mark + text,
            style = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode),
            color = color,
            textDecoration = if (op == "removed") TextDecoration.LineThrough else null,
        )
        if (op == "reworded") d.s("old")?.let { Text("  was: $it", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
    }
}

@Composable
private fun ChatTypeLineView(c: Card.ChatType, actions: CardActions) {
    CardBox {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(c.to.icon, null, Modifier.size(14.dp()), tint = MaterialTheme.colorScheme.muted)
            Spacer(Modifier.width(Space.sm))
            Text(c.line + (c.done?.let { " · ${if (it == "ended") "already over" else it}" } ?: ""), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
            if (c.done == null && c.markerId != null) LinkButton(if (c.suggested) "Switch to ${c.to.label}" else "Undo", onClick = { actions.chatTypeLine(c) })
        }
    }
}

// ── Persona ─────────────────────────────────────────────────────

@Composable
private fun PersonaCardView(c: Card.Persona, actions: CardActions) {
    var undone by remember(c.key) { mutableStateOf(false) }
    var dismissed by remember(c.key) { mutableStateOf(false) }
    if (c.switch) {
        CardBox {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    if (undone) "Switched back to ${c.fromName ?: "the previous persona"}" else "Switched from ${c.fromName ?: "?"} to ${c.toName}",
                    style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium, modifier = Modifier.weight(1f),
                )
                if (!undone && c.markerId != null) LinkButton("Undo", onClick = { actions.personaUndo(c); undone = true })
            }
            c.reason?.let { Muted(it) }
        }
    } else if (!dismissed) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Pill("Switch to ${c.toName}?", icon = OutisIcons.Agent, onClick = { dismissed = true; actions.personaSwitch(c) }, variant = dev.outis.app.core.ui.components.PillVariant.Input, onRemove = { dismissed = true })
        }
        c.reason?.let { Muted(it) }
    }
}

private val PlanIcon: ImageVector get() = OutisIcons.Plan
private val DraftIcon: ImageVector get() = OutisIcons.Draft
