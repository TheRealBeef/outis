package dev.outis.app.feature.workspace.ui

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.Toolbar
import androidx.compose.material3.Surface
import androidx.compose.material3.TextButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.unit.dp

/** Text + selection, independent of Compose so the formatting is unit-tested. */
data class TextSel(val text: String, val start: Int, val end: Int)

/** Markdown toolbar actions (bold, italic, code, heading, list, checkbox, quote, link). */
object MdFormat {
    /** Wraps the selection in [mark] (or inserts an empty pair with the cursor inside). Unwraps if already wrapped. */
    fun wrap(s: TextSel, mark: String, closing: String = mark): TextSel {
        val a = minOf(s.start, s.end).coerceIn(0, s.text.length)
        val b = maxOf(s.start, s.end).coerceIn(0, s.text.length)
        val before = s.text.substring(0, a)
        val sel = s.text.substring(a, b)
        val after = s.text.substring(b)
        if (before.endsWith(mark) && after.startsWith(closing) && sel.isNotEmpty()) {
            val t = before.dropLast(mark.length) + sel + after.drop(closing.length)
            return TextSel(t, a - mark.length, b - mark.length)
        }
        val t = before + mark + sel + closing + after
        return TextSel(t, a + mark.length, b + mark.length)
    }

    /** Toggles [prefix] at the start of every line the selection touches. */
    fun linePrefix(s: TextSel, prefix: String): TextSel {
        val a = minOf(s.start, s.end).coerceIn(0, s.text.length)
        val b = maxOf(s.start, s.end).coerceIn(0, s.text.length)
        val lineStart = s.text.lastIndexOf('\n', (a - 1).coerceAtLeast(-1)).let { if (a == 0) 0 else it + 1 }
        val lineEndIdx = s.text.indexOf('\n', b).let { if (it == -1) s.text.length else it }
        val block = s.text.substring(lineStart, lineEndIdx)
        val lines = block.split('\n')
        val allHave = lines.all { it.startsWith(prefix) }
        val newLines = if (allHave) lines.map { it.removePrefix(prefix) } else lines.map { prefix + it }
        val newBlock = newLines.joinToString("\n")
        val t = s.text.substring(0, lineStart) + newBlock + s.text.substring(lineEndIdx)
        val delta = newBlock.length - block.length
        val firstDelta = if (allHave) -prefix.length else prefix.length
        return TextSel(t, (a + firstDelta).coerceIn(lineStart, t.length), (b + delta).coerceIn(0, t.length))
    }

    fun link(s: TextSel): TextSel {
        val a = minOf(s.start, s.end)
        val b = maxOf(s.start, s.end)
        val sel = s.text.substring(a, b)
        val ins = "[$sel](url)"
        val t = s.text.substring(0, a) + ins + s.text.substring(b)
        val urlStart = a + sel.length + 3
        return TextSel(t, urlStart, urlStart + 3)
    }
}

private fun TextFieldValue.sel() = TextSel(text, selection.start, selection.end)
private fun TextSel.value() = TextFieldValue(text, TextRange(start, end))

/**
 * Plain markdown editor with a toolbar above the keyboard.
 * [readOnly] shows the text without the toolbar.
 */
@Composable
fun MarkdownEditor(value: TextFieldValue, onChange: (TextFieldValue) -> Unit, modifier: Modifier = Modifier, readOnly: Boolean = false, markdown: Boolean = true) {
    Column(modifier.fillMaxSize().imePadding()) {
        TextField(
            value = value,
            onValueChange = onChange,
            readOnly = readOnly,
            modifier = Modifier.weight(1f).fillMaxWidth(),
            textStyle = MaterialTheme.typography.bodyMedium.copy(fontFamily = FontFamily.Monospace),
            keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
            colors = TextFieldDefaults.colors(
                focusedContainerColor = MaterialTheme.colorScheme.background,
                unfocusedContainerColor = MaterialTheme.colorScheme.background,
                focusedIndicatorColor = Color.Transparent,
                unfocusedIndicatorColor = Color.Transparent,
            ),
        )
        if (!readOnly && markdown) {
            Toolbar(scroll = true, background = MaterialTheme.colorScheme.card) {
                fun apply(f: (TextSel) -> TextSel) = onChange(f(value.sel()).value())
                Tool("B") { apply { MdFormat.wrap(it, "**") } }
                Tool("I") { apply { MdFormat.wrap(it, "_") } }
                Tool("H") { apply { MdFormat.linePrefix(it, "## ") } }
                Tool("List") { apply { MdFormat.linePrefix(it, "- ") } }
                Tool("Task") { apply { MdFormat.linePrefix(it, "- [ ] ") } }
                Tool("Quote") { apply { MdFormat.linePrefix(it, "> ") } }
                Tool("Code") { apply { MdFormat.wrap(it, "`") } }
                Tool("Link") { apply { MdFormat.link(it) } }
            }
        }
    }
}

/** One formatting button of the editor toolbar (a design-system pill). */
@Composable
private fun Tool(label: String, onClick: () -> Unit) {
    Pill(label, onClick = onClick)
}
