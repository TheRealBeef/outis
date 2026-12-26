package dev.outis.app.feature.chat.composer

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import dev.outis.app.AppContainer
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.chat.ChatItem
import dev.outis.app.feature.chat.cards.Card
import dev.outis.app.feature.chat.cards.CardActions
import dev.outis.app.feature.chat.cards.CardChangedException
import dev.outis.app.feature.chat.cards.CardParser
import dev.outis.app.feature.chat.cards.CardResume
import dev.outis.app.feature.chat.cards.CardView
import dev.outis.app.feature.chat.cards.CardsApi
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject

/** A command's answer (the web's in-chat `<pre>` reply), monospace and selectable. */
@Composable
internal fun ReplySheet(r: CommandReply, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = r.title, closeButton = true) {
        if (r.busy) LoadingState()
        OutisCard(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm)) {
            SelectionContainer {
                Text(
                    r.lines.joinToString("\n"),
                    Modifier.horizontalScroll(rememberScrollState()).padding(Space.md),
                    fontFamily = FontFamily.Monospace,
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        }
    }
}

/**
 * `/messages` (chat/slashCommands.js `_cmdMessages`): your messages in this chat; Rewind removes one and everything
 * after (its text goes back into the box, with Undo), Retry sends it again. Tap = the text into the box.
 */
@Composable
internal fun MessagesSheet(host: ChatCommandHost, vm: ComposerViewModel, onDismiss: () -> Unit) {
    val rows = remember { host.sentMessages() }
    OutisSheet(onDismiss = onDismiss, title = "Your messages in this chat", closeButton = true) {
        Text(
            "Rewind removes a message and everything after it (its text goes back into the box); Retry sends it again.",
            Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.muted,
        )
        CardGroup(null) {
            rows.forEachIndexed { i, m ->
                ListRow(
                    "${i + 1}. " + m.text.replace(Regex("""\s+"""), " ").take(140),
                    subtitle = m.timestamp?.take(16)?.replace('T', ' '),
                    divider = i < rows.lastIndex,
                    trailing = {
                        Row(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                            GhostButton("Rewind", small = true, onClick = { vm.rewindTo(host, m) })
                            GhostButton("Retry", small = true, onClick = { vm.retryFrom(host, m) })
                        }
                    },
                )
            }
        }
    }
}

/** "Update which skill?" (skills/actions.js:88 `pickSkill`): what to fix, then a skill of your own. */
@Composable
internal fun SkillPickSheet(p: SkillPick, onPick: (String, String) -> Unit, onDismiss: () -> Unit) {
    var focus by rememberSaveable { mutableStateOf(p.focus) }
    var q by rememberSaveable { mutableStateOf("") }
    OutisSheet(onDismiss = onDismiss, title = "Update which skill?") {
        Text(
            "The review reads this answer and proposes changes as a card; nothing is saved until you Save.",
            Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.muted,
        )
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            OutisTextField(focus, { focus = it }, placeholder = "What to fix (optional)")
            SearchField(q, { q = it }, placeholder = "Search skills...")
        }
        val shown = p.skills.filter { q.isBlank() || it.first.contains(q, true) || it.second.contains(q, true) }
        CardGroup(null) {
            shown.forEachIndexed { i, (name, desc) ->
                ListRow(name, subtitle = desc.ifBlank { null }, divider = i < shown.lastIndex, onClick = { onPick(name, focus.trim()) })
            }
        }
    }
}

/**
 * A Save as skill / Update skill draft from `/learn` or `/refine` (skills/actions.js `_showCard`), drawn with the
 * chat's own draft card. It also stays on the answer it was made from (`metadata.action_cards`). Save / Discard
 * resolve it in place (`POST /api/drafts/{id}/resolve`, no turn to resume).
 */
@Composable
internal fun DraftSheet(container: AppContainer, sessionId: String, raw: JsonObject, onDismiss: () -> Unit, onNotice: (String) -> Unit) {
    val api = remember { CardsApi(container.api) }
    val scope = rememberCoroutineScope()
    var card by remember(raw) { mutableStateOf(CardParser.draft(raw)) }
    val actions = remember(api) {
        object : CardActions {
            override fun approval(card: Card.Approval, decision: String, reason: String?) = Unit
            override fun answerForm(text: String) = Unit
            override fun draftResolve(card: Card.Draft, decision: String, args: JsonObject?, reason: String?, remember: String?) {
                scope.launch {
                    try {
                        val next = api.resolveDraft(card.draftId, CardResume.draftResolveBody(sessionId, decision, card.digest, reason, args, remember))
                        CardParser.draft(next)?.let { setCard(it) }
                    } catch (e: CancellationException) {
                        throw e
                    } catch (e: CardChangedException) {
                        onNotice(e.userText("This card changed since you saw it: review it again."))
                        refreshDraft(card)
                    } catch (e: Exception) {
                        onNotice("Could not answer the card: ${e.userText()}")
                    }
                }
            }
            override fun draftUndo(card: Card.Draft) {
                scope.launch { attempt { api.undoDraft(card.draftId, sessionId) }.onSuccess { o -> CardParser.draft(o)?.let { setCard(it) } }.onFailure { onNotice("Undo failed: ${it.userText()}") } }
            }
            override fun refreshDraft(card: Card.Draft) {
                scope.launch { attempt { api.draft(card.draftId) }.getOrNull()?.let { o -> CardParser.draft(o)?.let { setCard(it) } } }
            }
            override fun planApprove(card: Card.Plan) = Unit
            override fun planEdit(card: Card.Plan) = Unit
            override fun planDrop(card: Card.Plan) = Unit
            override fun planChange(card: Card.PlanChange, approve: Boolean, reason: String?) = Unit
            override fun planNoteAction(planId: String, note: JsonObject, action: String, onPlan: (JsonObject) -> Unit) = Unit
            override fun openPlanPanel() = Unit
            override fun personaUndo(card: Card.Persona) = Unit
            override fun personaSwitch(card: Card.Persona) = Unit
            override fun openWeb(path: String) = Unit
            fun setCard(c: Card.Draft) { card = c }
        }
    }
    OutisSheet(onDismiss = onDismiss, title = card?.title ?: "Skill draft", closeButton = true) {
        Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) {
            card?.let { CardView(it, actions) } ?: Text("Nothing to show.", color = MaterialTheme.colorScheme.muted)
        }
    }
}

