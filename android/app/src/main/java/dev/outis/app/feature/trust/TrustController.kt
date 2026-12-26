package dev.outis.app.feature.trust

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.material3.SnackbarDuration
import dev.outis.app.feature.trash.trashUndo
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

/** What the detail pane shows. */
sealed interface DetailState {
    data object Loading : DetailState
    data class Error(val message: String, val store: String, val id: String) : DetailState
    data class Ready(val detail: TrustDetail, val check: CheckState = CheckState.None) : DetailState
}

sealed interface CheckState {
    data object None : CheckState
    data object Busy : CheckState
    data class Done(val result: TrustCheckResult) : CheckState
}

/** The web's left-nav views beyond the queue (trust/review.js:405-419). */
enum class TrustPage(val label: String) { QUEUE("Trust"), NEW("New memories"), RULES("Trust rules"), MARKS("Trusted by you"), UPLOADS("Own chat uploads") }

/** A confirm the screen shows before a list-wide action (trust/review.js:1116-1178). */
sealed interface TrustAsk {
    data class Stale(val items: List<TrustItem>) : TrustAsk
    data class Batch(val items: List<TrustItem>, val n: Int, val budget: TrustBatchBudget?) : TrustAsk
    data class Rule(val kind: String, val value: String, val items: List<TrustItem>) : TrustAsk
}

/** Items waiting for the confirm dialog of Mark trusted. */
data class PendingMark(val items: List<TrustItem>)

/**
 * Screen state and actions of the Trust window. All writes go to the server and the list is
 * reloaded after each one (the server row is the truth); Undo uses the mark ids the server returned.
 */
/** Model-check poll while a run is going (trust/review.js:120 `BATCH_POLL_MS`). */
const val BATCH_POLL_MS = 2000L

class TrustController(private val api: TrustApi, private val scope: CoroutineScope, val snackbar: SnackbarHostState) {
    var queue by mutableStateOf(TrustQueue())
    var hidden by mutableStateOf<Map<String, Int>>(emptyMap())
    var loading by mutableStateOf(false)
    var error by mutableStateOf<String?>(null)
    var loaded by mutableStateOf(false)

    /** Which view the screen shows (queue, New memories, Rules / Trusted by rule, Trusted by you). */
    var page by mutableStateOf(TrustPage.QUEUE)
    var marks by mutableStateOf<List<TrustMarkView>>(emptyList())

    /** New memories to check (`GET /api/trust/new`) and the server's mode ("off" hides them). */
    var newItems by mutableStateOf<List<TrustItem>>(emptyList())
    var newMode by mutableStateOf<String?>(null)
    /** New view cutoff ("Since 14:05"). */
    var newSince by mutableStateOf<Double?>(null)

    /** Source rules and the items they trusted (`GET /api/trust/rules`). */
    var rules by mutableStateOf(TrustRules())

    var detail by mutableStateOf<DetailState?>(null)
    var pendingMark by mutableStateOf<PendingMark?>(null)

    /** Keys acted on this visit ("N of M reviewed", trust/review.js:483-491). */
    var reviewed by mutableStateOf<Set<String>>(emptySet())

    /** Grouping of the list and the groups folded / opened by hand (trust/review.js:101-102). */
    var grouping by mutableStateOf(TrustGrouping.ORIGIN)
    var expanded by mutableStateOf<Map<String, Boolean>>(emptyMap())

    /** Own chat uploads (`GET /api/trust/uploads`). */
    var uploads by mutableStateOf<List<TrustUpload>>(emptyList())

    /** The model-check run and the id of a finished one whose line was hidden (trust/review.js:107-108). */
    var batch by mutableStateOf<TrustBatch?>(null)
    var batchHidden by mutableStateOf("")
    var ask by mutableStateOf<TrustAsk?>(null)
    private var batchPoll: kotlinx.coroutines.Job? = null

    private var scanSeq = 0
    private var openSeq = 0

    fun load() {
        scope.launch {
            loading = true
            error = null
            try {
                val list = api.items()
                queue = queue.withItems(list.items)
                hidden = list.hidden
                batch = list.batch
                if (list.applied.isNotEmpty()) {
                    val n = list.applied.size
                    scope.launch { snackbar.showSnackbar("$n new item${if (n == 1) "" else "s"} trusted by your source rules (see Trusted by rule)") }
                }
                marks = attempt { api.marks() }.getOrDefault(marks)
                loadSide()
                loaded = true
            } catch (e: Exception) {
                error = e.userText()
            } finally {
                loading = false
            }
            syncBatchPoll()
            scanMissing()
        }
    }

    /** Fills risk chips in chunks of 60 (trust/review.js:367-384). */
    private suspend fun scanMissing() {
        val seq = ++scanSeq
        val todo = queue.items.filter { it.risk == null }
        for (part in todo.chunked(60)) {
            if (seq != scanSeq) return
            val res = attempt { api.scan(part) }.getOrNull() ?: return
            if (seq != scanSeq) return
            val byKey = part.associateBy { it.itemKey }
            val updated = queue.items.map { it ->
                if (it.itemKey !in byKey) return@map it
                if (!res.containsKey(it.itemKey)) return@map it
                val r = res[it.itemKey]
                when {
                    r == null -> it.copy(risk = TrustRisk(level = "none", unread = true))
                    r.fp == it.fp -> it.copy(risk = r)
                    else -> it
                }
            }
            queue = queue.copy(items = updated)
        }
    }

    fun open(store: String, id: String) {
        val seq = ++openSeq
        detail = DetailState.Loading
        scope.launch {
            detail = try {
                val d = api.detail(store, id)
                if (seq != openSeq) return@launch
                DetailState.Ready(d)
            } catch (e: Exception) {
                if (seq != openSeq) return@launch
                DetailState.Error(e.userText(), store, id)
            }
        }
    }

    fun closeDetail() {
        openSeq++
        detail = null
    }

    private suspend fun reopenDetail() {
        val d = (detail as? DetailState.Ready)?.detail?.item ?: return
        val seq = openSeq
        val fresh = attempt { api.detail(d.store, d.id) }.getOrNull()
        if (seq != openSeq) return
        detail = fresh?.let { DetailState.Ready(it) }
    }

    fun check() {
        val ready = detail as? DetailState.Ready ?: return
        val item = ready.detail.item
        val seq = openSeq
        detail = ready.copy(check = CheckState.Busy)
        scope.launch {
            val result = try {
                api.check(item.store, item.id)
            } catch (e: Exception) {
                TrustCheckResult(error = e.userText())
            }
            val now = detail as? DetailState.Ready ?: return@launch
            if (seq != openSeq || now.detail.item.itemKey != item.itemKey) return@launch
            detail = now.copy(check = CheckState.Done(result))
            if (result.error == null) {
                val advice = TrustAdvice(
                    clean = result.findings.isEmpty() && !result.unreadable,
                    summary = result.summary, n = result.findings.size, model = result.model,
                )
                queue = queue.copy(items = queue.items.map { if (it.itemKey == item.itemKey) it.copy(advice = advice) else it })
            }
        }
    }

    /** Asks the confirm dialog first, as the web does (trust/review.js:995-1013). */
    fun askMark(items: List<TrustItem>) {
        if (items.isNotEmpty()) pendingMark = PendingMark(items)
    }

    fun confirmMark() {
        val items = pendingMark?.items ?: return
        pendingMark = null
        scope.launch {
            val res = try {
                api.mark(items)
            } catch (e: Exception) {
                snackbar.showSnackbar(e.userText())
                return@launch
            }
            val ids = res.marked.map { it.markId }
            queue = queue.unselect(items)
            if (ids.isNotEmpty()) reviewed = reviewed + items.map { it.itemKey }
            reloadAfterChange(items)
            if (ids.isNotEmpty()) {
                undoSnackbar(TrustText.markedToast(items, ids.size, res.failed), ids)
            } else if (res.failed.isNotEmpty()) {
                snackbar.showSnackbar(res.failed[0].error)
            }
        }
    }

    fun queueAction(items: List<TrustItem>, action: QueueAction) {
        if (items.isEmpty()) return
        scope.launch {
            val res = try {
                api.queue(items, action)
            } catch (e: Exception) {
                snackbar.showSnackbar(e.userText())
                return@launch
            }
            val ids = res.marked.map { it.markId }
            queue = queue.unselect(items)
            reviewed = reviewed + items.map { it.itemKey }
            val open = (detail as? DetailState.Ready)?.detail?.item?.itemKey
            if (open != null && items.any { it.itemKey == open }) closeDetail()
            reload()
            val n = items.size
            undoSnackbar("${action.words}${if (n == 1) "" else ": $n items"}. Still untrusted.", ids) {
                reviewed = reviewed - items.map { it.itemKey }.toSet()
            }
        }
    }

    /** Mark untrusted / Put mark back / Back to queue / Undo of a mark row. */
    fun undo(markIds: List<String>, quiet: Boolean = false) {
        scope.launch { doUndo(markIds, quiet) }
    }

    private suspend fun doUndo(markIds: List<String>, quiet: Boolean): Boolean {
        val failed = try {
            api.undo(markIds)
        } catch (e: Exception) {
            snackbar.showSnackbar(e.userText())
            return false
        }
        reload()
        reopenDetail()
        if (!quiet) {
            snackbar.showSnackbar(if (failed.isNotEmpty()) "Undone, except ${failed.size}: ${failed[0].error}" else "Undone")
        }
        return true
    }

    private suspend fun undoSnackbar(message: String, ids: List<String>, onUndo: () -> Unit = {}) {
        val r = snackbar.showSnackbar(message, actionLabel = "Undo", withDismissAction = true, duration = SnackbarDuration.Long)
        if (r == SnackbarResult.ActionPerformed) {
            onUndo()
            doUndo(ids, quiet = false)
        }
    }

    private suspend fun reloadAfterChange(items: List<TrustItem>) {
        val open = (detail as? DetailState.Ready)?.detail?.item?.itemKey
        reload()
        if (open != null && items.any { it.itemKey == open }) reopenDetail()
    }

    /** Reload in the caller's coroutine (after an action). */
    private suspend fun reload() {
        try {
            val list = api.items()
            queue = queue.withItems(list.items)
            hidden = list.hidden
            batch = list.batch ?: batch
            error = null
            marks = attempt { api.marks() }.getOrDefault(marks)
            loadSide()
        } catch (e: Exception) {
            error = e.userText()
        }
        scanMissing()
    }

    private suspend fun loadSide() {
        attempt { api.newMemories() }.onSuccess { newItems = it.items; newMode = it.mode; newSince = it.since }
        attempt { api.rules() }.onSuccess { rules = it }
        attempt { api.uploads() }.onSuccess { uploads = it }
    }

    // ── Groups (trust/review.js:572-617, 1600-1612) ─────────────────

    fun toggleGroup(g: TrustGroup, filtering: Boolean) {
        expanded = expanded + (g.key to !TrustGroups.isOpen(g, expanded, filtering))
    }

    // ── Dismiss stale (trust/review.js:1116-1126) ───────────────────

    fun askStale() {
        val stale = queue.openItems.filter { it.stale }
        if (stale.isNotEmpty()) ask = TrustAsk.Stale(stale)
    }

    // ── Source rules: Trust this source (trust/review.js:1130-1148) ───

    fun askRule(kind: String?, value: String?, items: List<TrustItem>) {
        if (kind == null || value.isNullOrBlank() || kind !in TRUST_RULE_KINDS) return
        ask = TrustAsk.Rule(kind, value, items.filter { !TrustQueue.hits(it) })
    }

    private fun addRule(kind: String, value: String) {
        scope.launch {
            val res = try { api.addRule(kind, value) } catch (e: Exception) { snackbar.showSnackbar(e.userText()); return@launch }
            reviewed = reviewed + res.marked.map { "${it.store}:${it.id}" }
            reload()
            val ids = listOf(res.rule.ruleId) + res.marked.flatMap { listOf(it.markId, it.seenId) }
            undoSnackbar(TrustBatchText.ruleToast(res), ids.filter { it.isNotBlank() })
        }
    }

    // ── Check with model, many (trust/review.js:1162-1220) ──────────

    fun askBatch(items: List<TrustItem>) {
        if (items.isEmpty()) return
        if (batch?.running == true) { scope.launch { snackbar.showSnackbar("A model check is already running.") }; return }
        scope.launch {
            val info = attempt { api.batch(items.size) }.getOrNull()
            val max = info?.max?.takeIf { it > 0 } ?: items.size
            ask = TrustAsk.Batch(items, minOf(items.size, max), info?.budget)
        }
    }

    private fun startBatch(items: List<TrustItem>) {
        scope.launch {
            batch = try { api.startBatch(items) } catch (e: Exception) { snackbar.showSnackbar(e.userText()); return@launch }
            syncBatchPoll()
        }
    }

    fun cancelBatch() {
        scope.launch {
            try { batch = api.cancelBatch() } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
        }
    }

    /** OK: hides the finished run's line. Show clean ones: also the clean chip on To review (trust/review.js:1615-1617). */
    fun hideBatch(showClean: Boolean) {
        batchHidden = batch?.id.orEmpty()
        if (showClean) queue = queue.copy(view = TrustQueue.VIEW_ALL, chips = queue.chips + TrustChip.CLEAN)
    }

    /** Polls `GET /batch` every 2 s while a run is going and this screen is up (trust/review.js:1187-1214). */
    private fun syncBatchPoll() {
        batchPoll?.cancel()
        if (batch?.running != true) return
        batchPoll = scope.launch {
            val poll = dev.outis.app.core.platform.events.JobPoll(BATCH_POLL_MS)
            while (true) {
                poll.pause()
                val was = batch
                val b = attempt { api.batch().batch }.getOrNull() ?: was
                batch = b
                if (b == null || !b.running) { reload(); return@launch }
                if (b.done != was?.done) {
                    attempt { api.items() }.onSuccess { list ->
                        val risk = queue.items.filter { it.risk != null }.associateBy { it.itemKey }
                        queue = queue.withItems(list.items.map { it ->
                            val old = risk[it.itemKey]
                            if (it.risk == null && old != null && old.fp == it.fp) it.copy(risk = old.risk) else it
                        })
                        hidden = list.hidden
                    }
                }
            }
        }
    }

    /** Runs the confirmed [ask]. */
    fun confirmAsk() {
        val a = ask ?: return
        ask = null
        when (a) {
            is TrustAsk.Stale -> queueAction(a.items, QueueAction.DISMISSED)
            is TrustAsk.Batch -> startBatch(a.items.take(a.n))
            is TrustAsk.Rule -> addRule(a.kind, a.value)
        }
    }

    // ── Own uploads (trust/review.js:620-641) ───────────────────────

    fun untrustUpload(u: TrustUpload) {
        scope.launch {
            val ids = try { api.untrust(u.store, u.id, u.fp) } catch (e: Exception) { snackbar.showSnackbar(e.userText()); return@launch }
            reload()
            undoSnackbar("Marked untrusted: the agent reads it as outside content", ids)
        }
    }

    // ── New memories (trust/review.js:1293-1372) ────────────────────

    /** Seen on one row (seen list `trust_new`; no Undo, as the web). */
    fun seen(ids: List<String>) {
        scope.launch {
            try { api.seen.mark(dev.outis.app.core.network.Seen.TRUST_NEW, ids) } catch (e: Exception) { snackbar.showSnackbar(e.userText()); return@launch }
            reload()
        }
    }

    /** Mark all as read, with Undo (trust/review.js New since line). */
    fun seenAll() {
        scope.launch {
            dev.outis.app.core.ui.components.markAllSeen(api.seen, dev.outis.app.core.network.Seen.TRUST_NEW, snackbar,
                "Marked all new memories as read") { scope.launch { reload() } }
        }
    }

    /** Trash a new memory; Undo restores it from the Trash (trust/review.js:1363-1372). */
    fun trashMemory(id: String) {
        scope.launch {
            try { api.trashMemory(id) } catch (e: Exception) { snackbar.showSnackbar(e.userText()); return@launch }
            reload()
            if (snackbar.trashUndo("Memory moved to Trash", "memories")) {
                attempt { api.restoreMemory(id) }.onFailure { snackbar.showSnackbar(it.userText()) }
                reload()
            }
        }
    }

    // ── Rules / Trusted by rule (trust/review.js:665-691, 1150-1158, 1619-1623) ───

    /** Remove rule = undo its mark; Undo adds it back (items it trusted stay trusted). */
    fun removeRule(r: TrustRule) {
        scope.launch {
            if (!doUndo(listOf(r.ruleId), quiet = true)) return@launch
            val res = snackbar.showSnackbar("Rule removed (items it trusted stay trusted)", actionLabel = "Undo", withDismissAction = true, duration = SnackbarDuration.Long)
            if (res == SnackbarResult.ActionPerformed) {
                try { api.addRule(r.kind, r.value) } catch (e: Exception) { snackbar.showSnackbar(e.userText()); return@launch }
                reload()
                snackbar.showSnackbar("Rule back")
            }
        }
    }

    /** "Looks fine": drops the spot-check row (its seen mark). */
    fun byRuleOk(ids: List<String>) { scope.launch { doUndo(ids, quiet = true) } }

    /** "Mark untrusted": undoes the rule's mark and the spot-check row. */
    fun byRuleUntrust(b: TrustByRule) = undo(listOfNotNull(b.markId.ifBlank { null }, b.seenId))
}
