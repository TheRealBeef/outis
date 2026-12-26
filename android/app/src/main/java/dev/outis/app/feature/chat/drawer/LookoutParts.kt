package dev.outis.app.feature.chat.drawer

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.network.s
import dev.outis.app.core.network.b
import dev.outis.app.core.network.o
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextDecoration
import dev.outis.app.core.network.SessionSummary
import dev.outis.app.core.ui.FiraCode
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import kotlinx.serialization.json.JsonObject

/** lookout/cards.js:110 LESSON_KIND. */
private val LESSON_KIND = mapOf(
    "problem" to "Went wrong", "pattern" to "Pattern noticed", "approach" to "Worked well",
    "preference" to "Your preference", "shortcut" to "Shortcut",
)

/** The lesson lead (lookout/cards.js:132): "Went wrong: <noticed>", else "Lesson: ..." / "Lesson from this chat". */
fun lessonLead(p: JsonObject?): String {
    val kind = LESSON_KIND[p.s("type")]
    val noticed = p.s("noticed")
    return when {
        kind != null -> kind + (noticed?.let { ": $it" } ?: "")
        noticed != null -> "Lesson: $noticed"
        else -> "Lesson from this chat"
    }
}

/** What the lesson's Save writes (lookout/cards.js:114-118). */
fun lessonWhere(p: JsonObject?): String = when (p.s("target")) {
    "memory" -> "Save as a memory:"
    "entity" -> "Add a fact to ${p.s("entity") ?: "the entity"}:"
    "wiki" -> "Edit the wiki page ${p.s("page").orEmpty()}:"
    else -> if (p.b("new")) "Save as a new draft skill ${p.s("skill").orEmpty()}:" else "Propose an update of the skill ${p.s("skill").orEmpty()} (for review):"
}

/** A lesson card's body: lead, target, the text or the proposed edit as before / after (lookout/cards.js `_lessonBody`). */
@Composable
fun LessonBody(c: JsonObject) {
    val p = c.o("payload")
    val col = MaterialTheme.colorScheme
    Text(lessonLead(p), style = OutisText.meta, color = col.muted)
    Text(lessonWhere(p), style = OutisText.meta, color = col.muted)
    val find = p.s("find")
    val append = p.s("append")
    val mono = MaterialTheme.typography.bodySmall.copy(fontFamily = FiraCode)
    when {
        find != null -> {
            Text("Proposed edit", style = MaterialTheme.typography.labelMedium)
            Text("- $find", style = mono, color = col.error, textDecoration = TextDecoration.LineThrough)
            Text("+ ${p.s("replace").orEmpty()}", style = mono, color = col.success)
        }
        append != null -> {
            Text("Proposed addition", style = MaterialTheme.typography.labelMedium)
            Text("+ $append", style = mono, color = col.success)
        }
        else -> Text(c.s("text").orEmpty(), style = MaterialTheme.typography.bodyMedium)
    }
    if (c.b("untrusted")) Text("Written after outside content: check it before you save.", style = OutisText.meta, color = col.warn)
}

/**
 * "Send to chat" (lookout/index.js:191 sendToChat / pickChat): a new chat, this chat, recent chats, search. Lookout
 * queues it as a note; it goes with the next message in that chat. [onPick] gets a chat id, or null for a new chat.
 */
@Composable
fun ChatPickerSheet(d: DrawerApi, current: String, onPick: (String?, String) -> Unit, onDismiss: () -> Unit) {
    var chats by remember { mutableStateOf<List<SessionSummary>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var q by rememberSaveable { mutableStateOf("") }
    LaunchedEffect(Unit) { attempt { d.chats() }.onSuccess { chats = it }.onFailure { error = it.userText() } }
    OutisSheet(onDismiss = onDismiss, title = "Send to chat", icon = OutisIcons.Chat) {
        Text(
            "Lookout queues it as a note; it goes with your next message in that chat.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
        )
        OutisTextField(q, { q = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter), placeholder = "Search chats...")
        CardGroup(null) {
            ListRow("New chat", icon = OutisIcons.Plus, divider = true, onClick = { onPick(null, "the new chat") })
            ListRow("This chat", icon = OutisIcons.Chat, onClick = { onPick(current, "this chat") })
        }
        when {
            error != null -> Text(error!!, Modifier.padding(Space.gutter), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            chats == null -> LoadingState()
            else -> {
                val list = chats!!.filter { it.id != current && !it.automationChat && (q.isBlank() || it.name.orEmpty().contains(q, true)) }
                    .sortedByDescending { it.lastMessageAt ?: it.updatedAt ?: "" }.take(30)
                if (list.isNotEmpty()) CardGroup(if (q.isBlank()) "Recent" else "Matches", count = list.size) {
                    list.forEachIndexed { i, s ->
                        ListRow(s.name ?: "Chat", subtitle = s.model?.substringAfterLast('/'), subtitleLines = 1, divider = i < list.lastIndex, onClick = { onPick(s.id, s.name ?: "the chat") })
                    }
                }
            }
        }
        Column(Modifier.padding(Space.sm)) {}
    }
}
