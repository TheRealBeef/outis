package dev.outis.app.feature.trash

import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import dev.outis.app.core.network.TrashRef
import dev.outis.app.core.ui.components.showWithExtra
import dev.outis.app.feature.shell.FeatureNav

/**
 * The web's undo toast after a delete (static/js/data/trash.js:79-95 `undoToast`): the message, "Undo" and the extra
 * "Open Trash" action, which opens the Trash filtered to [source] (`openTrash(source)`; `trash` arg = source key).
 * Returns true when Undo was tapped. [undoLabel] null = no Undo (nothing to restore), Open Trash still shown.
 */
suspend fun SnackbarHostState.trashUndo(message: String, source: String? = null, undoLabel: String? = "Undo"): Boolean =
    showWithExtra(message, undoLabel, OPEN_TRASH, { openTrash(source) }, SnackbarDuration.Long) == SnackbarResult.ActionPerformed

const val OPEN_TRASH = "Open Trash"

/** Open the Trash at [source] from anywhere (the shell collects [FeatureNav.requests]). */
fun openTrash(source: String? = null) {
    FeatureNav.requests.tryEmit("trash" to source?.takeIf { it.isNotBlank() })
}

/**
 * [trashUndo] for a delete that answered [ref]: Undo (only with a ref) restores it through [restore]; a failed
 * restore shows "Could not undo: …". True when Undo was tapped.
 */
suspend fun SnackbarHostState.undoTrash(message: String, ref: TrashRef?, restore: suspend (TrashRef) -> Unit): Boolean {
    val acted = trashUndo(message, ref?.source?.ifBlank { null }, if (ref != null) "Undo" else null)
    if (acted && ref != null) {
        dev.outis.app.core.ui.attempt { restore(ref) }
            .onFailure { showSnackbar(dev.outis.app.core.ui.errorLine(it, dev.outis.app.core.ui.components.UNDO_FAILED_PREFIX)) }
    }
    return acted
}
