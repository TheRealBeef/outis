package dev.outis.app.feature.automations

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.DateText
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.muted
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * When a queued chat message starts (src/agent/chat_queue.py `START_KINDS`; web automations/queueFields.js):
 * `free` = when the queue is free, `after_chat` = after [sessionId] finishes, `time` = at [at].
 */
data class QueueStart(val kind: String = FREE, val sessionId: String? = null, val at: Instant? = null) {
    /** Why it can't be sent ("Pick a date and time."), else null. */
    fun problem(): String? = when (kind) {
        AFTER_CHAT -> if (sessionId.isNullOrBlank()) "Pick the chat to wait for." else null
        TIME -> if (at == null) "Pick a date and time." else null
        else -> null
    }

    /** `start_kind` / `start_session_id` / `start_at` as the queue routes read them. */
    fun fields(): JsonObject = buildJsonObject {
        put("start_kind", kind)
        if (kind == AFTER_CHAT) sessionId?.let { put("start_session_id", it) }
        if (kind == TIME) at?.let { put("start_at", it.toString()) }
    }

    companion object {
        const val FREE = "free"
        const val AFTER_CHAT = "after_chat"
        const val TIME = "time"
        val OPTIONS = listOf(FREE to "When the queue is free", AFTER_CHAT to "After a chat finishes", TIME to "At a time")

        /** A queued item's own start condition (`start_kind`, `start_session_id`, `start_at`). */
        fun of(kind: String?, sessionId: String?, at: String?): QueueStart = QueueStart(
            kind = kind?.takeIf { k -> OPTIONS.any { it.first == k } } ?: FREE,
            sessionId = sessionId?.takeIf { it.isNotBlank() },
            at = dev.outis.app.core.ui.RelTime.parse(at),
        )

        fun atText(at: Instant?, zone: ZoneId = ZoneId.systemDefault()): String =
            at?.atZone(zone)?.let { DateText.weekdayMonthDay(it) + ", " + DateText.time(it) } ?: "Pick a date and time"
    }
}

/**
 * The start condition fields (shared by Automations > Queue's Edit and the composer's Send later): a radio per kind,
 * the chat to wait for (running chats first, then recent; no automation chats), the date and time.
 * [defaultChat] is preselected when "After a chat finishes" is picked.
 */
@Composable
fun QueueStartFields(api: OutisApi, start: QueueStart, onChange: (QueueStart) -> Unit, defaultChat: String? = null) {
    var chats by remember { mutableStateOf<List<dev.outis.app.core.network.SessionSummary>?>(null) }
    var pickDate by remember { mutableStateOf(false) }
    var pickTime by remember { mutableStateOf<LocalDate?>(null) }
    LaunchedEffect(start.kind == QueueStart.AFTER_CHAT) {
        if (start.kind == QueueStart.AFTER_CHAT && chats == null) {
            chats = attempt { api.sessions() }.getOrDefault(emptyList()).filter { !it.automationChat && it.folder != dev.outis.app.core.network.SyncPrefShapes.AUTOMATIONS_FOLDER }
                .let { all -> all.filter { it.running } + all.filterNot { it.running }.sortedByDescending { it.lastMessageAt ?: it.updatedAt ?: "" }.take(40) }
        }
    }
    Column(Modifier.fillMaxWidth()) {
        Text("Start", Modifier.padding(horizontal = Space.gutter), style = MaterialTheme.typography.labelLarge)
        QueueStart.OPTIONS.forEach { (k, label) ->
            RadioRow(label, selected = start.kind == k, onClick = {
                onChange(when (k) {
                    QueueStart.AFTER_CHAT -> start.copy(kind = k, sessionId = start.sessionId ?: defaultChat)
                    QueueStart.TIME -> start.copy(kind = k, at = start.at ?: Instant.now().plusSeconds(3600))
                    else -> start.copy(kind = k)
                })
            })
        }
        when (start.kind) {
            QueueStart.AFTER_CHAT -> {
                val list = chats
                if (list == null) Text("Loading chats…", Modifier.padding(horizontal = Space.gutter), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                else Column(Modifier.heightIn(max = 240.dp).verticalScroll(rememberScrollState())) {
                    val shown = if (start.sessionId != null && list.none { it.id == start.sessionId }) listOf(dev.outis.app.core.network.SessionSummary(start.sessionId, "This chat")) + list else list
                    shown.forEach { s ->
                        RadioRow((s.name?.ifBlank { null } ?: "Untitled chat") + if (s.running) " (running)" else "", selected = s.id == start.sessionId,
                            onClick = { onChange(start.copy(sessionId = s.id)) })
                    }
                }
            }
            QueueStart.TIME -> GhostButton(QueueStart.atText(start.at), onClick = { pickDate = true }, small = true, modifier = Modifier.padding(horizontal = Space.gutter))
        }
    }
    if (pickDate) {
        val initial = start.at?.atZone(ZoneId.systemDefault())?.toLocalDate() ?: LocalDate.now()
        dev.outis.app.feature.tasks.DatePick(initial, onDismiss = { pickDate = false }) { d -> pickDate = false; pickTime = d }
    }
    pickTime?.let { day ->
        val initial = start.at?.atZone(ZoneId.systemDefault())?.toLocalTime() ?: LocalTime.now().plusHours(1).withMinute(0)
        dev.outis.app.feature.tasks.TimePick(initial, onDismiss = { pickTime = null }) { t ->
            pickTime = null
            onChange(start.copy(at = LocalDateTime.of(day, t).atZone(ZoneId.systemDefault()).toInstant()))
        }
    }
}
