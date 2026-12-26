package dev.outis.app.core.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import kotlinx.coroutines.flow.first
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet

/* Shared state lines and the action sheet (android/README.md "Shared components"). Loading, empty and error
   states are always shown: an error line with Retry, never a blank screen. The feature packages `research`
   (MoreUi.kt) and `notes` (NotesCommon.kt) re-export these. These are thin wrappers over the design system
   (core/ui/components: LoadingState, EmptyState, ErrorState, OutisSheet); new code calls those directly. */

@Composable
fun LoadingLine(modifier: Modifier = Modifier) = LoadingState(modifier)

/** An error line, with Retry when [onRetry] is given. */
@Composable
fun ErrorLine(message: String, onRetry: (() -> Unit)?, modifier: Modifier = Modifier) = ErrorState(message, onRetry, modifier)

@Composable
fun EmptyLine(text: String, modifier: Modifier = Modifier) = EmptyState(text, modifier)

/** One row of an [ActionSheet]. */
data class SheetAction(val label: String, val icon: ImageVector? = null, val danger: Boolean = false, val run: () -> Unit)

/** Long-press / overflow action sheet: every row action reachable without hover or right-click. */
@Composable
fun ActionSheet(title: String?, actions: List<SheetAction>, onDismiss: () -> Unit, header: (@Composable () -> Unit)? = null) {
    OutisSheet(onDismiss = onDismiss, title = title?.takeIf { it.isNotBlank() }, fullHeight = true) {
        header?.invoke()
        val tail = actions.takeLastWhile { it.danger }.takeIf { it.size < actions.size }.orEmpty()
        val main = actions.dropLast(tail.size)
        ActionCard(main, onDismiss)
        if (tail.isNotEmpty()) ActionCard(tail, onDismiss)
    }
}

@Composable
private fun ActionCard(actions: List<SheetAction>, onDismiss: () -> Unit) {
    if (actions.isEmpty()) return
    CardGroup(null) {
        actions.forEachIndexed { i, a ->
            ListRow(
                title = a.label,
                icon = a.icon,
                iconTint = MaterialTheme.colorScheme.onSurface,
                danger = a.danger,
                divider = i < actions.lastIndex,
                onClick = { onDismiss(); a.run() },
            )
        }
    }
}

/** Suspends until [lifecycle] is resumed; screen polls call it so a backgrounded app stops asking. */
suspend fun awaitResumed(lifecycle: androidx.lifecycle.Lifecycle) {
    lifecycle.currentStateFlow.first { it.isAtLeast(androidx.lifecycle.Lifecycle.State.RESUMED) }
}
