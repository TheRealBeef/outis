package dev.outis.app.core.ui

import dev.outis.app.core.network.userText
import android.content.Context
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.SignedOutException
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.InlineSpinner
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.QuestionAction
import dev.outis.app.core.ui.components.QuestionCard
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

private const val PREFS = "outis_item_talk"

/** Open / closed per item type, per device (web: localStorage per type). */
private fun openPref(ctx: Context, type: String): Boolean =
    ctx.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("open:$type", false)

private fun setOpenPref(ctx: Context, type: String, open: Boolean) {
    ctx.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean("open:$type", open).apply()
}

/**
 * Tell / Ask on one item (web ui/widgets/itemTalk.js): one collapsed row "Tell or ask"; open = a growing text
 * field + Send, the live status line, "Updated: field → value" with Undo, the note, and the model's questions
 * as question cards (Answer / Skip). Changes apply at once; [onChanged] reloads the screen.
 */
@Composable
fun ItemTalkBox(
    api: OutisApi,
    type: String,
    id: String,
    modifier: Modifier = Modifier,
    onChanged: () -> Unit = {},
    /** "Tune with questions": the model leads; starts on mount; summary + [onTryIt] at the end. */
    interview: Boolean = false,
    onTryIt: (() -> Unit)? = null,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var open by remember(type) { mutableStateOf(interview || openPref(context, type)) }
    var state by remember(type, id) { mutableStateOf(TalkState()) }
    val answers = remember(type, id) { mutableStateMapOf<String, String>() }
    val c = MaterialTheme.colorScheme

    LaunchedEffect(type, id, open) {
        if (!open || interview) return@LaunchedEffect
        attempt { ItemTalk.load(api, type, id) }.onSuccess { state = ItemTalk.loaded(state, it) }
    }

    fun send(text: String, ans: List<Pair<String, String?>> = emptyList()) {
        if (state.busy) return
        state = ItemTalk.started(state)
        scope.launch {
            try {
                ItemTalk.send(api, type, id, text, ans, interview).collect { ev ->
                    when (ev) {
                        is TalkEvent.Status -> state = ItemTalk.status(state, ev.label)
                        is TalkEvent.Done -> {
                            state = ItemTalk.done(state, ev.result)
                            answers.clear()
                            if (ev.result.exchange?.changes?.isNotEmpty() == true) onChanged()
                        }
                        is TalkEvent.Failed -> state = ItemTalk.failed(state, ev.message)
                        TalkEvent.Other -> Unit
                    }
                }
                if (state.busy) state = ItemTalk.failed(state, "The connection ended early; try again.")
            } catch (e: CancellationException) {
                throw e
            } catch (e: SignedOutException) {
                state = ItemTalk.failed(state, "Signed out.")
            } catch (e: Exception) {
                state = ItemTalk.failed(state, e.userText("Could not update the item."))
            }
        }
    }

    LaunchedEffect(type, id, interview) {
        if (interview) send("")
    }

    OutisCard(modifier, contentPadding = androidx.compose.foundation.layout.PaddingValues(0.dp)) {
        Row(
            Modifier.fillMaxWidth().clickable(role = Role.Button, onClickLabel = if (open) "Close" else "Open") {
                open = !open; setOpenPref(context, type, open)
            }.padding(horizontal = Space.md, vertical = Space.sm),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(OutisIcons.MessageSquareText, contentDescription = null, Modifier.size(16.dp), tint = c.muted)
            Spacer(Modifier.width(Space.sm))
            Text(if (interview) "Tune with questions" else "Tell or ask", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
            if (!open && state.busy) InlineSpinner()
            Icon(if (open) OutisIcons.ChevronUp else OutisIcons.ChevronDown, contentDescription = null, Modifier.size(16.dp), tint = c.muted)
        }
        if (!open) return@OutisCard
        Column(Modifier.fillMaxWidth().padding(start = Space.md, end = Space.md, bottom = Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            val ro = state.readOnly
            if (ro != null) {
                Text(ro, style = OutisText.meta, color = c.muted)
                return@Column
            }
            Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(state.input, { state = state.copy(input = it) }, Modifier.weight(1f),
                    placeholder = "Tell it a fact or ask it to change something", singleLine = false, maxLines = 5, enabled = !state.busy)
                PrimaryButton("Send", small = true, icon = OutisIcons.Send, enabled = state.input.isNotBlank() && !state.busy,
                    onClick = { send(state.input) })
            }
            state.status?.let { label ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    InlineSpinner()
                    Spacer(Modifier.width(Space.sm))
                    Text(label, style = MaterialTheme.typography.bodySmall, color = c.muted)
                }
            }
            state.error?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = c.error) }
            state.last?.let { ex ->
                val line = ItemTalk.summary(ex)
                if (line.isNotEmpty()) Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(line, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                    if (ex.canUndo) LinkButton("Undo", onClick = {
                        scope.launch {
                            attempt { ItemTalk.undo(api, type, id, ex.id) }
                                .onSuccess { got -> if (got != null) state = ItemTalk.undone(state, got); onChanged() }
                                .onFailure { state = state.copy(error = it.userText("Could not undo")) }
                        }
                    })
                }
                ex.error?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = c.error) }
                if (ex.note.isNotBlank()) Text(ex.note, style = OutisText.meta, color = c.muted)
                if (ex.refused.isNotEmpty()) Text("Not changed: " + ex.refused.joinToString("; "), style = OutisText.meta, color = c.muted)
            }
            state.questions.forEach { q ->
                QuestionCard(
                    question = q.text,
                    text = answers[q.id].orEmpty(),
                    onText = { answers[q.id] = it },
                    onOption = { send("", listOf(q.id to it)) },
                    onAnswer = { send("", listOf(q.id to answers[q.id].orEmpty().trim())) },
                    chips = q.options.map { it to it },
                    actions = listOf(QuestionAction("Skip") { send("", listOf(q.id to null)) }),
                    busy = state.busy,
                )
            }
            if (interview && ItemTalk.showSummary(state)) {
                Text("Done. It is now:", style = MaterialTheme.typography.bodySmall)
                state.interview?.lines?.forEach { Text(it, style = OutisText.meta, color = c.muted) }
                Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    onTryIt?.let { PrimaryButton("Try it", small = true, onClick = it) }
                    GhostButton("Ask me more", small = true, onClick = { send("") })
                }
            }
            if (state.last != null && !state.busy) GhostButton("Clear", small = true, onClick = {
                scope.launch { attempt { ItemTalk.clear(api, type, id) }.onSuccess { state = TalkState(readOnly = state.readOnly) } }
            })
        }
    }
}
