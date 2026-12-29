package dev.outis.app.core.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Snackbar
import androidx.compose.material3.SnackbarData
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.SnackbarVisuals
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import dev.outis.app.core.ui.minTouch
import kotlinx.coroutines.launch


/** A centred spinner with an optional muted [label] ("Loading settings"). */
@Composable
fun LoadingState(modifier: Modifier = Modifier, label: String? = null) {
    Column(
        modifier.fillMaxWidth().padding(Space.xl),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(Space.md),
    ) {
        CircularProgressIndicator(Modifier.size(28.dp), strokeWidth = 2.5.dp, color = MaterialTheme.colorScheme.accent)
        if (label != null) Text(label, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
    }
}

/** A small spinner beside a row, chip or header (14 dp, 2 dp stroke, accent unless [color]). */
@Composable
fun InlineSpinner(modifier: Modifier = Modifier, size: androidx.compose.ui.unit.Dp = 14.dp, color: androidx.compose.ui.graphics.Color = MaterialTheme.colorScheme.accent) {
    CircularProgressIndicator(modifier.size(size), strokeWidth = 2.dp, color = color)
}

/**
 * The empty state: an optional icon in a faint circle, a title, muted body and an optional action
 * (the web's italic "Nothing is waiting for you." line when there is only a [title]).
 */
@Composable
fun EmptyState(
    title: String,
    modifier: Modifier = Modifier,
    body: String? = null,
    icon: ImageVector? = null,
    actionLabel: String? = null,
    onAction: (() -> Unit)? = null,
) {
    val c = MaterialTheme.colorScheme
    Column(
        modifier.fillMaxWidth().padding(horizontal = Space.xl, vertical = Space.xxl - Space.xs),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(Space.sm),
    ) {
        if (icon != null) {
            Box(
                Modifier.size(56.dp).clip(OutisShapes.pill).background(c.card).border(Borders.width, c.border, OutisShapes.pill),
                contentAlignment = Alignment.Center,
            ) { Icon(icon, contentDescription = null, tint = c.muted, modifier = Modifier.size(26.dp)) }
            Spacer(Modifier.height(Space.xs))
        }
        Text(
            title,
            style = if (body == null && icon == null) MaterialTheme.typography.bodyMedium.copy(fontStyle = FontStyle.Italic) else MaterialTheme.typography.titleSmall,
            color = if (body == null && icon == null) c.muted else c.onSurface,
            textAlign = TextAlign.Center,
        )
        if (body != null) Text(body, style = MaterialTheme.typography.bodySmall, color = c.muted, textAlign = TextAlign.Center)
        if (actionLabel != null && onAction != null) {
            Spacer(Modifier.height(Space.xs))
            GhostButton(actionLabel, onAction, small = true)
        }
    }
}

/** The error state: the message in the error colour and a Retry button when [onRetry] is given. */
@Composable
fun ErrorState(message: String, onRetry: (() -> Unit)?, modifier: Modifier = Modifier, title: String? = null) {
    val c = MaterialTheme.colorScheme
    Column(
        modifier.fillMaxWidth().padding(Space.xl),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(Space.sm),
    ) {
        Icon(OutisIcons.Warning, contentDescription = null, tint = c.error, modifier = Modifier.size(24.dp))
        if (title != null) Text(title, style = MaterialTheme.typography.titleSmall, color = c.onSurface, textAlign = TextAlign.Center)
        Text(message, style = MaterialTheme.typography.bodyMedium, color = c.error, textAlign = TextAlign.Center)
        if (onRetry != null) {
            Spacer(Modifier.height(Space.xs))
            GhostButton("Retry", onRetry, icon = OutisIcons.Refresh, small = true)
        }
    }
}

/** Tone of a [Banner]. */
enum class BannerTone { Info, Success, Warn, Error }

/**
 * A notice card inside a screen (the web's "Not connected to TickTick ..." strip, the http warning):
 * a tone-coloured icon and text in a bordered card, with an optional action and dismiss.
 * Compact: tight padding, the action an accent text link under the text (not a full button), so a
 * standing notice on every view costs about two text lines.
 */
@Composable
fun Banner(
    text: String,
    modifier: Modifier = Modifier,
    tone: BannerTone = BannerTone.Info,
    title: String? = null,
    icon: ImageVector? = null,
    actionLabel: String? = null,
    onAction: (() -> Unit)? = null,
    onDismiss: (() -> Unit)? = null,
) {
    val c = MaterialTheme.colorScheme
    val color = when (tone) {
        BannerTone.Info -> c.accent
        BannerTone.Success -> c.success
        BannerTone.Warn -> c.warn
        BannerTone.Error -> c.error
    }
    Row(
        modifier.fillMaxWidth().clip(OutisShapes.control)
            .background(if (tone == BannerTone.Info) c.card else color.copy(alpha = 0.10f))
            .border(Borders.width, if (tone == BannerTone.Info) c.border else color.copy(alpha = 0.7f), OutisShapes.control)
            .padding(start = Space.md, top = Space.sm, bottom = Space.sm, end = if (onDismiss != null) Space.xxs else Space.md),
        verticalAlignment = Alignment.Top,
    ) {
        Icon(icon ?: if (tone == BannerTone.Info) OutisIcons.Info else OutisIcons.Warning, contentDescription = null, tint = color, modifier = Modifier.padding(top = 1.dp).size(16.dp))
        Spacer(Modifier.width(Space.sm))
        Column(Modifier.weight(1f).padding(top = if (onDismiss != null) Space.xxs else 0.dp)) {
            if (title != null) Text(title, style = MaterialTheme.typography.titleSmall, color = c.onSurface, modifier = Modifier.padding(bottom = Space.xxs))
            Text(text, style = MaterialTheme.typography.bodySmall, color = if (tone == BannerTone.Error) c.error else c.onSurface)
            if (actionLabel != null && onAction != null) {
                Text(
                    actionLabel,
                    style = MaterialTheme.typography.bodySmall.copy(fontWeight = FontWeight.SemiBold),
                    color = if (tone == BannerTone.Info) c.accent else color,
                    modifier = Modifier
                        .clip(OutisShapes.control)
                        .clickable(role = Role.Button, onClick = onAction)
                        .minTouch()
                        .padding(top = Space.xs, bottom = Space.xxs, end = Space.sm),
                )
            }
        }
        if (onDismiss != null) OutisIconButton(OutisIcons.Cross, contentDescription = "Dismiss", onClick = onDismiss, size = 28.dp)
    }
}

/**
 * The web's toast for a [SnackbarHostState]: a bordered card with the message and an accent action.
 * Use in a Scaffold's `snackbarHost = { OutisSnackbarHost(state) }`.
 */
@Composable
fun OutisSnackbarHost(state: SnackbarHostState, modifier: Modifier = Modifier) {
    val shown = state.currentSnackbarData
    androidx.compose.runtime.LaunchedEffect(shown) {
        shown?.let { dev.outis.app.core.platform.ToastLog.record(it.visuals.message, it.visuals.actionLabel) }
    }
    SnackbarHost(state, modifier) { data -> OutisSnackbar(data) }
}

/**
 * The one in-app toast, fire-and-forget (does not wait for it to close). With [action], [onAction] runs when it
 * is tapped; without, a close button. Long by default ([long] = false for a passing note).
 */
fun SnackbarHostState.toast(
    scope: kotlinx.coroutines.CoroutineScope,
    message: String,
    action: String? = null,
    long: Boolean = true,
    onAction: (suspend () -> Unit)? = null,
): kotlinx.coroutines.Job = scope.launch {
    val r = showSnackbar(message, actionLabel = action, withDismissAction = action == null,
        duration = if (long) SnackbarDuration.Long else SnackbarDuration.Short)
    if (r == androidx.compose.material3.SnackbarResult.ActionPerformed) onAction?.invoke()
}

/** Text of a failed Undo. */
const val UNDO_FAILED_PREFIX = "Could not undo"

/**
 * A snackbar with Undo (long); [undo] runs when tapped, a failure shows "Could not undo: …" (cancellation passes).
 * True when Undo was tapped.
 */
suspend fun SnackbarHostState.undoable(text: String, undo: suspend () -> Unit): Boolean {
    if (showSnackbar(text, actionLabel = "Undo", duration = SnackbarDuration.Long) != androidx.compose.material3.SnackbarResult.ActionPerformed) return false
    dev.outis.app.core.ui.attempt { undo() }.onFailure { showSnackbar(dev.outis.app.core.ui.errorLine(it, UNDO_FAILED_PREFIX)) }
    return true
}

/**
 * A snackbar with a second action before the main one (the web toast's `extraActions`: "Open Trash" on an Undo toast,
 * "Open" on Send to wiki). [onExtra] runs and the snackbar closes (result Dismissed); the main action returns
 * ActionPerformed as usual.
 */
class ExtraActionVisuals(
    override val message: String,
    override val actionLabel: String?,
    val extraLabel: String,
    val onExtra: () -> Unit,
    override val duration: SnackbarDuration = SnackbarDuration.Long,
    override val withDismissAction: Boolean = false,
) : SnackbarVisuals

/** Show [message] with [actionLabel] (may be null) and the extra action [extraLabel]. */
suspend fun SnackbarHostState.showWithExtra(
    message: String, actionLabel: String?, extraLabel: String, onExtra: () -> Unit,
    duration: SnackbarDuration = SnackbarDuration.Long,
): SnackbarResult = showSnackbar(ExtraActionVisuals(message, actionLabel, extraLabel, onExtra, duration))

@Composable
private fun OutisSnackbar(data: SnackbarData) {
    val c = MaterialTheme.colorScheme
    val v = data.visuals
    if (v is ExtraActionVisuals) {
        Snackbar(
            modifier = Modifier.padding(Space.md).border(Borders.width, c.border, OutisShapes.control),
            shape = OutisShapes.control,
            containerColor = c.card,
            contentColor = c.onSurface,
            action = {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    LinkButton(v.extraLabel, onClick = { v.onExtra(); data.dismiss() })
                    v.actionLabel?.let { LinkButton(it, onClick = { data.performAction() }) }
                }
            },
        ) { Text(v.message) }
        return
    }
    Snackbar(
        snackbarData = data,
        modifier = Modifier.padding(Space.md).border(Borders.width, c.border, OutisShapes.control),
        shape = OutisShapes.control,
        containerColor = c.card,
        contentColor = c.onSurface,
        actionColor = c.primary,
        actionContentColor = c.primary,
        dismissActionContentColor = c.muted,
    )
}
