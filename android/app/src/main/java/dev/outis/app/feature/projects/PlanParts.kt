package dev.outis.app.feature.projects

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import io.ktor.http.encodeURLPathPart
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** Plan parts shared by the project page: a changed step, a change waiting for the user, state dots and progress. */
@Serializable
data class DiffRow(val op: String = "same", val text: String = "", val old: String = "", val moved: Boolean = false)

data class PendingChange(val planId: String, val changeId: String, val diff: List<DiffRow>, val who: String)

object PlanText {
    /** "Added: x" / "Removed: x" / "Reworded: old → new" / "Moved: x"; null for unchanged rows. */
    fun diffLine(d: DiffRow): String? = when (d.op) {
        "added" -> "Added: ${d.text}"
        "removed" -> "Removed: ${d.text}"
        "reworded" -> "Reworded: ${d.old} → ${d.text}"
        "moved" -> "Moved: ${d.text}"
        else -> null
    }
}

class PlanChangeApi(private val api: OutisApi) {
    suspend fun answerChange(planId: String, changeId: String, approve: Boolean) {
        api.postJson("/api/plans/${planId.encodeURLPathPart()}/change", buildJsonObject {
            put("change_id", changeId); put("decision", if (approve) "approve" else "reject")
        })
    }
}

@Composable
internal fun lookColor(look: String): Color {
    val c = MaterialTheme.colorScheme
    return when (look) {
        "running" -> c.success
        "checking", "queued" -> c.warn
        "needs_you", "stuck", "failed" -> c.error
        "done" -> c.accent
        else -> c.muted
    }
}

@Composable
internal fun StateDot(look: String) {
    Box(Modifier.size(7.dp).clip(CircleShape).background(lookColor(look)))
}

@Composable
internal fun MiniProgress(done: Int, total: Int, modifier: Modifier = Modifier) {
    if (total <= 0) return
    LinearProgressIndicator(progress = { done.toFloat() / total }, modifier = modifier.fillMaxWidth().padding(vertical = Space.xxs),
        color = MaterialTheme.colorScheme.accent, trackColor = MaterialTheme.colorScheme.surfaceVariant)
}

@Composable
internal fun PendingChangeCard(p: PendingChange, busy: Boolean, onAnswer: (Boolean) -> Unit) {
    OutisCard(title = "Plan change waiting · ${p.who}") {
        val rows = p.diff.mapNotNull { PlanText.diffLine(it) }
        if (rows.isEmpty()) Text("The steps change; see its card in the chat.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        rows.forEach { Text(it, style = MaterialTheme.typography.bodySmall) }
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            PrimaryButton("Approve", small = true, enabled = !busy, onClick = { onAnswer(true) })
            GhostButton("Reject", small = true, enabled = !busy, onClick = { onAnswer(false) })
        }
    }
}
