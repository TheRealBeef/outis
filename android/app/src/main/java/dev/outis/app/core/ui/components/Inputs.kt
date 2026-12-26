package dev.outis.app.core.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.muted


/**
 * A text field.
 *
 * @param label shown above the box (a form field); leave null for search and inline fields and set [placeholder].
 * @param supportingText the hint under the box; [errorText] replaces it in the error colour and marks the box.
 * @param leadingIcon a monochrome icon inside the box on the left (search).
 * @param trailing content inside the box on the right (a clear [OutisIconButton], a unit).
 */
@Composable
fun OutisTextField(
    value: String,
    onValueChange: (String) -> Unit,
    modifier: Modifier = Modifier,
    label: String? = null,
    placeholder: String? = null,
    supportingText: String? = null,
    errorText: String? = null,
    leadingIcon: ImageVector? = null,
    trailing: (@Composable () -> Unit)? = null,
    singleLine: Boolean = true,
    minLines: Int = 1,
    maxLines: Int = if (singleLine) 1 else Int.MAX_VALUE,
    enabled: Boolean = true,
    readOnly: Boolean = false,
    keyboardOptions: KeyboardOptions = KeyboardOptions.Default,
    keyboardActions: KeyboardActions = KeyboardActions.Default,
    visualTransformation: VisualTransformation = VisualTransformation.None,
    textStyle: TextStyle = MaterialTheme.typography.bodyMedium,
) {
    val interaction = remember { MutableInteractionSource() }
    BasicTextField(
        value = value,
        onValueChange = onValueChange,
        modifier = modifier,
        enabled = enabled,
        readOnly = readOnly,
        textStyle = textStyle.copy(color = if (enabled) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.muted),
        cursorBrush = SolidColor(MaterialTheme.colorScheme.primary),
        keyboardOptions = keyboardOptions,
        keyboardActions = keyboardActions,
        visualTransformation = visualTransformation,
        singleLine = singleLine,
        minLines = minLines,
        maxLines = maxLines,
        interactionSource = interaction,
        decorationBox = { inner ->
            FieldDecoration(value.isEmpty(), inner, interaction, label, placeholder, supportingText, errorText, leadingIcon, trailing, singleLine, enabled, textStyle)
        },
    )
}

/** [OutisTextField] over a [TextFieldValue] (selection and composition kept by the caller). */
@Composable
fun OutisTextField(
    value: TextFieldValue,
    onValueChange: (TextFieldValue) -> Unit,
    modifier: Modifier = Modifier,
    label: String? = null,
    placeholder: String? = null,
    supportingText: String? = null,
    errorText: String? = null,
    leadingIcon: ImageVector? = null,
    trailing: (@Composable () -> Unit)? = null,
    singleLine: Boolean = true,
    minLines: Int = 1,
    maxLines: Int = if (singleLine) 1 else Int.MAX_VALUE,
    enabled: Boolean = true,
    readOnly: Boolean = false,
    keyboardOptions: KeyboardOptions = KeyboardOptions.Default,
    keyboardActions: KeyboardActions = KeyboardActions.Default,
    visualTransformation: VisualTransformation = VisualTransformation.None,
    textStyle: TextStyle = MaterialTheme.typography.bodyMedium,
) {
    val interaction = remember { MutableInteractionSource() }
    BasicTextField(
        value = value,
        onValueChange = onValueChange,
        modifier = modifier,
        enabled = enabled,
        readOnly = readOnly,
        textStyle = textStyle.copy(color = if (enabled) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.muted),
        cursorBrush = SolidColor(MaterialTheme.colorScheme.primary),
        keyboardOptions = keyboardOptions,
        keyboardActions = keyboardActions,
        visualTransformation = visualTransformation,
        singleLine = singleLine,
        minLines = minLines,
        maxLines = maxLines,
        interactionSource = interaction,
        decorationBox = { inner ->
            FieldDecoration(value.text.isEmpty(), inner, interaction, label, placeholder, supportingText, errorText, leadingIcon, trailing, singleLine, enabled, textStyle)
        },
    )
}

@Composable
private fun FieldDecoration(
    empty: Boolean,
    inner: @Composable () -> Unit,
    interaction: MutableInteractionSource,
    label: String?,
    placeholder: String?,
    supportingText: String?,
    errorText: String?,
    leadingIcon: ImageVector?,
    trailing: (@Composable () -> Unit)?,
    singleLine: Boolean,
    enabled: Boolean,
    textStyle: TextStyle,
) {
    val c = MaterialTheme.colorScheme
    val focused by interaction.collectIsFocusedAsState()
    val line = when {
        errorText != null -> c.error
        focused -> c.primary
        else -> c.border
    }
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs + Space.xxs)) {
        if (label != null) {
            Text(label, style = MaterialTheme.typography.labelMedium, color = if (errorText != null) c.error else c.muted)
        }
        Row(
            Modifier
                .fillMaxWidth()
                .heightIn(min = Dimens.control + Space.xs)
                .clip(OutisShapes.control)
                .background(if (enabled) c.background else c.background.copy(alpha = 0.6f))
                .border(if (focused || errorText != null) Borders.focused else Borders.width, line, OutisShapes.control)
                .padding(start = Space.md, end = if (trailing != null) Space.xs else Space.md),
            verticalAlignment = if (singleLine) Alignment.CenterVertically else Alignment.Top,
        ) {
            if (leadingIcon != null) {
                Icon(
                    leadingIcon, contentDescription = null, tint = if (focused) c.primary else c.muted,
                    modifier = Modifier.padding(top = if (singleLine) 0.dp else Space.md).size(Dimens.iconSmall + Space.xxs),
                )
                Spacer(Modifier.width(Space.sm + Space.xxs))
            }
            Box(Modifier.weight(1f).padding(vertical = Space.sm + Space.xxs)) {
                if (empty && placeholder != null) {
                    Text(placeholder, style = textStyle, color = c.muted.copy(alpha = 0.8f), maxLines = if (singleLine) 1 else Int.MAX_VALUE)
                }
                inner()
            }
            if (trailing != null) {
                Box(Modifier.padding(start = Space.xs), contentAlignment = Alignment.Center) { trailing() }
            }
        }
        val hint = errorText ?: supportingText
        if (hint != null) {
            Text(hint, style = MaterialTheme.typography.bodySmall, color = if (errorText != null) c.error else c.muted)
        }
    }
}

/**
 * The web's search box: a search icon, a placeholder and a clear button ("Clear search") once there is text.
 */
@Composable
fun SearchField(
    value: String,
    onValueChange: (String) -> Unit,
    modifier: Modifier = Modifier,
    placeholder: String = "Search",
    keyboardActions: KeyboardActions = KeyboardActions.Default,
) {
    OutisTextField(
        value = value,
        onValueChange = onValueChange,
        modifier = modifier,
        placeholder = placeholder,
        leadingIcon = SearchIcon,
        keyboardActions = keyboardActions,
        trailing = if (value.isNotEmpty()) {
            { OutisIconButton(OutisIcons.Cross, contentDescription = "Clear search", onClick = { onValueChange("") }, size = 36.dp) }
        } else null,
    )
}

private val SearchIcon: ImageVector get() = OutisIcons.Search
