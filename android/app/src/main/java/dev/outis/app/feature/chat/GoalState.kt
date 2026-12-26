package dev.outis.app.feature.chat

import dev.outis.app.core.network.b
import dev.outis.app.core.network.o
import dev.outis.app.core.network.s
import kotlinx.serialization.json.JsonObject

/**
 * The chat's active goal as the Goal tab shows it, from the autonomy snapshot: `goal` (src/agent/goals.py `_view`)
 * for the text / remaining / next / checker, and the goal's status record (`statuses`, kind `goal`) for every
 * state word and the progress line (facts first, the agent's report marked). Null when no goal is active.
 */
data class GoalView(
    /** The header chip: the server's "Goal · turn 4 of 60 · 2 h of 8 h · agent reports 3/10". */
    val label: String,
    val text: String,
    val paused: Boolean,
    val checking: Boolean,
    /** The record's label: "Running" / "Checking the claim" / "Continues by itself" / "Paused". */
    val detail: String,
    /** The record's progress, facts first: "turn 4 of 60 · 2 h of 8 h · agent reports 3/10". */
    val lines: String,
    val remaining: String,
    val next: String,
    /** The checker's reason when it found the claim not met (the goal goes on). */
    val checker: String,
    /** The goal's status record (null from an older server). */
    val record: dev.outis.app.feature.status.StatusRecord? = null,
) {
    companion object {
        fun from(snap: JsonObject?): GoalView? {
            val g = snap.o("goal") ?: return null
            if (g.s("status") != "active") return null
            val p = g.o("progress")
            val records = dev.outis.app.feature.status.StatusRecord.list(snap?.get("statuses"))
            val rec = dev.outis.app.feature.status.StatusText.find(records, "goal", g.s("id"))
                ?: dev.outis.app.feature.status.StatusText.ofKind(records, "goal")
            val spec = dev.outis.app.core.network.AppSpecs.current.status
            val paused = rec?.state == "paused" || (rec == null && (snap.b("restart_paused") || snap.b("paused")))
            val checking = rec?.reason == "claim" || (rec == null && g.b("checking"))
            val checked = g.o("checked")
            return GoalView(
                label = g.s("label")?.takeIf { it.isNotBlank() } ?: "Goal",
                text = g.s("text").orEmpty(),
                paused = paused,
                checking = checking,
                detail = rec?.text() ?: when {
                    paused -> spec.label("paused")
                    checking -> spec.label("running", "claim")
                    snap.b("run_active") -> spec.label("running")
                    else -> spec.label("waiting", "next_turn")
                },
                lines = rec?.let { dev.outis.app.feature.status.StatusText.progressLine(it.progress) }.orEmpty(),
                remaining = p.s("remaining").orEmpty(),
                next = p.s("next").orEmpty(),
                checker = if (checked.s("verdict") == "not_met" && !checking) checked.s("reason").orEmpty() else "",
                record = rec,
            )
        }
    }
}
