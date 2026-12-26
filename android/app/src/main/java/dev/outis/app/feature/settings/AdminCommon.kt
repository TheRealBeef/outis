package dev.outis.app.feature.settings

import dev.outis.app.core.ui.runAction
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

/** Error line of an admin page read: a 403 reads as admin-only. */
fun adminErrorText(e: Throwable): String =
    if ((e as? ApiException)?.status == 403) "Only an admin can open this page." else e.userText()

/** Runs [block], shows [done] or the error in the snackbar, then [after] (usually a reload). */
fun CoroutineScope.act(snack: SnackbarHostState, done: String?, after: () -> Unit = {}, block: suspend () -> Unit) =
    runAction(snack, done, always = after) { block() }


/** A row of small buttons inside a card. */
@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun ButtonRow(gutter: Boolean = false, content: @Composable androidx.compose.foundation.layout.FlowRowScope.() -> Unit) {
    androidx.compose.foundation.layout.FlowRow(
        Modifier.fillMaxWidth().padding(horizontal = if (gutter) Space.gutter else Space.md, vertical = Space.sm),
        horizontalArrangement = Arrangement.spacedBy(Space.sm),
        verticalArrangement = Arrangement.spacedBy(Space.sm),
        content = content,
    )
}

/** A whole-number option with Save when changed and within [range]. */
@Composable
internal fun NumberOption(label: String, value: String, range: IntRange, hint: String? = null, onSave: (Int) -> Unit) {
    var v by remember(value) { mutableStateOf(value.toDoubleOrNull()?.toInt()?.toString() ?: "") }
    val n = v.toIntOrNull()
    OutisTextField(
        v, { v = it.filter(Char::isDigit) }, label = label, modifier = Modifier.fillMaxWidth(), supportingText = hint,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
        errorText = if (n != null && n !in range) "${range.first}-${range.last}" else null,
        trailing = { if (n != null && n in range && v != value) LinkButton("Save", onClick = { onSave(n) }) },
    )
}

/** A text option with Save when changed; a [secret] clears after saving. */
@Composable
internal fun TextOption(label: String, value: String, secret: Boolean = false, hint: String? = null, onSave: (String) -> Unit) {
    var v by remember(value) { mutableStateOf(value) }
    OutisTextField(
        v, { v = it }, label = label, modifier = Modifier.fillMaxWidth(), supportingText = hint,
        visualTransformation = if (secret) PasswordVisualTransformation() else androidx.compose.ui.text.input.VisualTransformation.None,
        trailing = { if (v != value && (v.isNotBlank() || !secret)) LinkButton("Save", onClick = { onSave(v.trim()); if (secret) v = "" }) },
    )
}
