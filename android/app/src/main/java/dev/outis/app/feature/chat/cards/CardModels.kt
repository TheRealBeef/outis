package dev.outis.app.feature.chat.cards

import dev.outis.app.core.ui.DateText
import dev.outis.app.core.network.StreamEvent
import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.i
import dev.outis.app.core.network.o
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.s
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.put

/** A card the server put in the chat. Fields are plain text; [raw] keeps the whole payload. */
sealed interface Card {
    val key: String
    /** True while the card waits for the user (the composer shows "Answer the card above"). */
    val pending: Boolean

    /**
     * Tool approval: an `ask_user` with `kind:"tool_approval"` (src/tools/approvals.py:450-541).
     * Option values: `approve_task` = Allow this time, `approve` = Allow for this chat, `deny`
     * (src/trust/approvals/scopes.py:18-20). The `approve` option is absent for vault / run-scope calls.
     */
    data class Approval(
        val approvalId: String,
        val question: String,
        val description: String?,
        val summary: String?,
        val effects: List<String>,
        val tool: String?,
        val content: String?,
        val options: List<Option>,
        val resolved: String?,
        val raw: JsonObject,
    ) : Card {
        override val key get() = "approval-$approvalId"
        override val pending get() = resolved == null
        val canAllowForChat: Boolean get() = options.any { it.value == "approve" }
        /** Epoch seconds an auto-review card denies itself (`deny_at`, server sweep); null = waits. */
        val denyAt: Double? get() = (raw["deny_at"] as? JsonPrimitive)?.doubleOrNull?.takeIf { it > 0 }
        /** Denied because nobody answered before [denyAt] (`timed_out` on the saved card). */
        val timedOut: Boolean get() = (raw["timed_out"] as? JsonPrimitive)?.booleanOrNull == true
    }

    /** ask_user question card (feature/questions); its state comes from the server card ([QuestionCard]). */
    data class Question(val q: dev.outis.app.feature.questions.QuestionCard) : Card {
        override val key get() = "ask-" + q.id.ifBlank { q.title.hashCode().toString() }
        /** A blocking open card holds the chat; a non-blocking one waits while the turn goes on. */
        override val pending get() = q.isOpen && q.blocking
    }

    /** Draft card payload (src/agent/draft_cards/cards.py:592-651). Save sends `card_digest` = `args_digest`. */
    data class Draft(
        val draftId: String,
        val title: String,
        val label: String?,
        val kind: String?,
        val status: String,
        val digest: String?,
        val changes: List<Triple<String, String?, String?>>,
        val fields: List<Pair<String, String>>,
        val untrustedSeen: Boolean,
        val untrustedNote: String?,
        val undoAvailable: Boolean,
        val resultText: String?,
        val note: String?,
        val informational: Boolean,
        val form: List<FormField> = emptyList(),
        val stale: Boolean = false,
        val editable: Boolean = true,
        val raw: JsonObject,
    ) : Card {
        override val key get() = "draft-$draftId"
        override val pending get() = status == "pending" && !informational
    }

    /** Plan card (src/plans/store.py:474-509). */
    data class Plan(
        val planId: String,
        val title: String,
        val goal: String?,
        val status: String,
        val steps: List<String>,
        val notePath: String?,
        val reviewLine: String?,
        val raw: JsonObject,
        /** The plan of a review or Restructure: Start sets the run going. */
        val brief: Boolean = false,
    ) : Card {
        override val key get() = "plan-$planId"
        override val pending get() = status == "proposed"
    }

    /** `plan_change {plan_id, change_id}`; the step diff is read from `GET /api/plans/{id}` `pending_change` (src/plans/store.py:357). */
    data class PlanChange(val planId: String, val changeId: String, val raw: JsonObject) : Card {
        override val key get() = "planchange-$changeId"
        override val pending get() = true
    }

    /** `chat_type`: the agent's switch of the chat's type (Undo) or its suggestion (Switch); src/plans/chat_type.py. */
    data class ChatType(val suggested: Boolean, val to: dev.outis.app.core.network.PlanState, val line: String, val markerId: String?, val done: String?) : Card {
        override val key get() = "chattype-" + (markerId ?: line)
        override val pending get() = false
    }

    /** `persona_event` switch (handoff card with Undo) or suggestion (src/agent/personas/handoff.py:286-293). */
    data class Persona(
        val switch: Boolean,
        val toName: String,
        val toId: String?,
        val fromName: String?,
        val markerId: String?,
        val reason: String?,
    ) : Card {
        override val key get() = "persona-" + (markerId ?: toId ?: toName)
        override val pending get() = false
    }

    /** Small lines: Lookout notes, continuation, card resumed/skipped. */
    data class Line(override val key: String, val kind: String, val text: String, val href: String? = null, val action: String? = null) : Card {
        override val pending get() = false
    }

    /** A vault secret the agent asked to show (`vault_reveal` on a tool event): revealed on the phone after unlock. */
    data class VaultReveal(val ref: dev.outis.app.feature.vault.VaultRevealRef) : Card {
        override val key get() = "vault-${ref.id}"
        override val pending get() = false
    }

    /** An entry the agent proposed for the Vault (`vault_proposal`; no value in it). */
    data class VaultProposal(val proposal: dev.outis.app.feature.vault.VaultProposal) : Card {
        override val key get() = "vault-proposal-${proposal.id}"
        override val pending get() = false
    }

    /** A whole-page rewrite the agent proposed (`wiki_rewrite`; state fetched by id). */
    data class WikiRewrite(val ref: dev.outis.app.feature.notes.RewriteRef) : Card {
        override val key get() = "wiki-rewrite-${ref.id}"
        override val pending get() = false
    }

    /**
     * A storyboard (`storyboard_card`) or video timeline (`video_card`) the agent showed: title, counts, last change;
     * Open goes to the web app's storyboard / timeline window. One per board / timeline in the chat (the newest).
     */
    data class Studio(
        val kind: String,
        val id: String,
        val scopeKind: String,
        val scopeId: String,
        val title: String,
        val count: Int,
        val seconds: Double?,
        val updatedAt: String?,
    ) : Card {
        override val key get() = "studio-$kind-$scopeKind-$scopeId-$id"
        override val pending get() = false
        val isVideo: Boolean get() = kind == "video"
        val countText: String get() = if (isVideo) "$count clip${if (count == 1) "" else "s"}" else "$count panel${if (count == 1) "" else "s"}"
        /** Web path that opens it (static/js/ui/boot/lazyModules.js openFromHash). */
        val webPath: String get() = "/#open=${if (isVideo) "video" else "storyboard"}&${if (scopeKind == "project") "project" else "chat"}=" +
            java.net.URLEncoder.encode(scopeId, "UTF-8") + "&${if (isVideo) "video" else "board"}=" + java.net.URLEncoder.encode(id, "UTF-8")
    }

    /** An event this app cannot draw yet. */
    data class Unsupported(val type: String) : Card {
        override val key get() = "unsupported-$type"
        override val pending get() = false
    }

    data class Option(val label: String, val value: String?, val description: String?)

    /** One editable field of a draft's `form` (`{key, label, kind: long|bool|select|text, value, options}`). */
    data class FormField(val key: String, val label: String, val kind: String, val value: String, val options: List<String>)
}

object CardParser {

    private fun options(o: JsonObject): List<Card.Option> = o.a("options").mapNotNull { e ->
        when (e) {
            is JsonPrimitive -> e.contentOrNull?.let { Card.Option(it, null, null) }
            else -> e.obj()?.let { Card.Option(it.s("label") ?: it.s("value") ?: "", it.s("value"), it.s("description")) }
        }
    }

    fun askUser(d: JsonObject, laterUser: Boolean = false): Card? {
        if (d.s("kind") == "tool_approval") {
            val id = d.s("approval_id") ?: return null
            val action = d.o("action")
            return Card.Approval(
                approvalId = id,
                question = d.s("question") ?: "Allow this request to continue?",
                description = d.s("description"),
                summary = d.s("summary"),
                effects = (d.a("effect_words").ifEmpty { action.a("effects") }).mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
                tool = action.s("tool"),
                content = action.s("content"),
                options = options(d),
                resolved = d.s("resolved") ?: d["resolved"]?.takeIf { it is JsonObject }?.toString(),
                raw = d,
            )
        }
        return dev.outis.app.feature.questions.QuestionCards.fromAsk(d, laterUser = laterUser)?.let { Card.Question(it) }
    }

    fun draft(d: JsonObject): Card.Draft? {
        val id = d.s("draft_id") ?: return null
        return Card.Draft(
            draftId = id,
            title = d.s("title") ?: d.s("label") ?: "Proposed change",
            label = d.s("label"),
            kind = d.s("kind"),
            status = d.s("status") ?: "pending",
            digest = d.s("args_digest"),
            changes = d.a("changes").mapNotNull { c -> c.obj()?.let { Triple(it.s("label").orEmpty(), it.s("before"), it.s("after")) } },
            fields = fieldsOf(d["fields"]),
            untrustedSeen = d.b("untrusted_seen") || d.b("chat_marked"),
            untrustedNote = d.s("untrusted_note"),
            undoAvailable = d.b("undo_available"),
            resultText = d.s("result_text"),
            note = d.s("note"),
            informational = d.b("notice") || d.b("review") || d.containsKey("user_action") && d["user_action"] !is kotlinx.serialization.json.JsonNull,
            form = d.a("form").mapNotNull { f ->
                val o = f.obj() ?: return@mapNotNull null
                Card.FormField(
                    key = o.s("key") ?: return@mapNotNull null,
                    label = o.s("label") ?: o.s("key")!!,
                    kind = o.s("kind") ?: "text",
                    value = (o["value"] as? JsonPrimitive)?.contentOrNull ?: "",
                    options = o.a("options").mapNotNull { (it as? JsonPrimitive)?.contentOrNull ?: it.obj()?.s("value") },
                )
            },
            stale = d.b("stale"),
            editable = !(d["editable"] is JsonPrimitive && (d["editable"] as JsonPrimitive).contentOrNull == "false"),
            raw = d,
        )
    }

    private fun fieldsOf(e: JsonElement?): List<Pair<String, String>> = when (e) {
        is JsonObject -> e.entries.map { (k, v) -> k to ((v as? JsonPrimitive)?.contentOrNull ?: v.toString()) }
        else -> e.arr().mapNotNull { f -> f.obj()?.let { (it.s("label") ?: it.s("key") ?: "") to (it.s("value") ?: it["value"]?.toString().orEmpty()) } }
    }

    private fun JsonElement?.arr() = (this as? kotlinx.serialization.json.JsonArray).orEmpty()

    fun plan(d: JsonObject): Card.Plan? {
        val id = d.s("id") ?: return null
        val review = d.o("review")
        return Card.Plan(
            planId = id,
            title = d.s("title") ?: "Plan",
            goal = d.s("goal"),
            status = d.s("status") ?: "proposed",
            steps = d.a("steps").mapNotNull { st -> st.obj()?.s("text") ?: (st as? JsonPrimitive)?.contentOrNull },
            notePath = d.o("note").s("path"),
            reviewLine = review?.let { r ->
                when (r.s("action")) {
                    "approved" -> "Auto-review approved" + (r.s("reason")?.let { ": $it" } ?: "")
                    "held" -> "Auto-review held it for you" + (r.s("reason")?.let { ": $it" } ?: "")
                    else -> null
                }
            },
            raw = d,
            brief = d.o("brief") != null,
        )
    }

    fun chatType(d: JsonObject, markerId: String? = null): Card.ChatType? {
        val to = dev.outis.app.core.network.PlanState.fromWire(d.s("to")) ?: return null
        return Card.ChatType(d.s("kind") == "suggested", to, d.s("line") ?: return null, d.s("marker_id") ?: markerId, d.s("done"))
    }

    fun persona(d: JsonObject): Card.Persona? {
        val to = d.o("persona") ?: return null
        return Card.Persona(
            switch = d.s("type") == "persona_switch",
            toName = to.s("name") ?: to.s("id") ?: "persona",
            toId = to.s("id"),
            fromName = d.o("from").s("name"),
            markerId = d.s("marker_id"),
            reason = d.s("reason"),
        )
    }

    /** Cards carried on saved (or live) tool events: `ask_user`, `draft`, `plan_card`, `plan_change` (chat/renderer.js:4596-4599). */
    /** One card per key, the newest (a plan updated several times in a turn): repeated keys crash the chat list. */
    fun fromToolEvents(events: List<JsonObject>, laterUser: Boolean): List<Card> =
        allFromToolEvents(events, laterUser).asReversed().distinctBy { it.key }.asReversed()

    private fun allFromToolEvents(events: List<JsonObject>, laterUser: Boolean): List<Card> = events.flatMap { ev ->
        listOfNotNull(
            ev.o("ask_user")?.let { ask -> askUser(ask, laterUser) },
            ev.o("draft")?.let(::draft),
            ev.o("plan_card")?.let(::plan),
            ev.o("plan_change")?.let { pc -> pc.s("plan_id")?.let { p -> pc.s("change_id")?.let { c -> Card.PlanChange(p, c, pc) } } },
            dev.outis.app.feature.vault.VaultCardText.revealOf(ev)?.let { Card.VaultReveal(it) },
            dev.outis.app.feature.vault.VaultCardText.proposalOf(ev)?.let { Card.VaultProposal(it) },
            dev.outis.app.feature.notes.RewriteText.refOf(ev)?.let { Card.WikiRewrite(it) },
            ev.o("storyboard_card")?.let { studio(it, "storyboard") },
            ev.o("video_card")?.let { studio(it, "video") },
        )
    }

    /** `storyboard_card` / `video_card` payload (src/storyboard/store.card, src/video/store.card). */
    fun studio(d: JsonObject, kind: String): Card.Studio? {
        val id = d.s(if (kind == "video") "video" else "board") ?: return null
        val scope = d.o("scope")
        return Card.Studio(
            kind = kind,
            id = id,
            scopeKind = scope.s("kind") ?: "chat",
            scopeId = scope.s("id") ?: d.s("session_id") ?: return null,
            title = d.s("title") ?: id,
            count = d.i(if (kind == "video") "clip_count" else "panel_count") ?: 0,
            seconds = (d["duration"] as? JsonPrimitive)?.doubleOrNull,
            updatedAt = d.s("updated_at"),
        )
    }

    /** Cards from a typed stream event; null = nothing to draw (e.g. attachments, handled elsewhere). */
    fun fromEvent(ev: StreamEvent.CardEvent): Card? {
        val d = ev.data
        return when (ev.type) {
            "ask_user" -> askUser(d)
            "draft_card", "draft_resolved" -> draft(d)
            "plan_card" -> plan(d)
            "plan_update" -> d.o("plan_card")?.let(::plan)
            "plan_change" -> d.s("plan_id")?.let { p -> d.s("change_id")?.let { c -> Card.PlanChange(p, c, d) } }
            "persona_event" -> persona(d)
            "chat_type" -> chatType(d)
            "card_resumed" -> Card.Line("resumed-${d.s("id")}", "resumed", "Picked up where it stopped")
            "card_resume_skipped" -> Card.Line("skipped-${d.s("id")}", "skipped", "Nothing to resume: the turn had moved on")
            "tool_approval_resolved" -> Card.Line("resolved-${d.s("decision")}", "resolved", if (d.s("decision") == "deny") "Denied" else "Answered")
            "lookout_note" -> ev.raw.a("data").mapNotNull { it.obj() }.firstOrNull()?.let { n ->
                Card.Line("lookout-${n.s("id") ?: n.s("text").hashCode()}", "lookout", "Lookout note" + (n.i("round")?.let { " at round $it" } ?: "") + ": " + n.s("text").orEmpty())
            }
            "continuation_started" -> d.o("continuation")?.let { c ->
                val loop = if ((c.i("loop_n") ?: 0) > 0) " · ${c.i("loop_k") ?: 0} of ${c.i("loop_n")}" else ""
                Card.Line("cont-${c.s("id")}", "continuation", "Continued after this turn$loop" + (c.s("note")?.let { ": $it" } ?: ""))
            }
            "doc_update", "doc_suggestions" -> (d.s("doc_id") ?: ev.raw.s("doc_id"))?.let { id ->
                val title = d.s("title") ?: ev.raw.s("title") ?: "document"
                val sugg = ev.type == "doc_suggestions"
                Card.Line("doc-${ev.type}-$id", "doc", if (sugg) "Suggested edits for $title" else "Document updated: $title", href = "#document-$id", action = "Open")
            }
            else -> null
        }
    }
}

/**
 * Request building for card answers (pure, unit-tested). Every answer resumes the turn through the
 * `/api/chat_stream` continuation with an empty message, never a "continue" text
 * (web chat/index.js:2746-2762, 140-183; server src/chat/routes/chat.py:2040-2056, 2283-2477).
 */
/** Countdown line of a timed approval card (chat/renderer.js `_denyAtLine`). */
object ApprovalDeadline {
    /** "Denied at HH:MM if not answered (N min left)."; null once passed. */
    fun line(denyAt: Double, nowMs: Long, zone: java.time.ZoneId = java.time.ZoneId.systemDefault()): String? {
        val leftS = denyAt - nowMs / 1000.0
        if (leftS <= 0) return null
        val clock = java.time.Instant.ofEpochMilli((denyAt * 1000).toLong()).atZone(zone)
            .let { DateText.time(it) }
        val mins = kotlin.math.ceil(leftS / 60).toInt()
        return "Denied at $clock if not answered ($mins min left)."
    }
}

object CardResume {
    const val ALLOW_ONCE = "approve_task"
    const val ALLOW_CHAT = "approve"
    const val DENY = "deny"

    /** Form fields for an approval answer; the reason is sent only on deny, cut to 500 characters. */
    fun approvalFields(approvalId: String, decision: String, reason: String? = null): Map<String, String> {
        require(decision in setOf(ALLOW_ONCE, ALLOW_CHAT, DENY)) { "bad decision $decision" }
        val m = linkedMapOf("tool_approval_id" to approvalId, "tool_approval_decision" to decision)
        if (decision == DENY && !reason.isNullOrBlank()) m["tool_approval_reason"] = reason.trim().take(500)
        return m
    }

    /** `resume_kind` / `resume_id` for a draft (`draft`, id = draft_id) or a plan change (`plan_change`, id = change_id). */
    fun resumeFields(kind: String, id: String): Map<String, String> {
        require(kind == "draft" || kind == "plan_change") { "bad resume kind $kind" }
        return linkedMapOf("resume_kind" to kind, "resume_id" to id)
    }

    /** A draft answered with this new status resumes its turn (chat/index.js:171-183): only real decisions. */
    fun draftResumes(newStatus: String?, informational: Boolean): Boolean =
        !informational && newStatus in setOf("saved", "discarded", "failed")

    /**
     * `POST /api/drafts/{id}/resolve` body (src/agent/routes/drafts.py:18-31; web agent/draftCard.js:458-483): a Save names
     * the card version shown (`card_digest` = `args_digest`); Edit is a Save with the changed `args`;
     * [remember] `chat` | `object` is "Save and don't ask again".
     */
    fun draftResolveBody(
        sessionId: String,
        decision: String,
        digest: String?,
        reason: String? = null,
        args: JsonObject? = null,
        remember: String? = null,
        /** `new_version`: save a changed document as a new version (src/agent/routes/drafts.py:98; agent/draftCard.js:426). */
        onConflict: String? = null,
    ): JsonObject = buildJsonObject {
        put("session_id", sessionId)
        put("resume", "client")
        put("decision", decision)
        if (decision == "save") put("card_digest", digest.orEmpty())
        if (args != null) put("args", args)
        if (!reason.isNullOrBlank()) put("reason", reason)
        if (remember != null) put("remember", remember)
        if (onConflict != null) put("on_conflict", onConflict)
    }

    /** `POST /api/plans/{id}/change` body (src/plans/routes.py:123). */
    fun planChangeBody(changeId: String, approve: Boolean, reason: String?): JsonObject = buildJsonObject {
        put("change_id", changeId)
        put("decision", if (approve) "approve" else "reject")
        if (!approve && !reason.isNullOrBlank()) put("reason", reason)
        put("resume", "client")
    }

    /** The message the web sends after approving a plan (static/js/plans/card.js:285-300). */
    fun carryOutPlanMessage(title: String): String = "Carry out the approved plan \"$title\"."
}

/** Shared composer state: whether a card waits, so the composer can say "Answer the card above". */
interface PendingCardState {
    val pendingCard: Card?
    val hasPendingCard: Boolean get() = pendingCard != null
}
