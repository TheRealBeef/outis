package dev.outis.app.feature.chat

import androidx.compose.runtime.Immutable
import dev.outis.app.feature.chat.cards.Card
import kotlinx.serialization.json.JsonObject

/**
 * What the chat header reads from [ChatState]: no transcript / live fields, so a streamed token
 * leaves it equal and the header skips. Lists and JSON keep their instances across token updates
 * (state.copy), so equals hits the identity fast path.
 */
@Immutable
data class HeaderFacts(
    val sessionId: String?,
    val title: String?,
    val running: Boolean,
    val group: GroupState?,
    val currentPlan: JsonObject?,
    val goal: GoalView?,
    val queued: List<JsonObject>,
    /** The chat's status records (the Background chip reads its live helpers, continuations and jobs). */
    val statuses: List<dev.outis.app.feature.status.StatusRecord>,
    val lookoutNew: Int,
    val lookoutReviewing: Boolean,
    val contextPercent: Double?,
    val costUsd: Double?,
    /** A plan waits: the drawer button's badge. */
    val planWaiting: Boolean,
    val recapBusy: Boolean,
    val deleteUndoCount: Int?,
) {
    companion object {
        /** [pending] = state.pendingCard, computed once by the caller. */
        fun of(s: ChatState, pending: Card?): HeaderFacts = HeaderFacts(
            sessionId = s.sessionId,
            title = s.title,
            running = s.running,
            group = s.group,
            currentPlan = s.currentPlan,
            goal = s.goal,
            queued = s.queued,
            statuses = s.statuses,
            lookoutNew = s.lookoutNew,
            lookoutReviewing = s.lookoutReviewing,
            contextPercent = s.contextPercent,
            costUsd = s.costUsd,
            planWaiting = s.planWaiting || pending is Card.Plan,
            recapBusy = s.recapBusy,
            deleteUndoCount = s.deleteUndo?.count,
        )
    }
}

/** The end-of-turn line's text (chat/turnStatus.js): null = no line. */
fun turnEndLabel(running: Boolean, pending: Card?, endState: String?, turn: dev.outis.app.feature.status.StatusRecord? = null): String? {
    if (running) return null
    turn?.takeIf { it.state in setOf("waiting_you", "stopped", "failed") }?.let {
        return if (it.state == "failed" && it.detail.isNotBlank()) "${it.text()}: ${it.detail}" else it.text()
    }
    val spec = dev.outis.app.core.network.AppSpecs.current.status
    return when {
        pending is Card.Approval -> spec.label("waiting_you", "approval")
        pending is Card.Question -> spec.label("waiting_you", "answer")
        endState == "stopped" -> spec.label("stopped")
        endState == "error" -> spec.label("failed")
        else -> null
    }
}
