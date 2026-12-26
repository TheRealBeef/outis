package dev.outis.app.core.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.muted

/** One tail action under a [QuestionCard] (Skip, Decide later). */
class QuestionAction(val label: String, val run: () -> Unit)

/**
 * The one question card (web entities/questions.js `questionCard`): question, quoted context, meta (tap opens
 * it), option chips, a short answer field, Answer and the [actions]. Entity questions and Tell / Ask use it.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun QuestionCard(
    question: String,
    text: String,
    onText: (String) -> Unit,
    onOption: (String) -> Unit,
    onAnswer: () -> Unit,
    modifier: Modifier = Modifier,
    quote: String = "",
    meta: String = "",
    onMeta: (() -> Unit)? = null,
    chips: List<Pair<String, String>> = emptyList(),
    actions: List<QuestionAction> = emptyList(),
    busy: Boolean = false,
    error: String? = null,
    fieldModifier: Modifier = Modifier,
) {
    val c = MaterialTheme.colorScheme
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Text(question, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold)
        if (quote.isNotBlank()) Text("“$quote”", style = OutisText.meta, fontStyle = FontStyle.Italic, color = c.muted)
        if (meta.isNotBlank()) {
            if (onMeta != null) LinkButton(meta, onClick = onMeta)
            else Text(meta, style = OutisText.meta, color = c.muted)
        }
        if (chips.isNotEmpty()) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                chips.forEach { (value, label) -> Pill(label, enabled = !busy, onClick = { onOption(value) }) }
            }
        }
        // a longer answer with line breaks (answer queue takes up to 4000 characters)
        OutisTextField(text, onText, fieldModifier.fillMaxWidth(), singleLine = false, maxLines = 6,
            placeholder = if (chips.isEmpty()) "Your answer" else "Or say it in your words")
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            PrimaryButton("Answer", small = true, enabled = text.isNotBlank() && !busy, onClick = onAnswer)
            actions.forEach { a -> GhostButton(a.label, small = true, enabled = !busy, onClick = a.run) }
        }
        error?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = c.error) }
    }
}
