package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.RelTime
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.automations.ScheduleText
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


@Serializable
data class ReviewState(val enabled: Boolean = false, @SerialName("automation_id") val automationId: String? = null,
                       val day: Int = 0, val time: String = "08:00", @SerialName("next_run") val nextRun: String = "",
                       @SerialName("last_run") val lastRun: String = "", @SerialName("chat_id") val chatId: String? = null)

object ReviewText {
    /** "Next in 3 days · Last 4 days ago", or what the review does while never run. */
    fun line(st: ReviewState): String = listOfNotNull(
        RelTime.of(st.nextRun).takeIf { st.enabled && it.isNotEmpty() }?.let { "Next $it" },
        RelTime.of(st.lastRun).takeIf { it.isNotEmpty() }?.let { "Last $it" },
    ).joinToString(" · ").ifEmpty { "Updates the card, proposes next steps as tasks you approve, adds a Log line" }

    /** PUT body: switch, and day / time while on. */
    fun body(enabled: Boolean, day: Int? = null, time: String? = null): JsonObject = buildJsonObject {
        put("enabled", enabled)
        day?.let { put("day", it) }
        time?.let { put("time", it) }
    }
}

class ProjectReviewApi(private val api: OutisApi) {
    suspend fun get(pid: String): ReviewState = api.get("/api/projects/$pid/review").decode(ReviewState.serializer())
    suspend fun put(pid: String, body: JsonObject): ReviewState = api.putJson("/api/projects/$pid/review", body).decode(ReviewState.serializer())
    suspend fun runNow(automationId: String) { api.postJson("/api/automations/$automationId/run") }
}

/** Overview card: Weekly review switch, day + time (24 h), Run now, Review chat. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun WeeklyReviewCard(api: OutisApi, pid: String, readOnly: Boolean, refreshKey: Int, notify: (String) -> Unit,
                              onOpenChat: (String) -> Unit) {
    val review = remember { ProjectReviewApi(api) }
    val scope = rememberCoroutineScope()
    var st by remember(pid) { mutableStateOf<ReviewState?>(null) }
    var error by remember(pid) { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(pid, refreshKey) { try { st = review.get(pid); error = null } catch (e: Exception) { error = e.userText() } }
    fun save(body: JsonObject) {
        busy = true
        scope.launch { try { st = review.put(pid, body) } catch (e: Exception) { notify(e.userText()) } finally { busy = false } }
    }
    OutisCard(title = "Weekly next steps", icon = OutisIcons.CalendarDays) {
        val s = st
        if (s == null) {
            Text(error ?: "Loading…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            return@OutisCard
        }
        SwitchRow("Weekly next steps", s.enabled, { if (!readOnly && !busy) save(ReviewText.body(it)) }, subtitle = ReviewText.line(s))
        if (s.enabled && !readOnly) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                ScheduleText.DAY_LABELS.forEachIndexed { i, d ->
                    Pill(d, selected = i == s.day, onClick = { if (i != s.day && !busy) save(ReviewText.body(true, day = i)) })
                }
            }
            var timeText by remember(s.time) { mutableStateOf(s.time) }
            val clock = ScheduleText.normClock(timeText)
            OutisTextField(timeText, { v ->
                timeText = v
                ScheduleText.normClock(v).takeIf { it.isNotEmpty() && it != s.time }?.let { save(ReviewText.body(true, time = it)) }
            }, Modifier.fillMaxWidth(), label = "At (24h)", placeholder = "HH:MM",
                errorText = if (timeText.isNotBlank() && clock.isEmpty()) "HH:MM" else null)
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            val aid = s.automationId
            if (s.enabled && !readOnly && aid != null) GhostButton("Run now", {
                busy = true
                scope.launch {
                    try { review.runNow(aid); notify("Weekly next steps started; its next steps arrive in the review chat") }
                    catch (e: Exception) { notify(e.userText()) } finally { busy = false }
                }
            }, icon = OutisIcons.Play, small = true, enabled = !busy)
            s.chatId?.let { cid -> GhostButton("Review chat", { onOpenChat(cid) }, icon = OutisIcons.MessageSquare, small = true) }
        }
    }
}
