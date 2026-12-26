package dev.outis.app.core.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.muted

/**
 * Yes / no confirm (the web's styledConfirm). [confirm] is a verb ("Delete", "Move to Trash");
 * [danger] draws it as a [DangerButton]. Dismisses before [onConfirm] runs.
 */
@Composable
fun ConfirmDialog(title: String, text: String, confirm: String, danger: Boolean = false, onDismiss: () -> Unit, onConfirm: () -> Unit) {
    OutisDialog(
        onDismiss = onDismiss,
        title = title,
        text = { Text(text, style = MaterialTheme.typography.bodyMedium) },
        confirmButton = {
            if (danger) DangerButton(confirm, onClick = { onDismiss(); onConfirm() }, small = true)
            else PrimaryButton(confirm, onClick = { onDismiss(); onConfirm() }, small = true)
        },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}

/**
 * One-field prompt (the web's styledPrompt / askName): optional [text] above, the field, an optional muted [hint].
 * [onOk] gets the value trimmed (raw for [password]); blank is refused unless [allowEmpty].
 */
@Composable
fun NameDialog(
    title: String,
    initial: String = "",
    label: String? = null,
    confirm: String = "Save",
    placeholder: String? = null,
    hint: String? = null,
    text: String? = null,
    allowEmpty: Boolean = false,
    password: Boolean = false,
    maxLength: Int = Int.MAX_VALUE,
    /** More than 1: a multi-line field of at least this height. */
    minLines: Int = 1,
    onDismiss: () -> Unit,
    onOk: (String) -> Unit,
) {
    var v by rememberSaveable { mutableStateOf(initial) }
    val ok = allowEmpty || v.isNotBlank()
    OutisDialog(
        onDismiss = onDismiss,
        title = title,
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                text?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
                OutisTextField(
                    v, { v = it.take(maxLength) }, Modifier.fillMaxWidth(), label = label, placeholder = placeholder,
                    singleLine = minLines == 1, minLines = minLines,
                    visualTransformation = if (password) PasswordVisualTransformation() else VisualTransformation.None,
                    keyboardOptions = if (password) KeyboardOptions(keyboardType = KeyboardType.Password) else KeyboardOptions.Default,
                )
                if (hint != null) Text(hint, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            }
        },
        confirmButton = { PrimaryButton(confirm, onClick = { if (ok) onOk(if (password) v else v.trim()) }, enabled = ok, small = true) },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}
