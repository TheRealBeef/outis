package dev.outis.app.feature.chat.cards

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.InlineSpinner
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.network.i
import dev.outis.app.core.network.o
import dev.outis.app.core.network.s
import kotlinx.serialization.json.JsonObject

/**
 * Research jobs started from this chat (`GET /api/research/chat-jobs/{sid}` → `{jobs}`,
 * src/research/routes.py:674, src/sandbox/background_tool_jobs.py:82-115), polled like
 * static/js/chat/backgroundToolJobs.js:101 (3 s while visible).
 */
object ResearchJobs {
    /** chat/backgroundToolJobs.js researchCardState: (title, detail, state) with state running|done|failed; [rec] = the job's status record. */
    fun state(job: JsonObject, rec: dev.outis.app.feature.status.StatusRecord? = null): Triple<String, String, String> {
        val status = job.s("status")
        val outcome = job.s("outcome")
        return when {
            status == "failed" || outcome == "error" -> Triple("Research failed", "Open research for details.", "failed")
            outcome == "stopped" && (status == "delivered" || status == "ready") -> Triple(
                "Research stopped early",
                (job.s("stopped_reason")?.let { "Stopped early: $it" } ?: "Stopped early") +
                    if (status == "delivered") " · See the partial update in chat." else " · Preparing chat update.",
                if (status == "delivered") "done" else "running",
            )
            outcome == "no_sources" -> Triple("No sources found", "This run did not return source-backed findings.", "done")
            status == "delivered" -> Triple("Research finished", "${job.i("source_count") ?: 0} sources · See the update in chat.", "done")
            status == "ready" -> Triple("Preparing chat update", "The report is ready. You can keep chatting.", "running")
            else -> {
                val words = rec?.takeIf { it.isLive() }?.text() ?: job.s("phase_label")?.takeIf { it.isNotBlank() }
                    ?: dev.outis.app.core.network.AppSpecs.current.status.label("running")
                val facts = rec?.let { dev.outis.app.feature.status.StatusText.progressLine(it.progress) }?.ifBlank { null }
                    ?: job.s("facts")?.takeIf { it.isNotBlank() }
                Triple(words, listOfNotNull(facts, "You can keep chatting.").joinToString(" · "), "running")
            }
        }
    }

    fun visible(jobs: List<JsonObject>) = jobs.filter { it.s("status") != "discarded" }

    fun anyRunning(jobs: List<JsonObject>) = jobs.any { it.s("status") == "running" || it.s("status") == "ready" }
}

/** One research card: header "Research", BG task badge while running, stage; expands to query + detail + Open research. */
@Composable
fun ResearchCard(job: JsonObject, rec: dev.outis.app.feature.status.StatusRecord? = null, onOpen: (String) -> Unit) {
    val (title, detail, state) = ResearchJobs.state(job, rec)
    var open by rememberSaveable(job.s("id")) { mutableStateOf(false) }
    OutisCard(
        title = "Research",
        icon = if (state == "failed") OutisIcons.Cross else if (state == "done") OutisIcons.Check else OutisIcons.Running,
        onClick = { open = !open },
        contentPadding = PaddingValues(Space.md),
        headerAction = {
            if (state == "running") {
                Badge("BG task", tone = BadgeTone.Accent)
                InlineSpinner(size = Dimens.iconSmall)
            }
        },
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(title, style = MaterialTheme.typography.bodyMedium, color = when (state) {
                "failed" -> MaterialTheme.colorScheme.error
                "done" -> MaterialTheme.colorScheme.success
                else -> MaterialTheme.colorScheme.onSurface
            }, modifier = Modifier.weight(1f))
            Icon(if (open) OutisIcons.ChevronDown else OutisIcons.ChevronRight, contentDescription = null, tint = MaterialTheme.colorScheme.muted, modifier = Modifier.size(Dimens.iconSmall))
        }
        if (open) {
            Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                job.s("query")?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                Text(detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                job.s("id")?.let { id -> LinkButton("Open research", onClick = { onOpen(id) }) }
            }
        } else {
            Spacer(Modifier.width(0.dp()))
            Text(detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 1)
        }
    }
}

private fun Int.dp() = androidx.compose.ui.unit.Dp(this.toFloat())
