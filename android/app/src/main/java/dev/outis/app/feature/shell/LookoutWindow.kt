package dev.outis.app.feature.shell

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.toast
import dev.outis.app.core.network.jsonElement
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.input.ImeAction
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.muted
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.put

/**
 * The Lookout window outside a chat (static/js/lookout/pane.js): "Looking at" one pane (a window's area, reviewed
 * server-side as the user) or System review. A chat's own suggestions stay in the chat's right drawer.
 * Endpoints: src/lookout/routes.py:85-158 (`/api/lookout/pane/...`) and :164-191 (`/review`, `/review/run`).
 */
val lookoutFeature = FeatureEntry(
    key = "lookout",
    label = "Lookout",
    icon = OutisIcons.Lookout,
    content = { ctx -> LookoutScreen(ctx) },
)

/** One "Looking at" target: the web pane id (src/lookout/pane.py:60-74 AREA_BY_PANE) plus context. */
data class LookTarget(val id: String, val label: String, val context: Map<String, String> = emptyMap(), val feature: String? = null)

object LookoutTargets {
    /** SYSTEM_REVIEW_PANE (lookout/pane.js:65). */
    const val REVIEW = "lookout-review"

    val all: List<LookTarget> = listOf(
        LookTarget(REVIEW, "System review"),
        LookTarget("todos-modal", "Tasks", feature = "tasks"),
        LookTarget("calendar-modal", "Calendar"),
        LookTarget("email-lib-modal", "Email", feature = "email"),
        LookTarget("doclib-modal", "Library", feature = "library"),
        LookTarget("doclib-modal", "Wiki", mapOf("tab" to "wiki"), feature = "notes"),
        LookTarget("research-overlay", "Research", feature = "research"),
        LookTarget("entities-modal", "Entities", feature = "entities"),
        LookTarget("memory-modal", "Memory", feature = "memory"),
        LookTarget("memory-modal", "Skills", mapOf("mode" to "skills"), feature = "skills"),
        LookTarget("automations-modal", "Automations", feature = "automations"),
        LookTarget("settings-modal", "Settings", feature = "settings"),
    )

    /** The window's arg: "review", "pane:<feature key>" or a label; else the last window used (pane-aware). */
    fun pick(arg: String?, lastFeature: String?): LookTarget {
        val a = arg?.trim().orEmpty()
        if (a == "review" || a == REVIEW) return all.first()
        val key = if (a.startsWith("pane:")) a.removePrefix("pane:") else a.ifEmpty { lastFeature.orEmpty() }
        return all.firstOrNull { it.feature == key || it.label.equals(key, ignoreCase = true) } ?: all.first()
    }

    /** A done card's Open (lookout/pane.js OPEN_HREF) as an app link. */
    fun openLink(kind: String?, id: String?, known: Set<String>): DeepLink? {
        if (kind.isNullOrBlank()) return null
        return when (kind) {
            "wiki" -> id?.takeIf(String::isNotBlank)?.let { DeepLink.Feature("notes", it) }
            "research" -> DeepLink.Feature("research", null)
            "task" -> id?.let { DeepLinks.parseFragment("todo-$it", known) }
            "automation" -> id?.let { DeepLinks.parseFragment("automation-$it", known) }
            else -> id?.let { DeepLinks.parseFragment("$kind-$it", known) }
        }
    }
}

/** The feature key the shell showed last (Lookout looks at it when opened without a target). */
object LastWindow {
    @Volatile var key: String? = null
}

/** One Lookout card (src/lookout/pane.py suggestion dicts). */
data class LookCard(
    val id: String,
    val kind: String,
    val text: String,
    val reason: String,
    val status: String,
    val summary: String,
    val canUndo: Boolean,
    val openKind: String?,
    val openId: String?,
    val describeTitle: String,
    val describeAsked: String,
    val describeArgs: List<Pair<String, String>>,
    val untrusted: Boolean,
    val settingsTab: String?,
)

data class LookResult(val ok: Boolean, val view: String, val error: String?, val cards: List<LookCard>)

/** One tracked System review point (R#); cleared ones carry when / by whom. */
data class ReviewIssue(
    val id: String,
    val kind: String,
    val title: String,
    val first: String,
    val seen: Int,
    val back: String?,
    val clearedAt: String?,
    val clearedBy: String?,
    val clearedSeen: Int,
)

data class ReviewStatus(
    val running: Boolean,
    val lastDate: String?,
    val lastPath: String?,
    val summary: String,
    val top: List<String>,
    val open: Int,
    val done: Int,
    val declined: Int,
    val result: LookResult?,
    val cleared: Int = 0,
    val issues: List<ReviewIssue> = emptyList(),
    val clearedIssues: List<ReviewIssue> = emptyList(),
)

object LookoutParse {
    private fun JsonObject.s(k: String): String? = (this[k] as? JsonPrimitive)?.contentOrNull
    private fun JsonObject.b(k: String): Boolean = (this[k] as? JsonPrimitive)?.booleanOrNull == true

    fun card(o: JsonObject): LookCard? {
        val id = o.s("id") ?: return null
        val d = o["describe"] as? JsonObject
        val open = o["open"] as? JsonObject
        val settings = (o["open_settings"] as? JsonObject) ?: (o["setting"] as? JsonObject)
        return LookCard(
            id = id,
            kind = o.s("kind") ?: "tip",
            text = o.s("text").orEmpty(),
            reason = o.s("reason").orEmpty(),
            status = o.s("status") ?: "new",
            summary = o.s("summary") ?: o.s("result").orEmpty(),
            canUndo = o.b("can_undo"),
            openKind = open?.s("kind"),
            openId = open?.s("id"),
            describeTitle = d?.s("title") ?: ((o["action"] as? JsonObject)?.s("tool")).orEmpty(),
            describeAsked = d?.s("asked").orEmpty(),
            describeArgs = (d?.get("args") as? JsonArray).orEmpty().mapNotNull { a ->
                val p = a as? JsonArray ?: return@mapNotNull null
                ((p.getOrNull(0) as? JsonPrimitive)?.contentOrNull ?: return@mapNotNull null) to (p.getOrNull(1) as? JsonPrimitive)?.contentOrNull.orEmpty()
            },
            untrusted = o.b("untrusted"),
            settingsTab = settings?.s("tab"),
        )
    }

    fun result(root: JsonElement?): LookResult {
        val o = root as? JsonObject ?: return LookResult(false, "", null, emptyList())
        return LookResult(
            ok = o.b("ok"),
            view = o.s("view").orEmpty(),
            error = o.s("error")?.takeIf(String::isNotBlank),
            cards = (o["suggestions"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonObject)?.let(::card) }.filter { it.status != "dismissed" },
        )
    }

    fun issue(o: JsonObject): ReviewIssue? {
        val id = o.s("id") ?: return null
        fun n(k: String) = (o[k] as? JsonPrimitive)?.intOrNull ?: 0
        return ReviewIssue(id, o.s("kind").orEmpty(), o.s("title").orEmpty(), o.s("first").orEmpty(), n("seen"),
            o.s("back")?.takeIf(String::isNotBlank), o.s("cleared_at")?.takeIf(String::isNotBlank),
            o.s("cleared_by")?.takeIf(String::isNotBlank), n("cleared_seen"))
    }

    private fun issues(e: JsonElement?) = (e as? JsonArray).orEmpty().mapNotNull { (it as? JsonObject)?.let(::issue) }

    fun review(root: JsonElement?): ReviewStatus {
        val o = root as? JsonObject
        val last = o?.get("last") as? JsonObject
        val recs = o?.get("recommendations") as? JsonObject
        fun n(k: String) = (recs?.get(k) as? JsonPrimitive)?.intOrNull ?: 0
        return ReviewStatus(
            running = o?.b("running") == true,
            lastDate = last?.s("date"),
            lastPath = last?.s("path")?.takeIf(String::isNotBlank),
            summary = last?.s("summary").orEmpty(),
            top = (last?.get("top") as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
            open = n("open"), done = n("done"), declined = n("declined"),
            result = (o?.get("result") as? JsonObject)?.takeIf { (it["ok"] as? JsonPrimitive)?.booleanOrNull == true }?.let(::result),
            cleared = n("cleared"),
            issues = issues(o?.get("issues")),
            clearedIssues = issues(o?.get("cleared")),
        )
    }

    /** Kind labels (lookout/pane.js KIND_LABEL; `/pane/config` labels override). */
    val KIND_LABEL = mapOf("tip" to "Tip", "pointer" to "You can", "action" to "Suggested action")
}

private class LookoutApi(private val api: OutisApi) {
    private suspend fun post(path: String, body: JsonObject = buildJsonObject { }): JsonElement =
        api.postJson(path, body).jsonElement()
    private suspend fun get(path: String, params: Map<String, Any?> = emptyMap()): JsonElement =
        api.get(path, params).jsonElement()

    private fun body(t: LookTarget, question: String? = null) = buildJsonObject {
        put("pane", buildJsonObject { put("id", t.id); put("label", t.label) })
        put("context", buildJsonObject { t.context.forEach { (k, v) -> put(k, v) } })
        if (question != null) put("question", question)
    }

    /** `POST /api/lookout/pane/review` (src/lookout/routes.py:85-89). */
    suspend fun look(t: LookTarget) = LookoutParse.result(post("/api/lookout/pane/review", body(t)))
    /** `POST /api/lookout/pane/ask` (:91-98). */
    suspend fun ask(t: LookTarget, q: String) = LookoutParse.result(post("/api/lookout/pane/ask", body(t, q)))
    /** `GET /api/lookout/pane/last?pane=` (:153-158). */
    suspend fun last(t: LookTarget) = LookoutParse.result(get("/api/lookout/pane/last", mapOf("pane" to t.id)))
    /** `GET /api/lookout/pane/config` (:100-106): kind labels. */
    suspend fun labels(): Map<String, String> =
        ((get("/api/lookout/pane/config") as? JsonObject)?.get("labels") as? JsonObject).orEmpty()
            .mapNotNull { (k, v) -> (v as? JsonPrimitive)?.contentOrNull?.let { k to it } }.toMap()
    /** `POST /api/lookout/pane/actions/{id}/run {confirm:true}` (:108-121), the user's Confirm only. */
    suspend fun run(id: String): JsonObject = post("/api/lookout/pane/actions/$id/run", buildJsonObject { put("confirm", true) }) as JsonObject
    /** `POST .../undo` (:123-135). */
    suspend fun undo(id: String): JsonObject = post("/api/lookout/pane/actions/$id/undo") as JsonObject
    /** `POST .../dismiss` (:137-142) and its Undo `/restore` (:144-151). */
    suspend fun dismiss(id: String) { post("/api/lookout/pane/actions/$id/dismiss") }
    suspend fun restore(id: String) { post("/api/lookout/pane/actions/$id/restore") }
    /** `GET /api/lookout/review` (:164-170) and `POST /api/lookout/review/run` (:172-191). */
    suspend fun review() = LookoutParse.review(get("/api/lookout/review"))
    suspend fun reviewRun() { post("/api/lookout/review/run") }
    /** `POST /api/lookout/review/issues/clear|restore {ids}`: Clear = out of later reviews. */
    private fun ids(id: String) = buildJsonObject { put("ids", JsonArray(listOf(JsonPrimitive(id)))) }
    suspend fun clearIssue(id: String) { post("/api/lookout/review/issues/clear", ids(id)) }
    suspend fun restoreIssue(id: String) { post("/api/lookout/review/issues/restore", ids(id)) }
}

private const val REVIEW_POLL_MS = 4000L

@Composable
private fun LookoutScreen(ctx: FeatureContext) {
    val api = remember { LookoutApi(ctx.container.api) }
    val known = remember { Features.all.map { it.key }.toSet() }
    var target by remember { mutableStateOf(LookoutTargets.pick(ctx.arg, LastWindow.key)) }
    val results = remember { mutableStateMapOf<String, LookResult>() }
    var review by remember { mutableStateOf<ReviewStatus?>(null) }
    var showCleared by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var ask by remember { mutableStateOf("") }
    var labels by remember { mutableStateOf(LookoutParse.KIND_LABEL) }
    val confirming = remember { mutableStateMapOf<String, Boolean>() }
    val snack = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val isReview = target.id == LookoutTargets.REVIEW
    val key = target.id + target.context

    fun fail(e: Throwable, fallback: String) = (e as? dev.outis.app.core.network.ApiException)?.message?.let { "Lookout: $it" } ?: fallback
    fun replace(card: LookCard) {
        val k = if (isReview) LookoutTargets.REVIEW else key
        val r = (if (isReview) review?.result else results[k]) ?: return
        val next = r.copy(cards = r.cards.map { if (it.id == card.id) card else it }.filter { it.status != "dismissed" })
        if (isReview) review = review?.copy(result = next) else results[k] = next
    }

    LaunchedEffect(Unit) { attempt { api.labels() }.onSuccess { if (it.isNotEmpty()) labels = LookoutParse.KIND_LABEL + it } }
    LaunchedEffect(key) {
        error = null
        if (!isReview && results[key] == null) attempt { api.last(target) }.onSuccess { if (it.ok) results[key] = it }
    }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(isReview, lifecycle) {
        if (!isReview) return@LaunchedEffect
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            val reviewPoll = dev.outis.app.core.platform.events.JobPoll(REVIEW_POLL_MS)
            var wasRunning = review?.running == true
            val before = review?.lastDate
            while (true) {
                attempt { api.review() }
                    .onSuccess { r ->
                        if (wasRunning && !r.running) {
                            val fresh = r.lastDate != before
                            if (fresh && r.lastPath != null) snack.toast(scope, "System review done", "Open report") { ctx.openFeature("notes", r.lastPath) }
                            else snack.toast(scope, if (fresh) "System review done" else "The system review ended without a new report; Automations > Activity shows why.", long = false)
                        }
                        wasRunning = r.running
                        review = r
                    }
                    .onFailure { if (review == null) error = "Couldn't load the last review." }
                if (review?.running != true) break
                reviewPoll.pause()
            }
        }
    }

    fun look(question: String? = null) {
        if (busy) return
        busy = true
        error = null
        scope.launch {
            attempt { if (question.isNullOrBlank()) api.look(target) else api.ask(target, question) }
                .onSuccess { r -> if (r.ok) { results[key] = r; ask = "" } else error = r.error ?: "Lookout could not look at this window." }
                .onFailure { error = fail(it, "Lookout could not look at this window.") }
            busy = false
        }
    }

    Scaffold(
        topBar = { OutisTopBar("Lookout", onBack = ctx.onBack, icon = OutisIcons.Agent, subtitle = "Looking at ${target.label}") },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            item("targets") {
                SectionHeader("Looking at")
                PillRow {
                    LookoutTargets.all.forEach { t ->
                        Pill(t.label, selected = t == target, onClick = { target = t; confirming.clear() })
                    }
                }
            }
            if (isReview) {
                item("review") {
                    ReviewBlock(review, error, onRun = {
                        scope.launch {
                            attempt { api.reviewRun() }
                                .onSuccess { review = (review ?: LookoutParse.review(null)).copy(running = true); snack.toast(scope, "System review started", long = false) }
                                .onFailure { snack.toast(scope, fail(it, "Lookout could not start the review."), long = false) }
                        }
                    }, onReport = { p -> ctx.openFeature("notes", p) })
                }
                val rv = review
                if (rv != null && (rv.issues.isNotEmpty() || rv.clearedIssues.isNotEmpty())) item("issues") {
                    fun reload() = scope.launch { attempt { api.review() }.onSuccess { review = it } }
                    ReviewIssues(rv, showCleared,
                        onToggleCleared = { showCleared = !showCleared },
                        onClear = { i ->
                            scope.launch {
                                attempt { api.clearIssue(i.id) }
                                    .onSuccess {
                                        reload()
                                        snack.toast(scope, "Cleared ${i.id}: left out of later reviews", "Undo") {
                                            attempt { api.restoreIssue(i.id) }.onSuccess { reload() }
                                                .onFailure { e -> snack.toast(scope, fail(e, "Lookout could not undo."), long = false) }
                                        }
                                    }
                                    .onFailure { snack.toast(scope, fail(it, "Lookout could not clear it."), long = false) }
                            }
                        },
                        onRestore = { i ->
                            scope.launch {
                                attempt { api.restoreIssue(i.id) }
                                    .onSuccess { reload(); snack.toast(scope, "Restored ${i.id}: back in the next review", long = false) }
                                    .onFailure { snack.toast(scope, fail(it, "Lookout could not restore it."), long = false) }
                            }
                        })
                }
            } else {
                item("look") {
                    Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                            PrimaryButton(if (results[key] == null) "Review" else "Review again", onClick = { look() }, loading = busy, small = true)
                            target.feature?.let { f -> if (f in known) GhostButton("Open ${target.label}", onClick = { ctx.openFeature(f, null) }, small = true) }
                        }
                        OutisTextField(
                            ask, { ask = it },
                            placeholder = "Ask Lookout about ${target.label}",
                            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                            keyboardActions = KeyboardActions(onSend = { if (ask.isNotBlank()) look(ask) }),
                            trailing = { LinkButton("Ask", onClick = { if (ask.isNotBlank()) look(ask) }) },
                        )
                        error?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error) }
                        if (busy) LoadingState(label = "Looking over ${target.label}")
                    }
                }
                val r = results[key]
                if (r != null && r.view.isNotBlank()) item("view") {
                    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) { Text(r.view, style = MaterialTheme.typography.bodyMedium) }
                }
                if (r == null && !busy) item("empty") { EmptyState("Review looks at ${target.label} as you would see it and suggests what to do.", icon = OutisIcons.Agent) }
            }
            val cards = (if (isReview) review?.result else results[key])?.cards.orEmpty()
            if (cards.isNotEmpty()) item("cards-h") { SectionHeader("Suggestions", count = cards.size) }
            items(cards, key = { "c:" + it.id }) { c ->
                LookCardView(
                    c, labels[c.kind] ?: c.kind, confirming[c.id] == true,
                    onStart = { confirming[c.id] = true },
                    onCancel = { confirming.remove(c.id) },
                    onConfirm = {
                        replace(c.copy(status = "running"))
                        scope.launch {
                            attempt { api.run(c.id) }
                                .onSuccess { out ->
                                    val ok = (out["ok"] as? JsonPrimitive)?.booleanOrNull == true
                                    val open = out["open"] as? JsonObject
                                    val done = c.copy(
                                        status = (out["status"] as? JsonPrimitive)?.contentOrNull ?: if (ok) "done" else "failed",
                                        summary = (out["summary"] as? JsonPrimitive)?.contentOrNull ?: (out["result"] as? JsonPrimitive)?.contentOrNull.orEmpty(),
                                        canUndo = (out["can_undo"] as? JsonPrimitive)?.booleanOrNull == true,
                                        openKind = (open?.get("kind") as? JsonPrimitive)?.contentOrNull,
                                        openId = (open?.get("id") as? JsonPrimitive)?.contentOrNull,
                                    )
                                    replace(done)
                                    if (ok && done.canUndo) snack.toast(scope, done.summary.ifBlank { "Done" }, "Undo") {
                                        attempt { api.undo(c.id) }
                                            .onSuccess { replace(done.copy(status = "undone", summary = "Undone", canUndo = false, openKind = null)); snack.toast(scope, "Undone", long = false) }
                                            .onFailure { e -> snack.toast(scope, fail(e, "Lookout could not undo it."), long = false) }
                                    } else snack.toast(scope, if (ok) done.summary.ifBlank { "Done" } else "Lookout: that did not work", long = false)
                                }
                                .onFailure { replace(c.copy(status = "failed", summary = (it as? dev.outis.app.core.network.ApiException)?.message.orEmpty())); snack.toast(scope, "Lookout: that did not work", long = false) }
                            confirming.remove(c.id)
                        }
                    },
                    onUndo = {
                        replace(c.copy(status = "undoing"))
                        scope.launch {
                            attempt { api.undo(c.id) }
                                .onSuccess { out ->
                                    if ((out["ok"] as? JsonPrimitive)?.booleanOrNull == true) {
                                        replace(c.copy(status = "undone", summary = (out["summary"] as? JsonPrimitive)?.contentOrNull ?: "Undone", canUndo = false, openKind = null)); snack.toast(scope, "Undone", long = false)
                                    } else { replace(c); snack.toast(scope, "Lookout could not undo it.", long = false) }
                                }
                                .onFailure { replace(c); snack.toast(scope, fail(it, "Lookout could not undo it."), long = false) }
                        }
                    },
                    onOpen = LookoutTargets.openLink(c.openKind, c.openId, known)?.let { l ->
                        {
                            when (l) {
                                is DeepLink.Chat -> ctx.openChat(l.sessionId)
                                is DeepLink.Feature -> ctx.openFeature(l.key, l.arg)
                            }
                        }
                    },
                    onSettings = if (c.settingsTab != null || c.kind == "pointer" && c.settingsTab != null) ({ ctx.openFeature("settings", c.settingsTab) }) else null,
                    onDismiss = {
                        scope.launch {
                            attempt { api.dismiss(c.id) }
                                .onSuccess {
                                    replace(c.copy(status = "dismissed"))
                                    confirming.remove(c.id)
                                    snack.toast(scope, "Dismissed", "Undo") {
                                        attempt { api.restore(c.id) }.onSuccess {
                                            if (isReview) review = attempt { api.review() }.getOrNull() ?: review
                                            else attempt { api.last(target) }.onSuccess { r -> if (r.ok) results[key] = r }
                                        }.onFailure { e -> snack.toast(scope, fail(e, "Lookout could not undo."), long = false) }
                                    }
                                }
                                .onFailure { snack.toast(scope, fail(it, "Lookout could not dismiss it."), long = false) }
                        }
                    },
                )
            }
        }
    }
}

@Composable
private fun ReviewBlock(r: ReviewStatus?, error: String?, onRun: () -> Unit, onReport: (String) -> Unit) {
    Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        if (r == null) {
            if (error != null) Text(error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            else LoadingState(label = "Loading the last review…")
            return@Column
        }
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            PrimaryButton("Review now", onClick = onRun, enabled = !r.running, loading = r.running, small = true)
            r.lastPath?.let { p -> GhostButton("Open report", onClick = { onReport(p) }, small = true) }
        }
        if (r.running) Text("Reviewing: collecting, then the review lenses, model scorecard and ranking. This takes a few minutes.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        if (r.lastDate != null) {
            OutisCard(title = "Last review: ${r.lastDate}") {
                if (r.summary.isNotBlank()) Text(r.summary, style = MaterialTheme.typography.bodyMedium)
                r.top.forEachIndexed { i, t -> Text("${i + 1}. $t", style = MaterialTheme.typography.bodyMedium) }
                Text("Recommendations: ${r.open} open, ${r.done} done, ${r.declined} declined, ${r.cleared} cleared.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            }
        } else if (!r.running) {
            Text("No review yet. Review now runs one; the weekly one runs Mondays (Automations).",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
    }
}

/** Open issues with Clear; Cleared list (toggle) with Restore and who cleared each. */
@Composable
private fun ReviewIssues(r: ReviewStatus, showCleared: Boolean, onToggleCleared: () -> Unit,
                         onClear: (ReviewIssue) -> Unit, onRestore: (ReviewIssue) -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        if (r.issues.isNotEmpty()) SectionHeader("Issues", count = r.issues.size)
        r.issues.forEach { i ->
            OutisCard(Modifier.padding(horizontal = Space.gutter), title = i.id) {
                Text(i.title, style = MaterialTheme.typography.bodyMedium)
                Text(listOfNotNull(i.kind.ifBlank { null }, "since ${i.first.ifBlank { "?" }}", "seen ${maxOf(i.seen, 1)}x",
                    i.back?.let { "back since you cleared it $it" }).joinToString(" · "),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                LinkButton("Clear", onClick = { onClear(i) })
            }
        }
        if (r.clearedIssues.isNotEmpty()) {
            Row(Modifier.padding(horizontal = Space.gutter)) {
                LinkButton(if (showCleared) "Hide cleared" else "Cleared (${r.clearedIssues.size})", onClick = onToggleCleared)
            }
            if (showCleared) r.clearedIssues.forEach { i ->
                OutisCard(Modifier.padding(horizontal = Space.gutter), title = i.id) {
                    Text(i.title, style = MaterialTheme.typography.bodyMedium)
                    Text(ReviewIssueText.clearedLine(i), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    LinkButton("Restore", onClick = { onRestore(i) })
                }
            }
        }
    }
}

object ReviewIssueText {
    fun clearedLine(i: ReviewIssue): String =
        "Cleared ${dev.outis.app.core.ui.DateText.isoDate(i.clearedAt)} by ${if (i.clearedBy == "agent") "the agent" else "you"}" +
            (if (i.clearedSeen > 0) " · came up ${i.clearedSeen}x since" else "")
}

@Composable
private fun LookCardView(
    c: LookCard,
    label: String,
    confirming: Boolean,
    onStart: () -> Unit,
    onCancel: () -> Unit,
    onConfirm: () -> Unit,
    onUndo: () -> Unit,
    onOpen: (() -> Unit)?,
    onSettings: (() -> Unit)?,
    onDismiss: () -> Unit,
) {
    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), title = label, icon = kindIcon(c.kind)) {
        Text(c.text, style = MaterialTheme.typography.bodyMedium)
        if (c.reason.isNotBlank()) Text(c.reason, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        val finished = c.status in setOf("done", "failed", "undone", "undoing")
        if (c.kind == "action" && finished) {
            val head = when (c.status) { "failed" -> "Failed: "; "undone" -> ""; else -> "Done: " }
            Text(head + c.summary, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        } else if (c.kind == "action" && (confirming || c.status == "running")) {
            OutisCard(Modifier.fillMaxWidth().padding(top = Space.xs)) {
                Text("Will run: ${c.describeTitle}", style = MaterialTheme.typography.labelLarge)
                if (c.describeAsked.isNotBlank()) Text(c.describeAsked, style = MaterialTheme.typography.bodyMedium)
                c.describeArgs.forEach { (k, v) -> Text("$k: $v", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
                if (c.untrusted) Badge("Based on outside content (mail, chats or web): check before you confirm.", tone = BadgeTone.Warn)
            }
        }
        Row(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            when {
                c.kind == "action" && finished -> {
                    if (c.status == "done" && onOpen != null) GhostButton("Open", onClick = onOpen, small = true)
                    if (c.status == "done" && onSettings != null) GhostButton("Open in Settings", onClick = onSettings, small = true)
                    if (c.status == "done" && c.canUndo) GhostButton("Undo", onClick = onUndo, small = true)
                    if (c.status == "undoing") GhostButton("Undoing...", onClick = {}, enabled = false, small = true)
                    LinkButton("Dismiss", onClick = onDismiss)
                }
                c.kind == "action" && (confirming || c.status == "running") -> {
                    PrimaryButton(if (c.status == "running") "Running..." else "Confirm", onClick = onConfirm, enabled = c.status != "running", small = true)
                    LinkButton("Cancel", onClick = onCancel)
                }
                c.kind == "action" -> {
                    PrimaryButton("Run...", onClick = onStart, small = true)
                    LinkButton("Dismiss", onClick = onDismiss)
                }
                else -> {
                    if (onSettings != null) GhostButton("Open in Settings", onClick = onSettings, small = true)
                    LinkButton("Dismiss", onClick = onDismiss)
                }
            }
        }
    }
}

private fun kindIcon(kind: String): ImageVector = when (kind) {
    "action" -> OutisIcons.Tool
    "pointer" -> OutisIcons.ChevronRight
    else -> OutisIcons.Agent
}
