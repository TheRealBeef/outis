package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.muted


object RemoveChatsLogic {
    /** Worker states still at work (web index.js WORKER_LIVE). */
    val WORKER_LIVE = setOf("queued", "running", "blocked", "checking")

    /** Chats the live lead run holds: its own chat and its working workers' chats. */
    fun busy(run: LeadRun?): Set<String> =
        if (run == null || run.status != "active") emptySet()
        else (listOf(run.sessionId) + run.workers.filter { it.status in WORKER_LIVE }.map { it.sessionId }).filter { it.isNotBlank() }.toSet()

    /** Every live run of the project (a project may run several leads). */
    fun busy(runs: List<LeadRun>): Set<String> = runs.flatMap { busy(it) }.toSet()

    fun removable(chatIds: List<String>, busy: Set<String>): List<String> = chatIds.filter { it !in busy }

    fun question(n: Int, name: String, busy: Boolean): String =
        "Take $n chat${if (n == 1) "" else "s"} out of \"$name\"? The project keeps its page, Log, sections and files." +
            if (busy) " The running lead and its workers stay." else ""

    const val ONLY_BUSY = "Only the running lead and its workers are in this project; stop the run first."

    /** After the run: [failed] trashes failed (a favourite is refused by the server). */
    fun done(left: Int, trashed: Int, failed: Int, name: String): String = when {
        trashed > 0 -> (if (trashed == 1) "Chat" else "$trashed chats") + " moved to Trash" +
            if (failed > 0) ", $failed not moved (favourites stay)" else ""
        failed > 0 -> "$left chat${if (left == 1) "" else "s"} left $name; none moved to Trash (favourites stay)"
        else -> "$left chat${if (left == 1) "" else "s"} left $name"
    }
}

/** Leave as plain chats (default) or move them to the Trash; [onPick] gets true for Trash. */
@Composable
internal fun RemoveChatsSheet(n: Int, name: String, busy: Boolean, onDismiss: () -> Unit, onPick: (Boolean) -> Unit) {
    var trash by remember { mutableStateOf(false) }
    OutisSheet(onDismiss = onDismiss, title = "Remove chats") {
        Text(RemoveChatsLogic.question(n, name, busy), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        RadioRow("Keep them as plain chats", selected = !trash, onClick = { trash = false })
        RadioRow("Move them to the Trash", selected = trash, onClick = { trash = true }, subtitle = "Favourites are kept.")
        Row(Modifier.padding(top = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            GhostButton("Cancel", onDismiss)
            PrimaryButton("Remove", { onPick(trash) })
        }
    }
}
