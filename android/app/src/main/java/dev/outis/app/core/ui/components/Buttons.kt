package dev.outis.app.core.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.indication
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.material3.ripple
import androidx.compose.runtime.remember
import dev.outis.app.core.ui.minTouch
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accentBorder
import dev.outis.app.core.ui.accentFill
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.dangerBorder
import dev.outis.app.core.ui.dangerTint
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.raised


private enum class Tone { Primary, Ghost, Danger }

@Composable
private fun OutisButton(
    tone: Tone,
    text: String,
    onClick: () -> Unit,
    modifier: Modifier,
    icon: ImageVector?,
    enabled: Boolean,
    loading: Boolean,
    small: Boolean,
) {
    val c = MaterialTheme.colorScheme
    val (fill, line, fg) = when (tone) {
        Tone.Primary -> Triple(c.accentFill, c.accentBorder, c.onSurface)
        Tone.Ghost -> Triple(Color.Transparent, c.border, c.onSurface)
        Tone.Danger -> Triple(c.dangerTint, c.dangerBorder, c.error)
    }
    CompositionLocalProvider(LocalMinimumInteractiveComponentSize provides if (small) Dimens.touch else LocalMinimumInteractiveComponentSize.current) {
    Button(
        onClick = onClick,
        enabled = enabled && !loading,
        modifier = modifier.defaultMinSize(minHeight = if (small) Dimens.controlSmall else Dimens.control),
        shape = OutisShapes.control,
        colors = ButtonDefaults.buttonColors(
            containerColor = fill,
            contentColor = fg,
            disabledContainerColor = if (tone == Tone.Ghost) Color.Transparent else fill.copy(alpha = 0.5f),
            disabledContentColor = c.muted.copy(alpha = 0.7f),
        ),
        border = BorderStroke(Borders.width, if (enabled) line else line.copy(alpha = 0.5f)),
        contentPadding = PaddingValues(horizontal = if (small) Space.md else Space.lg, vertical = 0.dp),
        elevation = null,
    ) {
        if (loading) {
            CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp, color = fg)
        } else {
            if (icon != null) {
                Icon(icon, contentDescription = null, modifier = Modifier.size(Dimens.iconSmall))
                Spacer(Modifier.width(Space.sm))
            }
            Text(text, style = if (small) MaterialTheme.typography.bodySmall else MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
    }
}

/** The main action of a screen or card (Sign in, Save, Continue). One per view. */
@Composable
fun PrimaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: ImageVector? = null,
    enabled: Boolean = true,
    loading: Boolean = false,
    small: Boolean = false,
) = OutisButton(Tone.Primary, text, onClick, modifier, icon, enabled, loading, small)

/** A secondary action: outline only. The default button of the web. */
@Composable
fun GhostButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: ImageVector? = null,
    enabled: Boolean = true,
    loading: Boolean = false,
    small: Boolean = false,
) = OutisButton(Tone.Ghost, text, onClick, modifier, icon, enabled, loading, small)

/** A destructive action (Delete, Sign out, Revoke). */
@Composable
fun DangerButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: ImageVector? = null,
    enabled: Boolean = true,
    loading: Boolean = false,
    small: Boolean = false,
) = OutisButton(Tone.Danger, text, onClick, modifier, icon, enabled, loading, small)

/**
 * A text-only action in the accent colour (the web's underlined links: "Change server", "Reset to default").
 * Use it inside rows and under forms, never as a screen's main action.
 */
@Composable
fun LinkButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true, danger: Boolean = false) {
    val c = MaterialTheme.colorScheme
    CompositionLocalProvider(LocalMinimumInteractiveComponentSize provides Dimens.touch) {
    androidx.compose.material3.TextButton(
        onClick = onClick,
        enabled = enabled,
        modifier = modifier,
        shape = OutisShapes.control,
        colors = ButtonDefaults.textButtonColors(contentColor = if (danger) c.error else c.primary),
        contentPadding = PaddingValues(horizontal = Space.sm, vertical = 0.dp),
    ) { Text(text, style = MaterialTheme.typography.bodyMedium) }
    }
}

/**
 * An icon button. [bordered] draws the web's square outlined icon button (archive, grid toggles);
 * plain is the toolbar icon. [contentDescription] is required: it is the button's name for TalkBack and tests.
 */
@Composable
fun OutisIconButton(
    icon: ImageVector,
    contentDescription: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    bordered: Boolean = false,
    selected: Boolean = false,
    tint: Color = Color.Unspecified,
    size: Dp = Dimens.touch,
) {
    val c = MaterialTheme.colorScheme
    val color = when {
        !enabled -> c.muted.copy(alpha = 0.5f)
        tint != Color.Unspecified -> tint
        selected -> c.primary
        else -> c.onSurface
    }
    val shape = if (bordered) OutisShapes.control else CircleShape
    val press = remember { MutableInteractionSource() }
    Box(
        modifier
            .clickable(enabled = enabled, role = Role.Button, interactionSource = press, indication = null, onClick = onClick)
            .semantics { this.contentDescription = contentDescription }
            .minTouch()
            .size(size)
            .clip(shape)
            .then(if (selected) Modifier.background(c.accentFill) else Modifier)
            .then(if (bordered) Modifier.border(Borders.width, if (selected) c.accentBorder else c.border, OutisShapes.control) else Modifier)
            .indication(press, ripple()),
        contentAlignment = Alignment.Center,
    ) {
        Icon(icon, contentDescription = null, tint = color, modifier = Modifier.size(Dimens.icon))
    }
}

/** The web's round close button of sheets and panels (a raised circle with a cross). Description "Close". */
@Composable
fun CloseButton(onClick: () -> Unit, modifier: Modifier = Modifier, contentDescription: String = "Close") {
    val press = remember { MutableInteractionSource() }
    Box(
        modifier
            .clickable(role = Role.Button, interactionSource = press, indication = null, onClick = onClick)
            .semantics { this.contentDescription = contentDescription }
            .minTouch()
            .size(40.dp)
            .clip(CircleShape)
            .background(MaterialTheme.colorScheme.raised)
            .indication(press, ripple()),
        contentAlignment = Alignment.Center,
    ) {
        Icon(OutisIcons.Cross, contentDescription = null, tint = MaterialTheme.colorScheme.onSurface, modifier = Modifier.size(18.dp))
    }
}
