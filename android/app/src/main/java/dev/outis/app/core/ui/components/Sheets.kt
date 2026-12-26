package dev.outis.app.core.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card

/**
 * A bottom sheet in the web's popover style: the page background, an 18 dp top radius with a border,
 * the web's drag handle, an accent title row with an optional icon, trailing [actions] and a divider.
 *
 * ```
 * if (open) OutisSheet(onDismiss = { open = false }, title = "Filter", icon = FilterIcon) {
 *     CardGroup(null) { RadioRow("All", selected = f == All, onClick = { f = All }) }
 * }
 * ```
 *
 * @param scrollable wraps [content] in a vertical scroll (off when [content] is a LazyColumn).
 * @param fullHeight opens fully expanded (long lists, forms); otherwise half-open first.
 * @param closeButton shows the round close button on the title row.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun OutisSheet(
    onDismiss: () -> Unit,
    modifier: Modifier = Modifier,
    title: String? = null,
    icon: ImageVector? = null,
    subtitle: String? = null,
    actions: (@Composable RowScope.() -> Unit)? = null,
    closeButton: Boolean = false,
    scrollable: Boolean = true,
    fullHeight: Boolean = true,
    content: @Composable ColumnScope.() -> Unit,
) {
    val c = MaterialTheme.colorScheme
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = fullHeight)
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        modifier = modifier,
        shape = OutisShapes.sheet,
        containerColor = c.background,
        contentColor = c.onSurface,
        tonalElevation = 0.dp,
        dragHandle = null,
    ) {
        Column(Modifier.fillMaxWidth().border(Borders.width, c.border, OutisShapes.sheet)) {
            SheetHandle()
            if (title != null) {
                SheetTitle(title, icon, subtitle, actions, if (closeButton) onDismiss else null)
                OutisDivider()
            }
            Column(
                Modifier.fillMaxWidth()
                    .then(if (scrollable) Modifier.verticalScroll(rememberScrollState()) else Modifier)
                    .navigationBarsPadding()
                    .padding(bottom = Space.md),
                content = content,
            )
        }
    }
}

/** The web's sheet handle: a short bar in the border colour. */
@Composable
fun SheetHandle(modifier: Modifier = Modifier) {
    Box(modifier.fillMaxWidth().padding(top = Space.sm + Space.xxs, bottom = Space.xs), contentAlignment = Alignment.Center) {
        Box(Modifier.width(36.dp).height(4.dp).clip(OutisShapes.pill).background(MaterialTheme.colorScheme.border))
    }
}

/** A sheet's title row (also for custom sheets and dialogs): accent icon + accent title, actions, close. */
@Composable
fun SheetTitle(
    title: String,
    icon: ImageVector? = null,
    subtitle: String? = null,
    actions: (@Composable RowScope.() -> Unit)? = null,
    onClose: (() -> Unit)? = null,
) {
    val c = MaterialTheme.colorScheme
    Row(
        Modifier.fillMaxWidth().padding(start = Space.gutter, end = Space.md, top = Space.xs, bottom = Space.md),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (icon != null) {
            Icon(icon, contentDescription = null, tint = c.accent, modifier = Modifier.size(Dimens.icon))
            Spacer(Modifier.width(Space.sm))
        }
        Column(Modifier.weight(1f)) {
            Text(title, style = OutisText.screenTitle, color = c.accent, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.semantics { heading() })
            if (!subtitle.isNullOrBlank()) Text(subtitle, style = MaterialTheme.typography.bodySmall, color = c.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
        if (actions != null) Row(verticalAlignment = Alignment.CenterVertically, content = actions)
        if (onClose != null) {
            Spacer(Modifier.width(Space.sm))
            CloseButton(onClose)
        }
    }
}

/**
 * An [androidx.compose.material3.AlertDialog] in the web's modal style: the card surface, a border,
 * 12 dp radius, accent title. Buttons: [LinkButton] or [PrimaryButton] / [GhostButton] (small).
 */
@Composable
fun OutisDialog(
    onDismiss: () -> Unit,
    title: String?,
    confirmButton: @Composable () -> Unit,
    modifier: Modifier = Modifier,
    dismissButton: (@Composable () -> Unit)? = null,
    text: (@Composable () -> Unit)? = null,
) {
    val c = MaterialTheme.colorScheme
    androidx.compose.material3.AlertDialog(
        onDismissRequest = onDismiss,
        confirmButton = { CompositionLocalProvider(LocalMinimumInteractiveComponentSize provides Dimens.touch, content = confirmButton) },
        modifier = modifier.border(Borders.width, c.border, OutisShapes.dialog),
        dismissButton = dismissButton?.let { b -> { CompositionLocalProvider(LocalMinimumInteractiveComponentSize provides Dimens.touch, content = b) } },
        title = title?.let { t -> { Text(t, style = OutisText.screenTitle, color = c.accent) } },
        text = text,
        shape = OutisShapes.dialog,
        containerColor = c.card,
        titleContentColor = c.accent,
        textContentColor = c.onSurface,
        tonalElevation = 0.dp,
    )
}
