package dev.outis.app.feature.chat.composer

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.PlanState
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.automations.QueueStart
import dev.outis.app.feature.automations.QueueStartFields
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put

/** `request` of a queued message (web chat/sendLater.js `_requestFields`): the turn's fields as the chat stream reads them. */
object SendLater {
    fun request(req: TurnRequest): JsonObject = buildJsonObject {
        for ((k, v) in req.fields) put(k, v)
        put("plan_state", (req.planState ?: PlanState.AUTO).wire)
        put("mode", if (req.agentMode) "agent" else "chat")
        if (req.attachmentIds.isNotEmpty()) put("attachments", JsonArray(req.attachmentIds.map { JsonPrimitive(it) }).toString())
    }

    /** First start condition: after this chat when it is running (it waits for the turn), else when the queue is free. */
    fun defaultStart(sessionId: String?, running: Boolean): QueueStart =
        if (running && sessionId != null) QueueStart(QueueStart.AFTER_CHAT, sessionId) else QueueStart()
}

/** The header chip's text (chat/sendLater.js `_paintChip`). */
object SendLaterText {
    fun chip(queued: List<JsonObject>): String {
        val first = queued.firstOrNull() ?: return ""
        val status = (first["status"] as? JsonPrimitive)?.contentOrNull
        val start = (first["start_text"] as? JsonPrimitive)?.contentOrNull.orEmpty()
        val text = if (status == "running") "Queued item running" else "Later: $start"
        return if (queued.size > 1) "$text (+${queued.size - 1})" else text
    }
}

/**
 * Send later (web chat/sendLater.js `_open`): in this chat (once it started) or as a new chat, and when it starts
 * (queue free / after a chat / at a time). Queued chats run one at a time; Automations > Queue lists them.
 */
@Composable
fun SendLaterSheet(api: OutisApi, sessionId: String?, running: Boolean, onQueue: (newChat: Boolean, start: QueueStart) -> Unit, onDismiss: () -> Unit) {
    var newChat by remember(sessionId) { mutableStateOf(sessionId == null) }
    var start by remember(sessionId) { mutableStateOf(SendLater.defaultStart(sessionId, running)) }
    OutisSheet(onDismiss = onDismiss, title = "Send later", icon = OutisIcons.Clock) {
        RadioRow("In this chat", selected = !newChat, enabled = sessionId != null, onClick = { newChat = false },
            subtitle = if (sessionId == null) "This chat has not started yet" else null)
        RadioRow("As a new chat", selected = newChat, onClick = { newChat = true })
        QueueStartFields(api, start, { start = it }, defaultChat = sessionId)
        Text("Queued chats run one at a time; Automations > Queue lists them.", Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            PrimaryButton("Queue", small = true, onClick = { onQueue(newChat, start) })
            GhostButton("Cancel", small = true, onClick = onDismiss)
        }
    }
}
