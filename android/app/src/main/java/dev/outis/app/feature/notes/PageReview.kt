package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.ui.runAction
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.feature.library.LineDiff
import io.ktor.http.encodeURLPathPart
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put

/** `wiki_rewrite` on a tool event (src/vault/rewrites.py `_tool_result`): the card's id; state is fetched. */
@Serializable
data class RewriteRef(val id: String = "", val path: String = "", val title: String = "", val status: String = "waiting")

@Serializable
data class RewriteFact(val i: Int = 0, val text: String = "", val choice: String = "", @SerialName("put_back") val putBack: String = "")

@Serializable
data class RewriteReview(val mode: String? = null, val action: String? = null, val why: String? = null, val by: String? = null)

/** GET /api/vault/rewrites/{id} (src/vault/rewrites.py `view`). */
@Serializable
data class RewriteView(
    val id: String = "",
    @SerialName("page_id") val pageId: String = "",
    val path: String = "",
    val title: String = "",
    val status: String = "waiting",
    val reason: String = "",
    val old: String = "",
    val new: String = "",
    val missing: List<RewriteFact> = emptyList(),
    val review: RewriteReview = RewriteReview(),
    @SerialName("can_undo") val canUndo: Boolean = false,
    val untrusted: Boolean = false,
    val stale: Boolean = false,
    val gone: Boolean = false,
    val conflicts: Int = 0,
    /** Edit's answer: the text to open in the editor as an unsaved draft. */
    val draft: String? = null,
)

/** Rewrite texts on their way from a card's Edit to the page editor (one per page; taken once). */
object RewriteDrafts {
    private val drafts = java.util.concurrent.ConcurrentHashMap<String, String>()
    fun put(path: String, body: String) { drafts[path] = body }
    fun has(path: String): Boolean = drafts.containsKey(path)
    fun take(path: String): String? = drafts.remove(path)
}

/** Pure words and rules of the rewrite card (web vault/rewriteCard.js). */
object RewriteText {
    val CHOICES = listOf("keep", "earlier", "drop")
    const val REPROPOSE = "The page changed since your rewrite proposal. Read it again and propose the rewrite again."
    const val FACTS_HEAD = "These facts are no longer in the new text:"

    fun refOf(event: JsonObject): RewriteRef? {
        val r = event["wiki_rewrite"] as? JsonObject ?: return null
        val id = (r["id"] as? JsonPrimitive)?.contentOrNull ?: return null
        if (!Regex("^rw-[0-9a-f]{6,32}$").matches(id)) return null
        return attempt { OutisJson.decodeFromJsonElement(RewriteRef.serializer(), r) }.getOrNull()
    }

    fun statusLabel(status: String): String = when (status) {
        "waiting" -> "Waiting for you"; "applied" -> "Applied"; "discarded" -> "Discarded"; "edited" -> "In the editor"
        "undone" -> "Undone"; "replaced" -> "Replaced by a newer proposal"; "gone" -> "Closed: the page is gone"
        else -> status
    }

    fun choiceLabel(choice: String): String = when (choice) { "keep" -> "Keep"; "earlier" -> "Under Earlier"; else -> "Drop" }

    fun reviewLine(v: RewriteView): String = when {
        v.status == "applied" && v.review.by == "user" -> "Applied by you."
        v.status == "applied" && v.review.action == "applied" -> "Applied by auto-review: ${v.review.why ?: "approved"}"
        v.status == "applied" -> "Applied."
        v.status != "waiting" -> statusLabel(v.status)
        v.review.action == "held" -> "Auto-review held it for you: ${v.review.why ?: "no clear verdict"}"
        else -> "Nothing is written until you decide."
    }

    /** Facts still without keep / Earlier / drop: Apply waits for them. */
    fun openFacts(v: RewriteView): List<Int> = v.missing.filter { it.choice !in CHOICES }.map { it.i }

    fun canApply(v: RewriteView): Boolean = v.status == "waiting" && !v.stale && openFacts(v).isEmpty()

    fun staleLine(v: RewriteView): String? = if (v.status != "waiting" || !v.stale) null
        else if (v.gone) "The page is gone." else "The page changed since; re-propose."

    fun showsFacts(v: RewriteView): Boolean = v.missing.isNotEmpty() && v.status !in setOf("discarded", "replaced", "gone")

    fun choiceBody(index: Int, choice: String) = buildJsonObject { put("index", index); put("choice", choice) }
    fun putBackBody(index: Int, where: String) = buildJsonObject { put("index", index); put("where", where) }
    fun indexBody(index: Int) = buildJsonObject { put("index", index) }
}

/** Review chat open answer: a chat id, or an old / finished one offered back (src/vault/page_review.py `open_chat`). */
@Serializable
data class ReviewOffer(@SerialName("session_id") val sessionId: String = "", val messages: Int = 0, val finished: Boolean = false, val stale: Boolean = false)

@Serializable
data class ReviewOpen(@SerialName("session_id") val sessionId: String? = null, val created: Boolean = false, val offer: ReviewOffer? = null,
                      /** A writing guide's first message (Formats), else null = [PageReviewText.KICKOFF]. */
                      val kickoff: String? = null)

object PageReviewText {
    /** First message of a new review chat (web vault/pageReview.js `KICKOFF`). */
    const val KICKOFF = "Review this page with me: ask me what you need to know first."

    /** Continue-or-new question for an old / finished review chat (web vault/pageReview.js). */
    fun offerLine(o: ReviewOffer): String =
        "The last review chat of this page (${o.messages} message${if (o.messages == 1) "" else "s"}) is " +
            (if (o.finished) "finished" else "old") + ". Continue it or start a new one?"
}

class PageReviewApi(private val api: OutisApi) {
    private fun rw(id: String, act: String = "") = "/api/vault/rewrites/" + id.encodeURLPathPart() + (if (act.isEmpty()) "" else "/$act")

    suspend fun view(id: String): RewriteView = api.get(rw(id)).decode(RewriteView.serializer())

    suspend fun act(id: String, act: String, body: JsonObject = JsonObject(emptyMap())): RewriteView =
        api.postJson(rw(id, act), body).decode(RewriteView.serializer())

    suspend fun open(path: String, new: Boolean = false): ReviewOpen =
        api.postJson("/api/vault/page-review", buildJsonObject { put("path", path); put("new", new) }).decode(ReviewOpen.serializer())
}

/** The chat card of `write_wiki propose_rewrite` (web vault/rewriteCard.js). Edit opens the text in the page editor as an unsaved draft. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun RewriteCard(api: OutisApi, ref: RewriteRef, onSend: (String) -> Unit, onOpenPage: (String) -> Unit, modifier: Modifier = Modifier) {
    val scope = rememberCoroutineScope()
    val rapi = remember(api) { PageReviewApi(api) }
    var view by remember(ref.id) { mutableStateOf<RewriteView?>(null) }
    var note by remember(ref.id) { mutableStateOf<String?>(null) }
    var busy by remember(ref.id) { mutableStateOf(false) }
    var showDiff by remember(ref.id) { mutableStateOf(false) }
    LaunchedEffect(ref.id) { view = attempt { rapi.view(ref.id) }.getOrElse { note = it.userText(); null } }
    fun run(act: String, body: JsonObject = JsonObject(emptyMap())) {
        busy = true
        scope.runAction({ note = it; view = dev.outis.app.core.ui.attempt { rapi.view(ref.id) }.getOrDefault(view) }, always = { busy = false }) {
            view = rapi.act(ref.id, act, body); note = null
        }
    }
    val v = view
    OutisCard(modifier, title = "Rewrite of ${v?.title ?: ref.title.ifEmpty { ref.path }}", icon = OutisIcons.Edit) {
        if (v == null) { Text(note ?: "Loading…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted); return@OutisCard }
        Text(RewriteText.statusLabel(v.status), style = MaterialTheme.typography.labelSmall,
            color = if (v.status == "applied") MaterialTheme.colorScheme.success else MaterialTheme.colorScheme.muted)
        if (v.reason.isNotBlank()) Text("Why: ${v.reason}", style = MaterialTheme.typography.bodySmall)
        Text(RewriteText.reviewLine(v), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        RewriteText.staleLine(v)?.let { line ->
            Text(line, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            if (!v.gone) GhostButton("Ask to re-propose", onClick = { onSend(RewriteText.REPROPOSE) }, small = true)
        }
        if (v.status in setOf("waiting", "applied", "undone")) {
            GhostButton(if (showDiff) "Hide changes" else "Show changes", onClick = { showDiff = !showDiff }, small = true)
            if (showDiff) Column(Modifier.fillMaxWidth().heightIn(max = 320.dp).verticalScroll(rememberScrollState())) {
                val lines = remember(v.old, v.new) { LineDiff.diff(v.old, v.new) }
                lines?.forEach { l ->
                    val (prefix, color) = when (l.op) {
                        LineDiff.Op.ADDED -> "+ " to MaterialTheme.colorScheme.success
                        LineDiff.Op.REMOVED -> "- " to MaterialTheme.colorScheme.error
                        LineDiff.Op.SAME -> "  " to MaterialTheme.colorScheme.muted
                    }
                    Text(prefix + l.text, color = color, fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall)
                } ?: Text("Too long to compare here; open it on the web.", style = MaterialTheme.typography.bodySmall)
            }
        }
        if (RewriteText.showsFacts(v)) {
            Text(RewriteText.FACTS_HEAD, style = MaterialTheme.typography.bodySmall)
            v.missing.forEach { f ->
                Text("• ${f.text}", style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = Space.xs))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    when (v.status) {
                        "waiting" -> RewriteText.CHOICES.forEach { c ->
                            if (f.choice == c) PrimaryButton(RewriteText.choiceLabel(c), onClick = {}, small = true)
                            else GhostButton(RewriteText.choiceLabel(c), onClick = { run("choice", RewriteText.choiceBody(f.i, c)) }, enabled = !busy, small = true)
                        }
                        "applied" -> if (f.putBack.isNotEmpty()) {
                            Text(if (f.choice == "earlier") "Put back under Earlier" else "Put back", style = MaterialTheme.typography.labelSmall)
                            GhostButton("Undo", onClick = { run("undo_put", RewriteText.indexBody(f.i)) }, enabled = !busy, small = true)
                        } else if (f.choice == "keep" || f.choice == "earlier") {
                            Text(if (f.choice == "keep") "Kept" else "Kept under Earlier", style = MaterialTheme.typography.labelSmall)
                        } else {
                            GhostButton("Put it back", onClick = { run("put_back", RewriteText.putBackBody(f.i, "keep")) }, enabled = !busy, small = true)
                            GhostButton("Under Earlier", onClick = { run("put_back", RewriteText.putBackBody(f.i, "earlier")) }, enabled = !busy, small = true)
                        }
                        else -> if (f.choice.isNotEmpty()) Text(RewriteText.choiceLabel(f.choice), style = MaterialTheme.typography.labelSmall)
                    }
                }
            }
        }
        note?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error) }
        FlowRow(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (v.status == "waiting") {
                PrimaryButton("Apply", onClick = { run("apply") }, enabled = !busy && RewriteText.canApply(v), small = true)
                GhostButton("Edit", onClick = {
                    busy = true
                    scope.launch {
                        try {
                            val out = rapi.act(ref.id, "edit")
                            view = out
                            out.draft?.let { RewriteDrafts.put(out.path, it) }
                            onOpenPage(out.path)
                        } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (e: Exception) { note = e.userText() }
                        busy = false
                    }
                }, enabled = !busy, small = true)
                GhostButton("Discard", onClick = { run("discard") }, enabled = !busy, small = true)
            } else if (v.canUndo) {
                GhostButton("Undo", onClick = { run("undo") }, enabled = !busy, small = true)
            }
            if (v.status !in setOf("discarded", "replaced", "gone")) GhostButton("Open page", onClick = { onOpenPage(v.path) }, small = true)
        }
    }
}
