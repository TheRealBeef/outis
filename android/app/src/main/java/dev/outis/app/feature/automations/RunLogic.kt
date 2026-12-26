package dev.outis.app.feature.automations

import dev.outis.app.core.ui.attempt
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/** One step of a run's timeline (core/run_steps.py). [ref] = `kind:id` source ref ([RecordDetail.refTarget]). */
data class RunStep(
    val i: Int, val atMs: Long, val kind: String, val label: String, val detail: String?, val meta: String,
    val ms: Long?, val bad: Boolean, val running: Boolean, val depth: Int, val ref: String?,
    val tokIn: Int? = null, val tokOut: Int? = null,
)

/** A link of a change (`links[]`, src/automations/run_changes.py:532-536): a web hash such as `#todo-<id>`. */
data class ChangeLink(val label: String, val href: String, val deleted: Boolean)

/** One resolved change of a run (src/automations/run_changes.py:501-575 `resolve` items). */
data class ChangeItem(
    val kind: String,
    val label: String,
    val change: String?,
    val tool: String?,
    val detail: String?,
    val href: String?,
    val deleted: Boolean,
    val links: List<ChangeLink>,
    val settings: List<String>,
    val uncertain: Boolean,
    val via: String?,
    val diffBefore: String?,
    val diffAfter: String?,
    val diffTruncated: Boolean,
    /** Journaled change (file move / copy / trash) undone on its own (`undo_key`). */
    val undoKey: String? = null,
) {
    val hasDiff get() = diffBefore != null || diffAfter != null
}

/** One line of what "Undo this run" did (src/automations/run_undo.py outcome `items`). */
data class UndoLine(val status: String, val label: String, val message: String?, val key: String? = null)

/** `GET /runs/{id}/changes`: items, more, and the Prompt run undo state (`undo.can`, `undo.done`). */
data class RunChanges(
    val items: List<ChangeItem>,
    val more: Int,
    val record: Boolean,
    val canUndo: Boolean,
    val undoDone: JsonObject?,
)

/** One change of a clean-up / Organise record (`details.record.items`, web automations/runs.js:218-226). */
data class RecordItem(val change: String, val label: String, val was: String, val step: Int?, val stepUndone: Boolean, val op: Int?)

/** An applied op of an Organise run (`details.record.ops`, web runs.js:291-307). */
data class RecordOp(val n: Int, val op: String, val titles: String, val reason: String, val undone: Boolean)

/**
 * Run view logic: what a run changed and which Undo it offers (web static/js/automations/detail.js:622-865 and
 * automations/runs.js:200-363). Three kinds: a Prompt run's recorded changes (`details.changes`, resolved by
 * `GET /runs/{id}/changes`, Undo via `/runs/{id}/undo`), a built-in's record (`details.record`, Undo via
 * `/housekeeping-runs/{id}/undo[...]`) and a notebook run's wiki pages (`details.notebook`, Undo via
 * `/notebook-runs/{id}/undo`).
 */
object RunLogic {
    private val CHANGE_WORD = mapOf("created" to "created", "edited" to "edited", "deleted" to "deleted")
    private val UNDO_WORD = mapOf(
        "undone" to "undone", "skipped" to "changed since — skipped", "cannot" to "can't be undone",
        "failed" to "failed", "running" to "not finished",
    )

    fun running(r: AutomationRun) = r.status == "running" || r.status == "queued"

    fun changes(o: JsonObject): RunChanges = RunChanges(
        items = o.jos("items").map { it ->
            val diff = it.jo("diff")
            ChangeItem(
                kind = it.js("kind").orEmpty(),
                label = it.js("label") ?: "Change",
                change = it.js("change"),
                tool = it.js("tool"),
                detail = it.js("detail")?.takeIf { d -> d.isNotBlank() },
                href = it.js("href"),
                deleted = it.jb("deleted"),
                links = it.jos("links").map { l -> ChangeLink(l.js("label").orEmpty(), l.js("href").orEmpty(), l.jb("deleted")) },
                settings = it.jstrs("settings"),
                uncertain = it.jb("uncertain"),
                via = it.js("via"),
                diffBefore = diff?.let { d -> d.js("before").orEmpty() },
                diffAfter = diff?.let { d -> d.js("after").orEmpty() },
                diffTruncated = diff.jb("truncated"),
                undoKey = it.js("undo_key"),
            )
        },
        more = o.ji("more") ?: 0,
        record = o.jb("record"),
        canUndo = o.jo("undo").jb("can"),
        undoDone = o.jo("undo").jo("done"),
    )

    /** The verb shown before a change (web detail.js:640). */
    fun changeWord(it: ChangeItem): String = when (it.kind) {
        "call" -> it.tool?.takeIf { t -> t.isNotBlank() } ?: "call"
        "delivery" -> "delivery"
        else -> CHANGE_WORD[it.change] ?: it.change ?: it.kind
    }

    /** Whether the run recorded changes to load (`details.changes`). */
    fun hasRecordedChanges(r: AutomationRun): Boolean = r.details.ja("changes").isNotEmpty()

    /** How many changes the run's own details record (web detail.js:625 `_changeCount`). */
    fun changeCount(r: AutomationRun): Int {
        val d = r.details
        var n = d.ja("changes").size + (d.ji("changes_more") ?: 0)
        val undoItems = d.jo("undo").jos("items")
        if (d.ja("changes").isNotEmpty() && d.jo("undo").has("items")) n = undoItems.count { it.js("status") != "undone" } + (d.ji("changes_more") ?: 0)
        val rec = d.jo("record")
        if (rec != null && !rec.has("undone")) n += rec.ja("items").size + (rec.ji("more") ?: 0)
        val nb = d.jo("notebook")
        if (nb != null && !nb.has("undo")) n += nb.jo("report").ja("pages").size
        return n
    }

    fun record(r: AutomationRun): JsonObject? = r.details.jo("record")

    /** Web runs.js:213 `canUndoRecord`. */
    fun canUndoRecord(r: AutomationRun): Boolean {
        val rec = record(r) ?: return false
        return !rec.has("undone") && rec.ja("undo").isNotEmpty() && !running(r)
    }

    /** Web runs.js `canUndoWholeRecord`: "Undo this run" (a `step_undo_only` record undoes per change only). */
    fun canUndoWholeRecord(r: AutomationRun): Boolean = canUndoRecord(r) && record(r)?.jb("step_undo_only") != true

    /** A notebook run that changed wiki pages and is not undone (web detail.js:777). */
    fun canUndoNotebook(r: AutomationRun): Boolean {
        val nb = r.details.jo("notebook") ?: return false
        return !running(r) && !nb.has("undo") && nb.jo("report").ja("pages").isNotEmpty()
    }

    fun canUndoPrompt(r: AutomationRun, c: RunChanges?): Boolean = !running(r) && c?.canUndo == true

    /** "Undo this run" or "Retry undo" (web detail.js:794). */
    fun undoLabel(r: AutomationRun, c: RunChanges?): String =
        if (!canUndoWholeRecord(r) && canUndoPrompt(r, c) && c?.undoDone != null) "Retry undo" else "Undo this run"

    /** The confirm of a Prompt run's Undo (web detail.js:692-696). */
    fun undoConfirm(retry: Boolean): Pair<String, String> = if (retry) {
        "Try again what the last Undo could not finish? What was undone stays undone." to "Retry undo"
    } else {
        "Put back what this run changed, newest first? Anything changed since the run is left as it is." to "Undo run"
    }

    fun undoLines(u: JsonObject?): List<UndoLine> =
        u.jos("items").map { UndoLine(it.js("status").orEmpty(), it.js("label") ?: "Change", it.js("message"), it.js("key")) }

    /** What an earlier Undo did to a journaled change ([ChangeItem.undoKey]); null = not undone yet. */
    fun undoneStatus(c: RunChanges?, key: String?): String? =
        key?.let { k -> undoLines(c?.undoDone).firstOrNull { it.key == k }?.status }

    fun undoWord(status: String): String = UNDO_WORD[status] ?: status

    /** "2 undone, 1 changed since — skipped" (web detail.js:678 `_promptUndoSummary`). */
    fun undoSummary(u: JsonObject?): String {
        val parts = listOf("undone", "skipped", "cannot", "failed").mapNotNull { k -> u.ji(k)?.takeIf { it > 0 }?.let { "$it ${UNDO_WORD[k]}" } }.toMutableList()
        u.ji("not_recorded")?.takeIf { it > 0 }?.let { parts.add("$it not recorded (not undone)") }
        return parts.joinToString(", ").ifEmpty { "nothing to undo" }
    }

    /** Record items (web runs.js:218 `_itemLine`): change word, label, "before → after", its own undo step. */
    fun recordItems(rec: JsonObject?): List<RecordItem> {
        val undo = rec.ja("undo")
        return rec.jos("items").map { it ->
            val before = it.js("before").orEmpty()
            val after = it.js("after").orEmpty()
            val was = if (before.isNotEmpty() && after.isNotEmpty()) "$before → $after" else before.ifEmpty { after }
            val step = it.ji("step")
            val stepObj = step?.let { s -> undo.getOrNull(s) as? JsonObject }
            RecordItem(it.js("change").orEmpty(), it.js("label").orEmpty(), was, if (stepObj != null) step else null, stepObj.has("undone"), it.ji("op"))
        }
    }

    fun recordOps(rec: JsonObject?): List<RecordOp> = rec.jos("ops").map {
        RecordOp(it.ji("n") ?: 0, it.js("op").orEmpty(), it.js("titles").orEmpty(), it.js("reason").orEmpty(), it.has("undone"))
    }

    private fun skipText(x: Any?): String = when (x) {
        is JsonObject -> listOfNotNull(x.js("op"), x.js("titles") ?: x.jstrs("targets").joinToString(", ").ifEmpty { null }, x.js("why")?.let { "($it)" })
            .joinToString(" ")
        is JsonPrimitive -> x.content
        else -> ""
    }

    /** "Skipped: ..." / "Dropped by the plan: ..." / "Undone: ..." lines of a record (web runs.js:350-357). */
    fun recordNotes(rec: JsonObject?): List<String> {
        if (rec == null) return emptyList()
        val out = mutableListOf<String>()
        val skipped = rec.ja("skipped")
        if (skipped.isNotEmpty()) out.add("Skipped: " + skipped.take(5).joinToString("; ") { skipText(it) } + if (skipped.size > 5) " (+${skipped.size - 5})" else "")
        val dropped = rec.ja("dropped")
        if (dropped.isNotEmpty()) out.add("Dropped by the plan: " + dropped.take(5).joinToString("; ") { skipText(it) } + if (dropped.size > 5) " (+${dropped.size - 5})" else "")
        rec.jo("undone")?.let { u ->
            out.add(
                "Undone" + (if (u.js("by") == "review") " by the review jury" else "") + ": ${u.ji("undone") ?: 0} change(s) put back" +
                    (u.ji("conflicts")?.takeIf { it > 0 }?.let { "; $it changed again since and left as they are" } ?: "") + ".",
            )
        }
        (rec.ji("more") ?: 0).takeIf { it > 0 }?.let { out.add("… and $it more") }
        return out
    }

    /** Wiki pages of a notebook run: (change, title, path) (web detail.js:867 `_notebookHtml`). */
    fun notebookPages(r: AutomationRun): List<Triple<String, String, String>> =
        r.details.jo("notebook").jo("report").jos("pages").map { Triple(it.js("change").orEmpty(), it.js("title") ?: it.js("path").orEmpty(), it.js("path").orEmpty()) }

    fun notebookUndone(r: AutomationRun): String? = r.details.jo("notebook").jo("undo")?.let { u ->
        "Undone: ${u.ji("undone") ?: 0} page(s) put back" + (u.ji("conflicts")?.takeIf { it > 0 }?.let { "; $it changed again since and left as they are" } ?: "") + "."
    }

    /** "Undone: 3 change(s) put back; ..." toast of a record / notebook undo. */
    fun undoneToast(u: JsonObject?, noun: String = "change"): String =
        "Undone: ${u.ji("undone") ?: 0} $noun(s) put back" + (u.ji("conflicts")?.takeIf { it > 0 }?.let { "; $it changed again since and left as they are." } ?: ".")

    /** Run meta line: attempt, duration, steps, tokens, model, tool failures, delivery (web runs.js:85 `runMetaHtml`). */
    /** "Run again with this input" for a finished run with stored trigger input. */
    fun canRerun(a: Automation, r: AutomationRun): Boolean =
        r.inputCount > 0 && r.status != "running" && r.status != "queued" && a.status != "completed"
            && a.liveState != "running" && a.liveState != "queued" && AutomationLogic.canStart(a)

    /** One stored trigger's heading ("Webhook call" / "Event email_received"). */
    fun inputLabel(i: RunInputItem): String =
        (if (i.kind == "webhook") "Webhook call" else "Event ${i.kind.orEmpty()}") + (i.at?.let { " · ${AutomationLogic.absTime(it)}" } ?: "")

    fun metaLine(r: AutomationRun): String {
        val parts = mutableListOf<String>()
        if (r.dryRun) parts.add("dry run")
        r.attempt?.takeIf { it > 1 }?.let { parts.add("attempt $it") }
        AutomationLogic.durationText(r.durationMs)?.let(parts::add)
        rounds(r)?.takeIf { it > 0 }?.let { parts.add("$it step" + if (it == 1) "" else "s") }
        r.tokensUsed?.takeIf { it > 0 }?.let { parts.add(if (it >= 1000) "%.1fk tokens".format(it / 1000.0) else "$it tokens") }
        val ran = r.ranModel ?: r.model
        if (!ran.isNullOrBlank()) {
            val from = r.details.js("fallback_from")
            parts.add("ran on ${ran.substringAfterLast('/')}" + if (from != null) " (fallback)" else "")
        }
        if (r.toolFailures.isNotEmpty()) parts.add("${r.toolFailures.size} tool failure" + if (r.toolFailures.size == 1) "" else "s")
        val del = r.deliveryStatus.orEmpty()
        when {
            del == "delivered" -> parts.add("delivered")
            del.startsWith("failed") -> parts.add("delivery failed")
            del.isNotEmpty() -> parts.add(del.take(40))
        }
        return parts.joinToString(" · ")
    }

    /** `steps.rounds` (a JSON string or object). */
    fun rounds(r: AutomationRun): Int? {
        val el = r.steps ?: return null
        val o = (el as? JsonObject) ?: (el as? JsonPrimitive)?.takeIf { it.isString }?.let {
            attempt { dev.outis.app.core.network.OutisJson.parseToJsonElement(it.content) as? JsonObject }.getOrNull()
        }
        return o.ji("rounds")
    }

    /** Run step timeline (core/run_steps.py; web static/js/automations/timeline.js): `steps.items` of the run detail. */
    fun timeline(r: AutomationRun): List<RunStep> = stepsObject(r).jos("items").map { s ->
        val counts = s.jo("counts")?.entries?.joinToString(" · ") { (k, v) -> "${(v as? JsonPrimitive)?.content ?: v} $k" }.orEmpty()
        val meta = buildList {
            s.js("model")?.let { add(it.substringAfterLast('/')) }
            if (s.has("tok_in") || s.has("tok_out")) add("${tokens(s.ji("tok_in"))} in / ${tokens(s.ji("tok_out"))} out")
            if (counts.isNotEmpty()) add(counts)
        }.joinToString(" · ")
        val ref = s.jo("ref")?.let { o -> o.js("id")?.let { id -> (if (o.js("type") == "wiki") "note" else o.js("type").orEmpty()) + ":" + id } }
        RunStep(
            i = s.ji("i") ?: 0, atMs = (s.ji("at") ?: 0).toLong(), kind = s.js("kind") ?: "note",
            label = s.js("label").orEmpty(), detail = listOfNotNull(s.js("args"), s.js("detail")).joinToString(" ").ifBlank { null },
            meta = meta, ms = s.ji("ms")?.toLong(), bad = s.js("kind") in setOf("warn", "error") || (s["ok"] as? JsonPrimitive)?.content == "false",
            running = s.jb("running"), depth = (s.ji("depth") ?: 0).coerceIn(0, 4), ref = ref,
            tokIn = s.ji("tok_in"), tokOut = s.ji("tok_out"),
        )
    }

    /** Steps the cap left out, by kind ("6 model calls"). */
    fun timelineDropped(r: AutomationRun): String? = stepsObject(r).jo("dropped")?.entries
        ?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.content?.toIntOrNull()?.takeIf { it > 0 }?.let { "$it $k" } }
        ?.joinToString(", ")?.ifBlank { null }

    /** Rows to show: consecutive finished model calls at one depth fold into one group; [errorsOnly] keeps bad steps. */
    fun timelineRows(steps: List<RunStep>, errorsOnly: Boolean): List<List<RunStep>> {
        val shown = if (errorsOnly) steps.filter { it.bad } else steps
        val out = mutableListOf<MutableList<RunStep>>()
        shown.forEach { s ->
            val last = out.lastOrNull()
            if (!errorsOnly && s.kind == "model" && !s.running && last != null && last[0].kind == "model" && !last[0].running && last[0].depth == s.depth) last.add(s)
            else out.add(mutableListOf(s))
        }
        return out
    }

    /** Folded model calls: "organise:card · 3.2k in / 580 out · 1 failed". */
    fun groupLine(group: List<RunStep>): String = listOfNotNull(
        group.map { it.label }.distinct().take(3).joinToString(", "),
        "${tokens(group.sumOf { it.tokIn ?: 0 })} in / ${tokens(group.sumOf { it.tokOut ?: 0 })} out",
        group.count { it.bad }.takeIf { it > 0 }?.let { "$it failed" },
    ).joinToString(" · ")

    /** "+1 min 2 s · 3 s" line of a step. */
    fun stepTime(s: RunStep): String = listOfNotNull("+" + (AutomationLogic.durationText(s.atMs) ?: "0 s"),
        if (s.running) "running" else s.ms?.takeIf { s.kind != "write" && s.kind != "note" }?.let { AutomationLogic.durationText(it) }).joinToString(" · ")

    private fun tokens(n: Int?): String = (n ?: 0).let { if (it >= 1000) "%.1fk".format(it / 1000.0) else "$it" }

    private fun stepsObject(r: AutomationRun): JsonObject? {
        val el = r.steps ?: return null
        return (el as? JsonObject) ?: (el as? JsonPrimitive)?.takeIf { it.isString }?.let {
            attempt { dev.outis.app.core.network.OutisJson.parseToJsonElement(it.content) as? JsonObject }.getOrNull()
        }
    }

    /** Tool failures: (tool, error) (web runs.js:117). */
    fun toolFailures(r: AutomationRun): List<Pair<String, String>> = r.toolFailures.map { f ->
        val o = f as? JsonObject
        if (o != null) (o.js("tool") ?: o.js("name") ?: "tool") to (o.js("error") ?: o.js("reason")).orEmpty().take(400)
        else "tool" to ((f as? JsonPrimitive)?.content.orEmpty())
    }

    /** Warnings as text (web detail.js:785). */
    fun warnings(r: AutomationRun): List<String> = r.warnings.map { w ->
        (w as? JsonPrimitive)?.content ?: (w as? JsonObject)?.let { it.js("message") ?: it.js("text") } ?: w.toString()
    }

    /** Runs whose row says why (failures and stopped runs; web runs.js `saysWhy`). */
    fun isBad(r: AutomationRun): Boolean =
        r.status in setOf("error", "failed", "needs_approval", "partial", "aborted") || r.deliveryStatus.orEmpty().startsWith("failed")

    /** Row preview length; rows show 2 lines. */
    const val PREVIEW_MAX = 600
    private val WS = Regex("\\s+")
    private val FAILED_PREFIX = Regex("^failed:?\\s*")
    private val NO_MODEL = Regex("No model/endpoint configured", RegexOption.IGNORE_CASE)

    /** [text] on one line, whitespace collapsed; long run output is cut before the regex. */
    fun oneLine(text: String, max: Int = PREVIEW_MAX): String {
        val head = if (text.length > max * 4) text.trimStart().take(max * 4) else text
        return head.trim().replace(WS, " ").take(max)
    }

    /** One-line reason of a failed / partial run (web runs.js:196 `runReasonHtml`). */
    fun reasonLine(r: AutomationRun): String? {
        if (!isBad(r)) return null
        val del = r.deliveryStatus.orEmpty()
        val text = r.error?.takeIf { it.isNotBlank() }
            ?: (if (del.startsWith("failed")) "Not delivered: " + del.replace(FAILED_PREFIX, "") else null)
            ?: toolFailures(r).firstOrNull()?.let { "${it.first}: ${it.second}" }
            ?: return null
        val line = oneLine(text, 180)
        if (NO_MODEL.containsMatchIn(line)) {
            return "No model is set up for automations — pick one on the automation or the Automations & jobs role in Settings › Roles."
        }
        return line
    }

    // ── Activity (web automations/activity.js) ──────────────────────

    enum class ActivityFilter(val label: String) {
        NEW("New"), ALL("All"), OUTPUTS("Outputs"), FAILURES("Failures"), BACKGROUND("Background"), CHATS("Chats"), NOTIFICATIONS("Notifications")
    }

    /** One Activity row: an automation run or a chat-side ending (web activity.js merges both by time). */
    sealed interface Entry {
        val key: String
        /** Epoch seconds (0 = unknown, sorts last). */
        val at: Double
        val isNew: Boolean

        data class RunRow(val run: AutomationRun) : Entry {
            override val key get() = "run:" + run.id
            override val at: Double get() = (run.finishedAt ?: run.startedAt)?.let { AutomationLogic.parseTime(it) }?.let { it.toEpochMilli() / 1000.0 } ?: 0.0
            override val isNew get() = run.isNew
        }

        data class Ending(val event: ActivityEvent) : Entry {
            override val key get() = event.key
            override val at get() = event.at
            override val isNew get() = event.isNew
        }
    }

    /** Runs and endings newest first (a running / undated run keeps its place before older rows). */
    fun merge(runs: List<AutomationRun>, events: List<ActivityEvent>): List<Entry> =
        (runs.map { Entry.RunRow(it) } + events.map { Entry.Ending(it) }).sortedByDescending { if (it.at <= 0.0) Double.MAX_VALUE else it.at }

    /** As [matches] for both kinds: endings show under New, All and Chats only. */
    fun matches(e: Entry, f: ActivityFilter, query: String): Boolean = when (e) {
        is Entry.RunRow -> matches(e.run, f, query)
        is Entry.Ending -> (f == ActivityFilter.ALL || f == ActivityFilter.CHATS || (f == ActivityFilter.NEW && e.isNew)) &&
            query.trim().lowercase().let { q -> q.isEmpty() || "${e.event.title} ${e.event.detail} ${e.event.label}".lowercase().contains(q) }
    }

    /** "Helper", "Goal", "Plan", "Research", "Project lead", "MCP call", "Issue sync" (web activity.js EVENT_KIND). */
    fun endingKind(kind: String): String = when (kind) {
        "helper" -> "Helper"
        "goal" -> "Goal"
        "plan" -> "Plan"
        "research" -> "Research"
        "lead_run" -> "Project lead"
        "mcp" -> "MCP call"
        "issues" -> "Issue sync"
        else -> kind.replace('_', ' ').replaceFirstChar { it.uppercase() }
    }

    /** Ending state -> run status for the badge tone (web activity.js EVENT_CHIP). */
    fun endingStatus(state: String): String = when (state) {
        "done", "met" -> "success"
        "limit", "conflict" -> "partial"
        "stopped", "skipped" -> "aborted"
        "failed" -> "error"
        "held" -> "needs_approval"
        else -> "success"
    }

    fun isFinished(r: AutomationRun) = r.status !in setOf("queued", "running", "skipped")
    fun isOutput(r: AutomationRun) = isFinished(r) && (r.automationType == "llm" || r.automationType == "research") && !r.result.isNullOrBlank() &&
        (r.status == "success" || r.status == "partial")
    fun isFailure(r: AutomationRun) = r.status == "error" || r.status == "failed" || r.status == "needs_approval" || r.toolFailures.isNotEmpty()
    fun isNotification(r: AutomationRun) = r.outputTarget == "notification"
    fun deletable(r: AutomationRun) = !running(r)

    /** Web activity.js:63 `_matches`. */
    fun matches(r: AutomationRun, f: ActivityFilter, query: String): Boolean {
        val ok = when (f) {
            ActivityFilter.ALL -> true
            ActivityFilter.NEW -> r.isNew
            ActivityFilter.OUTPUTS -> isOutput(r)
            ActivityFilter.FAILURES -> isFailure(r)
            ActivityFilter.NOTIFICATIONS -> isNotification(r)
            ActivityFilter.BACKGROUND -> r.automationType == "action"
            ActivityFilter.CHATS -> false
        }
        if (!ok) return false
        val q = query.trim().lowercase()
        return q.isEmpty() || "${r.automationName.orEmpty()} ${r.result.orEmpty()} ${r.error.orEmpty()}".lowercase().contains(q)
    }

    /** Groups by automation in first-seen order (web activity.js:244 `_groupsHtml`). */
    fun groups(rows: List<AutomationRun>): List<Pair<String, List<AutomationRun>>> =
        rows.groupBy { it.automationId ?: it.automationName ?: "?" }.toList()

    /** Status kinds of "Clear all ... runs" (web activity.js:403 `_STATUS_KINDS`). */
    fun statusKinds(status: String): List<String> = when (status) {
        "error", "failed" -> listOf("error", "failed")
        else -> listOf(status)
    }
}
