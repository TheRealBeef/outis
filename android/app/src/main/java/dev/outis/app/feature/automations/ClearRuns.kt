package dev.outis.app.feature.automations

import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import dev.outis.app.feature.trash.trashUndo
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import kotlinx.coroutines.CoroutineScope
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Defaults of the dialog (src/constants.AUTOMATION_RUNS_CLEAR_DEFAULT_DAYS / _KEEP, web automations/clearRuns.js:14-15). */
internal const val CLEAR_DEFAULT_DAYS = 30
internal const val CLEAR_DEFAULT_KEEP = 20

/** Trash source of cleared runs (web clearRuns.js:105, src/automations/run_trash.py). */
internal const val RUNS_TRASH_SOURCE = "automation_runs"

/** "12 runs of Daily brief will go to the Trash." (web clearRuns.js:72-78). */
internal fun clearCountText(count: Int, name: String): String =
    if (count == 0) "No runs to clear." else "$count run${if (count == 1) "" else "s"} of $name will go to the Trash."

/**
 * "Clear old runs" (web static/js/automations/clearRuns.js): older than N days or all but the last N; a live
 * dry-run count; Move to Trash with an Undo snackbar. [automationId] null = pick the automation in the dialog.
 */
@Composable
internal fun ClearOldRunsDialog(
    api: AutomationsApi,
    automations: List<Automation>,
    automationId: String?,
    automationName: String?,
    onDismiss: () -> Unit,
    /** After the clear: (count, Trash batch id, automation name); the caller shows the Undo snackbar. */
    onCleared: (Int, String?, String) -> Unit,
) {
    val scope = rememberCoroutineScope()
    var picked by remember { mutableStateOf(automationId) }
    var mode by remember { mutableStateOf("older") }
    var days by remember { mutableStateOf(CLEAR_DEFAULT_DAYS.toString()) }
    var keep by remember { mutableStateOf(CLEAR_DEFAULT_KEEP.toString()) }
    var countText by remember { mutableStateOf("Counting...") }
    var count by remember { mutableStateOf(0) }
    var busy by remember { mutableStateOf(false) }
    val name = automationName ?: automations.firstOrNull { it.id == picked }?.name ?: "this automation"
    val value = (if (mode == "older") days else keep).trim().toIntOrNull()?.takeIf { it > 0 }
    LaunchedEffect(picked, mode, value) {
        count = 0
        val id = picked
        if (id == null || value == null) { countText = if (id == null) "Pick an automation." else "Enter a number of 1 or more."; return@LaunchedEffect }
        countText = "Counting..."
        delay(200)
        try {
            count = api.clearOldRuns(id, mode, value, dryRun = true).ji("count") ?: 0
            countText = clearCountText(count, name)
        } catch (e: Exception) {
            countText = e.userText()
        }
    }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Clear old runs",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                Text("Cleared runs go to the Trash (Undo or restore them there). The latest run always stays.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                if (automationId == null) {
                    ChoiceField(
                        "Automation",
                        automations.sortedBy { it.name.orEmpty().lowercase() }.map { it.id to (it.name ?: "Automation") },
                        picked ?: "",
                        { picked = it },
                        Modifier.fillMaxWidth(),
                        placeholder = "Choose an automation",
                    )
                }
                RadioRow("Older than N days", selected = mode == "older", onClick = { mode = "older" })
                if (mode == "older") OutisTextField(days, { days = it.filter(Char::isDigit).take(4) }, Modifier.fillMaxWidth(), label = "Days", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                RadioRow("All but the last N runs", selected = mode == "keep", onClick = { mode = "keep" })
                if (mode == "keep") OutisTextField(keep, { keep = it.filter(Char::isDigit).take(4) }, Modifier.fillMaxWidth(), label = "Runs to keep", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                Text(countText, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            }
        },
        confirmButton = {
            DangerButton("Move to Trash", enabled = count > 0 && !busy && value != null && picked != null, small = true, onClick = {
                val id = picked ?: return@DangerButton
                val n = value ?: return@DangerButton
                busy = true
                scope.launch {
                    try {
                        val out = api.clearOldRuns(id, mode, n, dryRun = false)
                        onDismiss()
                        onCleared(out.ji("count") ?: 0, out.js("batch_id"), name)
                    } catch (e: Exception) {
                        busy = false
                        countText = e.userText()
                    }
                }
            })
        },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}

/**
 * The Undo snackbar of runs moved to the Trash ([ids] = Trash entries of [RUNS_TRASH_SOURCE]); [message]
 * as the web's undoToast. [onChanged] after the move and after a restore.
 */
internal fun CoroutineScope.runsTrashUndo(
    api: AutomationsApi,
    snackbar: SnackbarHostState,
    count: Int,
    ids: List<String>,
    message: String,
    onChanged: () -> Unit,
) {
    onChanged()
    launch {
        if (count <= 0 || ids.isEmpty()) { snackbar.showSnackbar("No runs to clear"); return@launch }
        if (snackbar.trashUndo(message, RUNS_TRASH_SOURCE)) {
            try { api.restoreAll(RUNS_TRASH_SOURCE, ids) } catch (e: Exception) { snackbar.showSnackbar(e.userText()) }
            onChanged()
        }
    }
}
