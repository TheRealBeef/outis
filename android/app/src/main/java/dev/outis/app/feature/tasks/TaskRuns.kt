package dev.outis.app.feature.tasks

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.chat.list.relativeTime
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** One background job's task changes (src/tasks/batches.py `_public`). */
@Serializable
data class TaskChangeRun(
    val id: String,
    val job: String = "",
    val label: String = "",
    val count: Int = 0,
    /** created / updated / deleted -> n. */
    val counts: Map<String, Int> = emptyMap(),
    val lines: List<String> = emptyList(),
    @SerialName("outside_content") val outsideContent: Boolean = false,
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("undone_at") val undoneAt: String? = null,
    /** Calls planned when the run ended part-way. */
    val stopped: Int? = null,
    val undone: Int? = null,
    val skipped: List<String> = emptyList(),
)

/** Texts of Tasks > Recent changes (web tasks/taskRuns.js). */
object TaskRunText {
    const val LINES_SHOWN = 6

    fun summary(r: TaskChangeRun): String {
        val names = mapOf("created" to "added", "updated" to "changed", "deleted" to "deleted")
        return r.counts.entries.joinToString(", ") { (k, n) -> "$n ${names[k] ?: k}" }
    }

    fun status(r: TaskChangeRun): String {
        if (r.undoneAt != null) {
            val kept = r.skipped.size
            return "Undone ${relativeTime(r.undoneAt)}" + if (kept > 0) "; $kept kept (changed since)" else ""
        }
        return listOfNotNull(
            r.stopped?.let { "stopped part-way ($it planned)" },
            "from outside content".takeIf { r.outsideContent },
        ).joinToString(" · ")
    }

    /** Snackbar after Undo (web `undoText`). */
    fun undone(r: TaskChangeRun): String {
        val n = r.undone ?: 0
        var text = "Undid $n task change${if (n == 1) "" else "s"}"
        if (r.skipped.isNotEmpty()) {
            text += "; kept ${r.skipped.size} changed since: " + r.skipped.take(3).joinToString(", ") { "\"$it\"" } +
                if (r.skipped.size > 3) "…" else ""
        }
        return "$text."
    }
}

/** Tasks > Recent changes: task changes background jobs made (email, Lookout, research, automations), Undo per run. */
@Composable
fun TaskRunsSheet(vm: TasksViewModel, onDismiss: () -> Unit) {
    val scope = rememberCoroutineScope()
    var runs by remember { mutableStateOf<List<TaskChangeRun>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf<String?>(null) }
    var attempt by remember { mutableStateOf(0) }
    LaunchedEffect(attempt) {
        error = null
        try { runs = vm.api.taskRuns() } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (e: Exception) { error = e.userMessage("Could not load the recent task changes") }
    }
    OutisSheet(onDismiss = onDismiss, title = "Recent task changes", icon = TasksIcons.ListIcon) {
        Text(
            "Task changes made by background jobs (email, Lookout, research, automations). Undo reverts a whole run.",
            Modifier.padding(horizontal = Space.gutter),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.muted,
        )
        val list = runs
        when {
            error != null -> ErrorState(error!!, onRetry = { attempt++ })
            list == null -> LoadingState()
            list.isEmpty() -> EmptyState("No background task changes yet.")
            else -> Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                list.forEach { r ->
                    OutisCard(Modifier.fillMaxWidth(), title = listOf(r.label.ifBlank { "Background job" }, TaskRunText.summary(r)).filter { it.isNotBlank() }.joinToString(" · ")) {
                        Text(relativeTime(r.createdAt), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                        r.lines.take(TaskRunText.LINES_SHOWN).forEach { Text(it, style = MaterialTheme.typography.bodyMedium) }
                        if (r.lines.size > TaskRunText.LINES_SHOWN) {
                            Text("and ${r.lines.size - TaskRunText.LINES_SHOWN} more", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                        }
                        Row(Modifier.fillMaxWidth().padding(top = Space.xs), verticalAlignment = Alignment.CenterVertically) {
                            Text(TaskRunText.status(r), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                            if (r.undoneAt == null) GhostButton("Undo", small = true, loading = busy == r.id, enabled = busy == null, onClick = {
                                busy = r.id
                                scope.launch {
                                    try {
                                        val out = vm.api.undoTaskRun(r.id)
                                        runs = runs?.map { if (it.id == out.id) out else it }
                                        vm.notify(Notice(TaskRunText.undone(out)))
                                        vm.refresh()
                                    } catch (e: kotlinx.coroutines.CancellationException) {
                                        throw e
                                    } catch (e: Exception) {
                                        vm.notify(Notice(e.userMessage("Could not undo the task changes")))
                                    }
                                    busy = null
                                }
                            })
                        }
                    }
                }
            }
        }
    }
}
