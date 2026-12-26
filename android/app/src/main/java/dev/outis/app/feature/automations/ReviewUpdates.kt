package dev.outis.app.feature.automations

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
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
import androidx.compose.ui.text.style.TextDecoration
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.chat.cards.Card
import dev.outis.app.feature.chat.cards.CardParser
import dev.outis.app.feature.chat.cards.CardResume
import dev.outis.app.feature.chat.cards.CardsApi
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject

/** Texts of "Review for updates" (web static/js/agent/reviewUpdates.js). */
object ReviewText {
    val ITEM_LABELS = mapOf(
        "queued" to "Waiting", "reviewing" to "Reviewing…", "proposed" to "Proposed below", "unchanged" to "No change needed",
        "rejected" to "Not proposed", "failed" to "Failed",
    )

    /** The estimate line (agent/reviewUpdates.js:46 `_renderEstimate`). */
    fun estimate(type: String, est: JsonObject): String {
        val c = est.jo("counts")
        val noun = if (type == "skills") "skills of yours" else "automations"
        val parts = mutableListOf("${c.ji("total") ?: 0} $noun, ${c.ji("flagged") ?: 0} use outdated tools or miss newer guidance")
        c.ji("to_check")?.takeIf { it > 0 }?.let { parts.add("$it agent-made to check again") }
        c.ji("skipped")?.takeIf { it > 0 }?.let { parts.add("$it skipped earlier") }
        c.ji("pending")?.takeIf { it > 0 }?.let { parts.add("$it with a proposal waiting") }
        c.ji("too_long")?.takeIf { it > 0 }?.let { parts.add("$it too long to review") }
        var text = parts.joinToString(", ") + "."
        val toReview = est.ji("to_review") ?: 0
        val waiting = c.ji("waiting") ?: 0
        val pending = c.ji("pending") ?: 0
        text += when {
            toReview > 0 -> " Review $toReview now (~${"%,d".format(est.ji("estimated_tokens") ?: 0)} tokens, a model call or two each)" +
                (est.ji("capped")?.takeIf { it > 0 }?.let { "; $it more next time" } ?: "") + "."
            waiting > pending -> " Nothing new to scan; $waiting proposal${if (waiting == 1) "" else "s"} waiting below."
            else -> " Nothing new to review."
        }
        return text
    }

    /** The job status line (agent/reviewUpdates.js:84 `_renderJob`). */
    fun jobStatus(job: JsonObject?): String {
        if (job == null) return ""
        val done = job.ji("done") ?: 0
        val total = job.ji("total") ?: 0
        return when (job.js("status")) {
            "running" -> "Reviewing $done/$total…"
            "done" -> "Review finished: $done/$total checked."
            "cancelled" -> "Review cancelled."
            else -> job.js("error")?.let { "Review failed ($it)." }.orEmpty()
        }
    }

    /** A proposal card's (primary, edit, skip) labels; a suggested automation (src/automations/suggestions.py,
     * agent/draftCard.js) is Create (the form, prefilled) / Edit (the wizard chat) / Dismiss. */
    fun buttons(raw: JsonObject): Triple<String, String, String> {
        val suggestion = raw.jb("suggestion")
        val primary = raw.js("save_label")?.takeIf { it.isNotEmpty() } ?: if (suggestion) "Create" else "Save"
        return Triple(primary, "Edit", if (suggestion) "Dismiss" else "Skip")
    }

    /** Line under a discarded proposal. */
    fun discarded(raw: JsonObject): String =
        if (raw.jb("suggestion")) raw.js("result_text")?.takeIf { it.isNotEmpty() } ?: "Dismissed; it won't be suggested again."
        else "Skipped; not proposed again until it changes."

    fun intro(type: String): String =
        "Proposes updated versions that use the current tools (Tasks instead of the TickTick MCP, web_search / web_fetch instead of raw websift, " +
            "set_delivery push / set_delivery quiet when there is nothing to report instead of the old [[quiet]] / [[push]] markers, " +
            "output-only guidance)." +
            (if (type == "skills") " Agent-made skills are checked again: one that is really a preference, wiki knowledge, a duplicate or a one-off " +
                "gets a card to turn it into a rule, file it as a wiki page or bin it." else "") +
            " Nothing changes until you Save (or Apply) a card; Skip hides it until the ${if (type == "skills") "skill" else "automation"} changes."
}

/**
 * "Review for updates" (web static/js/agent/reviewUpdates.js, src/automations/routes/review_updates.py): the estimate, Start /
 * Cancel, progress (polled every 2 s while a job runs and the screen is shown) and one proposal card per
 * proposal with Save / Skip through `POST /api/drafts/{id}/resolve`.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ReviewUpdatesScreen(api: AutomationsApi, outis: OutisApi, type: String, nav: AutoNav) {
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    val cards = remember { CardsApi(outis) }
    var estimate by remember { mutableStateOf<JsonObject?>(null) }
    var job by remember { mutableStateOf<JsonObject?>(null) }
    var proposals by remember { mutableStateOf<List<JsonObject>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var status by remember { mutableStateOf("") }
    var key by remember { mutableIntStateOf(0) }
    var starting by remember { mutableStateOf(false) }
    LaunchedEffect(key) {
        loading = true
        try {
            estimate = api.reviewEstimate(type)
            job = attempt { api.reviewLatest(type) }.getOrNull()
            proposals = api.reviewProposals(type)
            status = ReviewText.jobStatus(job)
            error = null
        } catch (e: Exception) { error = e.userText() }
        loading = false
    }
    val running = job.js("status") == "running"
    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(running, job.js("job_id")) {
        val id = job.js("job_id") ?: return@LaunchedEffect
        while (running) {
            delay(2000)
            dev.outis.app.core.ui.awaitResumed(lifecycle)
            val j = attempt { api.reviewJob(id) }.getOrNull() ?: break
            job = j
            status = ReviewText.jobStatus(j)
            proposals = attempt { api.reviewProposals(type) }.getOrDefault(proposals)
            if (j.js("status") != "running") { key++; break }
        }
    }

    fun resolve(d: Card.Draft, decision: String) {
        scope.launch {
            try {
                val live = cards.draft(d.draftId)
                val sid = live.js("session_id") ?: d.raw.js("session_id") ?: ""
                val digest = live.js("args_digest") ?: d.digest
                cards.resolveDraft(d.draftId, CardResume.draftResolveBody(sid, decision, digest))
                snackbar.showSnackbar(if (decision == "save") "Saved" else ReviewText.discarded(d.raw))
            } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
            key++
        }
    }

    /** Edit (agent/draftCard.js:236 `_openEditor`): re-read; a stale or resolved draft is not opened; else the form. */
    fun edit(d: Card.Draft) {
        scope.launch {
            try {
                val live = cards.draft(d.draftId)
                when {
                    live.js("status") != "pending" -> { snackbar.showSnackbar("This draft is already ${live.js("status")}."); key++ }
                    live.jb("stale") -> snackbar.showSnackbar("The automation changed since this draft was made; skip it and review again.")
                    else -> nav.push(AutoScreen.Form(null, draft = DraftEdit(
                        draftId = d.draftId,
                        sessionId = live.js("session_id") ?: d.raw.js("session_id") ?: "",
                        targetId = if (live.js("kind") == "update") live.js("target_id") else null,
                        seed = live.jo("form_seed") ?: JsonObject(emptyMap()),
                        changes = live.jstrs("form_changes"),
                    )))
                }
            } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
        }
    }

    /** Suggestion Edit = the automation wizard in a new chat (StartersScreen `handOff`). */
    fun wizard(d: Card.Draft) {
        scope.launch {
            try {
                val created = outis.createSession("New automation", outis.defaultChat())
                api.startWizard(created.id, null, null)
                dev.outis.app.feature.wizards.ChatKickoff.post(created.id, d.raw.js("wizard_text")?.takeIf { it.isNotEmpty() } ?: d.title)
                nav.openChat(created.id)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) { snackbar.showSnackbar("Could not start the wizard. " + e.userText()) }
        }
    }

    Scaffold(
        topBar = { OutisTopBar("Review for updates · ${if (type == "skills") "Skills" else "Automations"}", onBack = { nav.pop() }) },
        snackbarHost = { OutisSnackbarHost(snackbar) },
    ) { pad ->
        AutoList(loading && estimate == null, error, false, "", onRefresh = { key++ }, modifier = Modifier.padding(pad).fillMaxSize()) {
            item {
                OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) {
                    Text(ReviewText.intro(type), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    estimate?.let { Text(ReviewText.estimate(type, it), Modifier.padding(top = Space.sm), style = MaterialTheme.typography.bodyMedium) }
                    FlowRow(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        PrimaryButton("Start review", enabled = !running && !starting && (estimate.ji("to_review") ?: 0) > 0, loading = starting, small = true, onClick = {
                            starting = true
                            status = "Starting…"
                            scope.launch {
                                try { job = api.reviewStart(type); status = ReviewText.jobStatus(job) } catch (e: Exception) { status = e.userText() }
                                starting = false
                            }
                        })
                        if (running) GhostButton("Cancel", small = true, onClick = {
                            scope.launch {
                                val id = job.js("job_id") ?: return@launch
                                try { job = api.reviewCancel(id); status = ReviewText.jobStatus(job) } catch (e: Exception) { status = e.userText() }
                            }
                        })
                    }
                    if (status.isNotEmpty()) Text(status, Modifier.padding(top = Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                }
            }
            val items = job.jos("items")
            if (items.isNotEmpty()) {
                item { SectionHeader("This review", count = items.size) }
                cardItems(items) { it ->
                    ListRow(it.js("name") ?: "", meta = (ReviewText.ITEM_LABELS[it.js("status")] ?: it.js("status")) + (it.js("error")?.let { e -> " ($e)" } ?: ""), divider = true)
                }
            }
            item { SectionHeader("Proposals", count = proposals.size) }
            val parsed = proposals.mapNotNull { CardParser.draft(it) }
            if (parsed.isEmpty()) item { CardGroup(null) { EmptyState("No proposals waiting.") } }
            parsed.forEach { d ->
                val suggestion = d.raw.jb("suggestion")
                item(key = d.draftId) { ProposalCard(d, onSave = { if (suggestion) edit(d) else resolve(d, "save") }, onSkip = { resolve(d, "discard") }, onEdit = { if (suggestion) wizard(d) else if (type == "skills") nav.openFeature("skills", "draft:${d.draftId}") else edit(d) }) }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ProposalCard(d: Card.Draft, onSave: () -> Unit, onSkip: () -> Unit, onEdit: (() -> Unit)?) {
    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), title = d.title) {
        d.label?.takeIf { it != d.title }?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
        d.raw.jstrs("reasons").takeIf { it.isNotEmpty() }?.let { rs ->
            Text(rs.joinToString("\n") { "- $it" }, Modifier.padding(top = Space.xs), style = MaterialTheme.typography.bodySmall)
        }
        if (d.changes.isNotEmpty()) d.changes.forEach { (label, before, after) ->
            Column(Modifier.padding(top = Space.sm)) {
                Text(label, style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                before?.let { Text(it, style = MaterialTheme.typography.bodySmall, textDecoration = TextDecoration.LineThrough, color = MaterialTheme.colorScheme.muted) }
                after?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
            }
        } else d.fields.forEach { (k, v) ->
            Column(Modifier.padding(top = Space.sm)) {
                Text(k, style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                Text(v, style = MaterialTheme.typography.bodySmall)
            }
        }
        if (d.stale) Text("This changed since the draft was made; Save is off.", Modifier.padding(top = Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        val (primary, editLabel, skipLabel) = ReviewText.buttons(d.raw)
        when (d.status) {
            "pending" -> FlowRow(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                PrimaryButton(primary, enabled = !d.stale, small = true, onClick = onSave)
                if (onEdit != null && (d.editable || d.raw.jb("suggestion")) && !d.stale) GhostButton(editLabel, small = true, onClick = onEdit)
                GhostButton(skipLabel, small = true, onClick = onSkip)
            }
            "saved" -> Text(d.resultText ?: "Saved", Modifier.padding(top = Space.sm), style = MaterialTheme.typography.bodySmall)
            "discarded" -> Text(ReviewText.discarded(d.raw), Modifier.padding(top = Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            else -> Text(d.status, Modifier.padding(top = Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
    }
}
