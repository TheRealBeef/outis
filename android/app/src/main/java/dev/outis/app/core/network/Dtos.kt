package dev.outis.app.core.network

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

/**
 * Hand-written DTOs. Every class tolerates unknown fields (Json { ignoreUnknownKeys = true })
 * and missing optional fields, since the server adds fields freely.
 */

/** `GET /api/version` (auth-exempt). `api_level` / `min_app_api_level` / `features` are the app handshake (§2.2). */
@Serializable
data class VersionInfo(
    val name: String? = null,
    val version: String? = null,
    @SerialName("api_level") val apiLevel: Int? = null,
    @SerialName("min_app_api_level") val minAppApiLevel: Int? = null,
    val features: List<String> = emptyList(),
)

@Serializable
data class HealthInfo(val status: String? = null)

@Serializable
data class DeviceLoginRequest(
    val username: String,
    val password: String,
    @SerialName("totp_code") val totpCode: String? = null,
    @SerialName("device_name") val deviceName: String,
    val platform: String = "android",
    @SerialName("app_version") val appVersion: String,
)

/**
 * `POST /api/auth/device/login`:
 * 200 `{ok:true, device_id, token, username, is_admin}`, 200 `{ok:false, requires_totp:true}`, 401 `{ok:false, error}`.
 */
@Serializable
data class DeviceLoginResponse(
    val ok: Boolean = false,
    @SerialName("device_id") val deviceId: JsonElement? = null,
    val token: String? = null,
    val username: String? = null,
    @SerialName("is_admin") val isAdmin: Boolean = false,
    @SerialName("requires_totp") val requiresTotp: Boolean = false,
    val error: String? = null,
    val detail: JsonElement? = null,
)

/**
 * One row of `GET /api/sessions` (src/chat/routes/sessions.py:352-494): a bare JSON array, ordered
 * `is_important DESC, updated_at DESC`, archived excluded. Times are ISO-8601 with offset
 * (core/database.py `utc_iso`). `running` / `waiting` / `status` come from the chat turn's status record.
 */
@Serializable
data class SessionSummary(
    val id: String,
    val name: String? = null,
    val model: String? = null,
    @SerialName("endpoint_id") val endpointId: String? = null,
    @SerialName("endpoint_name") val endpointName: String? = null,
    val folder: String? = null,
    val tags: List<String> = emptyList(),
    @SerialName("is_important") val isImportant: Boolean = false,
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("updated_at") val updatedAt: String? = null,
    @SerialName("last_message_at") val lastMessageAt: String? = null,
    val mode: String? = null,
    @SerialName("message_count") val messageCount: Int = 0,
    @SerialName("automation_chat") val automationChat: Boolean = false,
    /** The turn is preparing, running or waiting on the model (`status.state`). */
    val running: Boolean = false,
    /** The chat turn's status record words `{state, reason, label}` (src/app/status.py `turn_brief`). */
    val status: JsonObject? = null,
)

/**
 * `GET /api/history/{id}?limit=N` (src/chat/routes/history.py:415-522, DB path with paging):
 * `{history:[...], model, name, offset, limit, total, has_more_before, has_more_after}`.
 */
@Serializable
data class HistoryPage(
    val history: List<HistoryMessage> = emptyList(),
    val model: String? = null,
    val name: String? = null,
    val offset: Int = 0,
    val limit: Int = 0,
    val total: Int = 0,
    @SerialName("has_more_before") val hasMoreBefore: Boolean = false,
    @SerialName("has_more_after") val hasMoreAfter: Boolean = false,
)

/**
 * One saved message `{role, content, metadata?}` (src/chat/routes/history.py:400-413). `content` is a string or
 * null (tool-call-only assistant rows). Reasoning lives in `metadata.thinking`
 * (src/chat/request.py:1640-1698), tools in `metadata.tool_events` (src/agent/loop.py:23600-23678).
 */
@Serializable
data class HistoryMessage(
    val role: String,
    val content: JsonElement? = null,
    val metadata: HistoryMetadata? = null,
)

@Serializable
data class HistoryMetadata(
    @SerialName("_db_id") val dbId: String? = null,
    val timestamp: String? = null,
    val thinking: String? = null,
    @SerialName("thinking_time") val thinkingTime: JsonElement? = null,
    @SerialName("thinking_interrupted") val thinkingInterrupted: Boolean = false,
    @SerialName("tool_events") val toolEvents: List<ToolEventDto> = emptyList(),
    @SerialName("round_texts") val roundTexts: List<JsonElement> = emptyList(),
    val stopped: Boolean = false,
    val model: String? = null,
    val attachments: List<AttachmentDto> = emptyList(),
)

/** A saved tool event (src/agent/loop.py:23600-23678); many optional fields are ignored for now. */
@Serializable
data class ToolEventDto(
    val round: JsonElement? = null,
    val tool: String? = null,
    val desc: JsonElement? = null,
    val describe: JsonElement? = null,
    val command: JsonElement? = null,
    val output: JsonElement? = null,
    @SerialName("exit_code") val exitCode: JsonElement? = null,
    val held: JsonElement? = null,
)

@Serializable
data class AttachmentDto(
    val id: String? = null,
    val name: String? = null,
    val mime: String? = null,
    val size: Long? = null,
)

/** `GET /api/default-chat` (src/models/routes/models.py:2776-2836). Empty strings when none is configured. */
@Serializable
data class DefaultChat(
    @SerialName("endpoint_id") val endpointId: String? = null,
    @SerialName("endpoint_url") val endpointUrl: String? = null,
    val model: String? = null,
    @SerialName("endpoint_name") val endpointName: String? = null,
)

/** `POST /api/session` -> `SessionResponse` (src/app/request_models.py:104-109). */
@Serializable
data class CreatedSession(
    val id: String,
    val name: String? = null,
    val model: String? = null,
)

/**
 * `GET /api/chat/stream_status/{sid}` (src/chat/routes/chat.py:4516-4538; idle shape src/agent/turn_status.py:196-210):
 * `{status:"streaming", ...}` or `{status:"idle", last, waiting?}`.
 */
@Serializable
data class StreamStatus(
    val status: String? = null,
    val detached: Boolean = false,
    /** Request still building its turn; no run to resume yet. */
    val preparing: Boolean = false,
    val mode: String? = null,
    val last: String? = null,
    val waiting: String? = null,
    /** The chat turn's status record (src/app/status.py `chat_turn`; feature/status/StatusRecord.kt parses it). */
    val record: JsonObject? = null,
) {
    val isStreaming: Boolean get() = status == "streaming"
}

/** `POST /api/chat/stop/{sid}` -> `{stopped, saved}` (src/chat/routes/chat.py:4492-4503). */
@Serializable
data class StopResult(val stopped: Boolean = false, val saved: Boolean = false)
