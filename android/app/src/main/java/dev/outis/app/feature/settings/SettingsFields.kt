package dev.outis.app.feature.settings

import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSwitch
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.RadioRow
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

/**
 * One settings row. Switches act at once; every other kind opens an editor dialog. Saves one key
 * per POST, as static/js/settings/cards.js does.
 */
@Composable
fun SettingRow(
    spec: SettingSpec,
    value: JsonElement?,
    editable: Boolean,
    saving: Boolean,
    isAdmin: Boolean,
    onSave: (JsonElement) -> Unit,
    onOpenWeb: () -> Unit,
    context: String? = null,
    /** The native page that edits this key (SettingsNav.nativePage), shown instead of "Edit on web". */
    nativePage: String? = null,
) {
    var editing by remember { mutableStateOf(false) }
    val control = spec.control
    val missing = value == null && spec.kind != FieldKind.SECRET
    val canEdit = editable && control != SettingSpec.Control.READ_ONLY && control != SettingSpec.Control.WEB_ONLY
    val summary = when {
        !isAdmin && missing -> "Admin only"
        control == SettingSpec.Control.WEB_ONLY -> nativePage?.let { "Edit on Settings > $it" } ?: "Edit on web"
        control == SettingSpec.Control.READ_ONLY -> SettingInput.summary(spec, value).let { if (it == "(empty)") "Not set" else it } + " · on Settings > " + (nativePage ?: "Roles")
        else -> SettingInput.summary(spec, value)
    }
    val webish = control == SettingSpec.Control.WEB_ONLY || control == SettingSpec.Control.READ_ONLY
    val subtitle = listOfNotNull(
        context,
        summary.takeIf(String::isNotEmpty),
        spec.hint,
        if (spec.protected) "The agent cannot change this" else null,
    ).joinToString("\n").ifEmpty { null }
    ListRow(
        title = spec.label,
        subtitle = subtitle,
        subtitleLines = 4,
        enabled = canEdit || webish || (control == SettingSpec.Control.SWITCH && editable),
        leading = if (SettingInput.changed(spec, value)) {
            { Box(Modifier.size(Space.sm).clip(CircleShape).background(MaterialTheme.colorScheme.primary)) }
        } else null,
        trailing = {
            when {
                saving -> CircularProgressIndicator(Modifier.size(Dimens.iconSmall + Space.xs), strokeWidth = Borders.focused)
                control == SettingSpec.Control.SWITCH -> OutisSwitch(
                    checked = SettingInput.isOn(spec, value),
                    onCheckedChange = { on -> onSave(SettingInput.switchValue(spec, on)) },
                    enabled = editable,
                )
                webish && nativePage != null -> Icon(OutisIcons.ChevronRight, contentDescription = "Open $nativePage", tint = MaterialTheme.colorScheme.onSurfaceVariant)
                webish -> Icon(OutisIcons.OpenExternal, contentDescription = "Edit on web", tint = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        },
        onClick = if (canEdit || webish) {
            {
                when {
                    webish -> onOpenWeb()
                    control == SettingSpec.Control.SWITCH -> onSave(SettingInput.switchValue(spec, !SettingInput.isOn(spec, value)))
                    else -> editing = true
                }
            }
        } else null,
    )
    if (editing) {
        val close = { editing = false }
        val save: (JsonElement) -> Unit = { v -> onSave(v); editing = false }
        when (control) {
            SettingSpec.Control.CHOICE -> ChoiceDialog(spec, value, close, save)
            SettingSpec.Control.CHOICE_MAP -> ChoiceMapDialog(spec, value, close, save)
            else -> TextEditDialog(spec, value, close, save)
        }
    }
}

@Composable
private fun ResetButton(spec: SettingSpec, value: JsonElement?, onSave: (JsonElement) -> Unit) {
    val d = spec.default
    if (d != null && SettingInput.changed(spec, value)) {
        LinkButton("Reset to default", onClick = { onSave(d) })
    }
}

@Composable
private fun ChoiceDialog(spec: SettingSpec, value: JsonElement?, onDismiss: () -> Unit, onSave: (JsonElement) -> Unit) {
    OutisDialog(
        onDismiss = onDismiss,
        title = spec.label,
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                if (spec.choices.none { sameJson(it.value, value) } && value != null) {
                    Text("Saved: ${value.display().ifEmpty { "(empty)" }}", style = MaterialTheme.typography.bodySmall)
                }
                spec.choices.forEach { c ->
                    RadioRow(c.label, selected = sameJson(c.value, value), onClick = { onSave(c.value) })
                }
            }
        },
        confirmButton = { LinkButton("Close", onClick = onDismiss) },
        dismissButton = { ResetButton(spec, value, onSave) },
    )
}

@Composable
private fun ChoiceMapDialog(spec: SettingSpec, value: JsonElement?, onDismiss: () -> Unit, onSave: (JsonElement) -> Unit) {
    val current = (value as? JsonObject).orEmpty()
    var draft by remember { mutableStateOf(spec.entries.associate { e -> e.key to (current[e.key] ?: e.default) }) }
    OutisDialog(
        onDismiss = onDismiss,
        title = spec.label,
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                spec.entries.forEach { e ->
                    var open by remember { mutableStateOf(false) }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(e.label, Modifier.weight(1f))
                        Box {
                            GhostButton(
                                spec.choices.firstOrNull { sameJson(it.value, draft[e.key]) }?.label ?: draft[e.key].display(),
                                onClick = { open = true },
                                small = true,
                            )
                            DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                                spec.choices.forEach { c ->
                                    DropdownMenuItem(text = { Text(c.label) }, onClick = {
                                        draft = draft + (e.key to c.value)
                                        open = false
                                    })
                                }
                            }
                        }
                    }
                }
            }
        },
        confirmButton = {
            LinkButton("Save", onClick = {
                val out = LinkedHashMap<String, JsonElement>(current)
                draft.forEach { (k, v) -> if (v != null) out[k] = v }
                onSave(JsonObject(out))
            })
        },
        dismissButton = { LinkButton("Cancel", onClick = onDismiss) },
    )
}

@Composable
private fun TextEditDialog(spec: SettingSpec, value: JsonElement?, onDismiss: () -> Unit, onSave: (JsonElement) -> Unit) {
    var text by remember { mutableStateOf(SettingInput.editText(spec, value)) }
    var problem by remember { mutableStateOf<String?>(null) }
    val multi = spec.kind == FieldKind.TEXTAREA || spec.kind == FieldKind.LINES
    val number = spec.kind == FieldKind.INT || spec.kind == FieldKind.FLOAT
    fun parse(): SettingInput.Parsed = when (spec.kind) {
        FieldKind.INT, FieldKind.FLOAT -> SettingInput.number(spec, text)
        FieldKind.LINES -> SettingInput.lines(text)
        else -> SettingInput.text(spec, text)
    }
    OutisDialog(
        onDismiss = onDismiss,
        title = spec.label,
        text = {
            Column {
                val placeholder = when {
                    spec.kind == FieldKind.SECRET && value.display().isNotEmpty() -> "Set (type to replace)"
                    number && spec.default != null -> SettingInput.editText(spec, spec.default)
                    else -> null
                }
                OutisTextField(
                    value = text,
                    onValueChange = { text = it; problem = null },
                    singleLine = !multi,
                    minLines = if (multi) 4 else 1,
                    modifier = Modifier.fillMaxWidth().heightIn(max = 360.dp),
                    visualTransformation = if (spec.kind == FieldKind.SECRET) PasswordVisualTransformation() else androidx.compose.ui.text.input.VisualTransformation.None,
                    keyboardOptions = KeyboardOptions(
                        keyboardType = when {
                            number && spec.kind == FieldKind.INT -> KeyboardType.Number
                            number -> KeyboardType.Decimal
                            spec.kind == FieldKind.SECRET -> KeyboardType.Password
                            else -> KeyboardType.Text
                        },
                    ),
                    placeholder = placeholder,
                )
                val hint = when {
                    problem != null -> problem
                    number && spec.min != null && spec.max != null ->
                        "From ${SettingInput.editText(spec, kotlinx.serialization.json.JsonPrimitive(spec.min))} to " +
                            SettingInput.editText(spec, kotlinx.serialization.json.JsonPrimitive(spec.max)) + (spec.unit?.let { " $it" } ?: "")
                    spec.kind == FieldKind.LINES -> "One entry per line."
                    else -> null
                }
                if (hint != null) {
                    Text(
                        hint,
                        style = MaterialTheme.typography.bodySmall,
                        color = if (problem != null) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(top = Space.xs),
                    )
                }
                if (spec.kind == FieldKind.SECRET && value.display().isNotEmpty()) {
                    LinkButton("Clear", onClick = { onSave(kotlinx.serialization.json.JsonPrimitive("")) }, danger = true)
                }
            }
        },
        confirmButton = {
            LinkButton("Save", onClick = {
                if (spec.kind == FieldKind.SECRET && text.isEmpty()) {
                    onDismiss()
                } else {
                    when (val p = parse()) {
                        is SettingInput.Parsed.Ok -> onSave(p.value)
                        is SettingInput.Parsed.Bad -> problem = p.message
                    }
                }
            })
        },
        dismissButton = {
            Row {
                ResetButton(spec, value, onSave)
                LinkButton("Cancel", onClick = onDismiss)
            }
        },
    )
}
