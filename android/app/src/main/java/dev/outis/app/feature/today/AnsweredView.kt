package dev.outis.app.feature.today

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted

/**
 * Needs you > Answered (web notify/answered.js): each answer with its state and every change it made (all apply at
 * once; before -> after for edits and removes). Undo (the whole answer), Adjust (reply again: intake runs on top of
 * the earlier result), Open (a changed item), Retry / Edit answer (failed), Dismiss (needs you / failed; Undo = Reopen),
 * Reopen (closed). Polls while an answer is being worked on.
 */
@Composable
internal fun AnsweredList(vm: TodayViewModel, go: (NeedsOpen) -> Unit) {
    val list = vm.answers.value
    LaunchedEffect(Unit) { vm.loadAnswers() }
    LaunchedEffect(list) {
        if ((list?.working ?: 0) > 0) { kotlinx.coroutines.delay(ANSWERS_POLL_MS); vm.loadAnswers() }
    }
    dev.outis.app.core.platform.events.OnLive(Answers.SOURCE) { vm.loadAnswers() }
    vm.answers.error?.let { Text(it, Modifier.padding(Space.md), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error) }
    val rows = list?.answers.orEmpty()
    if (list != null && rows.isEmpty() && list.questions.isEmpty()) {
        Text("No answers yet. What you answer shows here.", Modifier.padding(Space.md),
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
    }
    rows.forEach { a -> AnsweredRow(a, vm, go, Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) }
    list?.questions.orEmpty().forEach { q -> AnsweredQuestion(q, go, Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) }
}

@Composable
private fun AnsweredQuestion(q: dev.outis.app.feature.questions.QuestionCard, go: (NeedsOpen) -> Unit, modifier: Modifier) {
    val c = MaterialTheme.colorScheme
    val shown = q.answer?.shown.orEmpty().map { it.question.ifBlank { q.title } to it.answer.ifBlank { "Skipped" } }
        .ifEmpty { listOf(q.title to q.answer?.text.orEmpty().ifBlank { "Sent" }) }
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Badge("Answered", tone = BadgeTone.Success)
        shown.forEach { (question, answer) ->
            Text(question, style = MaterialTheme.typography.bodyMedium)
            Text("You said", style = OutisText.meta, color = c.muted)
            Text(answer, style = MaterialTheme.typography.bodySmall)
        }
        q.sessionId?.takeIf { it.isNotBlank() }?.let { sid -> LinkButton("Open its chat", onClick = { go(NeedsOpen(NeedsTarget.Chat(sid))) }) }
    }
}

private const val ANSWERS_POLL_MS = 3000L

private fun tone(status: String): BadgeTone = when (status) {
    "applied" -> BadgeTone.Success
    "needs_you" -> BadgeTone.Accent
    "failed" -> BadgeTone.Error
    else -> BadgeTone.Neutral
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun AnsweredRow(a: KnowledgeAnswer, vm: TodayViewModel, go: (NeedsOpen) -> Unit, modifier: Modifier = Modifier,
                         /** False in Needs you: its shared foot has the Dismiss. */
                         dismiss: Boolean = true) {
    val c = MaterialTheme.colorScheme
    var reply by rememberSaveable(a.id) { mutableStateOf("") }
    var editing by rememberSaveable(a.id) { mutableStateOf<String?>(null) }
    if (editing == "retry" && reply.isEmpty()) reply = a.answer
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Badge(Answers.word(a.status), tone = tone(a.status))
            if (a.title.isNotBlank()) Text(a.title, style = OutisText.meta, color = c.muted)
        }
        Text(a.question, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold)
        Text("You said", style = OutisText.meta, color = c.muted)
        Text(a.answer, style = MaterialTheme.typography.bodySmall)
        a.adjust.forEach { Text(it, style = MaterialTheme.typography.bodySmall) }
        if (Answers.open(a)) Text(Answers.waitText(a), style = OutisText.meta, color = c.muted)
        if (a.note.isNotBlank()) Text(a.note, style = OutisText.meta, color = c.muted)
        if (a.status == "closed" && a.closed.isNotBlank()) Text(a.closed, style = OutisText.meta, color = c.muted)
        a.changes.forEach { ChangeLine(it, go) }
        Answers.clarifyWaits(a)?.let { cl ->
            Text(cl.text, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold)
            if (cl.options.isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                cl.options.forEach { o -> Pill(o, onClick = { vm.answerAction(a.id, "adjust", o) }) }
            }
            if (editing == null) editing = "adjust"
        }
        if (a.status == "failed") Text(a.error.ifBlank { "Could not take it in." }, style = MaterialTheme.typography.bodySmall, color = c.error)
        editing?.let { mode ->
            OutisTextField(reply, { reply = it.take(Answers.CHARS) }, Modifier.fillMaxWidth(), singleLine = false, maxLines = 6,
                placeholder = if (mode == "retry") "Your answer" else "What should change?")
            PrimaryButton("Send", small = true, enabled = reply.isNotBlank(), onClick = {
                vm.answerAction(a.id, mode, reply.trim()); reply = ""; editing = null
            })
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (a.status == "failed") {
                PrimaryButton("Retry", small = true, onClick = { vm.answerAction(a.id, "retry") })
                if (editing == null) GhostButton("Edit answer", small = true, onClick = { editing = "retry" })
            }
            if (a.canUndo && !Answers.open(a)) GhostButton("Undo", small = true, onClick = { vm.answerAction(a.id, "undo") })
            if (a.canDismiss && dismiss) GhostButton("Dismiss", small = true, onClick = { vm.answerAction(a.id, "dismiss") })
            if (a.canReopen) GhostButton("Reopen", small = true, onClick = { vm.answerAction(a.id, "reopen") })
            if (Answers.canAdjust(a) && editing == null) GhostButton("Adjust", small = true, onClick = { editing = "adjust" })
        }
    }
}

@Composable
private fun ChangeLine(ch: AnswerChange, go: (NeedsOpen) -> Unit) {
    val c = MaterialTheme.colorScheme
    Column {
        Text(ch.label, style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.SemiBold,
            color = if (ch.state == "error") c.error else c.onSurface)
        if (ch.detail.isNotBlank()) Text(ch.detail, style = OutisText.meta, color = c.muted)
        if (ch.error.isNotBlank()) Text("Not done: ${ch.error}", style = OutisText.meta, color = c.error)
        Answers.openTarget(ch)?.let { (feature, arg) -> LinkButton("Open", onClick = { go(NeedsOpen(NeedsTarget.Feature(feature, arg))) }) }
    }
}
