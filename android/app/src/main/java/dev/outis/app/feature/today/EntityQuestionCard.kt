package dev.outis.app.feature.today

import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.QuestionAction
import dev.outis.app.core.ui.components.QuestionCard

/**
 * One entity question (web entities/questions.js `questionCard`): question, quoted context, name and source
 * (tap opens it), option chips, a short answer field, Skip, Not sure (item yes / no questions) and Decide later. Never starts a chat. A card whose
 * subject changed meanwhile shows the server's "Already changed" as its error line and leaves (TodayViewModel).
 */
@Composable
fun EntityQuestionCard(
    q: EntityQuestion,
    onAnswer: (option: String?, text: String?, act: String?, onError: (String) -> Unit) -> Unit,
    onOpen: (() -> Unit)?,
    modifier: Modifier = Modifier,
    /** New / Changed since you looked (Needs you seen list). */
    seen: dev.outis.app.core.network.SeenMark = dev.outis.app.core.network.SeenMark(),
    canLater: Boolean = true,
    fieldModifier: Modifier = Modifier,
) {
    var text by rememberSaveable(q.id) { mutableStateOf("") }
    var busy by rememberSaveable(q.id) { mutableStateOf(false) }
    var error by rememberSaveable(q.id) { mutableStateOf<String?>(null) }
    fun send(option: String? = null, typed: String? = null, act: String? = null) {
        if (busy) return
        busy = true
        error = null
        onAnswer(option, typed, act) { busy = false; error = it }
    }
    QuestionCard(
        question = q.question.ifBlank { "Who is this?" },
        text = text,
        onText = { text = it.take(Answers.CHARS) },
        onOption = { send(option = it) },
        onAnswer = { send(typed = text.trim()) },
        modifier = modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
        quote = q.proposal?.let { p -> listOf(p.answer, *p.evidence.toTypedArray()).filter(String::isNotBlank).joinToString("\n") } ?: q.quote,
        meta = listOfNotNull(EntityQuestions.meta(q).ifBlank { null }, when {
            seen.isNew -> "New"
            seen.isChanged -> "Changed"
            else -> null
        }).joinToString(" · "),
        onMeta = onOpen,
        chips = EntityQuestions.cardChips(q),
        actions = listOfNotNull(QuestionAction("Skip") { send(act = "skip") },
            if (q.unsure) QuestionAction("Not sure") { send(act = "unsure") } else null,
            if (canLater) QuestionAction(dev.outis.app.core.network.AppSpecs.current.inbox.decideLaterLabel.ifBlank { "Decide later" }) { send(act = "later") } else null),
        busy = busy,
        error = error,
        fieldModifier = fieldModifier,
    )
}
